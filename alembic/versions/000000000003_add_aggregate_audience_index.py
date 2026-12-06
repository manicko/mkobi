"""Add the managed audience access path over ``aggregated_data``.

The index is a B-tree over ``dashboard_id``, ``graph_id`` and the text
expression ``dims ->> 'audience'``. It is the predicate form the managed
dashboard query emits when the trusted ``audience`` key is rendered as a SQL
literal, so a generic prepared plan can include the audience in the index
condition instead of filtering heap rows the dashboard/graph prefix returned.

Shape (policy: ``docs/09-database/migration-index-policy.md`` sections 1 and 5):

* The revision runs entirely inside Alembic's transaction, so it uses the
  in-transaction ``CREATE INDEX IF NOT EXISTS`` form. It is a no-op when the
  valid index already exists.
* ``CREATE INDEX CONCURRENTLY`` is not expressible in a revision under this
  project's async ``alembic/env.py`` and is never issued here. A populated
  deployment builds the index out of band first, then lands this revision as a
  state no-op. That operator path, including the invalid-index retry, is the
  section 5 procedure in the policy document.
* On a populated table whose index is absent or INVALID, ``upgrade`` raises
  :class:`AudienceIndexRequiresOutOfBandBuild` naming the operator step instead
  of building under a table-wide write lock or accepting an invalid index.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from alembic import context, op

revision: str = "000000000003"
down_revision: str | None = "000000000002"
branch_labels: str | None = None
depends_on: str | None = None

INDEX_NAME = "idx_aggregated_data_dashboard_graph_audience"
TABLE_NAME = "aggregated_data"
# The expression PostgreSQL stores for the model's declared index (which uses the
# normalized ``(dims ->> 'audience'::text)`` form so ``alembic check`` sees no
# drift). PostgreSQL rewrites this bare form to the same normalized expression, so
# the migration and the model create one identical index.
INDEX_EXPRESSION = "(dims ->> 'audience')"
OUT_OF_BAND_STEP = (
    "Run the out-of-band psql build documented in "
    "docs/09-database/migration-index-policy.md section 5 before applying "
    "revision 000000000003 against a populated deployment:\n"
    "  CREATE INDEX CONCURRENTLY IF NOT EXISTS "
    "idx_aggregated_data_dashboard_graph_audience\n"
    "    ON aggregated_data (dashboard_id, graph_id, (dims ->> 'audience'));\n"
    "If the named index is present and INVALID, drop it with "
    "DROP INDEX CONCURRENTLY IF EXISTS and rebuild with the statement above."
)


class AudienceIndexRequiresOutOfBandBuild(RuntimeError):
    """A populated table cannot take this index in-transaction.

    Raised instead of building under a table-wide write lock (the cost recorded
    in policy section 1.4) or silently accepting an INVALID index left by an
    interrupted concurrent build. The message names the out-of-band operator
    step that completes the work.
    """


def upgrade() -> None:
    """Create the audience expression index; idempotent when it already exists."""
    if context.is_offline_mode():
        # Offline SQL generation has no table to probe; emit the same statement
        # the online path would run against an empty table.
        op.execute(_create_statement())
        return
    bind: Any = op.get_bind()
    state = _index_state(bind)
    if state is not None and not state["indisvalid"]:
        raise AudienceIndexRequiresOutOfBandBuild(
            f"index {INDEX_NAME} exists but is INVALID on table {TABLE_NAME}; "
            "an interrupted concurrent build leaves this state. " + OUT_OF_BAND_STEP
        )
    if state is None and _table_is_populated(bind):
        raise AudienceIndexRequiresOutOfBandBuild(
            f"index {INDEX_NAME} is absent on populated table {TABLE_NAME}; "
            "an in-transaction build would take a table-wide write lock for the "
            "whole build. " + OUT_OF_BAND_STEP
        )
    op.execute(_create_statement())


def downgrade() -> None:
    """Drop the audience expression index; idempotent when it is absent."""
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")


def _create_statement() -> str:
    return (
        f"CREATE INDEX IF NOT EXISTS {INDEX_NAME} "
        f"ON {TABLE_NAME} (dashboard_id, graph_id, {INDEX_EXPRESSION})"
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
    """Whether ``aggregated_data`` holds at least one row."""
    found = bind.execute(text(f"SELECT 1 FROM {TABLE_NAME} LIMIT 1")).first()
    return found is not None
