"""Add the nullable confirmed overlap-report digest to a managed batch.

When a ``KEY_OVERLAP`` batch is confirmed, the client echoes the digest of the
overlap report it saw. Storing the confirmed digest lets the batch record exactly
which report answered its Load. The column is nullable and forward-only: a batch
that was never confirmed reads back with no digest, and no row is backfilled.
"""

import sqlalchemy as sa

from alembic import op

revision: str = "000000000011"
down_revision: str | None = "000000000010"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add the nullable confirmed-digest column; no default and no backfill."""
    op.add_column(
        "ingestion_batches",
        sa.Column("confirmed_report_digest", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    """Drop the confirmed-digest column; the batch's other state is untouched."""
    op.drop_column("ingestion_batches", "confirmed_report_digest")
