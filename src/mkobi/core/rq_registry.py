"""Shared RQ worker-registry liveness semantics.

Two observers answer "is a live worker subscribed?": the ``rq-worker``
container healthcheck (``mkobi.rq_worker_wrapper``) and the internal queue
exporter (``mkobi.queue_exporter``). Both must judge a worker heartbeat the same
way, so the TTL derivation and the timestamp parser live here rather than being
duplicated in either caller.
"""

from datetime import UTC, datetime, timedelta
from typing import Any, Final

from rq.defaults import DEFAULT_WORKER_TTL

# A registered worker is considered dead once its last heartbeat is older than
# the worker hash's own TTL. RQ's ``Worker.heartbeat`` performs
# ``expire(self.key, worker_ttl + 60)`` (``timeout = timeout or
# self.worker_ttl + 60``), so a live hash can never carry a heartbeat older than
# ``worker_ttl + 60``: past that age the hash has already expired and no live
# worker can produce it. Judging the heartbeat against ``worker_ttl + 60`` rather
# than the bare ``worker_ttl`` also closes a false-negative margin - an idle
# worker's heartbeat is refreshed only once per dequeue iteration, whose timeout
# is ``worker_ttl - 15``, so a legitimately idle worker can present a heartbeat
# nearly ``worker_ttl`` seconds old.
#
# RQ 3 adds a second TTL path while a job executes:
# ``BaseWorker.maintain_heartbeats`` calls ``heartbeat(job_monitoring_interval +
# 60)`` (90 s with the default 30 s interval) and refreshes ``last_heartbeat``
# every ``job_monitoring_interval``. That hash TTL is shorter than
# ``worker_ttl + 60`` during a job, but it is refreshed far more often, so a live
# executing worker always presents a heartbeat well inside this bound. RQ 3 also
# writes a separate ``rq:execution:*`` namespace for in-flight executions, and
# on 3.0.1 ``maintain_heartbeats`` restores the worker hash
# (``hset(self.key, mapping=self.serialize())``) when a heartbeat finds it had
# expired. The 480 s bound therefore remains the correct liveness ceiling for
# both the idle and the executing path; only this explanation is
# version-specific.
WORKER_LIVENESS_TTL_SECONDS: Final = DEFAULT_WORKER_TTL + 60
WORKER_LIVENESS_MAX_AGE: Final = timedelta(seconds=WORKER_LIVENESS_TTL_SECONDS)


def parse_rq_timestamp(value: Any) -> datetime | None:
    """Parse an RQ Redis timestamp into an aware UTC datetime.

    RQ writes ``last_heartbeat`` and ``enqueued_at`` with ``utcformat``
    (ISO-8601 with a ``Z`` suffix). Returns ``None`` when the value is missing
    or malformed rather than raising, so a corrupt registry entry cannot break
    an observer.
    """
    if value is None:
        return None
    if isinstance(value, bytes):
        value = value.decode()
    text = str(value)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def heartbeat_is_fresh(value: Any, *, now: datetime | None = None) -> bool:
    """Whether a ``last_heartbeat`` value is inside the liveness ceiling.

    Args:
        value: The raw Redis value read from the worker hash.
        now: Reference instant; defaults to the current aware UTC time.

    Returns:
        bool: True only when the value parses and its age is at most
            :data:`WORKER_LIVENESS_MAX_AGE`.
    """
    heartbeat = parse_rq_timestamp(value)
    if heartbeat is None:
        return False
    reference = now or datetime.now(UTC)
    return reference - heartbeat <= WORKER_LIVENESS_MAX_AGE
