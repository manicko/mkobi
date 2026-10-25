"""Add 'queued' value to the processing_status ENUM.

The admission path used to write ``UPLOADED`` at commit and the periodic
reconciler swept any ``UPLOADED`` row older than the stale-processing horizon,
so an accepted-but-not-yet-picked-up upload could be reported as ``FAILED`` on
age alone (TOPO-103). A distinct ``QUEUED`` state records "file is committed and
awaiting pickup"; the sweep excludes it, so age can no longer fail a live
upload.

``queued`` is inserted between ``started`` and ``uploaded`` to match the
lifecycle order (STARTED -> QUEUED -> UPLOADED [legacy] -> PROCESSING). The
``ADD VALUE IF NOT EXISTS`` form is idempotent, and PostgreSQL allows it inside
a transaction on 12+ (this project runs PG 18), so it is committed with the
migration.

``downgrade()`` is a deliberate no-op: PostgreSQL cannot remove an enum value
without recreating the type and rewriting every dependent column, a destructive
reverse out of proportion to an additive value. Leaving ``queued`` in the type
is harmless to code that never writes it.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-10-23 21:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: str | Sequence[str] | None = "b2c3d4e5f6a7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the 'queued' label to the processing_status ENUM."""
    op.execute(
        "ALTER TYPE processing_status ADD VALUE IF NOT EXISTS 'queued' AFTER 'started'"
    )


def downgrade() -> None:
    """No-op: PostgreSQL cannot drop an enum value without recreating the type.

    Recreating ``processing_status`` and rewriting ``processing_logs.status``
    would be a destructive reverse of a purely additive change, and would fail
    if any row already holds ``queued``. The value is therefore left in place.
    """
