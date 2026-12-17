import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def fk(name, table, **kwargs):
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="SET NULL"), **kwargs
    )


def created_at():
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade():
    op.create_table(
        "settlements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        fk("customer_id", "customers"),
        fk("supplier_id", "suppliers"),
        sa.Column("counterparty_name", sa.String(200), nullable=False),
        fk("document_id", "documents"),
        fk("purchase_order_id", "purchase_orders"),
        fk("invoice_file_id", "attachments"),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("due_date", sa.Date()),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("memo", sa.Text()),
        fk("created_by", "users"),
        created_at(),
        sa.CheckConstraint("kind IN ('receivable', 'payable')", name="ck_settlements_kind"),
        sa.CheckConstraint("status IN ('open', 'cancelled')", name="ck_settlements_status"),
        sa.CheckConstraint("amount > 0", name="ck_settlements_amount"),
    )
    op.create_table(
        "transactions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tx_date", sa.Date(), nullable=False),
        sa.Column("direction", sa.String(12), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("counterparty", sa.String(200), nullable=False),
        fk("settlement_id", "settlements"),
        fk("evidence_file_id", "attachments"),
        sa.Column("memo", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        fk("created_by", "users"),
        created_at(),
        sa.CheckConstraint(
            "direction IN ('deposit', 'withdrawal')", name="ck_transactions_direction"
        ),
        sa.CheckConstraint("amount > 0", name="ck_transactions_amount"),
    )
    op.create_index("ix_transactions_settlement_id", "transactions", ["settlement_id"])


def downgrade():
    op.drop_table("transactions")
    op.drop_table("settlements")