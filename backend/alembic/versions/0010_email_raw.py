import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("emails", sa.Column("raw_name", sa.String(32)))


def downgrade():
    op.drop_column("emails", "raw_name")