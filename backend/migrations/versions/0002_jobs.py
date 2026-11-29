"""Store local jobs and source listings."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table(
        "jobs",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("status", sa.Text, nullable=False, server_default="New"),
        sa.Column("notes", sa.Text, nullable=False, server_default=""),
    )
    op.create_table(
        "job_sources",
        sa.Column("source", sa.Text, primary_key=True),
        sa.Column("row_key", sa.Text, primary_key=True),
        sa.Column("job_id", sa.Integer, sa.ForeignKey("jobs.id"), nullable=False),
        sa.Column("company_key", sa.Text, nullable=False),
        sa.Column("requisition_id", sa.Text),
        sa.Column("apply_url", sa.Text),
        sa.Column("listing", sa.JSON, nullable=False),
    )
    op.create_index("ix_job_sources_job_id", "job_sources", ["job_id"])
    op.create_index("ix_job_sources_apply_url", "job_sources", ["apply_url"])
    op.create_index("ix_job_sources_requisition", "job_sources", ["company_key", "requisition_id"])


def downgrade() -> None:
    op.drop_table("job_sources")
    op.drop_table("jobs")
