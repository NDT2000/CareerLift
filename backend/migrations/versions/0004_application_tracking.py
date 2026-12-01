"""Track submissions, due dates, and application status changes."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.add_column("jobs", sa.Column("submitted_on", sa.Date))
    op.add_column("jobs", sa.Column("application_deadline", sa.Date))
    op.create_table(
        "application_history",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("job_id", sa.Integer, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("previous_status", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("changed_at", sa.Text, nullable=False),
    )
    op.create_index("ix_application_history_job_id", "application_history", ["job_id"])


def downgrade() -> None:
    op.drop_table("application_history")
    op.drop_column("jobs", "application_deadline")
    op.drop_column("jobs", "submitted_on")
