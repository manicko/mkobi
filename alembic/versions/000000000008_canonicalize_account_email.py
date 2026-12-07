"""Canonicalize account emails in ``users`` and ``registration_requests``.

The application writers (B11) store one canonical account identity: a
validated address with its surrounding whitespace stripped and its characters
lower-cased. Existing rows may still carry the case that was submitted before
those writers existed, so this data-only revision rewrites both identity
tables to that same canonical form.

**Frozen rule.** ``canonicalize_address`` is the entire normalization rule and
is deliberately inlined: it is ``value.strip().lower()``, the same expression
the application's ``utils.validators.canonical_email`` uses. The revision does
not import the application function (a later edit to it must never change what
this revision does) and never delegates to SQL ``lower()``, whose result under
the builtin ``C.UTF-8`` collation is not guaranteed to match Python's
``str.lower()`` for non-ASCII input. The value is derived from the validated
form, because ``EmailStr`` also normalizes an internationalized domain to
punycode; deriving it from the raw string could produce a second identity for
the same address.

**Preflight.** Before any ``UPDATE`` the revision reads both tables and plans
the rewrite. It refuses, naming the offending row identifiers (never the
addresses), when two rows in the same table canonicalize to the same value
(a case-variant collision within a unique index) or when a stored address is
not structurally valid. A refusal raises ``EmailCanonicalizationRefused``
before a single row is written; the migration transaction rolls back, leaving
the Alembic version and every row exactly as they were. Operators resolve
collisions with the account owners and correct invalid legacy addresses, then
re-run.

**Coordinated rollout.** Apply this revision together with the canonicalizing
writers and exclude old writers for the window: an old writer could otherwise
insert a non-canonical address after the preflight read. The revision takes a
``SHARE ROW EXCLUSIVE`` lock on both tables before the read so no concurrent
write can invalidate the plan while it runs. ``users.email`` and
``registration_requests.email`` keep their existing unique indexes; this
revision adds no index, no column, no constraint and no ``CONCURRENTLY``.

**Downgrade.** The original case is not reconstructable, so ``downgrade`` is an
explicit no-op: it never invents a "restore". Rolling back the data means
restoring the case-preserving backup taken before the revision ran; downgrading
only the revision marker leaves the canonical values in place, which the
canonicalizing writers read correctly.

**Linearization (plan 14).** This revision descends from ``000000000007``, the
plan-14 ingestion-batch paging index (``ix_ingestion_paging``), and becomes the
single head of the merged chain. The order is
``... -> 000000000006 -> 000000000007 (paging index) -> 000000000008
(identity)``. Revision ``000000000004`` stays reserved and untouched. The
merged-chain rehearsal runs that full sequence and re-runs the collision
preflight and downgrade rehearsals.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

import sqlalchemy as sa
from alembic import op
from pydantic import EmailStr, TypeAdapter, ValidationError

revision: str = "000000000008"
down_revision: str | None = "000000000007"
branch_labels: str | None = None
depends_on: str | None = None

USERS_TABLE = "users"
REGISTRATION_REQUESTS_TABLE = "registration_requests"
EMAIL_COLUMN = "email"

#: The same address predicate the JSON login request model applies. The
#: revision validates the stored value with it, then applies the frozen rule.
_EMAIL_ADDRESS_ADAPTER: TypeAdapter[EmailStr] = TypeAdapter(EmailStr)

#: How many offending row identifiers one refusal message lists per category.
MAX_LISTED_ROW_IDS = 10


class EmailCanonicalizationRefused(RuntimeError):
    """Stored identities cannot be canonicalized without operator action."""


@dataclass(frozen=True)
class TableCanonicalization:
    """The planned rewrite of one identity table.

    ``updates`` holds only rows whose stored value differs from the canonical
    value, as ``(row id, canonical address)`` pairs. ``collision_groups`` holds
    each set of row identifiers that canonicalize to one address;
    ``invalid_ids`` holds rows no canonical address can be derived for.
    """

    table: str
    updates: tuple[tuple[uuid.UUID, str], ...]
    collision_groups: tuple[tuple[uuid.UUID, ...], ...]
    invalid_ids: tuple[uuid.UUID, ...]

    @property
    def is_clean(self) -> bool:
        """True when the table has neither a collision nor an invalid address."""
        return not self.collision_groups and not self.invalid_ids


@dataclass(frozen=True)
class CanonicalizationPlan:
    """Both identity tables, planned before a single row is written."""

    users: TableCanonicalization
    registration_requests: TableCanonicalization

    @property
    def is_clean(self) -> bool:
        """True when every stored identity can be canonicalized."""
        return self.users.is_clean and self.registration_requests.is_clean

    @property
    def tables(self) -> tuple[TableCanonicalization, ...]:
        """The table plans in rewrite order."""
        return (self.users, self.registration_requests)


def canonicalize_address(value: str) -> str:
    """Return the frozen canonical account identity for a validated address.

    This is the complete rule, stated once and inlined on purpose: strip the
    surrounding whitespace and lower-case the address. It is the same rule the
    application writers use, frozen at this revision.
    """
    return value.strip().lower()


def build_table_plan(
    table: str, rows: Iterable[tuple[uuid.UUID, str]]
) -> TableCanonicalization:
    """Plan one table's rewrite without touching the database.

    Args:
        table: The identity table name (a module constant, never user input).
        rows: ``(row id, stored email)`` pairs read from the table.

    Returns:
        The table plan: per-row canonical updates plus any collision groups and
        invalid row identifiers found. No address is copied into the refusal
        message later built from this plan.
    """
    canonical_to_ids: dict[str, list[uuid.UUID]] = {}
    updates: list[tuple[uuid.UUID, str]] = []
    invalid_ids: list[uuid.UUID] = []

    for row_id, stored in rows:
        try:
            validated = _EMAIL_ADDRESS_ADAPTER.validate_python(stored)
        except ValidationError:
            invalid_ids.append(row_id)
            continue
        canonical = canonicalize_address(validated)
        canonical_to_ids.setdefault(canonical, []).append(row_id)
        if canonical != stored:
            updates.append((row_id, canonical))

    collision_groups = tuple(
        tuple(ids)
        for canonical, ids in sorted(canonical_to_ids.items())
        if len(ids) > 1
    )
    return TableCanonicalization(
        table=table,
        updates=tuple(updates),
        collision_groups=collision_groups,
        invalid_ids=tuple(invalid_ids),
    )


def build_canonicalization_plan(
    users_rows: Iterable[tuple[uuid.UUID, str]],
    registration_rows: Iterable[tuple[uuid.UUID, str]],
) -> CanonicalizationPlan:
    """Plan the rewrite of both identity tables before any write."""
    return CanonicalizationPlan(
        users=build_table_plan(USERS_TABLE, users_rows),
        registration_requests=build_table_plan(
            REGISTRATION_REQUESTS_TABLE, registration_rows
        ),
    )


def _format_row_ids(ids: Iterable[uuid.UUID]) -> str:
    """Name at most ``MAX_LISTED_ROW_IDS`` identifiers, never an address."""
    listed = [str(row_id) for row_id in ids]
    shown = listed[:MAX_LISTED_ROW_IDS]
    remaining = len(listed) - len(shown)
    suffix = f", and {remaining} more" if remaining > 0 else ""
    return ", ".join(shown) + suffix


def refusal_message(plan: CanonicalizationPlan) -> str | None:
    """Build the actionable refusal text, or ``None`` when the plan is clean.

    The message names offending row identifiers and never the addresses: an
    operator can resolve each account without a credential-bearing log line.
    """
    reasons: list[str] = []
    for table_plan in plan.tables:
        for group in table_plan.collision_groups:
            reasons.append(
                f"{table_plan.table} holds a case-variant collision across "
                f"row ids: {_format_row_ids(group)}"
            )
        if table_plan.invalid_ids:
            reasons.append(
                f"{table_plan.table} holds {len(table_plan.invalid_ids)} "
                f"address(es) that are not valid email addresses; row ids: "
                f"{_format_row_ids(table_plan.invalid_ids)}"
            )
    if not reasons:
        return None
    return (
        "Refusing to canonicalize account emails: stored identities need "
        "operator action before they can be rewritten ("
        + "; ".join(reasons)
        + "). No rows were written and the revision was not applied. Resolve "
        "each collision with the account owners and correct each invalid "
        "legacy address, then re-run this revision."
    )


def raise_for_refusal(plan: CanonicalizationPlan) -> None:
    """Raise ``EmailCanonicalizationRefused`` unless the plan is clean."""
    message = refusal_message(plan)
    if message is not None:
        raise EmailCanonicalizationRefused(message)


def _load_rows(bind: sa.engine.Connection, table: str) -> list[tuple[uuid.UUID, str]]:
    """Read ``(id, email)`` for one identity table (read-only)."""
    rows = bind.execute(
        sa.text(f"SELECT id, {EMAIL_COLUMN} FROM {table}")
    ).all()
    return [(row[0], row[1]) for row in rows]


def _apply_plan(bind: sa.engine.Connection, plan: CanonicalizationPlan) -> None:
    """Write each planned canonical value, parameterized per row."""
    for table_plan in plan.tables:
        if not table_plan.updates:
            continue
        statement = sa.text(
            f"UPDATE {table_plan.table} "
            f"SET {EMAIL_COLUMN} = :email WHERE id = :id"
        )
        for row_id, canonical in table_plan.updates:
            bind.execute(statement, {"id": row_id, "email": canonical})


def upgrade() -> None:
    """Preflight both identity tables, then rewrite them to canonical values.

    A ``--sql`` offline render cannot build this plan: it must read every stored
    address before deciding, and an offline bind has no result set. The revision
    therefore emits no data statement offline and only advances the version
    stamp; this is a data migration and operators run it online, where the table
    lock, the read-only preflight and the rewrite all execute inside the
    migration transaction. The frozen transform and the refusal rules below stay
    exactly as specified for that online path.
    """
    if op.get_context().as_sql:
        return
    bind = op.get_bind()
    # Block concurrent writes for the duration of the preflight and rewrite, so
    # a legacy writer cannot introduce a row the plan did not see. The lock is
    # released with the migration transaction.
    op.execute(
        f"LOCK TABLE {USERS_TABLE}, {REGISTRATION_REQUESTS_TABLE} "
        "IN SHARE ROW EXCLUSIVE MODE"
    )
    plan = build_canonicalization_plan(
        _load_rows(bind, USERS_TABLE),
        _load_rows(bind, REGISTRATION_REQUESTS_TABLE),
    )
    raise_for_refusal(plan)
    _apply_plan(bind, plan)


def downgrade() -> None:
    """No-op by design: original case is not reconstructable from canonical data.

    This revision only rewrites stored values. Reversing it would have to invent
    the original case, so it deliberately changes nothing; the version marker
    moves back to ``000000000007`` while the data stays canonical, which the
    canonicalizing writers read correctly. Restoring the pre-revision values
    requires the case-preserving backup taken before the upgrade.
    """
    return None
