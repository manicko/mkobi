"""Add the nullable ``processing_logs.detail`` column (DP-104).

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-10-24 20:05:00.000000

The worker composes a structured, client-facing detail for the
empty-selection / graph-less failure class (the skipped chart names) and needs a
durable column to carry it: ``processing_logs.message`` is length-capped and
carries a fixed class sentence, so the names cannot go there. This adds a
NULLABLE ``detail`` column (``String(1000)``) that carries that detail.

Additive and nullable: every existing row and every failure without extra detail
stays valid with no backfill. The downgrade drops the column; the detail is
composed from chart names and a fixed sentence only, never from raw exception
text, so no sensitive data is introduced by this column.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the nullable ``processing_logs.detail`` column."""
    op.add_column(
        "processing_logs",
        sa.Column("detail", sa.String(length=1000), nullable=True),
    )


def downgrade() -> None:
    """Drop the ``processing_logs.detail`` column."""
    op.drop_column("processing_logs", "detail")
