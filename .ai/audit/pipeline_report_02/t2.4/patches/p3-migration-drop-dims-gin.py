"""Drop the unused GIN index on ``aggregated_data.dims``.

The index was created by revision ``000000000000`` with ``USING GIN (dims)``.
No managed query uses JSONB containment (``@>``, ``?``, ``has_key``); every
dimension filter compares ``dims ->> key`` text, which a GIN on ``dims`` cannot
serve. On the six T15 control runs (3,121,974 rows and a full read-back each)
``pg_stat_user_indexes.idx_scan`` stayed 0 and the index occupied 84 MB, 4.8 %
of the table's index bytes. It is therefore write amplification with no reader.

The downgrade recreates exactly the original definition, name and column.
"""

from __future__ import annotations

from alembic import op

revision: str = "000000000004"
down_revision: str | None = "000000000003"
branch_labels: str | None = None
depends_on: str | None = None

INDEX_NAME = "idx_aggregated_data_dims_gin"
TABLE_NAME = "aggregated_data"


def upgrade() -> None:
    """Remove the unused JSONB GIN index; idempotent when absent."""
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")


def downgrade() -> None:
    """Recreate the original GIN index exactly; idempotent when present."""
    op.execute(
        f"CREATE INDEX IF NOT EXISTS {INDEX_NAME} ON {TABLE_NAME} USING GIN (dims)"
    )
