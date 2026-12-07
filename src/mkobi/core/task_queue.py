"""RQ-backed task submission for data processing.

Single submission path for background work: jobs are enqueued onto a Redis-backed
RQ queue that the deployed ``rq-worker`` container consumes. This module is the
only place the RQ enqueue is written, so service modules never import ``rq``.
"""

import asyncio
import functools
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import redis
import rq
from redis.backoff import NoBackoff
from redis.retry import Retry
from rq.exceptions import DuplicateJobError, NoSuchJobError
from rq.job import Job, JobStatus

from mkobi.config import get_config
from mkobi.models.enums import ErrorCode, IngestionDeliveryStatus
from mkobi.models.ingestion_batch import DeliveryObservation, batch_job_id
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# A code invariant, not a setting: the synchronous submission transport never
# retries a failed attempt, matching the ``_NO_RETRY`` policy in
# ``mkobi.core.redis_client``. ``retries=0`` means exactly one try (retries
# counts retries *after* the first attempt), and ``NoBackoff`` adds no delay.
# This is the synchronous ``redis.retry.Retry``; ``redis_client._NO_RETRY`` is
# the asyncio variant and cannot be used on this synchronous client (its
# ``call_with_retry`` is a coroutine function and would never be awaited).
_NO_RETRY = Retry(NoBackoff(), 0)

# Name of the RQ queue the producer enqueues into and the worker must subscribe
# to. This is the single shared definition: ``rq_worker_wrapper`` imports it so
# the producer and the consumer cannot diverge onto different queues.
DEFAULT_QUEUE_NAME = "default"
BATCH_WORKER_FUNCTION = "mkobi.workers.ingestion_batch_worker.process_ingestion_batch"
LEGACY_WORKER_FUNCTION = "mkobi.workers.data_worker.process_csv_background_sync"

#: The sanitized sentence a submission failure is reported with. It is fixed
#: because the broker error's own text carries the host, port and URL of the
#: endpoint, which must never reach a caller. Exported so the acceptance path
#: reuses the one sentence when it refuses delivery before submitting.
ENQUEUE_FAILURE_DETAIL = "Failed to enqueue processing job"

#: What an inspection of a legacy delivery can conclude.
#:
#: ``absent`` is conclusive: RQ saves the job hash and pushes the queue entry in
#: one ``MULTI/EXEC``, so a job that cannot be fetched was never published.
#: ``unavailable`` is the opposite -- the broker could not answer -- and must
#: never be read as absence.
LegacyDeliveryState = Literal["present", "absent", "unavailable"]

#: The normalized progress of a verified legacy delivery, in the vocabulary the
#: managed delivery observation already uses. ``absent`` means the broker has no
#: such job; ``unavailable`` means the delivery could not be verified at all
#: (broker error, unknown RQ status, or an identity mismatch) and must never be
#: read as either absence or completion.
LegacyDeliveryProgress = Literal["pending", "running", "terminal", "absent", "unavailable"]


def legacy_job_id(task_id: str) -> str:
    """Return the deterministic RQ id of a legacy upload's processing job.

    A legacy upload stores no job id (no persisted identity and no database
    column), so the identity is derived from the processing-log id alone. Two
    observations of the same task therefore name the same job, which is what
    makes a later "the broker never got this" verdict defensible: with a random
    RQ id nothing could correlate a committed row with a job.

    Args:
        task_id: The processing-log id, in the text form the worker receives.

    Returns:
        str: The job id correlated with that task. It is pure, stores nothing
            and needs no schema change.
    """
    return f"legacy-upload-{task_id}"


#: The failure path's own worst case, counted in bounded statement sessions.
#:
#: After the managed deadline the worker must roll the publication transaction
#: back and commit a terminal failure for the generation it still owns. Two
#: separate database waits can each take up to ``db_statement_timeout_seconds``:
#: stopping the heartbeat (``stop_heartbeat``) and the failure-commit session
#: itself (``install_timeouts`` bounds it transaction-wide). Delivering the job
#: with less grace than their sum means RQ's hard kill can land inside the
#: failure path, which is exactly the state the grace exists to prevent.
MANAGED_DELIVERY_FAILURE_PATH_SESSIONS = 2

#: One finite grace between the managed execution deadline and RQ's hard kill.
#:
#: The worker stops a managed execution at ``managed_batch.job_timeout_seconds``
#: (``asyncio.timeout`` and the monotonic cancel deadline both derive from it)
#: so it can roll the publication transaction back and then commit a terminal
#: failure for the generation it still owns. RQ's ``job_timeout`` used to be
#: that same field, so on the full B07 import the broker killed the work horse at
#: the exact instant the worker self-cancelled; the failure commit never ran and
#: the batch read ``preparing`` with no terminal error.
#:
#: Delivery therefore asks for ``job_timeout_seconds + this`` so RQ always fires
#: strictly later than the worker. RQ still enforces a hard ceiling: its worker
#: monitors the horse at ``job.timeout + 60`` and force-kills it, so the effective
#: non-cooperative bound is ``job_timeout_seconds + 60 + 60``. This widens that
#: bound by design (the B07 plan's 1860 s hard kill becomes 1920 s); it never
#: removes it. The grace must also exceed the worst case of the failure path
#: itself -- ``stop_heartbeat`` (bounded by the DB statement timeout) plus one
#: bounded failure-commit session -- so raise it if
#: ``db_statement_timeout_seconds`` is ever configured far above the default.
#: :func:`delivery_grace_covers` is the executable form of that relation.
MANAGED_DELIVERY_GRACE_SECONDS = 60


def delivery_grace_covers(db_statement_timeout_seconds: int) -> bool:
    """Whether the delivery grace still covers the failure path's bounded waits.

    The grace is a module constant, not a setting, so the relation its comment
    promises - "grace must exceed the failure path's worst case" - had no owner to
    enforce it. This predicate is that owner. It is deliberately pure and imports
    nothing from :mod:`mkobi.config`: ``mkobi.config`` must not import this module
    (a ``Settings`` validator calling here would be a cycle, because this module
    reads settings through :func:`get_config`).

    It is not a startup rejection. It answers one question - does the configured
    ``db_statement_timeout_seconds`` still fit inside the grace? - for its test
    and for the deployment preflight.

    Args:
        db_statement_timeout_seconds: The configured managed-batch statement
            timeout, which bounds each of the failure path's two session waits.

    Returns:
        bool: True when the grace covers both bounded waits. The shipped defaults
            (60 s grace, 30 s statement timeout) are exactly at the boundary, so
            raising the statement timeout requires raising the grace.
    """
    return (
        MANAGED_DELIVERY_GRACE_SECONDS
        >= MANAGED_DELIVERY_FAILURE_PATH_SESSIONS * db_statement_timeout_seconds
    )


def managed_delivery_timeout(managed_deadline_seconds: int) -> int:
    """RQ ``job_timeout`` for a managed batch: the managed deadline plus the grace."""
    return managed_deadline_seconds + MANAGED_DELIVERY_GRACE_SECONDS


def effective_deadline(
    persisted_deadline: datetime,
    now_db: datetime,
    now_monotonic: float,
    admitted_seconds: int,
) -> float:
    """The one monotonic instant at which a managed execution must stop.

    The admitted execution duration is a budget; the batch lifetime is an
    absolute timestamp on the PostgreSQL clock. This is the single place the two
    are related. The remaining persisted lifetime is computed only from database
    values (``persisted_deadline - now_db``), never from a Python wall clock,
    and is then placed on the caller's monotonic clock. The result is the
    earlier of the admitted budget and that remaining lifetime, never before
    ``now_monotonic`` -- so managed work can never run past ``persisted_deadline``.

    Delivery converts the result back to a duration for RQ's ``job_timeout``
    (``effective_deadline(...) - now_monotonic``); the worker uses the returned
    instant directly for both its cancellation check and its preparation scope.
    Sharing this function keeps the broker timeout and the worker deadline on
    exactly the same clamp.
    """
    remaining = (persisted_deadline - now_db).total_seconds()
    return now_monotonic + max(0.0, min(float(admitted_seconds), remaining))


def _inspect_batch_delivery(batch_id: UUID, generation: int, job_id: str) -> DeliveryObservation:
    """Inspect only a verified job identity; unavailable is never missing."""
    queue = get_rq_queue()
    try:
        job = Job.fetch(job_id, connection=queue.connection)
    except NoSuchJobError:
        return DeliveryObservation(batch_id=batch_id, generation=generation, job_id=job_id, status=IngestionDeliveryStatus.MISSING)
    if (job.func_name != BATCH_WORKER_FUNCTION or job.args != (str(batch_id), generation)
            or job.kwargs or job.origin != DEFAULT_QUEUE_NAME):
        raise AppException(code=ErrorCode.INVALID_TRANSITION, detail="Managed batch delivery identity mismatch")
    status = job.get_status(refresh=True)
    # RQ 3 added ``RATE_LIMITED`` and ``READY_TO_ENQUEUE``. Both mean the job
    # exists and is not running yet, exactly like ``QUEUED``/``DEFERRED``, so
    # they normalize to the waiting state. Any other status (a future RQ
    # addition, or a known-but-unmapped one) stays unverifiable rather than
    # being read as terminal.
    if status in (
        JobStatus.QUEUED,
        JobStatus.DEFERRED,
        JobStatus.SCHEDULED,
        JobStatus.RATE_LIMITED,
        JobStatus.READY_TO_ENQUEUE,
    ):
        normalized = IngestionDeliveryStatus.PENDING
    elif status == JobStatus.STARTED:
        normalized = IngestionDeliveryStatus.RUNNING
    elif status in (JobStatus.FINISHED, JobStatus.FAILED, JobStatus.STOPPED, JobStatus.CANCELED):
        normalized = IngestionDeliveryStatus.TERMINAL
    else:
        raise AppException(code=ErrorCode.FILE_PROCESSING_ERROR, detail="Managed batch delivery state is unverifiable")
    return DeliveryObservation(batch_id=batch_id, generation=generation, job_id=job_id, status=normalized)


def _ensure_batch_delivery(batch_id: UUID, generation: int, job_id: str, timeout_seconds: int) -> DeliveryObservation:
    """RQ atomically saves/enqueues one persisted unique identity.

    ``timeout_seconds`` is the worker's *managed* deadline; the broker timeout is
    :func:`managed_delivery_timeout` of it, so RQ fires strictly after the worker
    has rolled back and committed its terminal failure. Applying the grace here,
    at the one seam every initial delivery and redelivery passes through, keeps
    the service, the reconciler and the worker from drifting apart.
    """
    current = _inspect_batch_delivery(batch_id, generation, job_id)
    if current.status != IngestionDeliveryStatus.MISSING:
        return current
    try:
        get_rq_queue().enqueue(BATCH_WORKER_FUNCTION, str(batch_id), generation,
                              job_id=job_id, unique=True,
                              job_timeout=managed_delivery_timeout(timeout_seconds))
    except DuplicateJobError:
        pass
    return _inspect_batch_delivery(batch_id, generation, job_id)


async def inspect_batch_delivery(batch_id: UUID, generation: int, job_id: str) -> DeliveryObservation:
    """Return a verified observation without blocking the event loop."""
    if job_id != batch_job_id(batch_id, generation):
        raise AppException(code=ErrorCode.VALIDATION_ERROR, detail="Invalid managed batch delivery identity")
    try:
        return await asyncio.to_thread(_inspect_batch_delivery, batch_id, generation, job_id)
    except AppException:
        raise
    except Exception as exc:
        logger.exception("Managed batch delivery inspection failed")
        raise AppException(code=ErrorCode.FILE_PROCESSING_ERROR, detail="Unable to inspect managed batch delivery") from exc


async def ensure_batch_delivery(batch_id: UUID, generation: int, job_id: str, timeout_seconds: int) -> DeliveryObservation:
    """Deliver a committed intent; callers retain ownership on broker failure."""
    if timeout_seconds <= 0 or job_id != batch_job_id(batch_id, generation):
        raise AppException(code=ErrorCode.VALIDATION_ERROR, detail="Invalid managed batch delivery options")
    try:
        return await asyncio.to_thread(_ensure_batch_delivery, batch_id, generation, job_id, timeout_seconds)
    except AppException:
        raise
    except Exception as exc:
        logger.exception("Managed batch delivery failed")
        raise AppException(code=ErrorCode.FILE_PROCESSING_ERROR, detail="Unable to deliver managed batch") from exc


@functools.cache
def get_rq_queue() -> rq.Queue:
    """Return the cached RQ queue built from RedisSettings.

    The connection is created once per process so a request does not open a new
    Redis connection on every submission. Host, port, db and password all come
    from ``mkobi.config.RedisSettings`` so the producer and the consumer cannot
    silently diverge onto different Redis databases.

    The submission client also carries the project's pinned transport policy:
    the same ``socket_timeout`` and ``socket_connect_timeout`` from
    ``RedisSettings`` and a zero-retry pin matching the ``_NO_RETRY`` policy in
    ``mkobi.core.redis_client`` (the synchronous counterpart, since this client
    is synchronous). Without them the client would inherit the redis-py library
    defaults (a 5 s read timeout over an eleven-attempt retry), so an
    unreachable Redis would stall a submission for roughly a minute instead of
    failing within the declared bound.

    Returns:
        rq.Queue: The queue the worker consumes from.
    """
    config = get_config()
    redis_settings = config.redis
    connection = redis.Redis(
        host=redis_settings.host,
        port=redis_settings.port,
        db=redis_settings.db,
        password=redis_settings.password,
        socket_timeout=redis_settings.socket_timeout_seconds,
        socket_connect_timeout=redis_settings.socket_connect_timeout_seconds,
        retry=_NO_RETRY,
    )
    return rq.Queue(DEFAULT_QUEUE_NAME, connection=connection)


def _legacy_identity_matches(job: Job, task_id: str, dashboard_id: str) -> bool:
    """Whether a fetched job is the legacy delivery of exactly this upload.

    A legacy job carries the five kwargs its submitter passes, so this compares
    the correlation keys and never requires empty kwargs. It stores nothing and
    reads nothing beyond the fetched job.
    """
    return bool(
        job.func_name == LEGACY_WORKER_FUNCTION
        and job.origin == DEFAULT_QUEUE_NAME
        and job.kwargs.get("task_id") == task_id
        and job.kwargs.get("dashboard_id_str") == dashboard_id
    )


def _normalize_legacy_job_status(status: JobStatus) -> LegacyDeliveryProgress:
    """Map one RQ job status onto the normalized delivery vocabulary.

    Mirrors :func:`_inspect_batch_delivery`: RQ 3's ``RATE_LIMITED`` and
    ``READY_TO_ENQUEUE`` join ``QUEUED``/``DEFERRED``/``SCHEDULED`` as "exists but
    has not started", ``STARTED`` is running, and the unsuccessful and finished
    endings are terminal. A status this module does not recognise -- a future RQ
    addition included -- stays ``unavailable`` rather than being guessed into a
    terminal state that would settle live work.

    Args:
        status: The job status read with ``refresh=True``.

    Returns:
        LegacyDeliveryProgress: ``pending``, ``running``, ``terminal`` or
            ``unavailable``.
    """
    if status in (
        JobStatus.QUEUED,
        JobStatus.DEFERRED,
        JobStatus.SCHEDULED,
        JobStatus.RATE_LIMITED,
        JobStatus.READY_TO_ENQUEUE,
    ):
        return "pending"
    if status == JobStatus.STARTED:
        return "running"
    if status in (
        JobStatus.FINISHED,
        JobStatus.FAILED,
        JobStatus.STOPPED,
        JobStatus.CANCELED,
    ):
        return "terminal"
    logger.warning("Legacy delivery carries an unverifiable job status: %s", status)
    return "unavailable"


def _classify_legacy_delivery(
    job_id: str, task_id: str, dashboard_id: str
) -> LegacyDeliveryProgress:
    """Fetch one legacy job and classify it, raising on an identity mismatch.

    ``NoSuchJobError`` reports ``absent``, which is conclusive because RQ saves
    the job hash and pushes the queue entry in one ``MULTI/EXEC`` transaction. A
    successful fetch is classified only when the job carries this upload's
    identity; a fetched job with another identity is an identity mismatch rather
    than a delivery of this task. Every other failure -- an unreachable broker
    included -- reports ``unavailable``, which a caller must never read as
    absence: it is the state in which the job may well exist.
    """
    try:
        queue = get_rq_queue()
        job = Job.fetch(job_id, connection=queue.connection)
    except NoSuchJobError:
        return "absent"
    except Exception:
        logger.warning("Legacy delivery inspection failed: job_id=%s", job_id, exc_info=True)
        return "unavailable"
    try:
        matches = _legacy_identity_matches(job, task_id, dashboard_id)
        if not matches:
            raise AppException(code=ErrorCode.INVALID_TRANSITION, detail="Legacy delivery identity mismatch")
        status = job.get_status(refresh=True)
    except AppException:
        raise
    except Exception:
        logger.warning("Legacy delivery identity unreadable: job_id=%s", job_id, exc_info=True)
        return "unavailable"
    return _normalize_legacy_job_status(status)


def _inspect_legacy_delivery(job_id: str, task_id: str, dashboard_id: str) -> LegacyDeliveryState:
    """Classify one legacy delivery as present, absent or unavailable."""
    progress = _classify_legacy_delivery(job_id, task_id, dashboard_id)
    if progress == "absent":
        return "absent"
    if progress == "unavailable":
        return "unavailable"
    return "present"


def _legacy_delivery_status(job_id: str, task_id: str, dashboard_id: str) -> LegacyDeliveryProgress:
    """Classify one legacy delivery's progress, never raising for a mismatch.

    The reconciliation sweep must not stop on a single unreadable job: an id
    occupied by another payload is exactly as unverifiable as an unreachable
    broker, so both report ``unavailable`` and the caller leaves the row alone.
    :func:`inspect_legacy_delivery` keeps its raise for the acceptance path,
    where the caller must know its id is taken by something else.
    """
    try:
        return _classify_legacy_delivery(job_id, task_id, dashboard_id)
    except AppException:
        logger.warning("Legacy delivery identity mismatch: job_id=%s", job_id)
        return "unavailable"


async def inspect_legacy_delivery(
    job_id: str,
    *,
    task_id: str,
    dashboard_id: str,
) -> LegacyDeliveryState:
    """Observe a legacy delivery without blocking the event loop.

    Args:
        job_id: The derived id, from :func:`legacy_job_id`.
        task_id: The processing-log id the job must carry.
        dashboard_id: The dashboard id the job must carry.

    Returns:
        LegacyDeliveryState: ``present``, ``absent`` or ``unavailable``.

    Raises:
        AppException: ``INVALID_TRANSITION`` when a job with this id carries
            another identity. Any other inspection failure is reported as
            ``unavailable`` instead of raising.
    """
    return await asyncio.to_thread(_inspect_legacy_delivery, job_id, task_id, dashboard_id)


async def legacy_delivery_status(
    job_id: str,
    *,
    task_id: str,
    dashboard_id: str,
) -> LegacyDeliveryProgress:
    """Observe a legacy delivery's progress without blocking the event loop.

    This is the settlement sweep's seam. It answers whether the job is still
    waiting, already running, already finished unsuccessfully, conclusively
    absent, or simply unverifiable -- and an identity mismatch is folded into
    ``unavailable`` rather than raised, because one unreadable job must not stop
    a sweep that is trying to settle many.

    Args:
        job_id: The derived id, from :func:`legacy_job_id`.
        task_id: The processing-log id the job must carry.
        dashboard_id: The dashboard id the job must carry.

    Returns:
        LegacyDeliveryProgress: ``pending``, ``running``, ``terminal``,
            ``absent`` or ``unavailable``.
    """
    return await asyncio.to_thread(_legacy_delivery_status, job_id, task_id, dashboard_id)


async def enqueue_job(
    func: Callable[..., Any],
    *args: Any,
    job_id: str | None = None,
    **kwargs: Any,
) -> str:
    """Submit a job to the RQ queue.

    Args:
        func: Function to execute in the worker.
        *args: Positional arguments.
        job_id: Optional deterministic identity. ``None`` lets RQ mint a random
            one, which is what every caller that cannot derive an identity gets.
        **kwargs: Keyword arguments.

    Returns:
        str: RQ job ID returned by the queue.

    Raises:
        AppException: If enqueue fails.
    """
    try:
        queue = get_rq_queue()
        job = await asyncio.to_thread(queue.enqueue, func, *args, job_id=job_id, **kwargs)
        return str(job.id)
    except Exception as e:
        # Keep the broker endpoint in the operator log only. The caller gets a
        # fixed message: the Redis connection error's text carries the host,
        # port and URL, which is infrastructure detail that must not surface in
        # an API response.
        logger.exception("Failed to enqueue job: %s", e)
        raise AppException(
            code=ErrorCode.FILE_PROCESSING_ERROR,
            detail=ENQUEUE_FAILURE_DETAIL,
        ) from e
