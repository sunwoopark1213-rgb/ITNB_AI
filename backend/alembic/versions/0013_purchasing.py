import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def active_column():
    return sa.Column(
        "is_active", sa.Boolean(), nullable=False, server_default=sa.true()
    )


def upgrade():
    op.create_table(
        "suppliers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("business_number", sa.String(20), unique=True),
        sa.Column("contact_name", sa.String(100)),
        sa.Column("phone", sa.String(50)),
        sa.Column("email", sa.String(255)),
        sa.Column("memo", sa.Text()),
        active_column(),
    )
    categories = op.create_table(
        "categories",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("group_name", sa.String(50), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("description", sa.String(500)),
        active_column(),
        sa.UniqueConstraint("group_name", "name", name="uq_categories_name"),
    )
    names = ["서버", "스토리지", "네트워크", "부품", "라이선스", "유지보수"]
    op.bulk_insert(
        categories, [{"group_name": "제품군", "name": name} for name in names]
    )


def downgrade():
    op.drop_table("categories")
    op.drop_table("suppliers")