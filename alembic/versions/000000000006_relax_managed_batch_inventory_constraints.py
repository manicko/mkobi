"""Replace managed-batch count ceilings with storage bounds and add the policy.

The deployment's member ceiling moves from the database into configuration, so
the schema must stop encoding "64" as an integrity rule. This revision replaces
only the two upper bounds:

* ``ck_ingestion_members_count``: ``expected_members BETWEEN 1 AND 64`` becomes
  ``expected_members >= 1`` — a batch still declares at least one member.
* ``ck_ingestion_member_ordinal``: ``ordinal BETWEEN 0 AND 63`` becomes
  ``ordinal >= 0`` — a position stays nonnegative; uniqueness still fixes order.

It also adds the nullable ``accepted_execution_policy`` JSONB column, where the
per-batch accepted workload snapshot is persisted. There is deliberately no
server default and no backfill: a historical row keeps ``NULL`` and is read
through the explicit legacy path, so an invented policy can never appear in
retained data. Every other constraint, foreign key and index is untouched and
the original revisions stay unchanged.

``upgrade`` uses plain ``DROP CONSTRAINT`` / ``ADD CONSTRAINT`` inside the single
migration transaction (``alembic/env.py`` ``do_run_migrations``). Under that
transaction a ``NOT VALID``/``VALIDATE`` pair buys no concurrency and only
leaves a window in which both definitions coexist.

``downgrade`` is lossy by construction, so it refuses rather than dropping
retained rows. It first takes ``ACCESS EXCLUSIVE`` on both relations — the lock
the reversed DDL needs anyway — so no concurrent writer can insert a row between
the probe and the reversal. The probe counts rows the previous schema cannot
represent: a member ordinal above 63, a batch ``expected_members`` outside
``1..64``, or a non-null ``accepted_execution_policy``. If any exists the
revision raises ``IncompatibleDowngradeRefused`` before issuing a single
reversing statement; the migration transaction rolls back, leaving the schema
and the data exactly as they were. Nothing is ever truncated or deleted.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "000000000006"
down_revision: str | None = "000000000005"
branch_labels: str | None = None
depends_on: str | None = None

BATCHES_TABLE = "ingestion_batches"
MEMBERS_TABLE = "ingestion_batch_members"
POLICY_COLUMN = "accepted_execution_policy"

BATCH_COUNT_CONSTRAINT = "ck_ingestion_members_count"
MEMBER_ORDINAL_CONSTRAINT = "ck_ingestion_member_ordinal"

#: The deployed expressions, restored verbatim by ``downgrade``.
LEGACY_BATCH_COUNT_EXPRESSION = "expected_members BETWEEN 1 AND 64"
LEGACY_MEMBER_ORDINAL_EXPRESSION = "ordinal BETWEEN 0 AND 63"

#: The storage bounds that replace the deployment ceiling.
BATCH_COUNT_EXPRESSION = "expected_members >= 1"
MEMBER_ORDINAL_EXPRESSION = "ordinal >= 0"

#: Bounds of the expressions the downgrade restores, used by the refusal probe.
LEGACY_MAX_MEMBERS = 64
LEGACY_MAX_ORDINAL = 63

_RETAINED_BATCH_VIOLATIONS = sa.text(
    f"""
    SELECT
        count(*) FILTER (
            WHERE expected_members < 1 OR expected_members > {LEGACY_MAX_MEMBERS}
        ),
        count(*) FILTER (WHERE {POLICY_COLUMN} IS NOT NULL)
    FROM {BATCHES_TABLE}
    """
)

_RETAINED_MEMBER_VIOLATIONS = sa.text(
    f"""
    SELECT count(*)
    FROM {MEMBERS_TABLE}
    WHERE ordinal < 0 OR ordinal > {LEGACY_MAX_ORDINAL}
    """
)


class IncompatibleDowngradeRefused(RuntimeError):
    """The retained rows cannot be represented by the previous revision."""


def _retained_row_counts() -> tuple[int, int, int]:
    """Count retained rows the previous revision's schema cannot represent."""
    bind = op.get_bind()
    batch_count, policy_count = bind.execute(_RETAINED_BATCH_VIOLATIONS).one()
    ordinal_count = bind.execute(_RETAINED_MEMBER_VIOLATIONS).scalar_one()
    return int(batch_count), int(policy_count), int(ordinal_count)


def _refuse_incompatible_retained_rows() -> None:
    """Raise before any reversing DDL when retained data would be lost."""
    batch_count, policy_count, ordinal_count = _retained_row_counts()
    reasons: list[str] = []
    if batch_count:
        reasons.append(
            f"{BATCHES_TABLE} holds {batch_count} row(s) whose expected_members "
            f"is outside 1..{LEGACY_MAX_MEMBERS}"
        )
    if ordinal_count:
        reasons.append(
            f"{MEMBERS_TABLE} holds {ordinal_count} row(s) whose ordinal "
            f"is outside 0..{LEGACY_MAX_ORDINAL}"
        )
    if policy_count:
        reasons.append(
            f"{BATCHES_TABLE} holds {policy_count} row(s) carrying {POLICY_COLUMN}"
        )
    if reasons:
        raise IncompatibleDowngradeRefused(
            "Refusing to downgrade 000000000006 to 000000000005: the previous "
            "schema cannot represent retained rows ("
            + "; ".join(reasons)
            + "). No schema or data was changed."
        )


def upgrade() -> None:
    """Relax both inventory bounds and add the nullable accepted policy."""
    op.drop_constraint(BATCH_COUNT_CONSTRAINT, BATCHES_TABLE, type_="check")
    op.create_check_constraint(
        BATCH_COUNT_CONSTRAINT, BATCHES_TABLE, BATCH_COUNT_EXPRESSION
    )
    op.drop_constraint(MEMBER_ORDINAL_CONSTRAINT, MEMBERS_TABLE, type_="check")
    op.create_check_constraint(
        MEMBER_ORDINAL_CONSTRAINT, MEMBERS_TABLE, MEMBER_ORDINAL_EXPRESSION
    )
    op.add_column(
        BATCHES_TABLE,
        sa.Column(POLICY_COLUMN, pg.JSONB(), nullable=True),
    )


def downgrade() -> None:
    """Refuse lossy retained data, then restore the original inventory bounds."""
    op.execute(
        f"LOCK TABLE {BATCHES_TABLE}, {MEMBERS_TABLE} IN ACCESS EXCLUSIVE MODE"
    )
    _refuse_incompatible_retained_rows()
    op.drop_constraint(BATCH_COUNT_CONSTRAINT, BATCHES_TABLE, type_="check")
    op.create_check_constraint(
        BATCH_COUNT_CONSTRAINT, BATCHES_TABLE, LEGACY_BATCH_COUNT_EXPRESSION
    )
    op.drop_constraint(MEMBER_ORDINAL_CONSTRAINT, MEMBERS_TABLE, type_="check")
    op.create_check_constraint(
        MEMBER_ORDINAL_CONSTRAINT, MEMBERS_TABLE, LEGACY_MEMBER_ORDINAL_EXPRESSION
    )
    op.drop_column(BATCHES_TABLE, POLICY_COLUMN)
