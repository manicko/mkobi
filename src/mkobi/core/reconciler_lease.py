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
import logging
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime

import redis.asyncio as aioredis
from redis.exceptions import RedisError

from mkobi.models.enums import (
    LeaseAcquisitionResult,
    ReconcilerLeaseState,
    ReconcilerOperation,
)

logger = logging.getLogger(__name__)

# Key every replica contends for. A single well-known name is enough - there is
# only one reconciler in the application.
LEASE_KEY = "mkobi:reconciler:stale_processing:lease"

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

# Compare-and-renew and compare-and-delete run as one server-side script so no
# other command can interleave between the token read and the write. A holder
# whose lease lapsed and was re-acquired by another replica must not renew or
# delete that replica's lease.
_LEASE_SCRIPTS: dict[str, str] = {
    "renew": (
        "if redis.call('GET', KEYS[1]) == ARGV[1] then "
        "return redis.call('EXPIRE', KEYS[1], ARGV[2]) "
        "else return 0 end"
    ),
    "release": (
        "if redis.call('GET', KEYS[1]) == ARGV[1] then "
        "return redis.call('DEL', KEYS[1]) "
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
    ) -> None:
        self._client = client
        self._ttl_seconds = ttl_seconds
        self._token: str | None = None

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
                self._client.set(
                    LEASE_KEY, token, nx=True, ex=self._ttl_seconds
                ),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            self._token = None
            return LeaseAcquisitionResult.UNREACHABLE
        if acquired:
            self._token = token
            return LeaseAcquisitionResult.ACQUIRED
        self._token = None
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
            return ReconcilerLeaseState.HOLDER

        if self._token is None:
            return ReconcilerLeaseState.NOT_HOLDER

        # SET NX: wins when our lease had lapsed and nobody else took it yet.
        token = secrets.token_urlsafe(32)
        try:
            acquired = await asyncio.wait_for(
                self._client.set(
                    LEASE_KEY, token, nx=True, ex=self._ttl_seconds
                ),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            # Cannot reach Redis: fail open, keep sweeping with the old token.
            return ReconcilerLeaseState.UNPROTECTED
        if acquired:
            self._token = token
            return ReconcilerLeaseState.HOLDER

        # NX lost because the key exists. Probe whether it is still ours.
        try:
            current = await asyncio.wait_for(
                self._client.get(LEASE_KEY),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            return ReconcilerLeaseState.UNPROTECTED
        current_token = current.decode() if isinstance(current, bytes) else current
        if current_token == self._token:
            return ReconcilerLeaseState.UNPROTECTED
        self._token = None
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
                    1,
                    LEASE_KEY,
                    self._token,
                    str(self._ttl_seconds),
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
        try:
            result = await asyncio.wait_for(
                self._client.eval(
                    _LEASE_SCRIPTS["release"], 1, LEASE_KEY, token
                ),
                timeout=RELEASE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            return False
        return int(result) == 1

    @property
    def is_holder(self) -> bool:
        """Whether this replica currently holds the lease token."""
        return self._token is not None

    @property
    def ttl_seconds(self) -> int:
        """Lease lifetime granted on acquire and renewal, in seconds."""
        return self._ttl_seconds
