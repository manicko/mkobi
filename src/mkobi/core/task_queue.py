"""RQ-backed task submission for data processing.

Single submission path for background work: jobs are enqueued onto a Redis-backed
RQ queue that the deployed ``rq-worker`` container consumes. This module is the
only place the RQ enqueue is written, so service modules never import ``rq``.
"""

import asyncio
import functools
import logging
from collections.abc import Callable
from typing import Any

import redis
import rq
from redis.backoff import NoBackoff
from redis.retry import Retry

from mkobi.config import get_config
from mkobi.models.enums import ErrorCode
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


async def enqueue_job(
    func: Callable[..., Any],
    *args: Any,
    **kwargs: Any,
) -> str:
    """Submit a job to the RQ queue.

    Args:
        func: Function to execute in the worker.
        *args: Positional arguments.
        **kwargs: Keyword arguments.

    Returns:
        str: RQ job ID returned by the queue.

    Raises:
        AppException: If enqueue fails.
    """
    try:
        queue = get_rq_queue()
        job = await asyncio.to_thread(queue.enqueue, func, *args, **kwargs)
        return str(job.id)
    except Exception as e:
        # Keep the broker endpoint in the operator log only. The caller gets a
        # fixed message: the Redis connection error's text carries the host,
        # port and URL, which is infrastructure detail that must not surface in
        # an API response.
        logger.exception("Failed to enqueue job: %s", e)
        raise AppException(
            code=ErrorCode.FILE_PROCESSING_ERROR,
            detail="Failed to enqueue processing job",
        ) from e
