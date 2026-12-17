import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def now_column(name):
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade():
    op.create_table(
        "template_groups",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("description", sa.String(500)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "templates",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "group_id", sa.Integer(), sa.ForeignKey("template_groups.id"), nullable=False
        ),
        sa.Column("doc_type", sa.String(50), nullable=False),
        sa.Column("description", sa.String(1000)),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")
        ),
        now_column("created_at"),
        now_column("updated_at"),
    )
    op.create_table(
        "template_versions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "template_id",
            sa.Integer(),
            sa.ForeignKey("templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("filename", sa.String(200), nullable=False),
        sa.Column("stored_name", sa.String(32), nullable=False, unique=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("analysis", sa.JSON(), nullable=False),
        sa.Column("fields", sa.JSON()),
        sa.Column("change_summary", sa.JSON()),
        sa.Column("note", sa.String(500)),
        sa.Column("is_current", sa.Boolean(), nullable=False),
        sa.Column(
            "uploaded_by", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")
        ),
        now_column("created_at"),
        sa.UniqueConstraint("template_id", "version_no", name="uq_template_version_no"),
    )
    op.create_index(
        "uq_template_current",
        "template_versions",
        ["template_id"],
        unique=True,
        postgresql_where=sa.text("is_current"),
    )


def downgrade():
    op.drop_table("template_versions")
    op.drop_table("templates")
    op.drop_table("template_groups")