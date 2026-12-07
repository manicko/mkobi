"""Add the managed-batch paging access path over ``ingestion_batches``.

The index is a plain composite B-tree over ``updated_at`` and ``id``. It is the
order the reconciler's two keyset sweeps require: both
``IngestionBatchRepository.recovery_candidates`` and
``.cleanup_candidates`` filter a page and order it by ``(updated_at, id)``,
carrying the previous page's last pair as the cursor. No index in the chain or
in the model leads with ``updated_at`` today, so the ordering has no access path.

Shape (policy: ``docs/09-database/migration-index-policy.md`` sections 1 and 8):

* The revision runs entirely inside Alembic's transaction, so it uses the
  in-transaction ``CREATE INDEX IF NOT EXISTS`` form. It is a no-op when the
  valid index already exists.
* ``CREATE INDEX CONCURRENTLY`` is not expressible in a revision under this
  project's async ``alembic/env.py`` and is never issued here. A populated
  deployment builds the index out of band first, then lands this revision as a
  state no-op. That operator path, including the invalid-index retry, is the
  section 8 procedure in the policy document.
* On a populated table whose index is absent or INVALID, ``upgrade`` raises
  :class:`PagingIndexRequiresOutOfBandBuild` naming the operator step instead of
  building under a table-wide write lock or accepting an invalid index.
"""

from __future__ import annotations

from typing import Any

from alembic import context, op
from sqlalchemy import text

revision: str = "000000000007"
down_revision: str | None = "000000000006"
branch_labels: str | None = None
depends_on: str | None = None

INDEX_NAME = "ix_ingestion_paging"
TABLE_NAME = "ingestion_batches"
OUT_OF_BAND_STEP = (
    "Run the out-of-band psql build documented in "
    "docs/09-database/migration-index-policy.md section 8 before applying "
    "revision 000000000007 against a populated deployment:\n"
    "  CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_ingestion_paging "
    "ON ingestion_batches (updated_at, id);\n"
    "If the named index is present and INVALID, drop it with "
    "DROP INDEX CONCURRENTLY IF EXISTS and rebuild with the statement above."
)


class PagingIndexRequiresOutOfBandBuild(RuntimeError):
    """A populated table cannot take this index in-transaction.

    Raised instead of building under a table-wide write lock (the cost recorded
    in policy section 1.4) or silently accepting an INVALID index left by an
    interrupted concurrent build. The message names the out-of-band operator
    step that completes the work.
    """


def upgrade() -> None:
    """Create the paging index; idempotent when it already exists."""
    if context.is_offline_mode():
        # Offline SQL generation has no table to probe; emit the same statement
        # the online path would run against an empty table.
        op.execute(_create_statement())
        return
    bind: Any = op.get_bind()
    state = _index_state(bind)
    if state is not None and not state["indisvalid"]:
        raise PagingIndexRequiresOutOfBandBuild(
            f"index {INDEX_NAME} exists but is INVALID on table {TABLE_NAME}; "
            "an interrupted concurrent build leaves this state. " + OUT_OF_BAND_STEP
        )
    if state is None and _table_is_populated(bind):
        raise PagingIndexRequiresOutOfBandBuild(
            f"index {INDEX_NAME} is absent on populated table {TABLE_NAME}; "
            "an in-transaction build would take a table-wide write lock for the "
            "whole build. " + OUT_OF_BAND_STEP
        )
    op.execute(_create_statement())


def downgrade() -> None:
    """Drop the paging index; idempotent when it is absent."""
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")


def _create_statement() -> str:
    return (
        f"CREATE INDEX IF NOT EXISTS {INDEX_NAME} "
        f"ON {TABLE_NAME} (updated_at, id)"
    )


def _index_state(bind: Any) -> dict[str, bool] | None:
    """The named index's readiness/validity, or ``None`` when it is absent."""
    row = bind.execute(
        text(
            "SELECT i.indisready, i.indisvalid FROM pg_index i "
            "JOIN pg_class c ON c.oid = i.indexrelid "
            "WHERE c.relname = :index_name"
        ),
        {"index_name": INDEX_NAME},
    ).first()
    if row is None:
        return None
    return {"indisready": bool(row[0]), "indisvalid": bool(row[1])}


def _table_is_populated(bind: Any) -> bool:
    """Whether ``ingestion_batches`` holds at least one row."""
    found = bind.execute(text(f"SELECT 1 FROM {TABLE_NAME} LIMIT 1")).first()
    return found is not None
