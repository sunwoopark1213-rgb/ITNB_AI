from alembic import op
import sqlalchemy as sa

revision = "0024"
down_revision = "0023"


def upgrade():
    op.add_column("users", sa.Column("department", sa.String(50)))
    op.create_table(
        "validation_settings",
        sa.Column(
            "project_id", sa.Integer, sa.ForeignKey("projects.id"), primary_key=True
        ),
        sa.Column("config", sa.JSON, nullable=False),
    )
    op.create_table(
        "validation_runs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "project_id",
            sa.Integer,
            sa.ForeignKey("projects.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("author", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "previous", sa.Integer, sa.ForeignKey("validation_runs.id"), unique=True
        ),
        sa.Column(
            "created",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("payload", sa.JSON, nullable=False),
        sa.Column("review", sa.JSON),
    )


def downgrade():
    op.drop_table("validation_runs")
    op.drop_table("validation_settings")
    op.drop_column("users", "department")
