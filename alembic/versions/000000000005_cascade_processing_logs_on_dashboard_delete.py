"""Make dashboard deletion cascade its processing logs.

The deployed foreign key was ``ON DELETE SET NULL`` while
``Dashboard.processing_logs`` declared ``cascade="all, delete-orphan"``, so the
schema and the ORM contradicted each other. Product Owner ratification
(``.ai/research/197-processing-log-retention-policy.md`` section 12) adopts
Option A: deleting a dashboard destroys its processing history in the same
transaction, and the schema says so. Every application path already produced
that outcome (the ORM before task 196, the explicit statement in
``DashboardRepository.delete`` after it), so this revision corrects a
declaration rather than changing observable behaviour.

The swap is deterministic: ``upgrade`` finds every foreign key on
``processing_logs.dashboard_id`` whose target is ``dashboards(id)`` in
``pg_constraint`` and drops it by its actual name, so a database whose
constraint was created outside the collapsed baseline (which uses
``CREATE TABLE IF NOT EXISTS``) cannot silently keep an ``ON DELETE SET NULL``
rule beside the new one. The replacement is created ``NOT VALID`` and then
``VALIDATE CONSTRAINT``-ed: the validation takes a weaker lock than an inline
``ADD CONSTRAINT`` would, and it turns "every existing non-null value already
satisfies the parent" from a comment into an enforced prerequisite — a
violating row fails the migration loudly at deploy time. The ``DROP`` still
holds ``ACCESS EXCLUSIVE`` on ``processing_logs`` for the statement itself.

``downgrade`` performs the symmetric deterministic lookup and restores
``ON DELETE SET NULL``. No column, index or data changes; ``NULL`` remains
legal. The migration does **not** delete pre-existing detached rows
(``dashboard_id IS NULL``): that is a separate, explicitly approved one-time
clean-up.
"""

from __future__ import annotations

from alembic import op

revision: str = "000000000005"
down_revision: str | None = "000000000003"
branch_labels: str | None = None
depends_on: str | None = None

TABLE_NAME = "processing_logs"
COLUMN_NAME = "dashboard_id"
CONSTRAINT_NAME = "processing_logs_dashboard_id_fkey"

#: Drop every FK on ``processing_logs.dashboard_id`` that references
#: ``dashboards(id)``, whatever it happens to be named. A fixed-name
#: ``DROP CONSTRAINT IF EXISTS`` would no-op on a differently named constraint
#: and let the old action survive beside the new one.
_DROP_MATCHING_FOREIGN_KEYS = f"""
DO $$
DECLARE
    constraint_name text;
BEGIN
    FOR constraint_name IN
        SELECT con.conname
        FROM pg_constraint con
        JOIN pg_class child ON child.oid = con.conrelid
        JOIN pg_class parent ON parent.oid = con.confrelid
        JOIN pg_attribute att ON att.attrelid = con.conrelid
            AND att.attnum = ANY (con.conkey)
        WHERE con.contype = 'f'
          AND child.relname = '{TABLE_NAME}'
          AND parent.relname = 'dashboards'
          AND att.attname = '{COLUMN_NAME}'
    LOOP
        EXECUTE format(
            'ALTER TABLE {TABLE_NAME} DROP CONSTRAINT %I', constraint_name
        );
    END LOOP;
END
$$;
"""


def _replace_foreign_key(ondelete: str) -> None:
    """Drop every matching FK, then add and validate the requested action."""
    op.execute(_DROP_MATCHING_FOREIGN_KEYS)
    op.execute(
        f"ALTER TABLE {TABLE_NAME} ADD CONSTRAINT {CONSTRAINT_NAME} "
        f"FOREIGN KEY ({COLUMN_NAME}) REFERENCES dashboards(id) "
        f"ON DELETE {ondelete} NOT VALID"
    )
    op.execute(f"ALTER TABLE {TABLE_NAME} VALIDATE CONSTRAINT {CONSTRAINT_NAME}")


def upgrade() -> None:
    """Re-create the dashboard foreign key with ``ON DELETE CASCADE``."""
    _replace_foreign_key("CASCADE")


def downgrade() -> None:
    """Restore the original ``ON DELETE SET NULL`` foreign key."""
    _replace_foreign_key("SET NULL")
