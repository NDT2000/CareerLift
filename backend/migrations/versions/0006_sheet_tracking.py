"""Track referral names and when tracking fields last changed, for two-way sheet sync."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    # Plain ADD COLUMN keeps the jobs table in place, so linked rows are never copied.
    op.add_column("jobs", sa.Column("referral_name", sa.Text, nullable=False, server_default=""))
    op.add_column("jobs", sa.Column("tracking_updated_at", sa.Text))
    op.add_column(
        "jobs", sa.Column("sheet_push_pending", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "app_state",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("value", sa.Text, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("app_state")
    op.drop_column("jobs", "sheet_push_pending")
    op.drop_column("jobs", "tracking_updated_at")
    op.drop_column("jobs", "referral_name")
