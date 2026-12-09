"""Stage discovery rows that need human confirmation."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table(
        "match_reviews",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("source", sa.Text, nullable=False),
        sa.Column("row_key", sa.Text, nullable=False),
        sa.Column("listing", sa.JSON, nullable=False),
        sa.Column("candidate_ids", sa.JSON, nullable=False),
        sa.UniqueConstraint("source", "row_key"),
    )


def downgrade() -> None:
    op.drop_table("match_reviews")
