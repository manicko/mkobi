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

The swap is one ``DROP CONSTRAINT`` plus one ``ADD CONSTRAINT`` on the inline
constraint created at ``000000000000_initial_schema.py:235``. No column, index
or data changes; ``NULL`` remains legal and every existing non-null value
already satisfies the referenced parent. The migration does **not** delete
pre-existing detached rows (``dashboard_id IS NULL``): that is a separate,
explicitly approved one-time clean-up.
"""

from __future__ import annotations

from alembic import op

revision: str = "000000000004"
down_revision: str | None = "000000000003"
branch_labels: str | None = None
depends_on: str | None = None

TABLE_NAME = "processing_logs"
CONSTRAINT_NAME = "processing_logs_dashboard_id_fkey"


def upgrade() -> None:
    """Re-create the dashboard foreign key with ``ON DELETE CASCADE``."""
    op.execute(
        f"ALTER TABLE {TABLE_NAME} DROP CONSTRAINT IF EXISTS {CONSTRAINT_NAME}"
    )
    op.execute(
        f"ALTER TABLE {TABLE_NAME} ADD CONSTRAINT {CONSTRAINT_NAME} "
        "FOREIGN KEY (dashboard_id) REFERENCES dashboards(id) ON DELETE CASCADE"
    )


def downgrade() -> None:
    """Restore the original ``ON DELETE SET NULL`` foreign key."""
    op.execute(
        f"ALTER TABLE {TABLE_NAME} DROP CONSTRAINT IF EXISTS {CONSTRAINT_NAME}"
    )
    op.execute(
        f"ALTER TABLE {TABLE_NAME} ADD CONSTRAINT {CONSTRAINT_NAME} "
        "FOREIGN KEY (dashboard_id) REFERENCES dashboards(id) ON DELETE SET NULL"
    )
