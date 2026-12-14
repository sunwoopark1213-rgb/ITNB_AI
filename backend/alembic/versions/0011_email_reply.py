import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "emails",
        sa.Column(
            "needs_reply", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
    )
    op.add_column("emails", sa.Column("draft", sa.Text()))


def downgrade():
    op.drop_column("emails", "draft")
    op.drop_column("emails", "needs_reply")