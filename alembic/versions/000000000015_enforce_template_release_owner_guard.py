"""Install the owner-based template release admission guard.

Revision ``000000000014`` installs the release projection and its trigger guard.
A database that applied the earlier guard definition keeps the session-setting
admission check until this forward revision replaces the function with the
owner/membership check. This revision carries function DDL only; role and grant
DDL stays in the deployment and bootstrap artefacts.
"""

from __future__ import annotations

from alembic import op
from mkobi.db import template_release_projection as projection

revision: str = "000000000015"
down_revision: str | None = "000000000014"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Replace the release guard with the relation-owner admission check."""
    op.execute(projection.CREATE_GUARD_FUNCTION_SQL)


def downgrade() -> None:
    """Keep the owner-based guard; the session-setting guard is not restored."""
    return
