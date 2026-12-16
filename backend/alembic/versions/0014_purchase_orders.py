import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def fk(name, table, ondelete="SET NULL"):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete=ondelete))


def upgrade():
    op.create_table(
        "purchase_orders",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("number", sa.String(30), unique=True),
        sa.Column("order_date", sa.Date(), nullable=False),
        fk("supplier_id", "suppliers"),
        sa.Column("supplier_name", sa.String(200), nullable=False),
        fk("customer_id", "customers"),
        fk("project_id", "projects"),
        fk("document_id", "documents"),
        sa.Column("tax_type", sa.String(10), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("is_urgent", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("delivery_date", sa.Date()),
        sa.Column("delivery_terms", sa.String(500)),
        sa.Column("supply_amount", sa.BigInteger(), nullable=False),
        sa.Column("vat_amount", sa.BigInteger(), nullable=False),
        sa.Column("total_amount", sa.BigInteger(), nullable=False),
        sa.Column("memo", sa.Text()),
        fk("created_by", "users"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'pending', 'ordered', 'awaiting_delivery', "
            "'partial', 'delivered', 'cancelled')",
            name="ck_purchase_orders_status",
        ),
    )
    op.create_table(
        "purchase_order_items",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("spec", sa.String(200)),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_purchase_order_items_order_id", "purchase_order_items", ["order_id"])
    op.create_table(
        "purchase_order_categories",
        sa.Column(
            "order_id",
            sa.Integer(),
            sa.ForeignKey("purchase_orders.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "category_id",
            sa.Integer(),
            sa.ForeignKey("categories.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )


def downgrade():
    op.drop_table("purchase_order_categories")
    op.drop_table("purchase_order_items")
    op.drop_table("purchase_orders")