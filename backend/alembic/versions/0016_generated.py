import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def fk(name, table):
    return sa.Column(name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="SET NULL"))


def upgrade():
    op.create_table(
        "generated_documents",
        sa.Column("id", sa.Integer(), primary_key=True),
        fk("template_id", "templates"),
        fk("template_version_id", "template_versions"),
        sa.Column("template_name", sa.String(200), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("stored_name", sa.String(32), nullable=False, unique=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("input_values", sa.JSON(), nullable=False),
        sa.Column("rows", sa.JSON(), nullable=False),
        sa.Column("issues", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        fk("customer_id", "customers"),
        fk("project_id", "projects"),
        fk("created_by", "users"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('verified', 'unverified')", name="ck_generated_status"
        ),
    )


def downgrade():
    op.drop_table("generated_documents")