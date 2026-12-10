"""Redis-backed lease for the stale-processing reconciler.

The production app runs a single uvicorn process, so the default topology starts
exactly one reconciler. The lease keeps that guarantee if the deployment is
scaled to several application replicas: any process that runs ``lifespan`` would
otherwise start its own copy of the periodic reconciler and its own boot-time
orphan repair. This lease elects a single holder so exactly one replica sweeps.

The lease is a load-and-observability optimisation, never a correctness gate.
It fails **open**: a worker that cannot reach Redis still sweeps, because
``cleanup_stale_processing_logs`` is a monotone, idempotent ``UPDATE`` and
skipping it during a Redis outage would silently disable the only sweeper of
``PROCESSING`` rows. The distinction that matters is "cannot reach Redis"
(``UNREACHABLE``) versus "reached Redis and it is not mine" (``NOT_ACQUIRED``);
those two must never share a branch.
"""

import asyncio
import json
import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from mkobi.models.enums import (
    LeaseAcquisitionResult,
    ReconcilerHeartbeatState,
    ReconcilerLeaseState,
    ReconcilerOperation,
)

logger = logging.getLogger(__name__)

# Key every replica contends for. A single well-known name is enough - there is
# only one reconciler in the application.
LEASE_KEY = "mkobi:reconciler:stale_processing:lease"

# Non-secret identity of the replica that currently owns ``LEASE_KEY``. It is
# kept in lockstep with the lease (written when the lease is won, renewed with
# the same TTL, deleted on release), so a reader can prove which replica's
# heartbeat is current. Its value is a random UUID, never the lease token, so
# publishing it discloses no credential: knowing it grants no ability to renew
# or release the lease, which the private token alone authorises.
HOLDER_KEY = "mkobi:reconciler:stale_processing:holder"

# Short-TTL aggregate snapshot written only by the current holder. Its value is
# JSON; its TTL is refreshed together with the lease so a dead holder's record
# expires on its own. Because the write is owner-checked against ``HOLDER_KEY``,
# an expired or previous holder cannot refresh it or make it look live.
HEARTBEAT_KEY = "mkobi:reconciler:stale_processing:heartbeat"

# Default lease lifetime. Kept comfortably below the reconciler interval so a
# crashed holder is replaced within one tick and a stale holder whose lease has
# lapsed never blocks a live one for long.
DEFAULT_LEASE_TTL_SECONDS = 90

# Explicit short budget for every Redis round-trip. redis-py's default retry
# backoff can push a single unguarded call past 50s; an unguarded SET NX in the
# event loop would stall startup and every request for that whole time. Budgets
# are therefore bounded well under the sweep interval.
ACQUIRE_TIMEOUT_SECONDS = 2.0
RENEW_TIMEOUT_SECONDS = 2.0
RELEASE_TIMEOUT_SECONDS = 2.0
HEARTBEAT_WRITE_TIMEOUT_SECONDS = 2.0
HEARTBEAT_READ_TIMEOUT_SECONDS = 2.0

# Compare-and-renew and compare-and-delete run as one server-side script so no
# other command can interleave between the token read and the write. A holder
# whose lease lapsed and was re-acquired by another replica must not renew or
# delete that replica's lease.
#
# The holder identity and heartbeat are kept in lockstep with the lease by the
# same scripts:
#   * ``renew`` extends the lease and (re)binds the holder id to this replica -
#     a successful token check proves ownership - and extends the heartbeat TTL
#     only when the record already belongs to this replica, so a previous
#     holder's record is never kept alive by the new owner.
#   * ``release`` deletes the lease, the holder id and the heartbeat together,
#     but only when this replica's token still owns the lease.
#   * ``heartbeat`` writes the aggregate snapshot only when this replica's
#     holder id is still the current owner, so an old holder can never refresh
#     it.
_LEASE_SCRIPTS: dict[str, str] = {
    "renew": (
        "if redis.call('GET', KEYS[1]) == ARGV[1] then "
        "redis.call('EXPIRE', KEYS[1], ARGV[2]) "
        "local owner = redis.call('GET', KEYS[2]) "
        "redis.call('SET', KEYS[2], ARGV[3], 'EX', ARGV[2]) "
        "if owner == ARGV[3] and redis.call('EXISTS', KEYS[3]) == 1 then "
        "redis.call('EXPIRE', KEYS[3], ARGV[4]) "
        "end "
        "return 1 "
        "else return 0 end"
    ),
    "release": (
        "if redis.call('GET', KEYS[1]) == ARGV[1] then "
        "redis.call('DEL', KEYS[1], KEYS[2], KEYS[3]) "
        "return 1 "
        "else return 0 end"
    ),
    "heartbeat": (
        "if redis.call('GET', KEYS[1]) == ARGV[1] then "
        "redis.call('SET', KEYS[2], ARGV[2], 'EX', ARGV[3]) "
        "return 1 "
        "else return 0 end"
    ),
}


# Bound the per-operation error category carried in the snapshot. Only the
# exception's class name is ever stored (never its text, which can carry paths,
# hosts or queries); the cap keeps the health snapshot small even for an
# unusually long class name.
MAX_OPERATION_ERROR_CATEGORY_LENGTH = 64


def _bound_error_category(error_category: str | None) -> str | None:
    """Trim an error category to a safe, bounded length.

    Args:
        error_category: A short, value-free category (typically an exception
            class name).

    Returns:
        str | None: The category truncated to
            :data:`MAX_OPERATION_ERROR_CATEGORY_LENGTH`, or ``None``.
    """
    if error_category is None:
        return None
    return error_category[:MAX_OPERATION_ERROR_CATEGORY_LENGTH]


@dataclass(frozen=True)
class OperationOutcome:
    """Bounded result of one reconciler operation on its most recent tick.

    Only safe, bounded data is retained so the snapshot can later be published on
    the health surface without leaking exception text: the operation name, an
    ok/failure flag, the counts the operation reported and the tick timestamp.
    On failure ``error_category`` carries the exception's class name - a short,
    value-free category - and never the message.
    """

    operation: ReconcilerOperation
    ok: bool
    count: int
    failed_count: int
    observed_at: datetime
    error_category: str | None = None


@dataclass
class ReconcilerStatus:
    """Mutable snapshot of the reconciler's observable state.

    ``lifespan`` creates one instance per process, hands it to the loop, and
    reads it from the health endpoint. The snapshot separates two timestamps:

    * ``last_tick_at`` advances on every attempted tick, even a partial one, so a
      live loop is distinguishable from a dead one regardless of any single
      operation's failure.
    * ``last_success_at`` advances only when a tick completes every operation, so
      it keeps meaning "the last time all operations succeeded" rather than "the
      loop woke up".

    ``operations`` carries a bounded, per-operation outcome keyed by
    :class:`ReconcilerOperation` for the most recent attempt. A partial tick
    records the failed operation(s) and the attempt timestamp but leaves
    ``last_success_at`` and the full-success totals untouched.

    ``settled_count``, ``terminal_count``, ``busy_count`` and ``unsafe_count``
    are the legacy-delivery settlement sweep's own totals. They are cumulative
    for the process and deliberately separate from the tick counters: a settled
    row is not a "work item disposed of" in the age sweep's sense and must never
    inflate ``last_swept_count`` or ``sweep_count``.

    ``locks_reclaimed_count``, ``locks_busy_count`` and ``locks_unsafe_count``
    are the managed-batch lock-retirement totals, separate from the delivery
    counters above because retiring a mutex is a filesystem lifecycle event, not
    a delivery settlement. They are cumulative for the process.
    """

    lease_state: ReconcilerLeaseState = ReconcilerLeaseState.UNKNOWN
    last_success_at: datetime | None = None
    last_tick_at: datetime | None = None
    last_swept_count: int = 0
    last_failed_count: int = 0
    sweep_count: int = 0
    unprotected_ticks: int = 0
    # Bounded class name of the last unexpected exception raised by the lease
    # stage, or None when the stage completed without raising. It distinguishes
    # "the lease code raised" from the deliberate Redis-unreachable fail-open,
    # which returns normally and never sets this. Only the class name is stored,
    # never the message (which can carry hosts, ports or queries).
    lease_error_category: str | None = None
    operations: dict[ReconcilerOperation, OperationOutcome] = field(
        default_factory=dict
    )
    # Legacy-delivery settlement totals (``workers/data_worker.py::
    # settle_abandoned_legacy_deliveries``). ``settled_count`` counts rows this
    # replica moved from QUEUED to FAILED because their job can never run;
    # ``terminal_count`` is the subset whose job was found in a terminal RQ
    # state; ``busy_count`` counts candidates left alone because the job was
    # still waiting or running; ``unsafe_count`` counts candidates left alone
    # because the delivery could not be verified (broker unavailable or an
    # identity mismatch).
    settled_count: int = 0
    terminal_count: int = 0
    busy_count: int = 0
    unsafe_count: int = 0
    # Managed-batch per-batch mutex retirement totals
    # (``services/ingestion_batch_reconciliation.py``). ``locks_reclaimed_count``
    # counts mutex files unlinked after durable terminal cleanup;
    # ``locks_busy_count`` counts entries preserved because a holder owns the
    # mutex or its locator stripe; ``locks_unsafe_count`` counts entries
    # preserved because eligibility or identity could not be proved. A retained
    # active-batch mutex is not unsafe and is not counted here.
    locks_reclaimed_count: int = 0
    locks_busy_count: int = 0
    locks_unsafe_count: int = 0
    # Aggregate-budget observation riding the existing capacity sub-record. It
    # is the API process's view: the tick rewrite runs in the API process, so a
    # worker-only pressure period becomes visible at the next rewrite. The
    # heartbeat payload intentionally carries timestamps and operations only;
    # these are read from the process-local snapshot by ``/health/detailed``.
    staged_bytes: int | None = None
    budget_reserved_bytes: int = 0
    budget_probe_failures: int = 0
    _last_warning_at: datetime | None = field(default=None, repr=False)

    def record_operation(
        self,
        operation: ReconcilerOperation,
        *,
        ok: bool,
        count: int = 0,
        failed_count: int = 0,
        observed_at: datetime | None = None,
        error_category: str | None = None,
    ) -> None:
        """Record one operation's bounded outcome and mark the tick attempt.

        Args:
            operation: Which operation this outcome belongs to.
            ok: Whether the operation completed without raising.
            count: Bounded count the operation reports (rows disposed of, files
                removed, batches reconciled).
            failed_count: Bounded failure count the operation reports (file
                removals that raised). Never folded into ``count``.
            observed_at: Timestamp for this tick; defaults to now.
            error_category: On failure, a short, value-free category (normally
                the exception class name). Never the exception message.
        """
        observed = observed_at or datetime.now(UTC)
        self.last_tick_at = observed
        self.operations[operation] = OperationOutcome(
            operation=operation,
            ok=ok,
            count=count,
            failed_count=failed_count,
            observed_at=observed,
            error_category=_bound_error_category(error_category),
        )

    def record_success(
        self,
        swept_count: int,
        failed_count: int = 0,
        *,
        observed_at: datetime | None = None,
    ) -> None:
        """Record a fully-successful tick.

        This is called only after every operation completed; a partial tick
        records per-operation outcomes and the attempt timestamp via
        :meth:`record_operation` instead.

        Args:
            swept_count: Work items disposed of since the last fully-successful
                tick, possibly 0. This is the loop's accumulated
                ``pending_swept``, not only the current tick's count: counts
                produced by operations that succeeded during a partial tick are
                held and published here on the next fully-successful tick, so a
                sibling's failure never hides work that was actually disposed
                of. It is the **sum** of two distinct kinds of item: processing
                rows the sweep moved to a terminal state (``FAILED``), plus stale
                temp files removed over that window. It is published verbatim as
                the client-visible ``last_swept_count`` on ``/health/detailed``,
                so the published integer does **not** mean "rows failed": a
                value of ``137`` may include 0 failed rows and 137 removed
                files. Its meaning is unchanged by the addition below.
            failed_count: Stale temp files whose removal raised a real
                ``OSError`` (``CleanupResult.failed``), possibly 0. Carried in
                its own ``last_failed_count`` field, published beside
                ``last_swept_count``, and deliberately **never** summed into
                ``swept_count``.
            observed_at: Timestamp for this tick; defaults to now. Passed by the
                loop so every operation and the success marker share one tick
                timestamp.
        """
        timestamp = observed_at or datetime.now(UTC)
        self.last_success_at = timestamp
        self.last_tick_at = timestamp
        self.last_swept_count = swept_count
        self.last_failed_count = failed_count
        self.sweep_count += 1
        if self.lease_state == ReconcilerLeaseState.UNPROTECTED:
            self.unprotected_ticks += 1

    def record_lease_error(self, error: BaseException) -> None:
        """Record that the lease stage raised an unexpected exception.

        Only the exception's bounded class name is stored - never its message,
        which can carry hosts, ports or queries. This lets the health surface
        distinguish "the lease code raised" from the deliberate
        Redis-unreachable fail-open, which returns normally and never sets the
        marker.

        Args:
            error: The exception the lease stage raised.
        """
        self.lease_error_category = _bound_error_category(type(error).__name__)

    def clear_lease_error(self) -> None:
        """Clear the lease-stage error marker after a stage that did not raise."""
        self.lease_error_category = None

    def record_legacy_settlement(
        self,
        *,
        settled: int = 0,
        terminal: int = 0,
        busy: int = 0,
        unsafe: int = 0,
    ) -> None:
        """Accumulate the legacy-delivery settlement counters.

        Kept out of :meth:`record_success` on purpose: the swept count answers
        "how many work items did this tick dispose of", and a settlement is a
        different lifecycle event reported by its own fields. A tick that
        settles nothing leaves every counter unchanged.

        Args:
            settled: Rows this sweep transitioned from ``QUEUED`` to ``FAILED``.
            terminal: The subset of ``settled`` whose job was already in a
                terminal RQ state.
            busy: Candidates left untouched because their job is still waiting
                or running.
            unsafe: Candidates left untouched because their delivery could not
                be verified (broker unavailable or identity mismatch).
        """
        self.settled_count += settled
        self.terminal_count += terminal
        self.busy_count += busy
        self.unsafe_count += unsafe

    def record_lock_retirement(
        self,
        *,
        reclaimed: int = 0,
        busy: int = 0,
        unsafe: int = 0,
    ) -> None:
        """Accumulate the managed-batch lock-retirement totals.

        Kept apart from :meth:`record_legacy_settlement` and from
        :meth:`record_success`: reclaiming a per-batch mutex after durable
        cleanup is neither a broker delivery settlement nor a work item the age
        sweep disposed of. A tick that retires nothing leaves every counter
        unchanged.

        Args:
            reclaimed: Mutex files unlinked after terminal cleanup ``COMPLETED``.
            busy: Entries preserved because a holder owns the mutex or its
                locator stripe.
            unsafe: Entries preserved because eligibility or identity could not
                be proved; unverifiable is never read as reclaimable.
        """
        self.locks_reclaimed_count += reclaimed
        self.locks_busy_count += busy
        self.locks_unsafe_count += unsafe


@dataclass(frozen=True)
class ReconcilerHeartbeatRead:
    """Decoded, ownership-bound aggregate reconciler heartbeat.

    ``state`` is the only field a caller must branch on. When it is not
    :attr:`ReconcilerHeartbeatState.LIVE` the timing fields are ``None`` (or, for
    ``unknown``, carry no snapshot at all), so a previous holder's record can
    never be read as a live signal even though its bytes may still exist in
    Redis.
    """

    state: ReconcilerHeartbeatState
    holder_id: str | None = None
    written_at: datetime | None = None
    last_tick_at: datetime | None = None
    last_success_at: datetime | None = None
    operations: dict[ReconcilerOperation, OperationOutcome] = field(
        default_factory=dict
    )


def _isoformat(value: datetime | None) -> str | None:
    """Return an ISO-8601 string for a timestamp, or ``None``."""
    return value.isoformat() if value is not None else None


def _parse_optional_datetime(value: Any) -> datetime | None:
    """Parse an ISO-8601 timestamp from decoded heartbeat JSON, or ``None``."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _serialize_heartbeat(
    holder_id: str,
    status: ReconcilerStatus,
    written_at: datetime,
) -> str:
    """Serialize the bounded aggregate snapshot written by the current holder.

    Only safe, bounded data is retained: the non-secret holder id, the attempt
    and full-success timestamps, and each operation's outcome (name, ok flag,
    counts, tick time and - on failure - a value-free error category). Exception
    text is never included.
    """
    payload = {
        "holder_id": holder_id,
        "written_at": written_at.isoformat(),
        "last_tick_at": _isoformat(status.last_tick_at),
        "last_success_at": _isoformat(status.last_success_at),
        "operations": {
            outcome.operation.value: {
                "ok": outcome.ok,
                "count": outcome.count,
                "failed_count": outcome.failed_count,
                "observed_at": outcome.observed_at.isoformat(),
                "error_category": outcome.error_category,
            }
            for outcome in status.operations.values()
        },
    }
    return json.dumps(payload, separators=(",", ":"))


def _decode_operations(
    raw_operations: Any,
) -> dict[ReconcilerOperation, OperationOutcome]:
    """Decode per-operation outcomes from heartbeat JSON, dropping bad entries.

    An unknown operation name or a malformed entry is skipped rather than
    failing the whole read: the aggregate is an observability signal and must
    stay readable even if one entry was written by an older/newer build.
    """
    operations: dict[ReconcilerOperation, OperationOutcome] = {}
    if not isinstance(raw_operations, dict):
        return operations
    for name, raw in raw_operations.items():
        try:
            operation = ReconcilerOperation(name)
            if not isinstance(raw, dict):
                continue
            operations[operation] = OperationOutcome(
                operation=operation,
                ok=bool(raw.get("ok", False)),
                count=int(raw.get("count", 0)),
                failed_count=int(raw.get("failed_count", 0)),
                observed_at=datetime.fromisoformat(str(raw["observed_at"])),
                error_category=_bound_error_category(raw.get("error_category")),
            )
        except (KeyError, TypeError, ValueError):
            continue
    return operations


async def _read_owner_and_payload(
    client: aioredis.Redis,
) -> tuple[Any, Any]:
    """Read the current owner id and the raw heartbeat payload."""
    owner = await client.get(HOLDER_KEY)
    payload = await client.get(HEARTBEAT_KEY)
    return owner, payload


def _decode_text(value: Any) -> str | None:
    """Decode a Redis value that may arrive as ``bytes`` or ``str``."""
    if value is None:
        return None
    if isinstance(value, bytes):
        return value.decode()
    return str(value)


async def read_reconciler_heartbeat(
    client: aioredis.Redis,
) -> ReconcilerHeartbeatRead:
    """Read the aggregate heartbeat and bind it to the current lease owner.

    The heartbeat is only reported ``live`` when the record's ``holder_id``
    equals the current ``HOLDER_KEY``. That binding is what makes an expired or
    previous holder unable to look live: when ownership turns over, the new
    holder overwrites ``HOLDER_KEY`` and the old record no longer matches. A
    missing owner or record is ``unknown``; a mismatched, unreadable or
    owner-less record is ``stale``; an unreachable Redis is ``unavailable`` so
    the caller can retain its own replica diagnostics rather than fabricate a
    healthy aggregate.

    Args:
        client: The process-wide shared async Redis client.

    Returns:
        ReconcilerHeartbeatRead: The decoded, ownership-bound heartbeat.
    """
    try:
        owner_raw, payload_raw = await asyncio.wait_for(
            _read_owner_and_payload(client),
            timeout=HEARTBEAT_READ_TIMEOUT_SECONDS,
        )
    except (RedisError, OSError, TimeoutError):
        return ReconcilerHeartbeatRead(state=ReconcilerHeartbeatState.UNAVAILABLE)
    except Exception as e:
        # A health probe must never fail the endpoint. Anything else the client
        # raises (e.g. a misconfigured client object) is reported as unavailable.
        logger.warning("Reconciler heartbeat read failed: %s", e)
        return ReconcilerHeartbeatRead(state=ReconcilerHeartbeatState.UNAVAILABLE)

    owner = _decode_text(owner_raw)
    payload = _decode_text(payload_raw)

    if payload is None:
        # No record yet: a fresh holder that has not ticked, or no holder at all.
        return ReconcilerHeartbeatRead(
            state=ReconcilerHeartbeatState.UNKNOWN, holder_id=owner
        )
    if owner is None:
        # A record exists but no replica currently owns the lease: it is a
        # previous holder's data and must not look live.
        return ReconcilerHeartbeatRead(state=ReconcilerHeartbeatState.STALE)

    try:
        data = json.loads(payload)
    except (TypeError, ValueError):
        return ReconcilerHeartbeatRead(
            state=ReconcilerHeartbeatState.STALE, holder_id=owner
        )
    if not isinstance(data, dict):
        return ReconcilerHeartbeatRead(
            state=ReconcilerHeartbeatState.STALE, holder_id=owner
        )
    if data.get("holder_id") != owner:
        # Ownership turned over: the record belongs to a previous holder.
        return ReconcilerHeartbeatRead(
            state=ReconcilerHeartbeatState.STALE, holder_id=owner
        )

    written_at = _parse_optional_datetime(data.get("written_at"))
    if written_at is None:
        return ReconcilerHeartbeatRead(
            state=ReconcilerHeartbeatState.STALE, holder_id=owner
        )

    return ReconcilerHeartbeatRead(
        state=ReconcilerHeartbeatState.LIVE,
        holder_id=owner,
        written_at=written_at,
        last_tick_at=_parse_optional_datetime(data.get("last_tick_at")),
        last_success_at=_parse_optional_datetime(data.get("last_success_at")),
        operations=_decode_operations(data.get("operations")),
    )


class ReconcilerLease:
    """Exclusive, TTL-bounded lease guarding a single reconciler replica.

    The instance only *uses* the process-wide shared async Redis client; it does
    not own its lifecycle. ``lifespan`` obtains that client from the
    ``functools.cache``d ``get_async_redis_client`` factory, so the same instance
    backs every request and every later health probe. The lease therefore never
    closes it: doing so would evict the pooled connections every later request
    depends on (the failure ``app.py:456-458`` warns against). The client's
    single close path is the process-wide ``close_async_redis_client`` step in
    ``lifespan``, which owns the resource. The lease's own state is confined to
    the Redis key it compares-and-deletes, released through ``release()``.
    """

    def __init__(
        self,
        client: aioredis.Redis,
        ttl_seconds: int = DEFAULT_LEASE_TTL_SECONDS,
        holder_id: str | None = None,
    ) -> None:
        self._client = client
        self._ttl_seconds = ttl_seconds
        # The heartbeat shares the lease TTL and is refreshed with it, so a dead
        # holder's record expires on the same schedule as its lease.
        self._heartbeat_ttl_seconds = ttl_seconds
        self._token: str | None = None
        # Last ownership position this replica actually resolved against Redis.
        # Advanced only by ``acquire``, ``renew_or_reelect`` and ``release``.
        # ``renew`` deliberately does not touch it: a failed renewal alone
        # cannot tell "still ours but Redis hiccuped" from "taken by another
        # replica", so it must not publish either answer.
        self._position = ReconcilerLeaseState.UNKNOWN
        # A non-secret, per-instance identity published beside the lease so a
        # reader can prove whose heartbeat is current. It is never the token and
        # cannot renew or release the lease; the token alone authorises that.
        self._holder_id = holder_id or uuid4().hex

    async def _bind_holder_identity(self) -> None:
        """Publish this replica's non-secret holder id in lockstep with the lease.

        Called only after the lease ``SET NX`` has been won. A failure here does
        not change the acquisition result: the lease is already held and the
        sweep proceeds, but the heartbeat stays unbound (reported ``unknown``)
        until a later renewal, rather than fabricating a live aggregate.
        """
        try:
            await asyncio.wait_for(
                self._client.set(HOLDER_KEY, self._holder_id, ex=self._ttl_seconds),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            logger.warning(
                "Could not publish reconciler holder identity; the aggregate "
                "heartbeat will stay unbound until the next renewal"
            )

    async def acquire(self) -> LeaseAcquisitionResult:
        """Try to take the lease for this replica.

        Returns:
            LeaseAcquisitionResult: ``ACQUIRED`` when the ``SET NX`` won,
                ``NOT_ACQUIRED`` when Redis was reached but the key is held by
                another replica, ``UNREACHABLE`` when Redis could not be
                contacted. The last two are deliberately distinct.
        """
        token = secrets.token_urlsafe(32)
        try:
            acquired = await asyncio.wait_for(
                self._client.set(LEASE_KEY, token, nx=True, ex=self._ttl_seconds),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            self._token = None
            self._position = ReconcilerLeaseState.UNPROTECTED
            return LeaseAcquisitionResult.UNREACHABLE
        if acquired:
            self._token = token
            self._position = ReconcilerLeaseState.HOLDER
            await self._bind_holder_identity()
            return LeaseAcquisitionResult.ACQUIRED
        self._token = None
        self._position = ReconcilerLeaseState.NOT_HOLDER
        return LeaseAcquisitionResult.NOT_ACQUIRED

    async def renew_or_reelect(self) -> ReconcilerLeaseState:
        """Renew this replica's lease, re-electing when ownership was lost.

        ``renew`` alone cannot tell "we still hold it but Redis hiccuped" from
        "our lease lapsed and another replica took it": both return ``False``.
        Leaving the caller believing it is still the holder forever is wrong, and
        blindly re-acquiring with ``SET NX`` would strand a replica that still
        owns its own unexpired key (NX cannot replace its own key). This method
        resolves the ambiguity on the failure path with one cheap ownership probe
        so the caller learns the true state.

        Returns:
            ReconcilerLeaseState: ``HOLDER`` when the renewal succeeded or the
                replica re-elected itself; ``UNPROTECTED`` when it still holds
                the lease by token but could not prove it (a Redis hiccup) or
                Redis was unreachable (fail open); ``NOT_HOLDER`` when the lease
                is provably owned by another replica, so the caller must stop
                sweeping.
        """
        if await self.renew():
            self._position = ReconcilerLeaseState.HOLDER
            return ReconcilerLeaseState.HOLDER

        if self._token is None:
            self._position = ReconcilerLeaseState.NOT_HOLDER
            return ReconcilerLeaseState.NOT_HOLDER

        # SET NX: wins when our lease had lapsed and nobody else took it yet.
        token = secrets.token_urlsafe(32)
        try:
            acquired = await asyncio.wait_for(
                self._client.set(LEASE_KEY, token, nx=True, ex=self._ttl_seconds),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            # Cannot reach Redis: fail open, keep sweeping with the old token.
            self._position = ReconcilerLeaseState.UNPROTECTED
            return ReconcilerLeaseState.UNPROTECTED
        if acquired:
            self._token = token
            self._position = ReconcilerLeaseState.HOLDER
            await self._bind_holder_identity()
            return ReconcilerLeaseState.HOLDER

        # NX lost because the key exists. Probe whether it is still ours.
        try:
            current = await asyncio.wait_for(
                self._client.get(LEASE_KEY),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            self._position = ReconcilerLeaseState.UNPROTECTED
            return ReconcilerLeaseState.UNPROTECTED
        current_token = current.decode() if isinstance(current, bytes) else current
        if current_token == self._token:
            self._position = ReconcilerLeaseState.UNPROTECTED
            return ReconcilerLeaseState.UNPROTECTED
        self._token = None
        self._position = ReconcilerLeaseState.NOT_HOLDER
        return ReconcilerLeaseState.NOT_HOLDER

    async def renew(self) -> bool:
        """Extend this replica's lease if (and only if) it still holds it.

        Best-effort: any failure leaves the caller free to keep sweeping. A lost
        ownership (token mismatch) or an unreachable Redis both return ``False``
        and neither raises.

        Returns:
            bool: True when this replica's lease was extended.
        """
        if self._token is None:
            return False
        try:
            result = await asyncio.wait_for(
                self._client.eval(
                    _LEASE_SCRIPTS["renew"],
                    3,
                    LEASE_KEY,
                    HOLDER_KEY,
                    HEARTBEAT_KEY,
                    self._token,
                    str(self._ttl_seconds),
                    self._holder_id,
                    str(self._heartbeat_ttl_seconds),
                ),
                timeout=RENEW_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            return False
        return int(result) == 1

    async def release(self) -> bool:
        """Best-effort, owner-checked release of this replica's lease.

        The compare-and-delete runs server-side, so a lease this replica lost and
        another replica re-acquired is left untouched. Never raises: a Redis error
        here must not break the caller's ``finally`` chain.

        Returns:
            bool: True when the owned key was deleted.
        """
        if self._token is None:
            return False
        token = self._token
        self._token = None
        # Ownership ends here whatever Redis answers; the position must not keep
        # claiming a token this instance no longer holds.
        self._position = ReconcilerLeaseState.NOT_HOLDER
        try:
            result = await asyncio.wait_for(
                self._client.eval(
                    _LEASE_SCRIPTS["release"],
                    3,
                    LEASE_KEY,
                    HOLDER_KEY,
                    HEARTBEAT_KEY,
                    token,
                ),
                timeout=RELEASE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            return False
        return int(result) == 1

    async def publish_heartbeat(self, status: ReconcilerStatus) -> bool:
        """Publish the aggregate heartbeat, only while holding the lease.

        The write is owner-checked server-side against ``HOLDER_KEY``: a replica
        that no longer owns the lease (its holder id was replaced by the new
        holder) writes nothing, so an expired or previous holder cannot refresh
        the record or make it look live. Best-effort: any Redis failure returns
        ``False`` and never raises into the reconciler loop.

        Args:
            status: The shared snapshot to serialize.

        Returns:
            bool: True when the owner-checked write succeeded.
        """
        if self._token is None:
            return False
        payload = _serialize_heartbeat(self._holder_id, status, datetime.now(UTC))
        try:
            result = await asyncio.wait_for(
                self._client.eval(
                    _LEASE_SCRIPTS["heartbeat"],
                    2,
                    HOLDER_KEY,
                    HEARTBEAT_KEY,
                    self._holder_id,
                    payload,
                    str(self._heartbeat_ttl_seconds),
                ),
                timeout=HEARTBEAT_WRITE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            return False
        return int(result) == 1

    @property
    def position(self) -> ReconcilerLeaseState:
        """Ownership position this replica last resolved against Redis.

        ``HOLDER`` and ``UNPROTECTED`` both permit work: the second is the
        documented fail-open state, where Redis is unreachable but this replica
        may still be the only sweeper. ``NOT_HOLDER`` is a *known* loss - Redis
        was reached and the key belongs to another replica - so a dispatch loop
        must stop starting units. ``UNKNOWN`` is the pre-election value.
        """
        return self._position

    @property
    def is_holder(self) -> bool:
        """Whether this replica currently holds the lease token."""
        return self._token is not None

    @property
    def holder_id(self) -> str:
        """This replica's non-secret holder identity (never the lease token)."""
        return self._holder_id

    @property
    def ttl_seconds(self) -> int:
        """Lease lifetime granted on acquire and renewal, in seconds."""
        return self._ttl_seconds
