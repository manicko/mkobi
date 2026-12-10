"""Add the nullable managed-batch and member stage instants.

Stage timing cannot be served from the columns that already exist: ``updated_at``
is rewritten by every compare-and-set and by the 20-second lease heartbeat, and
member rows carry no timestamp at all. This revision adds five nullable
``timestamptz`` instants to ``ingestion_batches`` and two to
``ingestion_batch_members`` so each stage boundary is recorded by the statement
that already performs the transition.

Owned-artifact cleanup is deliberately absent: it runs only after a terminal
settlement, so no execution stage is current and the stage projection never
publishes it. Every column is nullable, forward-only and has no default and no
index: a batch or member written before this revision reads back with no
instants, and no row is backfilled. Downgrade drops the columns and nothing else.
"""

import sqlalchemy as sa

from alembic import op

revision: str = "000000000012"
down_revision: str | None = "000000000011"
branch_labels: str | None = None
depends_on: str | None = None

_BATCH_COLUMNS = (
    "queued_at",
    "preparation_started_at",
    "preparation_completed_at",
    "finalizing_started_at",
    "confirmation_started_at",
)
_MEMBER_COLUMNS = (
    "preparing_started_at",
    "prepared_at",
)


def upgrade() -> None:
    """Add the nullable stage instants; no default, no backfill, no index."""
    for column in _BATCH_COLUMNS:
        op.add_column(
            "ingestion_batches",
            sa.Column(column, sa.DateTime(timezone=True), nullable=True),
        )
    for column in _MEMBER_COLUMNS:
        op.add_column(
            "ingestion_batch_members",
            sa.Column(column, sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    """Drop the stage instants; every other batch and member value is untouched."""
    for column in reversed(_MEMBER_COLUMNS):
        op.drop_column("ingestion_batch_members", column)
    for column in reversed(_BATCH_COLUMNS):
        op.drop_column("ingestion_batches", column)
