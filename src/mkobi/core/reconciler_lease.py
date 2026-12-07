"""Redis-backed lease for the stale-processing reconciler.

Production runs the application with several uvicorn workers, so every worker
executes ``lifespan`` and would otherwise start its own copy of the periodic
reconciler and its own boot-time orphan repair. This lease elects a single
holder so exactly one replica sweeps.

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

from mkobi.models.enums import LeaseAcquisitionResult, ReconcilerLeaseState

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


@dataclass
class ReconcilerStatus:
    """Mutable snapshot of the reconciler's observable state.

    ``lifespan`` creates one instance per process, hands it to the loop, and
    reads it from the health endpoint. ``last_success_at`` advances whenever a
    sweep completes - including a tick that marked zero rows - so a dead loop is
    distinguishable from an idle one.
    """

    lease_state: ReconcilerLeaseState = ReconcilerLeaseState.UNKNOWN
    last_success_at: datetime | None = None
    last_swept_count: int = 0
    last_failed_count: int = 0
    sweep_count: int = 0
    unprotected_ticks: int = 0
    _last_warning_at: datetime | None = field(default=None, repr=False)

    def record_success(self, swept_count: int, failed_count: int = 0) -> None:
        """Record a completed sweep tick.

        Args:
            swept_count: Work items the tick disposed of, possibly 0. This is
                the **sum** of two distinct kinds of item: processing rows the
                sweep moved to a terminal state (``FAILED``), plus stale temp
                files removed on the same tick. It is published verbatim as the
                client-visible ``last_swept_count`` on ``/health/detailed``, so
                the published integer does **not** mean "rows failed": a tick
                reporting ``137`` may have failed 0 rows and removed 137 files.
                Its meaning is unchanged by the addition below.
            failed_count: Stale temp files whose removal raised a real
                ``OSError`` (``CleanupResult.failed``), possibly 0. Carried in
                its own ``last_failed_count`` field, published beside
                ``last_swept_count``, and deliberately **never** summed into
                ``swept_count``.
        """
        self.last_success_at = datetime.now(UTC)
        self.last_swept_count = swept_count
        self.last_failed_count = failed_count
        self.sweep_count += 1
        if self.lease_state == ReconcilerLeaseState.UNPROTECTED:
            self.unprotected_ticks += 1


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
        # Last ownership position this replica actually resolved against Redis.
        # Advanced only by ``acquire``, ``renew_or_reelect`` and ``release``.
        # ``renew`` deliberately does not touch it: a failed renewal alone
        # cannot tell "still ours but Redis hiccuped" from "taken by another
        # replica", so it must not publish either answer.
        self._position = ReconcilerLeaseState.UNKNOWN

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
            self._position = ReconcilerLeaseState.UNPROTECTED
            return LeaseAcquisitionResult.UNREACHABLE
        if acquired:
            self._token = token
            self._position = ReconcilerLeaseState.HOLDER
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
                self._client.set(
                    LEASE_KEY, token, nx=True, ex=self._ttl_seconds
                ),
                timeout=ACQUIRE_TIMEOUT_SECONDS,
            )
        except (RedisError, OSError, TimeoutError):
            # Cannot reach Redis: fail open, keep sweeping with the old token.
            self._position = ReconcilerLeaseState.UNPROTECTED
            return ReconcilerLeaseState.UNPROTECTED
        if acquired:
            self._token = token
            self._position = ReconcilerLeaseState.HOLDER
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
        # Ownership ends here whatever Redis answers; the position must not keep
        # claiming a token this instance no longer holds.
        self._position = ReconcilerLeaseState.NOT_HOLDER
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
    def ttl_seconds(self) -> int:
        """Lease lifetime granted on acquire and renewal, in seconds."""
        return self._ttl_seconds
