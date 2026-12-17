import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("generated_documents", sa.Column("source_type", sa.String(10)))
    op.add_column("generated_documents", sa.Column("source_id", sa.Integer()))
    op.add_column("generated_documents", sa.Column("source_label", sa.String(200)))


def downgrade():
    op.drop_column("generated_documents", "source_label")
    op.drop_column("generated_documents", "source_id")
    op.drop_column("generated_documents", "source_type")