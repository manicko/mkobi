"""Make the stored ``aggregated_data.dims`` identity injective (DP-103).

Row identity on ``aggregated_data`` is the unique index
``uq_aggregated_data_dashboard_graph_dims`` over
``(dashboard_id, graph_id, dims::text)``, and the write surfaces name the
conflict target ``((dims)::text)``. Before DP-103 the two canonicalisers
(``services/aggregation_service.py::_coerce_dim_value`` and
``data/storage/manager.py::_canonicalize_dim_scalar``) collapsed ``None`` and
``""`` onto the empty string, and ``nan``/``inf`` onto the strings ``"nan"`` /
``"inf"``. Two logically distinct categories therefore shared one stored row
identity: under APPEND the ``ON CONFLICT DO UPDATE`` silently replaced one
group's aggregate with the other's across uploads.

The code fix stores a missing or non-finite dimension value as a real JSON
``null`` -- a distinct identity from ``""``. This migration normalises the rows
that already exist so they match the new identity.

LOSSY BY NECESSITY
------------------
This backfill cannot recover the original identities. The pre-fix code
destroyed the ``None``/``""`` and ``NaN``/``"nan"`` distinctions at write time,
so the surviving bytes are all that is left. The migration can only re-map the
bytes it can still read to the NEW canonical identity:

- A top-level ``""`` becomes JSON ``null``. A ``""`` that once came from a
  ``None`` and a ``""`` that was genuinely the empty string are now one
  identity again -- irreversibly, exactly as the old code stored them.
- A literal ``"nan"`` / ``"inf"`` text value is left unchanged. A value that
  once came from a non-finite float is indistinguishable from a genuine
  ``"nan"`` text dimension and is NOT rewritten; only new writes go through the
  ``math.isfinite`` guard.

Only *top-level* dims values are touched; nested objects/lists are left
byte-identical.

UNIQUE-INDEX COLLISION
----------------------
An ``UPDATE`` that changes ``dims::text`` cannot itself violate the unique
index for a single row, but two rows of the SAME ``(dashboard_id, graph_id)``
whose dims are ``{"region": ""}`` and ``{"region": null}`` become one identity
only *after* the rewrite, so the update would raise ``duplicate key value
violates unique constraint``. The migration therefore runs a **pre-flight
guard** in a ``DO`` block that raises a named exception listing the count of
colliding rows, and aborts before any write. Silent deduplication is rejected:
the duplicate rows are two different aggregates, and deleting either would lose
data with no trace -- the operator resolves them during the maintenance window.

Rollout order (see ``docs/03-processing/processing-api.md``): apply this
migration against a verified backup, THEN roll the application code forward.

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-10-24 18:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3d4e5f6a7b8"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Rewrite every top-level dims value that is the empty string to a real JSON
# ``null``. ``jsonb_object_agg`` rebuilds the object key-by-key; only a value
# equal to the empty-string JSON value is changed, every other value is copied
# byte-identically. The ``WHERE EXISTS`` predicate selects exactly the rows that
# carry at least one such value, for any key (dims keys are dashboard-defined).
_UPGRADE_SQL = """
DO $$
DECLARE
    collision_count integer;
BEGIN
    SELECT count(*) INTO collision_count
    FROM aggregated_data AS a
    WHERE EXISTS (
            SELECT 1 FROM jsonb_each(a.dims) AS e(k, v) WHERE v = '""'::jsonb
        )
      AND EXISTS (
            SELECT 1 FROM aggregated_data AS b
            WHERE b.dashboard_id = a.dashboard_id
              AND b.graph_id = a.graph_id
              AND b.id <> a.id
              AND b.dims = (
                  SELECT jsonb_object_agg(
                      k, CASE WHEN v = '""'::jsonb THEN 'null'::jsonb ELSE v END
                  )
                  FROM jsonb_each(a.dims) AS e(k, v)
              )
        );

    IF collision_count > 0 THEN
        RAISE EXCEPTION
            'DP-103 migration aborted: % row(s) would collapse onto an existing identity after the "" -> null rewrite',
            collision_count
            USING HINT = 'Resolve the duplicate (dashboard_id, graph_id, dims) groups manually before re-running the migration.';
    END IF;
END $$;
"""

_UPGRADE_UPDATE_SQL = """
UPDATE aggregated_data AS a
SET dims = (
    SELECT jsonb_object_agg(
        k, CASE WHEN v = '""'::jsonb THEN 'null'::jsonb ELSE v END
    )
    FROM jsonb_each(a.dims) AS e(k, v)
)
WHERE EXISTS (
    SELECT 1 FROM jsonb_each(a.dims) AS e(k, v) WHERE v = '""'::jsonb
)
"""

# Reverse: rewrite every top-level JSON ``null`` back to the empty string. Also
# lossy -- it re-merges the two identities this migration separated. It must
# only run AFTER the application code has been rolled back to the pre-fix
# canonicaliser, otherwise the read-path null arms disagree with the data. Any
# rows the upgrade's guard would have collapsed were never rewritten (the guard
# aborts first), so nothing is lost by the downgrade beyond the distinction it
# deliberately re-merges.
_DOWNGRADE_SQL = """
UPDATE aggregated_data AS a
SET dims = (
    SELECT jsonb_object_agg(
        k, CASE WHEN v = 'null'::jsonb THEN '""'::jsonb ELSE v END
    )
    FROM jsonb_each(a.dims) AS e(k, v)
)
WHERE EXISTS (
    SELECT 1 FROM jsonb_each(a.dims) AS e(k, v) WHERE v = 'null'::jsonb
)
"""


def upgrade() -> None:
    """Rewrite top-level ``""`` dimension values to JSON ``null``.

    Aborts with a named exception if the rewrite would collapse two rows of one
    ``(dashboard_id, graph_id)`` onto the same identity.
    """
    op.execute(_UPGRADE_SQL)
    op.execute(_UPGRADE_UPDATE_SQL)


def downgrade() -> None:
    """Rewrite top-level JSON ``null`` dimension values back to ``""``.

    Lossy: it re-merges the ``null`` and ``""`` identities the upgrade
    separated. Run only alongside a rollback of the application code.
    """
    op.execute(_DOWNGRADE_SQL)
