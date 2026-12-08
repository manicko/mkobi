"""Add scatter without rewriting the baseline or existing graph data."""

from __future__ import annotations

from sqlalchemy import text

from alembic import context, op

revision: str = "000000000001"
down_revision: str | None = "000000000000"
branch_labels: str | None = None
depends_on: str | None = None

SCATTER_LABEL = "scatter"


class IncompatibleDowngradeRefused(RuntimeError):
    """Retained scatter graphs cannot be represented by the previous revision."""


def upgrade() -> None:
    """A later transaction may insert scatter rows after this migration commits."""
    op.execute("ALTER TYPE graph_type ADD VALUE IF NOT EXISTS 'scatter'")


def downgrade() -> None:
    """Refuse to cross this revision while any scatter graph exists.

    PostgreSQL cannot remove an enum label in place, so the reverse of this
    revision can only move the stamp: the label is retained. The probe therefore
    refuses to pretend a downgrade the previous revision cannot represent, before
    any reversing statement runs.
    """
    if context.is_offline_mode():
        # Offline generation cannot probe a live table, so it renders the
        # stamp-only reverse: Alembic still emits its UPDATE alembic_version.
        return
    op.execute("LOCK TABLE graphs IN ACCESS EXCLUSIVE MODE")
    _refuse_scatter_rows()
    # A clean probe has nothing to reverse: the label stays (PostgreSQL cannot
    # remove it in place) and no schema object or row is touched.


def _refuse_scatter_rows() -> None:
    """Raise before the stamp moves when retained scatter graphs exist."""
    scatter_rows = int(
        op
        .get_bind()
        .execute(
            text("SELECT count(*) FROM graphs WHERE type = :graph_type"),
            {"graph_type": SCATTER_LABEL},
        )
        .scalar_one()
    )
    if scatter_rows:
        raise IncompatibleDowngradeRefused(
            "Refusing to downgrade 000000000001 to 000000000000: graphs holds "
            f"{scatter_rows} row(s) whose type is 'scatter'. PostgreSQL cannot "
            "remove an enum label in place and the previous revision cannot "
            "represent scatter rows, so the label is retained. "
            "No schema or data was changed."
        )
