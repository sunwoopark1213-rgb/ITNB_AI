import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def fk(name, table):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="SET NULL"))


def upgrade():
    op.create_table(
        "deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        fk("customer_id", "customers"),
        fk("project_id", "projects"),
        fk("purchase_order_id", "purchase_orders"),
        fk("document_id", "documents"),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("delivered_date", sa.Date()),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("inspection_status", sa.String(12), nullable=False),
        sa.Column("inspection_scheduled_date", sa.Date()),
        sa.Column("inspection_date", sa.Date()),
        sa.Column("inspection_note", sa.String(1000)),
        fk("inspection_file_id", "attachments"),
        sa.Column("memo", sa.Text()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        fk("created_by", "users"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('scheduled', 'preparing', 'delivered', 'cancelled')",
            name="ck_deliveries_status",
        ),
        sa.CheckConstraint(
            "inspection_status IN ('not_required', 'scheduled', 'in_progress', "
            "'passed', 'failed', 'reinspect')",
            name="ck_deliveries_inspection",
        ),
    )


def downgrade():
    op.drop_table("deliveries")