"""Declared, bounded, transaction-scoped advisory exclusion for aggregate rebuilds.

Two concurrent rebuilds of the same dashboard must not interleave: they clear and
rewrite the same ``aggregated_data`` rows, so the second one has to wait for the
first. Historically that exclusion was incidental - the rebuilders serialised on a
row lock that neither side declared - which left the wait unbounded, unlogged and
invisible. This module replaces the accident with an explicit per-dashboard
``pg_advisory_xact_lock`` and a configured bound on the wait.

The lock is transaction-scoped (the ``_xact_`` form), so PostgreSQL releases it at
transaction end on commit, on rollback and at session end on crash. It uses the
single-argument ``bigint`` form; the two-argument ``(int4, int4)`` form would force
an arbitrary 32/32 split of a key space the single-argument form gets for free by
prefixing a namespace into the hashed payload.

Rejected alternatives, one clause each:

- ``hash()`` - unseeded, so each process (the single ``uvicorn`` application
  process plus ``rq-worker``) would take a *different* key and the exclusion
  would not exist.
- SQL-side ``hashtextextended`` - undocumented, collation-sensitive, and it disagrees
  with a Python-side derivation anyway.
- UUID truncation - lossy on the least-uniform bits of a v4 UUID, so distinct
  dashboards collide.
- ``pg_try_advisory_xact_lock`` - converts ordinary queueing into a hard failure,
  when the correct behaviour is for the second rebuilder to wait (boundedly).
- ``statement_timeout`` - not scoped to lock acquisition, so it would also abort a
  long but legitimate aggregation.

The bound this module installs is a whole-transaction ``lock_timeout``, because
PostgreSQL has no per-lock timeout: it applies to every lock wait in the rebuild
transaction, not only the advisory one below. A row-lock wait later in the job that
exceeds the bound therefore also raises SQLSTATE ``55P03`` and is classified
``PROCESSING_IN_PROGRESS``; the timeout log line names this module's advisory lock,
which is the common case, while ``pg_locks`` remains the operator's window on any
other waiter.
"""

import hashlib
import logging
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.config import DatabaseSettings, get_config

logger = logging.getLogger(__name__)

# Namespace prefixed into every hashed payload. The Alembic migration lock lives in
# the same 2^64 advisory key space, so an unprefixed derivation could collide with it;
# naming the purpose keeps the two key spaces apart.
REBUILD_LOCK_NAMESPACE = "mkobi:aggregate-rebuild"

# Namespace for the single global advisory lock that serializes administrator
# population transitions. It is deliberately distinct from the rebuild namespace:
# the two key spaces must never alias, because one lock is per dashboard and the
# other is per installation.
ADMIN_POPULATION_LOCK_NAMESPACE = "mkobi:admin-population"

# The wait bound used when ``DATABASE__LOCK_TIMEOUT_MS`` is configured as ``0``
# (PostgreSQL's unbounded sentinel) or otherwise non-positive. Derived from the
# settings default so the value cannot drift away from ``DatabaseSettings``.
ADMIN_POPULATION_DEFAULT_BOUND_MS = int(
    DatabaseSettings.model_fields["lock_timeout_ms"].default
)

# PostgreSQL's ``lock_not_available`` SQLSTATE, raised when a ``lock_timeout`` elapses
# while waiting for a lock. Classification keys on this value rather than on the
# exception type because SQLAlchemy's asyncpg dialect maps only a handful of asyncpg
# exception classes and ``LockNotAvailableError`` is not among them, so
# ``isinstance(exc, OperationalError)`` is False for this error.
LOCK_TIMEOUT_SQLSTATE = "55P03"


def dashboard_rebuild_lock_key(dashboard_id: UUID) -> int:
    """Derive the advisory-lock key for a dashboard's aggregate rebuild.

    The key must be identical in every process (the ``uvicorn`` application
    process plus ``rq-worker``), so it is a stable digest and not ``hash()``,
    whose per-process salt would make each replica take a different lock.

    Args:
        dashboard_id: The dashboard whose rebuild is to be excluded.

    Returns:
        int: A signed int64-range advisory-lock key for this dashboard.

    Note:
        ``signed=True`` is load-bearing: asyncpg raises a hard ``DataError`` on an
        unsigned value above 2**63 - 1, it does not truncate. Big-endian is chosen
        simply because it is the canonical reading of a digest, so the derivation is
        spelled the same way in any other language an operator may reimplement it in.
    """
    payload = f"{REBUILD_LOCK_NAMESPACE}:{dashboard_id}".encode()
    return int.from_bytes(
        hashlib.blake2b(payload, digest_size=8).digest(),
        byteorder="big",
        signed=True,
    )


async def acquire_dashboard_rebuild_lock(
    session: AsyncSession,
    dashboard_id: UUID,
    *,
    task_id: str | None = None,
    timeout_ms: int | None = None,
) -> None:
    """Take the transaction-scoped rebuild exclusion for a dashboard, with a bounded wait.

    Issues exactly two statements, in this order, inside the caller's already-open
    transaction: a transaction-scoped ``lock_timeout`` and then the advisory lock
    itself. It never opens, commits or rolls back a transaction and never consumes the
    return value of either statement.

    Args:
        session: The caller's session, already inside ``async with session.begin()``.
        dashboard_id: The dashboard whose rebuild is to be excluded.
        task_id: Optional job id, used only to correlate the wait log lines.
        timeout_ms: Wait bound in milliseconds. Defaults to
            ``get_config().database.lock_timeout_ms``.

    Raises:
        DBAPIError: If the bound elapses (SQLSTATE ``55P03``) or any other database
            error occurs while acquiring the lock.

    Note:
        Both statements must be issued inside the caller's ``async with
        session.begin():`` block. SQLAlchemy autobegins, so a statement issued before
        ``session.begin()`` raises ``InvalidRequestError: A transaction is already
        begun on this Session``. The lock must also not be taken outside that block:
        the worker's failure-compensation handler runs after ``session.begin()`` has
        exited and rolled back, and depends on the lock already being released.
    """
    bound_ms = (
        timeout_ms if timeout_ms is not None else get_config().database.lock_timeout_ms
    )
    lock_key = dashboard_rebuild_lock_key(dashboard_id)

    # ``set_config(..., true)`` is transaction-scoped. A bare ``SET lock_timeout``
    # survives COMMIT on the pooled connection and would then bound every unrelated
    # lock wait in this process; ``SET LOCAL`` cannot take a bind parameter, which is
    # the only reason ``set_config`` is used at all.
    await session.execute(
        text("SELECT set_config('lock_timeout', :value, true)"),
        {"value": f"{bound_ms}ms"},
    )

    logger.info(
        "Acquiring dashboard rebuild lock: dashboard_id=%s, task_id=%s, lock_key=%s, bound_ms=%s",
        dashboard_id,
        task_id,
        lock_key,
        bound_ms,
    )

    try:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
    except DBAPIError as exc:
        if is_lock_timeout_error(exc):
            logger.warning(
                "Timed out waiting for dashboard rebuild lock after %sms: dashboard_id=%s, task_id=%s, lock_key=%s",
                bound_ms,
                dashboard_id,
                task_id,
                lock_key,
            )
        raise


def admin_population_lock_key() -> int:
    """Derive the single advisory-lock key for the administrator population.

    Every administrator-population transition (deletion here; role and
    active-state changes in plan 12) must serialize on one installation-wide
    key, so the derivation hashes a fixed namespace with no per-entity input.
    It is a stable digest rather than ``hash()``, whose per-process salt would
    make each ``uvicorn`` worker take a different key and remove the exclusion.

    Returns:
        int: A signed int64-range advisory-lock key for the administrator
            population.

    Note:
        ``signed=True`` is load-bearing: asyncpg raises a hard ``DataError`` on
        an unsigned value above 2**63 - 1 rather than truncating it.
    """
    payload = ADMIN_POPULATION_LOCK_NAMESPACE.encode()
    return int.from_bytes(
        hashlib.blake2b(payload, digest_size=8).digest(),
        byteorder="big",
        signed=True,
    )


def _admin_population_lock_bound_ms() -> int:
    """Resolve a strictly positive wait bound for the population lock.

    ``DATABASE__LOCK_TIMEOUT_MS`` has the PostgreSQL unbounded sentinel ``0`` as
    a legal value for consumers that deliberately choose it. The administrator
    population lock is not one of them: an unbounded wait on a mutation path is
    the defect this module exists to remove. A configured ``0`` or negative value
    therefore falls back to the project default, and the fallback is announced
    once here so operators can see the deviation without it repeating for every
    statement the lock issues.

    Returns:
        int: The configured positive bound, or the ``DatabaseSettings`` default.
    """
    configured_ms = get_config().database.lock_timeout_ms
    if configured_ms > 0:
        return configured_ms
    # Deliberately omits the configured value, the advisory key and any
    # credential material; this line may reach an aggregated log sink.
    logger.warning(
        "Administrator population lock wait is configured as unbounded; "
        "using the project default bound instead."
    )
    return ADMIN_POPULATION_DEFAULT_BOUND_MS


async def acquire_admin_population_lock(session: AsyncSession) -> None:
    """Take the transaction-scoped administrator-population exclusion, bounded.

    Issues exactly two statements, in this order, inside the caller's already-open
    transaction: a transaction-scoped ``lock_timeout`` and then the global
    advisory lock. It never opens, commits or rolls back a transaction and never
    consumes either statement's return value.

    The ``lock_timeout`` is transaction-wide by design, because PostgreSQL has no
    per-lock timeout: it also bounds a later wait in the same transaction, such
    as the cascading foreign-key work of a ``DELETE``. A wait that outlives the
    bound raises SQLSTATE ``55P03``, which the caller maps to the retryable
    service-unavailable problem.

    Args:
        session: The caller's session, already inside a transaction.

    Raises:
        DBAPIError: If the bound elapses (SQLSTATE ``55P03``) or any other
            database error occurs while acquiring the lock.
    """
    bound_ms = _admin_population_lock_bound_ms()
    lock_key = admin_population_lock_key()

    # ``set_config(..., true)`` is transaction-scoped. A bare ``SET lock_timeout``
    # survives COMMIT on the pooled connection and would then bound every unrelated
    # lock wait in this process. ``SET LOCAL`` cannot take a bind parameter, which is
    # the only reason ``set_config`` is used.
    await session.execute(
        text("SELECT set_config('lock_timeout', :value, true)"),
        {"value": f"{bound_ms}ms"},
    )

    logger.info(
        "Acquiring administrator population lock: lock_key=%s, bound_ms=%s",
        lock_key,
        bound_ms,
    )

    try:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(:lock_key)"),
            {"lock_key": lock_key},
        )
    except DBAPIError as exc:
        if is_lock_timeout_error(exc):
            logger.warning(
                "Timed out waiting for administrator population lock after %sms",
                bound_ms,
            )
        raise


def is_lock_timeout_error(error: BaseException) -> bool:
    """Return True when an exception is a PostgreSQL lock-timeout failure.

    Args:
        error: The exception to classify.

    Returns:
        bool: True if it is a ``DBAPIError`` whose driver error carries SQLSTATE
            ``55P03``; False otherwise.

    Note:
        The same state is also visible as ``.pgcode`` on the asyncpg error, but keying
        on ``sqlstate`` (read via ``getattr``, since ``orig`` is not guaranteed to
        expose the attribute) is the only portable form.
    """
    return (
        isinstance(error, DBAPIError)
        and getattr(error.orig, "sqlstate", None) == LOCK_TIMEOUT_SQLSTATE
    )
