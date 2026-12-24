from datetime import date, datetime, timedelta, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    Date,
    BigInteger,
    Integer,
    UniqueConstraint,
    Column,
    Table,
    JSON,
    Index,
    text,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
KST = timezone(timedelta(hours=9))


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin', 'executive', 'staff')", name="ck_users_role"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    department: Mapped[str | None] = mapped_column(String(50))
    position: Mapped[str | None] = mapped_column(String(30))
    role: Mapped[str] = mapped_column(String(20), server_default="staff")
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

class UserSession(Base):
    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255), index=True)
    ip: Mapped[str | None] = mapped_column(String(45))
    target_type: Mapped[str | None] = mapped_column(String(30))
    target_id: Mapped[int | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Customer(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    business_number: Mapped[str | None] = mapped_column(String(20), unique=True)
    contact_name: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    memo: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )



class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'active', 'on_hold', 'done')",
            name="ck_projects_status",
        ),
        CheckConstraint("due_date >= start_date", name="ck_projects_dates"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(20))
    start_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    customer: Mapped["Customer | None"] = relationship()

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint("status IN ('todo', 'doing', 'done')", name="ck_tasks_status"),
        CheckConstraint(
            "priority IN ('low', 'normal', 'high')", name="ck_tasks_priority"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL"), index=True
    )
    assignee_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    status: Mapped[str] = mapped_column(String(20))
    priority: Mapped[str] = mapped_column(String(20))
    due_date: Mapped[date | None] = mapped_column(Date)
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    project: Mapped["Project | None"] = relationship()
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assignee_id])

    @property
    def project_name(self):
        return self.project.name if self.project else None

    @property
    def assignee_name(self):
        return self.assignee.name if self.assignee else None


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("end_at >= start_at", name="ck_events_times"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    location: Mapped[str | None] = mapped_column(String(200))
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    description: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    customer: Mapped["Customer | None"] = relationship()
    project: Mapped["Project | None"] = relationship()

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None

    @property
    def project_name(self):
        return self.project.name if self.project else None



class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("kind IN ('quote', 'delivery')", name="ck_documents_kind"),
        CheckConstraint("status IN ('draft', 'issued')", name="ck_documents_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    number: Mapped[str | None] = mapped_column(String(30), unique=True)
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    customer_name: Mapped[str] = mapped_column(String(200))
    issue_date: Mapped[date] = mapped_column(Date)
    tax_type: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10))
    supply_amount: Mapped[int] = mapped_column(BigInteger)
    vat_amount: Mapped[int] = mapped_column(BigInteger)
    total_amount: Mapped[int] = mapped_column(BigInteger)
    memo: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    items: Mapped[list["DocumentItem"]] = relationship(
        cascade="all, delete-orphan", order_by="DocumentItem.id"
    )


class DocumentItem(Base):
    __tablename__ = "document_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    spec: Mapped[str | None] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(BigInteger)

    @property
    def amount(self):
        return self.quantity * self.unit_price



class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(20))
    filename: Mapped[str] = mapped_column(String(200))
    stored_name: Mapped[str] = mapped_column(String(32), unique=True)
    content_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    issue_date: Mapped[date | None] = mapped_column(Date)
    supply_amount: Mapped[int | None] = mapped_column(BigInteger)
    vat_amount: Mapped[int | None] = mapped_column(BigInteger)
    memo: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    customer: Mapped["Customer | None"] = relationship()
    document: Mapped["Document | None"] = relationship()

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None

    @property
    def document_number(self):
        return self.document.number if self.document else None


class Product(Base):
    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("name", "spec", name="uq_products_name_spec"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    spec: Mapped[str] = mapped_column(String(200))
    unit_price: Mapped[int] = mapped_column(BigInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())



class Email(Base):
    __tablename__ = "emails"
    __table_args__ = (
        UniqueConstraint("owner_id", "source", "uid", name="uq_emails_uid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(10))
    uid: Mapped[str] = mapped_column(String(100))
    sender_name: Mapped[str] = mapped_column(String(200))
    sender_address: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    attachment_names: Mapped[list] = mapped_column(JSON)
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    category: Mapped[str] = mapped_column(String(20))
    raw_name: Mapped[str | None] = mapped_column(String(32))
    needs_reply: Mapped[bool] = mapped_column(Boolean, server_default="false")
    draft: Mapped[str | None] = mapped_column(Text)
    is_important: Mapped[bool] = mapped_column(Boolean, server_default="false")
    customer: Mapped["Customer | None"] = relationship()

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None



class Approval(Base):
    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'cancelled')",
            name="ck_approvals_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text)
    amount: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(10))
    requester_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    approver_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    document_hash: Mapped[str | None] = mapped_column(String(64))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    requester: Mapped["User | None"] = relationship(foreign_keys=[requester_id])
    approver: Mapped["User | None"] = relationship(foreign_keys=[approver_id])
    document: Mapped["Document | None"] = relationship()
    events: Mapped[list["ApprovalEvent"]] = relationship(
        cascade="all, delete-orphan", order_by="ApprovalEvent.id"
    )

    @property
    def requester_name(self):
        return self.requester.name if self.requester else None

    @property
    def approver_name(self):
        return self.approver.name if self.approver else None

    @property
    def document_number(self):
        return self.document.number if self.document else None


class ApprovalEvent(Base):
    __tablename__ = "approval_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    approval_id: Mapped[int] = mapped_column(
        ForeignKey("approvals.id", ondelete="CASCADE")
    )
    actor_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(20))
    comment: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    actor: Mapped["User | None"] = relationship()

    @property
    def actor_name(self):
        return self.actor.name if self.actor else None



class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    business_number: Mapped[str | None] = mapped_column(String(20), unique=True)
    contact_name: Mapped[str | None] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    memo: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("group_name", "name", name="uq_categories_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    group_name: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())



purchase_order_categories = Table(
    "purchase_order_categories",
    Base.metadata,
    Column(
        "order_id",
        ForeignKey("purchase_orders.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "category_id",
        ForeignKey("categories.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'pending', 'ordered', 'awaiting_delivery', "
            "'partial', 'delivered', 'cancelled')",
            name="ck_purchase_orders_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str | None] = mapped_column(String(30), unique=True)
    order_date: Mapped[date] = mapped_column(Date)
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL")
    )
    supplier_name: Mapped[str] = mapped_column(String(200))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    tax_type: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20))
    is_urgent: Mapped[bool] = mapped_column(Boolean, server_default="false")
    delivery_date: Mapped[date | None] = mapped_column(Date)
    delivery_terms: Mapped[str | None] = mapped_column(String(500))
    supply_amount: Mapped[int] = mapped_column(BigInteger)
    vat_amount: Mapped[int] = mapped_column(BigInteger)
    total_amount: Mapped[int] = mapped_column(BigInteger)
    memo: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    items: Mapped[list["PurchaseOrderItem"]] = relationship(
        cascade="all, delete-orphan", order_by="PurchaseOrderItem.id"
    )
    categories: Mapped[list["Category"]] = relationship(
        secondary=purchase_order_categories, order_by="Category.id"
    )
    customer: Mapped["Customer | None"] = relationship()
    project: Mapped["Project | None"] = relationship()
    document: Mapped["Document | None"] = relationship()

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None

    @property
    def project_name(self):
        return self.project.name if self.project else None

    @property
    def document_number(self):
        return self.document.number if self.document else None


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    spec: Mapped[str | None] = mapped_column(String(200))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(BigInteger)

    @property
    def amount(self):
        return self.quantity * self.unit_price



class TemplateGroup(Base):
    __tablename__ = "template_groups"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())


class Template(Base):
    __tablename__ = "templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    group_id: Mapped[int] = mapped_column(ForeignKey("template_groups.id"))
    doc_type: Mapped[str] = mapped_column(String(50))
    description: Mapped[str | None] = mapped_column(String(1000))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    group: Mapped["TemplateGroup"] = relationship()
    versions: Mapped[list["TemplateVersion"]] = relationship(
        cascade="all, delete-orphan", order_by="TemplateVersion.version_no"
    )

    @property
    def group_name(self):
        return self.group.name

    @property
    def current_version(self):
        return next((v for v in self.versions if v.is_current), None)


class TemplateVersion(Base):
    __tablename__ = "template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version_no", name="uq_template_version_no"),
        Index(
            "uq_template_current",
            "template_id",
            unique=True,
            postgresql_where=text("is_current"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    template_id: Mapped[int] = mapped_column(
        ForeignKey("templates.id", ondelete="CASCADE")
    )
    version_no: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(200))
    stored_name: Mapped[str] = mapped_column(String(32), unique=True)
    kind: Mapped[str] = mapped_column(String(10))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    analysis: Mapped[dict] = mapped_column(JSON)
    fields: Mapped[list | None] = mapped_column(JSON)
    change_summary: Mapped[list | None] = mapped_column(JSON)
    note: Mapped[str | None] = mapped_column(String(500))
    is_current: Mapped[bool] = mapped_column(Boolean)
    uploaded_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )



class GeneratedDocument(Base):
    __tablename__ = "generated_documents"
    __table_args__ = (
        CheckConstraint(
            "status IN ('verified', 'unverified')", name="ck_generated_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    template_id: Mapped[int | None] = mapped_column(
        ForeignKey("templates.id", ondelete="SET NULL")
    )
    template_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("template_versions.id", ondelete="SET NULL")
    )
    template_name: Mapped[str] = mapped_column(String(200))
    version_no: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(10))
    filename: Mapped[str] = mapped_column(String(200))
    stored_name: Mapped[str] = mapped_column(String(32), unique=True)
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    input_values: Mapped[dict] = mapped_column(JSON)
    rows: Mapped[list] = mapped_column(JSON)
    item_rows: Mapped[list] = mapped_column(JSON, server_default=text("'[]'::json"))
    source_type: Mapped[str | None] = mapped_column(String(10))
    source_id: Mapped[int | None] = mapped_column()
    source_label: Mapped[str | None] = mapped_column(String(200))
    issues: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    creator: Mapped["User | None"] = relationship(foreign_keys=[created_by])

    @property
    def creator_name(self):
        return self.creator.name if self.creator else None



class Delivery(Base):
    __tablename__ = "deliveries"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'preparing', 'delivered', 'cancelled')",
            name="ck_deliveries_status",
        ),
        CheckConstraint(
            "inspection_status IN ('not_required', 'scheduled', 'in_progress', "
            "'passed', 'failed', 'reinspect')",
            name="ck_deliveries_inspection",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    purchase_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="SET NULL")
    )
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    scheduled_date: Mapped[date] = mapped_column(Date)
    delivered_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))
    inspection_status: Mapped[str] = mapped_column(String(12))
    inspection_scheduled_date: Mapped[date | None] = mapped_column(Date)
    inspection_date: Mapped[date | None] = mapped_column(Date)
    inspection_note: Mapped[str | None] = mapped_column(String(1000))
    inspection_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="SET NULL")
    )
    memo: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    customer: Mapped["Customer | None"] = relationship()
    project: Mapped["Project | None"] = relationship()
    purchase_order: Mapped["PurchaseOrder | None"] = relationship()
    document: Mapped["Document | None"] = relationship()
    inspection_file: Mapped["Attachment | None"] = relationship()

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None

    @property
    def project_name(self):
        return self.project.name if self.project else None

    @property
    def purchase_order_number(self):
        return self.purchase_order.number if self.purchase_order else None

    @property
    def document_number(self):
        return self.document.number if self.document else None

    @property
    def inspection_file_name(self):
        return self.inspection_file.filename if self.inspection_file else None

    @property
    def is_delayed(self):
        return (
            self.status in ("scheduled", "preparing")
            and self.scheduled_date < datetime.now(KST).date()
        )

    @property
    def inspection_overdue(self):
        return (
            self.status == "delivered"
            and self.inspection_status in ("scheduled", "in_progress", "reinspect")
            and self.inspection_scheduled_date is not None
            and self.inspection_scheduled_date < datetime.now(KST).date()
        )



class Settlement(Base):
    __tablename__ = "settlements"
    __table_args__ = (
        CheckConstraint("kind IN ('receivable', 'payable')", name="ck_settlements_kind"),
        CheckConstraint("status IN ('open', 'cancelled')", name="ck_settlements_status"),
        CheckConstraint("amount > 0", name="ck_settlements_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    title: Mapped[str] = mapped_column(String(200))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    supplier_id: Mapped[int | None] = mapped_column(
        ForeignKey("suppliers.id", ondelete="SET NULL")
    )
    counterparty_name: Mapped[str] = mapped_column(String(200))
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    purchase_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("purchase_orders.id", ondelete="SET NULL")
    )
    invoice_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="SET NULL")
    )
    amount: Mapped[int] = mapped_column(BigInteger)
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10))
    memo: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    document: Mapped["Document | None"] = relationship()
    purchase_order: Mapped["PurchaseOrder | None"] = relationship()
    invoice_file: Mapped["Attachment | None"] = relationship()
    entries: Mapped[list["Transaction"]] = relationship(
        back_populates="settlement", order_by="Transaction.id"
    )

    @property
    def transactions(self):
        return [t for t in self.entries if t.is_active]

    @property
    def paid_amount(self):
        return sum(t.amount for t in self.entries if t.is_active)

    @property
    def outstanding(self):
        return max(self.amount - self.paid_amount, 0)

    @property
    def state(self):
        if self.status == "cancelled":
            return "cancelled"
        paid = self.paid_amount
        if paid >= self.amount:
            return "paid"
        return "partial" if paid > 0 else "unpaid"

    @property
    def is_overdue(self):
        return (
            self.status == "open"
            and self.due_date is not None
            and self.due_date < datetime.now(KST).date()
            and self.paid_amount < self.amount
        )

    @property
    def document_number(self):
        return self.document.number if self.document else None

    @property
    def purchase_order_number(self):
        return self.purchase_order.number if self.purchase_order else None

    @property
    def invoice_file_name(self):
        return self.invoice_file.filename if self.invoice_file else None


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint(
            "direction IN ('deposit', 'withdrawal')", name="ck_transactions_direction"
        ),
        CheckConstraint("amount > 0", name="ck_transactions_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    tx_date: Mapped[date] = mapped_column(Date)
    direction: Mapped[str] = mapped_column(String(12))
    amount: Mapped[int] = mapped_column(BigInteger)
    counterparty: Mapped[str] = mapped_column(String(200))
    settlement_id: Mapped[int | None] = mapped_column(
        ForeignKey("settlements.id", ondelete="SET NULL"), index=True
    )
    evidence_file_id: Mapped[int | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="SET NULL")
    )
    memo: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    settlement: Mapped["Settlement | None"] = relationship(back_populates="entries")
    evidence_file: Mapped["Attachment | None"] = relationship()

    @property
    def settlement_title(self):
        return self.settlement.title if self.settlement else None

    @property
    def evidence_file_name(self):
        return self.evidence_file.filename if self.evidence_file else None



class Deal(Base):
    __tablename__ = "deals"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pipeline', 'ordered', 'cancelled')", name="ck_deals_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    customer_name: Mapped[str] = mapped_column(String(200))
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    status: Mapped[str] = mapped_column(String(10))
    reference_size: Mapped[int | None] = mapped_column(BigInteger)
    participation_amount: Mapped[int | None] = mapped_column(BigInteger)
    order_amount: Mapped[int | None] = mapped_column(BigInteger)
    order_date: Mapped[date | None] = mapped_column(Date)
    memo: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    project: Mapped["Project | None"] = relationship()
    entries: Mapped[list["DealRevenue"]] = relationship(
        order_by="DealRevenue.id", cascade="all, delete-orphan"
    )

    @property
    def revenues(self):
        return [r for r in self.entries if r.is_active]

    @property
    def revenue_total(self):
        return sum(r.amount for r in self.revenues)

    @property
    def cost_total(self):
        return sum(r.cost_amount for r in self.revenues)

    @property
    def gross_profit(self):
        return self.revenue_total - self.cost_total

    @property
    def margin(self):
        total = self.revenue_total
        return round(self.gross_profit / total * 100, 1) if total else None

    @property
    def backlog(self):
        if self.status != "ordered" or self.order_amount is None:
            return None
        return max(self.order_amount - self.revenue_total, 0)

    @property
    def project_name(self):
        return self.project.name if self.project else None


class DealRevenue(Base):
    __tablename__ = "deal_revenues"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_deal_revenues_amount"),
        CheckConstraint("cost_amount >= 0", name="ck_deal_revenues_cost"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    deal_id: Mapped[int] = mapped_column(
        ForeignKey("deals.id", ondelete="CASCADE"), index=True
    )
    rev_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[int] = mapped_column(BigInteger)
    cost_amount: Mapped[int] = mapped_column(BigInteger, server_default="0")
    note: Mapped[str | None] = mapped_column(String(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Target(Base):
    __tablename__ = "targets"
    __table_args__ = (
        UniqueConstraint("year", "period_type", "period", "metric", name="uq_targets"),
        CheckConstraint("amount >= 0", name="ck_targets_amount"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    year: Mapped[int] = mapped_column(Integer)
    period_type: Mapped[str] = mapped_column(String(8))
    period: Mapped[int] = mapped_column(Integer)
    metric: Mapped[str] = mapped_column(String(12))
    amount: Mapped[int] = mapped_column(BigInteger)
    updated_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )



class RecurringTask(Base):
    __tablename__ = "recurring_tasks"
    __table_args__ = (
        CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly', 'yearly')",
            name="ck_recurring_frequency",
        ),
        CheckConstraint(
            "status IN ('active', 'paused', 'ended')", name="ck_recurring_status"
        ),
        CheckConstraint("shift IN ('none', 'prev', 'next')", name="ck_recurring_shift"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    target: Mapped[str | None] = mapped_column(String(200))
    customer_id: Mapped[int | None] = mapped_column(
        ForeignKey("customers.id", ondelete="SET NULL")
    )
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("projects.id", ondelete="SET NULL")
    )
    assignee_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    frequency: Mapped[str] = mapped_column(String(8))
    repeat_every: Mapped[int] = mapped_column(Integer)
    weekdays: Mapped[list] = mapped_column(JSON, server_default=text("'[]'::json"))
    month_day: Mapped[int | None] = mapped_column(Integer)
    month: Mapped[int | None] = mapped_column(Integer)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    max_count: Mapped[int | None] = mapped_column(Integer)
    shift: Mapped[str] = mapped_column(String(4))
    lead_days: Mapped[list] = mapped_column(JSON, server_default=text("'[]'::json"))
    repeat_alert_days: Mapped[int | None] = mapped_column(Integer)
    checklist: Mapped[list] = mapped_column(JSON, server_default=text("'[]'::json"))
    memo: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(8))
    created_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    customer: Mapped["Customer | None"] = relationship()
    project: Mapped["Project | None"] = relationship()
    assignee: Mapped["User | None"] = relationship(foreign_keys=[assignee_id])
    occurrences: Mapped[list["RecurringOccurrence"]] = relationship(
        back_populates="task", order_by="RecurringOccurrence.seq",
        cascade="all, delete-orphan",
    )

    @property
    def customer_name(self):
        return self.customer.name if self.customer else None

    @property
    def project_name(self):
        return self.project.name if self.project else None

    @property
    def assignee_name(self):
        return self.assignee.name if self.assignee else None

    @property
    def pending(self):
        return next((o for o in self.occurrences if o.status == "pending"), None)

    @property
    def next_due(self):
        pending = self.pending
        return pending.due_date if pending else None

    @property
    def is_overdue(self):
        pending = self.pending
        return (
            self.status == "active"
            and pending is not None
            and pending.due_date < datetime.now(KST).date()
        )

    @property
    def days_until(self):
        pending = self.pending
        return (pending.due_date - datetime.now(KST).date()).days if pending else None

    @property
    def done_count(self):
        return sum(1 for o in self.occurrences if o.status == "done")


class RecurringOccurrence(Base):
    __tablename__ = "recurring_occurrences"
    __table_args__ = (
        UniqueConstraint("task_id", "seq", name="uq_occurrence_seq"),
        UniqueConstraint("task_id", "due_date", name="uq_occurrence_due"),
        CheckConstraint(
            "status IN ('pending', 'done', 'skipped', 'cancelled')",
            name="ck_occurrence_status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    task_id: Mapped[int] = mapped_column(
        ForeignKey("recurring_tasks.id", ondelete="CASCADE"), index=True
    )
    seq: Mapped[int] = mapped_column(Integer)
    due_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10))
    completed_date: Mapped[date | None] = mapped_column(Date)
    completed_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    result: Mapped[str | None] = mapped_column(String(14))
    note: Mapped[str | None] = mapped_column(Text)
    checklist_results: Mapped[list | None] = mapped_column(JSON)
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("documents.id", ondelete="SET NULL")
    )
    file_id: Mapped[int | None] = mapped_column(
        ForeignKey("attachments.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    task: Mapped["RecurringTask"] = relationship(back_populates="occurrences")
    completer: Mapped["User | None"] = relationship(foreign_keys=[completed_by])

    @property
    def task_title(self):
        return self.task.title

    @property
    def task_status(self):
        return self.task.status

    @property
    def customer_name(self):
        return self.task.customer_name

    @property
    def assignee_id(self):
        return self.task.assignee_id

    @property
    def assignee_name(self):
        return self.task.assignee_name

    @property
    def checklist(self):
        return list(self.task.checklist or [])

    @property
    def completed_by_name(self):
        return self.completer.name if self.completer else None

    @property
    def is_overdue(self):
        return (
            self.status == "pending"
            and self.task.status == "active"
            and self.due_date < datetime.now(KST).date()
        )

    @property
    def days_until(self):
        if self.status != "pending":
            return None
        return (self.due_date - datetime.now(KST).date()).days


class RecurringAlert(Base):
    __tablename__ = "recurring_alerts"
    __table_args__ = (
        UniqueConstraint("occurrence_id", "kind", "alert_date", name="uq_recurring_alert"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    occurrence_id: Mapped[int] = mapped_column(
        ForeignKey("recurring_occurrences.id", ondelete="CASCADE")
    )
    kind: Mapped[str] = mapped_column(String(8))
    alert_date: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Holiday(Base):
    __tablename__ = "holidays"

    id: Mapped[int] = mapped_column(primary_key=True)
    holiday_date: Mapped[date] = mapped_column(Date, unique=True)
    name: Mapped[str] = mapped_column(String(100))

class ValidationSettings(Base):
    __tablename__ = "validation_settings"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    config: Mapped[dict] = mapped_column(JSON)


class ValidationRun(Base):
    __tablename__ = "validation_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    author: Mapped[int] = mapped_column(ForeignKey("users.id"))
    previous: Mapped[int | None] = mapped_column(ForeignKey("validation_runs.id"), unique=True)
    created: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    payload: Mapped[dict] = mapped_column(JSON)
    review: Mapped[dict | None] = mapped_column(JSON)
