"""Add the managed audience-and-period access path over ``aggregated_data``.

The index is a B-tree over ``dashboard_id``, ``graph_id``, the text expression
``dims ->> 'audience'`` and the text expression ``dims ->> 'date'``. The managed
dashboard query renders both trusted keys as SQL literals and keeps every value a
bind parameter, so a generic prepared plan can carry the audience equality and
the ISO-text period range in one index condition. The stored date is always
``date.isoformat()``, so text order is chronological order and a text range is an
exact range over the stored days.

Why this index (task 365 diagnosis, ``.ai/tmp/365/changes/D0-diagnosis.md``): at
10x the ``channel`` graph's scope is 313,760 of 6,773,490 rows (4.63 %). The
shipped ``random_page_cost = 4`` against the 11 GB heap prices that scope's random
heap fetches above a whole-table sequential scan, so the planner seq-scanned the
channel graph four times. The existing ``(dashboard, graph, audience)`` and
``(dashboard, graph, date)`` indexes each cover only one half of the predicate;
neither gives the planner a single condition that returns the 313,760-row scope.
The composite does, and it deduplicates to a small index (measured 50 MB on the
6.77 M-row table), so the write-path cost is the posting-list maintenance for the
same four columns.

Shape (policy: ``docs/09-database/migration-index-policy.md`` sections 1 and 5):

* The revision runs entirely inside Alembic's transaction, so it uses the
  in-transaction ``CREATE INDEX IF NOT EXISTS`` form. It is a no-op when the valid
  index already exists.
* ``CREATE INDEX CONCURRENTLY`` is not expressible in a revision under this
  project's async ``alembic/env.py`` and is never issued here. A populated
  deployment builds the index out of band first, then lands this revision as a
  state no-op. That operator path, including the invalid-index retry, is the
  section 5 procedure in the policy document.
* On a populated table whose index is absent or INVALID, ``upgrade`` raises
  :class:`AudienceDateIndexRequiresOutOfBandBuild` naming the operator step
  instead of building under a table-wide write lock or accepting an invalid index.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from alembic import context, op

revision: str = "000000000013"
down_revision: str | None = "000000000012"
branch_labels: str | None = None
depends_on: str | None = None

INDEX_NAME = "idx_aggregated_data_dashboard_graph_audience_date"
TABLE_NAME = "aggregated_data"
# The expressions PostgreSQL stores for the model's declared index (which uses the
# normalized ``(dims ->> 'audience'::text)`` / ``(dims ->> 'date'::text)`` form so
# ``alembic check`` sees no drift). PostgreSQL rewrites these bare forms to the
# same normalized expressions, so the migration and the model create one identical
# index.
AUDIENCE_EXPRESSION = "(dims ->> 'audience')"
DATE_EXPRESSION = "(dims ->> 'date')"
OUT_OF_BAND_STEP = (
    "Run the out-of-band psql build documented in "
    "docs/09-database/migration-index-policy.md section 5 before applying "
    f"revision {revision} against a populated deployment:\n"
    "  CREATE INDEX CONCURRENTLY IF NOT EXISTS "
    f"{INDEX_NAME}\n"
    "    ON aggregated_data (dashboard_id, graph_id, "
    f"{AUDIENCE_EXPRESSION}, {DATE_EXPRESSION});\n"
    "If the named index is present and INVALID, drop it with "
    "DROP INDEX CONCURRENTLY IF EXISTS and rebuild with the statement above."
)


class AudienceDateIndexRequiresOutOfBandBuild(RuntimeError):
    """A populated table cannot take this index in-transaction.

    Raised instead of building under a table-wide write lock (the cost recorded
    in policy section 1.4) or silently accepting an INVALID index left by an
    interrupted concurrent build. The message names the out-of-band operator
    step that completes the work.
    """


def upgrade() -> None:
    """Create the audience-and-period expression index; idempotent when it exists."""
    if context.is_offline_mode():
        op.execute(_create_statement())
        return
    bind: Any = op.get_bind()
    state = _index_state(bind)
    if state is not None and not state["indisvalid"]:
        raise AudienceDateIndexRequiresOutOfBandBuild(
            f"index {INDEX_NAME} exists but is INVALID on table {TABLE_NAME}; "
            "an interrupted concurrent build leaves this state. " + OUT_OF_BAND_STEP
        )
    if state is None and _table_is_populated(bind):
        raise AudienceDateIndexRequiresOutOfBandBuild(
            f"index {INDEX_NAME} is absent on populated table {TABLE_NAME}; "
            "an in-transaction build would take a table-wide write lock for the "
            "whole build. " + OUT_OF_BAND_STEP
        )
    op.execute(_create_statement())


def downgrade() -> None:
    """Drop the audience-and-period expression index; idempotent when absent."""
    op.execute(f"DROP INDEX IF EXISTS {INDEX_NAME}")


def _create_statement() -> str:
    return (
        f"CREATE INDEX IF NOT EXISTS {INDEX_NAME} "
        f"ON {TABLE_NAME} (dashboard_id, graph_id, "
        f"{AUDIENCE_EXPRESSION}, {DATE_EXPRESSION})"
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
