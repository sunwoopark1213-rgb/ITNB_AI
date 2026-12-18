import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def fk(name, table, **kwargs):
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="SET NULL"), **kwargs
    )


def upgrade():
    op.create_table(
        "deals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        fk("customer_id", "customers"),
        sa.Column("customer_name", sa.String(200), nullable=False),
        fk("project_id", "projects"),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("reference_size", sa.BigInteger()),
        sa.Column("participation_amount", sa.BigInteger()),
        sa.Column("order_amount", sa.BigInteger()),
        sa.Column("order_date", sa.Date()),
        sa.Column("memo", sa.Text()),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        fk("created_by", "users"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('pipeline', 'ordered', 'cancelled')", name="ck_deals_status"
        ),
    )
    op.create_table(
        "deal_revenues",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "deal_id", sa.Integer(), sa.ForeignKey("deals.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rev_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.Column("cost_amount", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("note", sa.String(500)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        fk("created_by", "users"),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("amount > 0", name="ck_deal_revenues_amount"),
        sa.CheckConstraint("cost_amount >= 0", name="ck_deal_revenues_cost"),
    )
    op.create_index("ix_deal_revenues_deal_id", "deal_revenues", ["deal_id"])
    targets = op.create_table(
        "targets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("period_type", sa.String(8), nullable=False),
        sa.Column("period", sa.Integer(), nullable=False),
        sa.Column("metric", sa.String(12), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        fk("updated_by", "users"),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("year", "period_type", "period", "metric", name="uq_targets"),
        sa.CheckConstraint("amount >= 0", name="ck_targets_amount"),
    )
    # 2027년 연 매출 목표 150억 원 (관리자가 수정 가능)
    op.bulk_insert(
        targets,
        [{"year": 2027, "period_type": "year", "period": 0, "metric": "revenue",
          "amount": 15_000_000_000}],
    )


def downgrade():
    op.drop_table("targets")
    op.drop_table("deal_revenues")
    op.drop_table("deals")