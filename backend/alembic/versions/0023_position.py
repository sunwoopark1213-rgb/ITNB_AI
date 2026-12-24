from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"


def upgrade():
    op.add_column("users", sa.Column("position", sa.String(30), nullable=True))


def downgrade():
    op.drop_column("users", "position")
