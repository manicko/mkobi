"""Add scatter without rewriting the baseline or existing graph data."""

from alembic import op

revision: str = "000000000001"
down_revision: str | None = "000000000000"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """A later transaction may insert scatter rows after this migration commits."""
    op.execute("ALTER TYPE graph_type ADD VALUE IF NOT EXISTS 'scatter'")


def downgrade() -> None:
    """Retain the additive label: removing it would require destructive enum rebuilding."""
