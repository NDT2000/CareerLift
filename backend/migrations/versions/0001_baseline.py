"""Establish the local database migration baseline."""

revision = "0001"
down_revision = None


def upgrade() -> None:
    """Create the migration baseline before adding workbook-driven tables."""


def downgrade() -> None:
    """Remove the baseline revision marker through Alembic."""
