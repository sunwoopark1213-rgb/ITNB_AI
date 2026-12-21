import sqlalchemy as sa
from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def fk(name, table, **kwargs):
    return sa.Column(
        name, sa.Integer(), sa.ForeignKey(f"{table}.id", ondelete="SET NULL"), **kwargs
    )


def json_list(name):
    return sa.Column(
        name, sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")
    )


def now_column(name):
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
    )


def upgrade():
    op.create_table(
        "recurring_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("target", sa.String(200)),
        fk("customer_id", "customers"),
        fk("project_id", "projects"),
        fk("assignee_id", "users"),
        sa.Column("frequency", sa.String(8), nullable=False),
        sa.Column("repeat_every", sa.Integer(), nullable=False),
        json_list("weekdays"),
        sa.Column("month_day", sa.Integer()),
        sa.Column("month", sa.Integer()),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date()),
        sa.Column("max_count", sa.Integer()),
        sa.Column("shift", sa.String(4), nullable=False),
        json_list("lead_days"),
        sa.Column("repeat_alert_days", sa.Integer()),
        json_list("checklist"),
        sa.Column("memo", sa.Text()),
        sa.Column("status", sa.String(8), nullable=False),
        fk("created_by", "users"),
        now_column("created_at"),
        now_column("updated_at"),
        sa.CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly', 'yearly')",
            name="ck_recurring_frequency",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused', 'ended')", name="ck_recurring_status"
        ),
        sa.CheckConstraint(
            "shift IN ('none', 'prev', 'next')", name="ck_recurring_shift"
        ),
    )
    op.create_table(
        "recurring_occurrences",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "task_id",
            sa.Integer(),
            sa.ForeignKey("recurring_tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("completed_date", sa.Date()),
        fk("completed_by", "users"),
        sa.Column("result", sa.String(14)),
        sa.Column("note", sa.Text()),
        sa.Column("checklist_results", sa.JSON()),
        fk("document_id", "documents"),
        fk("file_id", "attachments"),
        now_column("created_at"),
        sa.UniqueConstraint("task_id", "seq", name="uq_occurrence_seq"),
        sa.UniqueConstraint("task_id", "due_date", name="uq_occurrence_due"),
        sa.CheckConstraint(
            "status IN ('pending', 'done', 'skipped', 'cancelled')",
            name="ck_occurrence_status",
        ),
    )
    op.create_index("ix_recurring_occurrences_task_id", "recurring_occurrences", ["task_id"])
    op.create_table(
        "recurring_alerts",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "occurrence_id",
            sa.Integer(),
            sa.ForeignKey("recurring_occurrences.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("alert_date", sa.Date(), nullable=False),
        now_column("created_at"),
        sa.UniqueConstraint("occurrence_id", "kind", "alert_date", name="uq_recurring_alert"),
    )
    op.create_table(
        "holidays",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("holiday_date", sa.Date(), nullable=False, unique=True),
        sa.Column("name", sa.String(100), nullable=False),
    )


def downgrade():
    op.drop_table("holidays")
    op.drop_table("recurring_alerts")
    op.drop_table("recurring_occurrences")
    op.drop_table("recurring_tasks")