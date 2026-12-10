"""Add the nullable APPEND overlap report to a managed batch.

The report is computed by the publication transaction and persisted beside the
batch's warning state. It is nullable and forward-only: a batch created before
this revision (or a batch that never ran detection) reads back with no report,
and no row is backfilled. The typed wire contract, its digest and the narrowed
publication gate are later work; this revision only reserves the storage.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

from alembic import op

revision: str = "000000000010"
down_revision: str | None = "000000000009"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add the nullable report column; no default and no backfill."""
    op.add_column(
        "ingestion_batches",
        sa.Column("overlap_report", pg.JSONB(), nullable=True),
    )


def downgrade() -> None:
    """Drop the report column; the batch's other state is untouched."""
    op.drop_column("ingestion_batches", "overlap_report")
