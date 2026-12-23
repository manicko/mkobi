"""RQ worker startup wrapper with Redis connection retry logic.

Provides a connection wrapper that retries Redis connection on startup failures
with exponential backoff, allowing the RQ worker to gracefully handle temporary
Redis unavailability during container startup.
"""

import asyncio
import logging
import sys
from datetime import UTC, datetime
from urllib.parse import quote

import redis
import rq
from rq.worker_registration import get_keys

from mkobi.config import get_config
from mkobi.core.logging_config import setup_logging
from mkobi.core.operational_metrics import (
    StageObservationTransport,
    configure_process_metrics,
    start_process_metrics_thread,
    start_stage_transport,
    stop_stage_transport,
)
from mkobi.core.rq_registry import (
    WORKER_LIVENESS_MAX_AGE,
    parse_rq_timestamp,
)
from mkobi.core.task_queue import DEFAULT_QUEUE_NAME
from mkobi.models.enums import EnvironmentEnum
from mkobi.startup import WORKER_REQUIRED_MODULES, check_dependencies

logger = logging.getLogger(__name__)

# Maximum number of retry attempts for Redis connection
MAX_RETRIES = 3

# Base delay in seconds for exponential backoff
BASE_DELAY_SECONDS = 2

# The liveness ceiling is shared with the queue exporter; see
# ``mkobi.core.rq_registry`` for why it is ``worker_ttl + 60`` and why a bare
# ``{last_heartbeat}`` hash must not be read for ``state``/``queues``.


def _build_redis_url() -> str:
    """Build the Redis URL from configuration.

    Carries the password from the same ``RedisSettings`` the producer
    (``core.task_queue.get_rq_queue``) authenticates with, so the producer and
    the consumer cannot derive different credentials for the same store. A
    password is percent-encoded because URL-reserved characters would otherwise
    corrupt the userinfo section and make the derived URL unparseable.

    Returns:
        str: A ``redis://[:<password>@]<host>:<port>/<db>`` URL built from
        RedisSettings host/port/db and the optional password.
    """
    config = get_config()
    password = config.redis.password
    credentials = f":{quote(password, safe='')}@" if password else ""
    return (
        f"redis://{credentials}"
        f"{config.redis.host}:{config.redis.port}/{config.redis.db}"
    )


async def check_redis_connection(
    redis_url: str, max_retries: int = MAX_RETRIES
) -> bool:
    """Check Redis connectivity with exponential backoff retry.

    Attempts to connect to Redis and pings it. Retries on connection failures
    using exponential backoff (2^attempt seconds).

    Args:
        redis_url: Redis connection URL (e.g., redis://redis:6379/0).
        max_retries: Maximum number of connection attempts.

    Returns:
        bool: True if connection successful, False otherwise.

    Raises:
        ConnectionError: If all retry attempts fail.
    """
    for attempt in range(max_retries):
        try:
            client = redis.Redis.from_url(redis_url)
            client.ping()
            client.close()
            if attempt > 0:
                logger.info(
                    "Redis connection established after %d attempt(s)",
                    attempt + 1,
                )
            return True
        except (ConnectionError, redis.ConnectionError, OSError) as e:
            if attempt < max_retries - 1:
                delay = BASE_DELAY_SECONDS**attempt
                logger.warning(
                    "Redis connection attempt %d/%d failed: %s. Retrying in %ds...",
                    attempt + 1,
                    max_retries,
                    e,
                    delay,
                )
                await asyncio.sleep(delay)
            else:
                logger.error(
                    "Redis connection failed after %d attempts: %s",
                    max_retries,
                    e,
                )
                raise ConnectionError(
                    f"Failed to connect to Redis after {max_retries} attempts: {e}"
                ) from e
    return False


def check_worker_registered() -> bool:
    """Check that a live RQ worker is subscribed to the configured queue.

    Reads the per-queue worker registry (``rq:workers:<queue>``) rather than the
    global ``rq:workers`` set, and requires a fresh ``last_heartbeat`` on a
    candidate. The registry observes the worker rather than the broker: a Redis
    ping measures the broker from inside the worker container and is green even
    when the worker is dead, wedged, or sitting in a startup retry.

    The per-queue set is the part that identifies the **wrong-queue** case. A
    fresh worker subscribed only to a different queue is still a member of the
    global ``rq:workers`` set, so the global membership test alone reports a
    healthy worker that can never consume the producer's jobs. RQ maintains the
    per-queue set from ``Worker.queue_names()`` (``worker_registration.register``)
    and removes it on a clean shutdown.

    The worker hash can legitimately contain ``last_heartbeat`` and nothing else.
    RQ's ``Worker.heartbeat`` is a bare single-field ``hset(self.key,
    'last_heartbeat', ...)`` which recreates the key when it has expired. On
    RQ 3, ``maintain_heartbeats`` (the executing path) restores the full hash
    when it finds the key had expired, but the idle path
    (``dequeue_job_and_maintain_ttl`` -> ``heartbeat``) still has no recovery
    step, and ``register_birth`` is the only other writer of ``state`` /
    ``queues``. So an idle worker that outlives its hash can still present a
    bare ``{last_heartbeat}`` hash and ``state`` / ``queues`` must not be
    required.

    The heartbeat age is judged against ``worker_ttl + 60`` (see
    ``mkobi.core.rq_registry``): that is the TTL ``heartbeat`` itself sets on the
    key, so a heartbeat older than it proves the hash has already expired and no
    live worker can produce it.

    Returns:
        bool: True when at least one worker subscribed to the configured queue
            has a recent heartbeat.
    """
    connection = redis.Redis.from_url(_build_redis_url())
    try:
        queue = rq.Queue(DEFAULT_QUEUE_NAME, connection=connection)
        worker_keys = get_keys(queue=queue)
        if not worker_keys:
            logger.error("No RQ worker subscribed to queue %r", DEFAULT_QUEUE_NAME)
            return False

        now = datetime.now(UTC)
        for key in worker_keys:
            raw_heartbeat = connection.hget(key, "last_heartbeat")
            heartbeat = parse_rq_timestamp(raw_heartbeat)
            if heartbeat is None:
                logger.warning("Worker %r has no parsable last_heartbeat", key)
                continue
            if now - heartbeat <= WORKER_LIVENESS_MAX_AGE:
                return True
            logger.warning(
                "Worker %r heartbeat is stale by %ds",
                key,
                (now - heartbeat).total_seconds(),
            )

        logger.error("No live RQ worker subscribed to queue %r", DEFAULT_QUEUE_NAME)
        return False
    finally:
        connection.close()


def main() -> None:
    """Entry point for the worker container healthcheck.

    Exits 0 when a live RQ worker subscribed to the configured queue has a fresh
    heartbeat, 1 otherwise, so the container healthcheck observes the worker
    rather than the broker. The queue identity is the shared
    ``DEFAULT_QUEUE_NAME`` constant the producer and the worker both read.
    """
    if check_worker_registered():
        sys.exit(0)
    sys.exit(1)


def start_rq_worker(redis_url: str | None = None) -> None:
    """Start RQ worker with Redis connection retry logic.

    Creates an RQ worker that connects to Redis. Retries the connection on startup
    failures with exponential backoff. This allows the worker to handle temporary
    Redis unavailability during container startup.

    Args:
        redis_url: Redis connection URL. If None, uses the URL from config.

    Raises:
        SystemExit: If Redis connection fails after all retries.
    """
    # Install application logging before any validation or connection check so
    # the failure paths below log through the configured handler rather than the
    # bare lastResort handler. Mirrors the app's sole call site (app.py:44-48).
    # RQ's own setup_loghandlers short-circuits on the resulting root handler, so
    # no idempotence guard is needed.
    config = get_config()
    setup_logging(
        log_level=config.log_level,
        log_file=config.log_file,
        json_logging=config.logging.json_logging,
        revision=config.app.revision,
        file_max_bytes=config.logging.file_max_bytes,
        file_backup_count=config.logging.file_backup_count,
    )
    configure_process_metrics(config.app.revision)
    metrics_enabled = config.environment != EnvironmentEnum.TEST
    if metrics_enabled:
        # Internal process-metrics listener (container network only). It is the
        # same bounded stdlib listener the API process runs from its lifespan;
        # the test tier never binds a port.
        start_process_metrics_thread()

    if redis_url is None:
        redis_url = _build_redis_url()

    check_dependencies(WORKER_REQUIRED_MODULES)

    try:
        # Run async connection check with retry
        asyncio.run(check_redis_connection(redis_url))
    except ConnectionError as e:
        logger.error("Unable to start RQ worker: %s", e)
        sys.exit(1)

    # Import data worker module (ensures task registration)
    import mkobi.workers.data_worker  # noqa: F401

    # Consume the exact queue the producer enqueues into. Both sides read the
    # one shared constant, and the healthcheck verifies the per-queue registry
    # (``rq:workers:<queue>``), so a queue-name divergence is now detected by
    # the probe in addition to being prevented by the shared constant.
    queue = rq.Queue(DEFAULT_QUEUE_NAME, connection=redis.Redis.from_url(redis_url))
    worker = rq.Worker([queue])
    stage_transport: StageObservationTransport | None = None
    try:
        if metrics_enabled:
            # POSIX-only inherited pipe carrying fixed 9-byte stage records from
            # forked RQ work horses to this parent process; disabled unchanged
            # when the metrics listener is disabled or on Windows/no-fork.
            stage_transport = start_stage_transport()
        worker.work()
    finally:
        if metrics_enabled:
            stop_stage_transport(stage_transport)


if __name__ == "__main__":
    start_rq_worker()
