"""Internal Prometheus-format exporter for the RQ queue.

The deployment ships no metrics stack, so this module is deliberately small and
dependency-free: a standard-library HTTP listener renders the Prometheus text
format from bounded Redis probes. It reuses the application's ``RedisSettings``
(through the shared async client factory) and the RQ key helpers, so the queue
name and store configuration never become a second, drifting definition.

Collection only. The listener is internal: the Compose service publishes no
port and nginx has no route to it, and no alert receiver is wired here. An
operator connects a scraper and an alert rule; see
``docs/10-deployment/deployment.md``.

Semantics that matter:

* ``mkobi_metrics_scrape_up`` is ``1`` after a successful Redis scrape and ``0``
  when Redis could not be reached. Queue series are emitted only on a successful
  scrape, so a healthy empty queue (``scrape_up 1`` plus depth ``0``) is never
  confused with an unavailable broker (no queue series, ``scrape_up 0``).
* ``mkobi_rq_queue_oldest_job_age_seconds`` is present only when the queue holds
  a job whose ``enqueued_at`` is readable. RQ enqueues with ``RPUSH`` (tail) and
  dequeues with ``LPOP`` (head), so the oldest waiting job is the list's head
  element (index ``0``). The value is absent - never zero - when the queue is
  empty or the head job's hash has no readable ``enqueued_at``.
* ``mkobi_build_info`` and the ``mkobi_container_*`` headroom gauges are the
  shared deployment-identity and cgroup helpers from
  ``core/operational_metrics.py``. Absent cgroup readings are omitted, never
  rendered as zero.
"""

import argparse
import asyncio
import logging
import os
import time
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Final

import redis.asyncio as aioredis
import rq
from redis.exceptions import RedisError
from rq.job import Job
from rq.worker_registration import WORKERS_BY_QUEUE_KEY

from mkobi.config import get_config
from mkobi.core.logging_config import setup_logging
from mkobi.core.operational_metrics import (
    ContainerResourceSnapshot,
    render_build_info_lines,
    render_container_resource_lines,
    sample_container_resources,
)
from mkobi.core.redis_client import get_async_redis_client
from mkobi.core.rq_registry import heartbeat_is_fresh, parse_rq_timestamp
from mkobi.core.task_queue import (
    DEFAULT_QUEUE_NAME,
    admission_depth,
    admission_permit_key,
    admission_refusal_key,
)

logger = logging.getLogger(__name__)

# Internal scrape listener. The Compose service declares this port with
# ``expose`` (container-network only) and never maps it to the host.
DEFAULT_LISTEN_HOST: Final = "0.0.0.0"
DEFAULT_LISTEN_PORT: Final = 9101

PROMETHEUS_CONTENT_TYPE: Final = "text/plain; version=0.0.4; charset=utf-8"
PLAIN_TEXT_CONTENT_TYPE: Final = "text/plain; charset=utf-8"

# Every Redis round-trip is bounded. The redis client already carries the
# declared settings socket timeouts; the outer ``asyncio.wait_for`` ceiling
# mirrors ``ReconcilerLease`` so a wedged socket cannot hold a scrape open. The
# scrape-wide budget bounds the sum of all probes.
PROBE_TIMEOUT_SECONDS: Final = 2.0
SCRAPE_TIMEOUT_SECONDS: Final = 5.0
HTTP_REQUEST_TIMEOUT_SECONDS: Final = 5.0
MAX_REQUEST_HEADER_LINES: Final = 64

# One queue today. Reading the shared constant keeps the exporter on the same
# queue the producer enqueues to and the worker consumes.
CONFIGURED_QUEUE_NAMES: Final[tuple[str, ...]] = (DEFAULT_QUEUE_NAME,)

# Bounds the per-scrape heartbeat fan-out. The shipped topology runs one worker,
# so a larger registry is an anomaly, not a reason to unbind the probe.
MAX_SUBSCRIBERS_CHECKED: Final = 50


@dataclass(frozen=True)
class QueueSnapshot:
    """One configured queue's observed state.

    ``admission_permits`` is read with ``ZCOUNT`` from the scrape's own reference
    instant, so a permit that has expired but not yet been pruned never inflates
    it. ``admission_limit`` is the derived depth for the queue's live config.
    ``admission_refusals`` is the monotone counter the admission gate increments.
    The ``depth`` field keeps its exact "jobs waiting" meaning: permits and the
    single running job are never folded into it.
    """

    name: str
    depth: int
    oldest_job_age_seconds: float | None
    live_subscribers: int
    admission_permits: int
    admission_limit: int
    admission_refusals: int


@dataclass(frozen=True)
class ScrapeSnapshot:
    """Result of one scrape; empty queues means the scrape itself failed."""

    queues: tuple[QueueSnapshot, ...]
    redis_available: bool


async def _bounded[T](awaitable: Awaitable[T]) -> T:
    """Await one Redis command inside the project's probe budget."""
    return await asyncio.wait_for(awaitable, timeout=PROBE_TIMEOUT_SECONDS)


async def _oldest_job_age_seconds(
    client: aioredis.Redis, queue: rq.Queue, now: datetime
) -> float | None:
    """Age of the oldest waiting job, or None when empty/unreadable.

    RQ enqueues an accepted job with ``RPUSH`` (tail) and the worker dequeues
    with ``LPOP`` (head), so the oldest waiting job id is the list's head
    element (index ``0``). Only that one job is fetched; the rest of the queue
    is never read. When that job hash is gone or carries no readable
    ``enqueued_at`` the answer is None and the series is omitted - a newer
    job's timestamp is never substituted and zero is never fabricated.
    """
    job_id = await _bounded(client.lindex(queue.key, 0))
    if job_id is None:
        return None
    raw_enqueued_at = await _bounded(client.hget(Job.key_for(job_id), "enqueued_at"))
    enqueued_at = parse_rq_timestamp(raw_enqueued_at)
    if enqueued_at is None:
        return None
    return float(max(0.0, (now - enqueued_at).total_seconds()))


async def _live_subscriber_count(
    client: aioredis.Redis, queue_name: str, now: datetime
) -> int:
    """Workers in ``rq:workers:<queue>`` whose heartbeat is still fresh."""
    worker_keys = await _bounded(client.smembers(WORKERS_BY_QUEUE_KEY % queue_name))
    live = 0
    for key in sorted(worker_keys)[:MAX_SUBSCRIBERS_CHECKED]:
        raw_heartbeat = await _bounded(client.hget(key, "last_heartbeat"))
        if heartbeat_is_fresh(raw_heartbeat, now=now):
            live += 1
    return live


def _admission_limit() -> int:
    """Return the derived admission depth for the exporter's live config."""
    config = get_config()
    return admission_depth(
        config.managed_batch.job_timeout_seconds,
        config.queue.waiting_budget_seconds,
    )


async def _probe_queue(
    client: aioredis.Redis,
    queue_name: str,
    now: datetime,
    admission_limit: int,
) -> QueueSnapshot:
    """Collect one queue's bounded snapshot."""
    queue = rq.Queue(queue_name, connection=client)
    depth = int(await _bounded(client.llen(queue.key)))
    now_ms = int(now.timestamp() * 1000)
    admission_permits = int(
        await _bounded(client.zcount(admission_permit_key(queue_name), now_ms, "+inf"))
    )
    raw_refusals = await _bounded(client.get(admission_refusal_key(queue_name)))
    admission_refusals = int(raw_refusals) if raw_refusals is not None else 0
    oldest_job_age = await _oldest_job_age_seconds(client, queue, now)
    live_subscribers = await _live_subscriber_count(client, queue_name, now)
    return QueueSnapshot(
        name=queue_name,
        depth=depth,
        oldest_job_age_seconds=oldest_job_age,
        live_subscribers=live_subscribers,
        admission_permits=admission_permits,
        admission_limit=admission_limit,
        admission_refusals=admission_refusals,
    )


async def collect_snapshot(
    client: aioredis.Redis,
    queue_names: tuple[str, ...] = CONFIGURED_QUEUE_NAMES,
    *,
    now: datetime | None = None,
) -> ScrapeSnapshot:
    """Probe every configured queue.

    Raises the underlying Redis/transport error on failure: the caller decides
    how an unavailable source is rendered, and the health signal stays explicit
    rather than being folded into a zero depth.

    Args:
        client: An asynchronous Redis client.
        queue_names: Queue names to probe; defaults to the configured set.
        now: Reference instant for ages; defaults to the current aware UTC time.

    Returns:
        ScrapeSnapshot: One entry per configured queue.
    """
    reference = now or datetime.now(UTC)
    admission_limit = _admission_limit()
    queues = tuple([
        await _probe_queue(client, name, reference, admission_limit)
        for name in queue_names
    ])
    return ScrapeSnapshot(queues=queues, redis_available=True)


def render_prometheus(
    snapshot: ScrapeSnapshot,
    *,
    scrape_duration_seconds: float,
    build_info_revision: str | None = None,
    container_resources: ContainerResourceSnapshot | None = None,
) -> str:
    """Render a scrape result in the Prometheus text exposition format."""
    lines: list[str] = [
        "# HELP mkobi_metrics_scrape_up Whether the last Redis scrape"
        " succeeded (1) or Redis was unavailable (0).",
        "# TYPE mkobi_metrics_scrape_up gauge",
        f"mkobi_metrics_scrape_up {1 if snapshot.redis_available else 0}",
        "# HELP mkobi_metrics_scrape_duration_seconds Wall-clock time the"
        " Redis scrape took.",
        "# TYPE mkobi_metrics_scrape_duration_seconds gauge",
        f"mkobi_metrics_scrape_duration_seconds {scrape_duration_seconds:.6f}",
    ]
    # Deployment identity and cgroup headroom are process facts independent of
    # the broker scrape, so they stay present even when Redis is unavailable.
    lines += render_build_info_lines(build_info_revision)
    lines += render_container_resource_lines(container_resources)

    # No queue series on a failed scrape: an absent series plus scrape_up 0 is
    # what makes "Redis unavailable" distinguishable from "healthy and empty".
    if not snapshot.redis_available:
        return "\n".join(lines) + "\n"

    lines += [
        "# HELP mkobi_rq_queue_depth Jobs currently waiting in the RQ queue.",
        "# TYPE mkobi_rq_queue_depth gauge",
    ]
    lines += [
        f'mkobi_rq_queue_depth{{queue="{queue.name}"}} {queue.depth}'
        for queue in snapshot.queues
    ]

    queues_with_age = [
        queue for queue in snapshot.queues if queue.oldest_job_age_seconds is not None
    ]
    if queues_with_age:
        lines += [
            "# HELP mkobi_rq_queue_oldest_job_age_seconds Age of the oldest"
            " waiting job; absent when the queue is empty or the job is gone.",
            "# TYPE mkobi_rq_queue_oldest_job_age_seconds gauge",
        ]
        lines += [
            f'mkobi_rq_queue_oldest_job_age_seconds{{queue="{queue.name}"}}'
            f" {queue.oldest_job_age_seconds:.3f}"
            for queue in queues_with_age
        ]

    lines += [
        "# HELP mkobi_rq_queue_live_subscribers Workers with a fresh heartbeat"
        " subscribed to the queue.",
        "# TYPE mkobi_rq_queue_live_subscribers gauge",
    ]
    lines += [
        f'mkobi_rq_queue_live_subscribers{{queue="{queue.name}"}}'
        f" {queue.live_subscribers}"
        for queue in snapshot.queues
    ]

    lines += [
        "# HELP mkobi_rq_queue_admission_permits Live admission permits"
        " (minted tokens that have not expired); excluded from queue depth.",
        "# TYPE mkobi_rq_queue_admission_permits gauge",
    ]
    lines += [
        f'mkobi_rq_queue_admission_permits{{queue="{queue.name}"}}'
        f" {queue.admission_permits}"
        for queue in snapshot.queues
    ]

    lines += [
        "# HELP mkobi_rq_queue_admission_limit Derived admission depth"
        " (waiting_job_timeout budget envelope) for the queue's live config.",
        "# TYPE mkobi_rq_queue_admission_limit gauge",
    ]
    lines += [
        f'mkobi_rq_queue_admission_limit{{queue="{queue.name}"}}'
        f" {queue.admission_limit}"
        for queue in snapshot.queues
    ]

    lines += [
        "# HELP mkobi_rq_queue_admission_refusals_total Cumulative intake"
        " refusals by the admission gate (monotone across restarts).",
        "# TYPE mkobi_rq_queue_admission_refusals_total counter",
    ]
    lines += [
        f'mkobi_rq_queue_admission_refusals_total{{queue="{queue.name}"}}'
        f" {queue.admission_refusals}"
        for queue in snapshot.queues
    ]
    return "\n".join(lines) + "\n"


async def collect_metrics_text() -> str:
    """Run one scrape and render it, degrading visibly on Redis failure."""
    started = time.monotonic()
    try:
        snapshot = await asyncio.wait_for(
            collect_snapshot(get_async_redis_client()),
            timeout=SCRAPE_TIMEOUT_SECONDS,
        )
    except (RedisError, OSError, TimeoutError) as exc:
        # Log the class only: connection errors can carry the endpoint.
        logger.warning("Queue metrics scrape failed: %s", type(exc).__name__)
        snapshot = ScrapeSnapshot(queues=(), redis_available=False)
    return render_prometheus(
        snapshot,
        scrape_duration_seconds=time.monotonic() - started,
        build_info_revision=get_config().app.revision,
        container_resources=sample_container_resources(),
    )


def _http_response(
    status_code: int,
    content_type: str,
    body: bytes,
    *,
    head_only: bool = False,
) -> bytes:
    """Build a minimal HTTP/1.1 response with an exact ``Content-Length``."""
    reason = HTTPStatus(status_code).phrase
    headers = (
        f"HTTP/1.1 {status_code} {reason}\r\n"
        f"Content-Type: {content_type}\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n"
        "\r\n"
    ).encode("latin-1")
    return headers + (b"" if head_only else body)


async def _discard_request_headers(reader: asyncio.StreamReader) -> None:
    """Consume the request headers so the response is not lost to a TCP reset.

    Only the request line is needed. Closing with unread bytes in the receive
    buffer can turn the close into a reset and discard the response, so the
    remaining header block is drained under the same bounded budget.
    """
    try:
        async with asyncio.timeout(HTTP_REQUEST_TIMEOUT_SECONDS):
            for _ in range(MAX_REQUEST_HEADER_LINES):
                line = await reader.readline()
                if line in (b"\r\n", b"\n", b""):
                    return
    except TimeoutError:
        return


async def _handle_client(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    """Serve one scrape or liveness request, then close the connection."""
    method = ""
    try:
        request_line = await asyncio.wait_for(
            reader.readline(), timeout=HTTP_REQUEST_TIMEOUT_SECONDS
        )
        parts = request_line.decode("latin-1", errors="replace").split()
        method = parts[0] if parts else ""
        path = parts[1].split("?", 1)[0] if len(parts) >= 2 else ""
        await _discard_request_headers(reader)

        if method not in ("GET", "HEAD"):
            response = _http_response(
                405,
                PLAIN_TEXT_CONTENT_TYPE,
                b"method not allowed\n",
                head_only=method == "HEAD",
            )
        elif path == "/healthz":
            response = _http_response(
                200, PLAIN_TEXT_CONTENT_TYPE, b"ok\n", head_only=method == "HEAD"
            )
        elif path == "/metrics":
            response = _http_response(
                200,
                PROMETHEUS_CONTENT_TYPE,
                (await collect_metrics_text()).encode("utf-8"),
                head_only=method == "HEAD",
            )
        else:
            response = _http_response(
                404, PLAIN_TEXT_CONTENT_TYPE, b"not found\n", head_only=method == "HEAD"
            )
        writer.write(response)
        await writer.drain()
    except (TimeoutError, ConnectionError):
        return
    except Exception:
        logger.exception("Queue metrics request failed")
        try:
            writer.write(
                _http_response(500, PLAIN_TEXT_CONTENT_TYPE, b"internal error\n")
            )
            await writer.drain()
        except (ConnectionError, OSError):
            pass
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionError, OSError):
            pass


async def serve(
    host: str = DEFAULT_LISTEN_HOST, port: int = DEFAULT_LISTEN_PORT
) -> None:
    """Listen for internal scrape requests until cancelled."""
    server = await asyncio.start_server(_handle_client, host, port)
    addresses = ", ".join(str(sock.getsockname()) for sock in server.sockets or ())
    logger.info("Queue metrics exporter listening on %s", addresses)
    async with server:
        await server.serve_forever()


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Resolve the listener address from flags or environment."""
    parser = argparse.ArgumentParser(
        description="Internal Prometheus-format RQ queue exporter."
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("MKOBI_EXPORTER_HOST", DEFAULT_LISTEN_HOST),
        help="Listen address (internal scrape network only).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("MKOBI_EXPORTER_PORT", str(DEFAULT_LISTEN_PORT))),
        help="Listen port (not published by Compose).",
    )
    return parser.parse_args(argv)


def main() -> None:
    """Command entry point used by the Compose service."""
    args = _parse_args()
    config = get_config()
    setup_logging(
        log_level=config.log_level,
        log_file=config.log_file,
        json_logging=config.logging.json_logging,
        revision=config.app.revision,
        file_max_bytes=config.logging.file_max_bytes,
        file_backup_count=config.logging.file_backup_count,
    )
    try:
        asyncio.run(serve(args.host, args.port))
    except KeyboardInterrupt:
        logger.info("Queue metrics exporter stopped")


if __name__ == "__main__":
    main()
