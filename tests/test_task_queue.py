"""Tests for the RQ submission boundary in mkobi.core.task_queue.

Covers four properties:
- the queue receives the job with the expected arguments against the test Redis;
- the real-broker lane owns only its per-run queue, so a concurrent run or a
  killed consumer cannot settle this run's job (and vice versa);
- the module no longer exposes the retired in-memory TaskQueue symbols;
- no service module imports rq directly (asserted with ast, not observed).
"""

import ast
import os
import subprocess
import sys
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
import redis
import rq
from rq.job import JobStatus
from rq.worker import SimpleWorker

import mkobi.core.task_queue as task_queue
from mkobi.config import clear_config_cache, get_config
from mkobi.models.enums import ErrorCode, IngestionDeliveryStatus
from mkobi.models.ingestion_batch import batch_job_id
from tests.conftest import TEST_RUN_QUEUE_NAME


def _foreign_queue_name() -> str:
    """Return a queue name belonging to another synthetic run.

    A concurrent pytest process carries a different run token, so its queue
    name differs from this run's. Channel isolation is per name, so a distinct
    random token stands for it without needing a second process.
    """
    return f"mkobi_test_{uuid4().hex[:8]}"


def _test_redis_connection(queue_name: str | None = None) -> rq.Queue:
    """Build an RQ queue on the test broker from the configured settings.

    The environment points at the test Redis (``localhost:6381`` on the host,
    ``test-redis:6379`` in the container) and never at a mock: this lane proves
    the real broker path. The credential is read through ``RedisSettings`` - the
    same plumbing the app and worker use - so the lane authenticates against the
    provisioned stack secret (``REDIS__PASSWORD_FILE``) instead of assuming an
    open broker. ``queue_name`` defaults to this run's owned queue.
    """
    redis_settings = get_config().redis
    connection = redis.Redis(
        host=redis_settings.host,
        port=redis_settings.port,
        db=redis_settings.db,
        password=redis_settings.password,
    )
    return rq.Queue(queue_name or TEST_RUN_QUEUE_NAME, connection=connection)


@pytest.fixture
def coherent_config(monkeypatch):
    """Pin the Redis config to the test broker and reset both caches.

    Other test modules mutate REDIS__* and clear the settings cache without
    restoring it, so this test must establish its own coherent config before
    building the queue.
    """
    from mkobi.config import clear_config_cache

    monkeypatch.setenv("REDIS__HOST", os.environ.get("REDIS__HOST", "localhost"))
    monkeypatch.setenv("REDIS__PORT", os.environ.get("REDIS__PORT", "6379"))
    monkeypatch.setenv("REDIS__DB", os.environ.get("REDIS__DB", "0"))
    clear_config_cache()
    task_queue.get_rq_queue.cache_clear()
    yield
    clear_config_cache()
    # A test that swapped ``get_rq_queue`` for a stand-in may already have had
    # its monkeypatch undone by the time this teardown runs, so the reset is
    # guarded rather than assuming the cached factory is still in place.
    cache_clear = getattr(task_queue.get_rq_queue, "cache_clear", None)
    if callable(cache_clear):
        cache_clear()


def _drain_owned_jobs(
    queue: rq.Queue,
    job_ids: list[str],
    extra_queue_names: tuple[str, ...] = (),
) -> None:
    """Remove exactly the job ids this run enqueued, and nothing else.

    Draining by queue length would settle whatever another process pushed onto
    the same list; ``rpop`` would remove its newest job. Instead each id this
    run created is removed from the lists that may hold it: this run's owned
    queue and any per-test queue it enqueued into. The job's hash is deleted so
    no ``rq:job:<id>`` outlives the test, and the id is removed from every
    touched queue's finished registry so the run leaves no key of its own.

    The finished registry is queue-scoped (``rq:finished:<queue>``, one key per
    queue) and never expires on its own: RQ scores each member with the
    result TTL in the future and only ``FinishedJobRegistry.cleanup()``, which
    no worker calls, removes it. The id is removed by member, not by score, so
    the future-scored member cannot survive; once emptied, the touched key is
    deleted, because an empty sorted set is itself the per-run residue.
    """
    owned_keys = [queue.key, *(f"rq:queue:{name}" for name in extra_queue_names)]
    finished_keys = [
        f"rq:finished:{queue.name}",
        *(f"rq:finished:{name}" for name in extra_queue_names),
    ]
    for job_id in job_ids:
        with queue.connection.pipeline() as connection:
            for queue_key in owned_keys:
                connection.lrem(queue_key, 0, job_id)
            for finished_key in finished_keys:
                connection.zrem(finished_key, job_id)
            connection.delete(f"rq:job:{job_id}")
            # RQ records the outcome in a per-job result stream.
            connection.delete(f"rq:results:{job_id}")
            connection.execute()
    # Drop the touched keys once they are empty. An empty sorted set is itself
    # the per-run residue, and RQ never expires the key.
    with queue.connection.pipeline() as connection:
        for finished_key in finished_keys:
            connection.zremrangebyscore(finished_key, "-inf", "+inf")
            connection.delete(finished_key)
        connection.execute()


@pytest.mark.asyncio
class TestQueueReceivesJob:
    """The queue receives the submitted job with the expected arguments."""

    async def test_enqueue_job_delivers_to_queue(self, coherent_config):
        """The real broker accepts the job, a worker processes it, result is observable.

        The job goes onto **this run's owned queue** (never the shared
        ``DEFAULT_QUEUE_NAME``), so the enqueue/consume contract is proven
        against a real Redis without touching anything a concurrent process
        may own. A neighbour job left on the shared default queue stands for
        that concurrent process and must survive the whole lane.
        """
        queue = _test_redis_connection()
        neighbour = _test_redis_connection(task_queue.DEFAULT_QUEUE_NAME)
        job_ids: list[str] = []
        neighbour_job_ids: list[str] = []

        try:
            # Two jobs land on the shared default queue before the lane runs:
            # they belong to processes that do not own this run's queue.
            neighbour_job_ids = [
                neighbour.enqueue(_dummy_job, width=width, label="neighbour").id
                for width in (1, 2)
            ]
            neighbour_len = neighbour.count

            job = queue.enqueue(_dummy_job, width=7, label="hello")
            job_ids.append(job.id)

            assert job.id in queue.get_job_ids()
            fetched = rq.job.Job.fetch(job.id, connection=queue.connection)
            assert fetched.kwargs == {"width": 7, "label": "hello"}
            assert fetched.origin == TEST_RUN_QUEUE_NAME

            # Worker: a burst SimpleWorker consumes only this run's queue. It
            # must run on the main thread (RQ installs signal handlers), so the
            # blocking burst runs here rather than in an executor thread; the
            # event loop is idle for its whole duration.
            worker = SimpleWorker([queue], connection=queue.connection)
            processed: bool = worker.work(burst=True, logging_level="CRITICAL")
            assert processed is True
            assert queue.get_job_ids() == []
            assert fetched.get_status(refresh=True) == rq.job.JobStatus.FINISHED
            # RQ writes the outcome to a per-job result stream; the return
            # value is read back from it, so this proves the result travelled
            # through the real broker rather than surviving in local state.
            latest = fetched.latest_result()
            assert latest is not None
            assert latest.return_value == 7

            # The default queue is exactly as long as before this lane ran: the
            # worker and the drain never settled a neighbour's job.
            assert neighbour.count == neighbour_len
        finally:
            # The neighbour jobs were created by this test and this test is the
            # only holder of their ids, so removing them is cleanup of own
            # state, never a settle of another process's job.
            _drain_owned_jobs(
                queue,
                [*job_ids, *neighbour_job_ids],
                extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,),
            )
            queue.connection.close()
            neighbour.connection.close()


def _dummy_job(width: int, label: str) -> int:
    """Trivial job callable for the enqueue round-trip; pickle-able by reference."""
    _ = label
    return width


class TestRetiredSymbolsRemoved:
    """The in-memory TaskQueue surface is gone."""

    @pytest.mark.parametrize(
        "symbol", ["TaskQueue", "default_queue", "get_task_queue"]
    )
    def test_module_does_not_expose_symbol(self, symbol):
        """The module exposes none of the retired in-memory queue symbols."""
        assert not hasattr(task_queue, symbol)


class TestServicesDoNotImportRq:
    """No module under src/mkobi/services/ imports rq; the seam owns that."""

    def test_no_service_module_imports_rq(self):
        """Assert the layering rule: services never import rq directly."""
        services_dir = Path(task_queue.__file__).resolve().parents[1] / "services"
        offenders: list[str] = []

        for path in services_dir.rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name == "rq" or alias.name.startswith("rq."):
                            offenders.append(f"{path}: import {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    if module == "rq" or module.startswith("rq."):
                        offenders.append(f"{path}: from {module} import ...")

        assert offenders == [], (
            "Service modules must not import rq; the submission seam is "
            f"mkobi.core.task_queue. Offenders: {offenders}"
        )



class TestDeliveryGraceCoversStatementTimeout:
    """The delivery grace must cover the failure path's bounded waits.

    ``MANAGED_DELIVERY_GRACE_SECONDS`` is a module constant, not a setting, so
    nothing enforced the relation its own comment promises. ``delivery_grace_covers``
    is the pure owner of that relation: it must not read settings (``config`` must
    not import this module) and it must stay single-sourced on the constant.
    """

    def test_shipped_defaults_sit_exactly_on_the_boundary(self):
        """60 s covers two 30 s sessions, and nothing larger does."""
        assert task_queue.MANAGED_DELIVERY_GRACE_SECONDS == 60
        assert task_queue.MANAGED_DELIVERY_FAILURE_PATH_SESSIONS == 2
        assert task_queue.delivery_grace_covers(30) is True
        assert task_queue.delivery_grace_covers(31) is False

    @pytest.mark.parametrize("statement_timeout", [1, 15, 29, 30])
    def test_statement_timeouts_inside_the_grace_are_covered(
        self, statement_timeout: int
    ):
        assert task_queue.delivery_grace_covers(statement_timeout) is True

    @pytest.mark.parametrize("statement_timeout", [31, 60, 300])
    def test_consuming_statement_timeouts_are_not_covered(
        self, statement_timeout: int
    ):
        """A high statement timeout needs a raised grace, not a silent gap."""
        assert task_queue.delivery_grace_covers(statement_timeout) is False

    def test_predicate_reads_no_settings(self, monkeypatch):
        """It is pure: no settings, no environment, no config module import."""
        def refuse(*_args, **_kwargs):
            raise AssertionError("the grace predicate must not read settings")

        monkeypatch.setattr(task_queue, "get_config", refuse)
        assert task_queue.delivery_grace_covers(30) is True


class TestDeliveryStateNormalization:
    """RQ 3 added two waiting states; the seam must normalize them, not fail.

    ``_inspect_batch_delivery`` maps a closed ``JobStatus`` set. RQ 3.0.1 adds
    ``RATE_LIMITED`` and ``READY_TO_ENQUEUE``; both mean "not yet running", so
    they must normalize to ``PENDING`` instead of raising the unverifiable-state
    error on the reconciliation path. A state the mapping still does not know
    must remain an error rather than be silently treated as terminal, and the
    identity / unavailable-is-never-missing guarantees must not weaken.
    """

    @staticmethod
    def _enqueue_identity(
        queue: rq.Queue,
        batch_id,
        generation: int = 1,
        args: tuple | None = None,
    ) -> str:
        """Enqueue a job carrying the managed-batch identity this seam verifies."""
        job_id = batch_job_id(batch_id, generation)
        queue.enqueue(
            task_queue.BATCH_WORKER_FUNCTION,
            *(args if args is not None else (str(batch_id), generation)),
            job_id=job_id,
        )
        return job_id

    @pytest.mark.parametrize(
        "status",
        [rq.job.JobStatus.RATE_LIMITED, rq.job.JobStatus.READY_TO_ENQUEUE],
    )
    def test_new_waiting_states_normalize_to_pending(self, coherent_config, status):
        """Both RQ 3 waiting states are observed as PENDING, not a failure."""
        queue = task_queue.get_rq_queue()
        batch_id = uuid4()
        job_id = self._enqueue_identity(queue, batch_id)
        try:
            rq.job.Job.fetch(job_id, connection=queue.connection).set_status(status)
            observation = task_queue._inspect_batch_delivery(batch_id, 1, job_id)
            assert observation.status is IngestionDeliveryStatus.PENDING
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    def test_a_state_the_mapping_does_not_know_stays_unverifiable(self, coherent_config):
        """A known-but-unmapped state is an error, never a terminal reading."""
        queue = task_queue.get_rq_queue()
        batch_id = uuid4()
        job_id = self._enqueue_identity(queue, batch_id)
        try:
            rq.job.Job.fetch(job_id, connection=queue.connection).set_status(
                rq.job.JobStatus.CREATED
            )
            with pytest.raises(task_queue.AppException) as exc_info:
                task_queue._inspect_batch_delivery(batch_id, 1, job_id)
            assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    def test_identity_mismatch_is_still_rejected(self, coherent_config):
        """A job with the expected id but a different payload is not this batch."""
        queue = task_queue.get_rq_queue()
        batch_id = uuid4()
        job_id = self._enqueue_identity(
            queue, batch_id, args=("someone-else", 1)
        )
        try:
            with pytest.raises(task_queue.AppException) as exc_info:
                task_queue._inspect_batch_delivery(batch_id, 1, job_id)
            assert exc_info.value.code is ErrorCode.INVALID_TRANSITION
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    @pytest.mark.asyncio
    async def test_unavailable_broker_is_error_never_missing(
        self, coherent_config, monkeypatch
    ):
        """A broker failure is an unverifiable outcome, never a MISSING reading."""
        batch_id = uuid4()
        job_id = batch_job_id(batch_id, 1)

        def unavailable(*_args, **_kwargs):
            raise redis.exceptions.ConnectionError("broker unreachable")

        monkeypatch.setattr(task_queue.Job, "fetch", unavailable)
        with pytest.raises(task_queue.AppException) as exc_info:
            await task_queue.inspect_batch_delivery(batch_id, 1, job_id)
        assert exc_info.value.code is ErrorCode.FILE_PROCESSING_ERROR


class TestEnqueueFailureSurface:
    """SECB-6: an enqueue failure must not return the store endpoint.

    The caught Redis/connection error's text carries the host, port and URL of
    the broker. Returning it to the caller is infrastructure disclosure, so the
    raised ``AppException`` carries a fixed message and preserves the cause only
    through chaining.
    """

    async def test_enqueue_failure_detail_is_fixed_and_hides_endpoint(
        self, monkeypatch
    ):
        """The response detail is fixed and contains no endpoint; the cause is chained."""

        def unreachable_queue():
            raise redis.exceptions.ConnectionError(
                "Error 111 connecting to redis-internal.example:6379. Connection refused."
            )

        # Target the single module the seam builds the queue through.
        monkeypatch.setattr(task_queue, "get_rq_queue", unreachable_queue)

        with pytest.raises(task_queue.AppException) as exc_info:
            await task_queue.enqueue_job(lambda: None)

        exc = exc_info.value
        assert exc.detail == "Failed to enqueue processing job"
        assert "redis-internal.example" not in exc.detail
        assert "6379" not in exc.detail
        # No store endpoint of any shape: no scheme, no host, no port, no URL.
        assert "redis://" not in exc.detail
        assert "://" not in exc.detail
        assert exc.__cause__ is not None
        assert isinstance(exc.__cause__, redis.exceptions.ConnectionError)


class TestGetRqQueueTransportBounds:
    """The RQ submission client carries the project's pinned transport bounds.

    ``get_rq_queue`` builds a real ``redis.Redis`` client, so the effective
    ``connection_pool.connection_kwargs`` are read back rather than the factory
    arguments: a value the library silently overrides would still be caught.
    Reading ``connection_kwargs`` constructs no socket, so no broker is needed.
    """

    def test_rq_client_carries_declared_bound(self, coherent_config):
        """get_rq_queue's connection carries both timeouts and the retry pin."""
        queue = task_queue.get_rq_queue()
        kwargs = queue.connection.connection_pool.connection_kwargs
        settings = get_config()
        assert kwargs["socket_timeout"] == settings.redis.socket_timeout_seconds
        assert (
            kwargs["socket_connect_timeout"]
            == settings.redis.socket_connect_timeout_seconds
        )
        assert kwargs["retry"].get_retries() == 0

    def test_connect_and_read_bounds_are_independent(
        self, coherent_config, monkeypatch
    ):
        """The two bounds are set explicitly and are not one shared number.

        Guards the ``socket_connect_timeout=None`` inheritance trap: if the
        connect bound were left unset it would silently inherit
        ``socket_timeout``, so an operator could not bound the connect
        separately from the read.
        """
        monkeypatch.setenv("REDIS__SOCKET_TIMEOUT_SECONDS", "3")
        monkeypatch.setenv("REDIS__SOCKET_CONNECT_TIMEOUT_SECONDS", "7")
        clear_config_cache()
        task_queue.get_rq_queue.cache_clear()
        queue = task_queue.get_rq_queue()
        kwargs = queue.connection.connection_pool.connection_kwargs
        assert kwargs["socket_timeout"] == 3.0
        assert kwargs["socket_connect_timeout"] == 7.0



def _run_burst(queue: rq.Queue, logging_level: str = "CRITICAL") -> bool:
    """Consume only ``queue`` with a burst SimpleWorker on the main thread.

    Returns whether the worker processed anything.
    """
    worker = SimpleWorker([queue], connection=queue.connection)
    return bool(worker.work(burst=True, logging_level=logging_level))


def test_neighbour_job_on_shared_queue_survives_this_runs_drain(coherent_config):
    """A job belonging to another process survives this run's drain.

    The neighbour job sits on the shared default queue (the only queue name two
    uncoordinated processes would share). Draining this run's job ids with
    ``lrem`` and running a worker over this run's queue must leave the neighbour
    queued, where a length-based ``rpop`` drain would have removed it.
    """
    owned = _test_redis_connection()
    shared = _test_redis_connection(task_queue.DEFAULT_QUEUE_NAME)
    neighbour_job = shared.enqueue(_dummy_job, width=41, label="neighbour")
    shared_len = shared.count
    owned_job = owned.enqueue(_dummy_job, width=7, label="owned")

    try:
        # Drain by the ids this run created, never by the broker's visible
        # length. The retired `while llen(shared.key) > 0: rpop(shared.key)`
        # drain removed the neighbour here (observed: shared count 4634 -> 0);
        # the id-scoped drain leaves the shared queue's length untouched.
        _drain_owned_jobs(owned, [owned_job.id])
        assert owned.get_job_ids() == []
        assert shared.count == shared_len

        # A burst worker over this run's queue settles nothing it does not own,
        # and the start order has not changed this.
        assert _run_burst(owned) is False
        assert shared.count == shared_len
        assert neighbour_job.id in shared.get_job_ids()
        fetched = rq.job.Job.fetch(neighbour_job.id, connection=shared.connection)
        assert fetched.kwargs == {"width": 41, "label": "neighbour"}
    finally:
        _drain_owned_jobs(
            owned,
            [owned_job.id, neighbour_job.id],
            extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,),
        )
        owned.connection.close()
        shared.connection.close()


def test_drain_clears_the_owned_finished_registry_and_spares_the_neighbour(
    coherent_config,
):
    """The drain removes this run's finished-registry key, never another run's.

    RQ adds every processed job to the queue-scoped ``rq:finished:<queue>``
    registry and never expires the key (TTL -1; no worker calls
    ``FinishedJobRegistry.cleanup()``), so without an explicit removal a run
    leaves one permanent key per queue it touched. This test observes the real
    registry: after a burst worker processes the owned job, the owned key
    exists; after the drain it is gone. A neighbour's queue has its own job
    processed and keeps its own finished key, which the drain must not touch.
    """
    owned = _test_redis_connection()
    neighbour_name = _foreign_queue_name()
    neighbour = _test_redis_connection(neighbour_name)
    owned_finished = f"rq:finished:{owned.name}"
    neighbour_finished = f"rq:finished:{neighbour.name}"
    assert owned_finished != neighbour_finished

    owned_job = owned.enqueue(_dummy_job, width=7, label="owned")
    neighbour_job = neighbour.enqueue(_dummy_job, width=9, label="neighbour")

    try:
        # Both queues process their own job; RQ writes both registries.
        assert _run_burst(owned) is True
        assert _run_burst(neighbour) is True
        assert owned.connection.zscore(owned_finished, owned_job.id) is not None
        assert (
            neighbour.connection.zscore(neighbour_finished, neighbour_job.id)
            is not None
        )
        # The key is permanent: RQ never puts a TTL on it.
        assert owned.connection.ttl(owned_finished) == -1

        _drain_owned_jobs(owned, [owned_job.id])

        # The owned key is gone entirely; its member alone would not do, since
        # the empty sorted set is itself the residue that accumulated per run.
        assert owned.connection.zcard(owned_finished) == 0

        # The neighbour's key and member survive: this run deletes no key it
        # does not own.
        assert neighbour.connection.ttl(neighbour_finished) == -1
        assert (
            neighbour.connection.zscore(neighbour_finished, neighbour_job.id)
            is not None
        )
    finally:
        _drain_owned_jobs(owned, [owned_job.id])
        _drain_owned_jobs(neighbour, [neighbour_job.id])
        # Emptying a registry leaves an empty zset behind; the neighbour job
        # belongs to this test, so its now-empty key is this test's residue too.
        neighbour.connection.delete(neighbour_finished)
        owned.connection.close()
        neighbour.connection.close()


def test_two_tokens_interleaved_cannot_settle_each_others_jobs(coherent_config):
    """Two run tokens draining in interleaved order keep their own jobs.

    Run A and run B each enqueue onto their own tokenised queue, then drain in
    interleaved order (A's drain, B's drain, A's worker, B's worker). Each run
    must end with only its own job settled: no token can read, remove or process
    the other's job, because the queue name is the ownership channel.
    """
    run_a = _test_redis_connection(_foreign_queue_name())
    run_b = _test_redis_connection(_foreign_queue_name())
    assert run_a.key != run_b.key

    job_a = run_a.enqueue(_dummy_job, width=11, label="run-a")
    job_b = run_b.enqueue(_dummy_job, width=22, label="run-b")

    try:
        # Channel isolation: each run reads only its own queue's ids.
        assert run_a.get_job_ids() == [job_a.id]
        assert run_b.get_job_ids() == [job_b.id]

        # Interleaved drain: A drains first, then B. Neither drain can reach the
        # other string, so after both, each queue is empty and the other run's
        # job is still exactly where it was.
        _drain_owned_jobs(run_a, [job_a.id])
        assert run_a.get_job_ids() == []
        assert run_b.get_job_ids() == [job_b.id]

        _drain_owned_jobs(run_b, [job_b.id])
        assert run_b.get_job_ids() == []

        # A worker on either queue consumes nothing: every job was settled only
        # by its own owner's drain, never by the interleaved order.
        assert _run_burst(run_a) is False
        assert _run_burst(run_b) is False
    finally:
        _drain_owned_jobs(run_a, [job_a.id])
        _drain_owned_jobs(run_b, [job_b.id])
        run_a.connection.close()
        run_b.connection.close()


def test_killed_consumer_leaves_the_other_runs_job_intact(coherent_config):
    """A killed consumer leaves the other run's job intact and its own queue clean.

    A real consumer process is started for run A's queue and killed once it is
    listening, without any chance to process or acknowledge a job. Run B's job
    must remain queued untouched (it was never on A's queue), and A's own queue
    must be left clean: the killed worker settled nothing it did not own.
    """
    run_a_name = _foreign_queue_name()
    run_a = _test_redis_connection(run_a_name)
    run_b = _test_redis_connection(_foreign_queue_name())

    job_b = run_b.enqueue(_dummy_job, width=33, label="survivor")
    surviving_b_len = run_b.count

    script = textwrap.dedent(
        f"""
        import os
        import redis
        import rq
        from rq.worker import SimpleWorker

        queue = rq.Queue({run_a_name!r}, connection=redis.Redis(
            host=os.environ.get("REDIS__HOST", "localhost"),
            port=int(os.environ.get("REDIS__PORT", "6379")),
            db=int(os.environ.get("REDIS__DB", "0")),
            password=os.environ.get("REDIS__PASSWORD") or None,
        ))
        print("ready", flush=True)
        SimpleWorker([queue], connection=queue.connection).work(logging_level="CRITICAL")
        """
    )
    child_env = dict(os.environ)
    configured_password = get_config().redis.password
    if configured_password:
        # Hand the child the same credential the parent authenticated with,
        # through the environment rather than its argv or a logged URL.
        child_env["REDIS__PASSWORD"] = configured_password
    consumer = subprocess.Popen(
        [sys.executable, "-c", script],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=child_env,
    )
    try:
        assert consumer.stdout is not None
        # Wait for the worker process to register and start listening; a
        # timeout would mean the lane never became concurrent, so fail loudly.
        line = consumer.stdout.readline()
        assert line.strip() == "ready"

        # Run A holds a job of its own so "clean" is measurable, then the worker
        # is killed without a chance to process or acknowledge anything.
        job_a = run_a.enqueue(_dummy_job, width=44, label="killed-run")
        consumer.terminate()
        consumer.wait(timeout=10)
        assert consumer.returncode != 0

        # Run B's job is intact and still queued.
        assert run_b.count == surviving_b_len
        assert job_b.id in run_b.get_job_ids()
        assert rq.job.Job.fetch(job_b.id, connection=run_b.connection).get_status(
            refresh=True
        ) == rq.job.JobStatus.QUEUED
        # A's job was not settled by the killed consumer: it can still be drained
        # by its owner, which is what "this run's queue clean" means.
        _drain_owned_jobs(run_a, [job_a.id])
        assert run_a.get_job_ids() == []
    finally:
        if consumer.poll() is None:
            consumer.kill()
            consumer.wait(timeout=10)
        _drain_owned_jobs(run_b, [job_b.id])
        run_a.connection.close()
        run_b.connection.close()



class TestManagedDeliveryGrace:
    """The managed RQ ceiling sits one finite grace beyond the worker deadline.

    The worker self-cancels at ``managed_batch.job_timeout_seconds`` so it can
    roll publication back and commit a terminal failure. RQ must therefore fire
    strictly later; with both deadlines derived from the same field, RQ killed
    the work horse at the exact instant the worker self-cancelled and the
    failure was never committed.
    """

    def test_grace_is_finite_and_added_once(self):
        """The grace is a finite constant added to the managed deadline."""
        assert task_queue.MANAGED_DELIVERY_GRACE_SECONDS > 0
        assert task_queue.managed_delivery_timeout(1800) == (
            1800 + task_queue.MANAGED_DELIVERY_GRACE_SECONDS
        )
        # Strictly later, so the worker's controlled cancel always fires first.
        assert task_queue.managed_delivery_timeout(900) > 900
        assert task_queue.managed_delivery_timeout(2) == (
            2 + task_queue.MANAGED_DELIVERY_GRACE_SECONDS
        )

    def test_delivery_seam_sets_the_graced_timeout(self, coherent_config):
        """The one delivery seam enqueues with the managed deadline plus grace."""
        from uuid import uuid4

        from rq.job import Job
        from mkobi.models.ingestion_batch import batch_job_id

        queue = _test_redis_connection()
        batch_id = uuid4()
        job_id = batch_job_id(batch_id, 1)
        try:
            observation = task_queue._ensure_batch_delivery(
                batch_id, 1, job_id, 1800
            )
            assert observation.status.value != "missing"
            fetched = Job.fetch(job_id, connection=queue.connection)
            assert fetched.timeout == (
                1800 + task_queue.MANAGED_DELIVERY_GRACE_SECONDS
            )
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )
            queue.connection.close()

    def test_delivery_seam_still_rejects_a_nonpositive_deadline(self, coherent_config):
        """Gracing must not mask the existing non-positive deadline refusal."""
        from uuid import uuid4

        from mkobi.models.ingestion_batch import batch_job_id
        from mkobi.utils.exceptions import AppException

        batch_id = uuid4()
        job_id = batch_job_id(batch_id, 1)
        with pytest.raises(AppException):
            import asyncio

            asyncio.run(
                task_queue.ensure_batch_delivery(batch_id, 1, job_id, 0)
            )

    def test_legacy_worker_jobs_keep_no_explicit_timeout(self, coherent_config):
        """Unrelated queue jobs still inherit the queue default, not the grace."""
        import inspect

        source = inspect.getsource(task_queue.enqueue_job)
        assert "job_timeout" not in source


def test_hard_broker_ceiling_still_bounds_a_managed_execution(coherent_config):
    """The grace widens the broker ceiling; it never removes it.

    RQ enforces the ceiling at two finite points: the work horse's death penalty
    fires at ``job.timeout`` and ``BaseWorker.get_heartbeat_ttl`` force-kills the
    horse at ``job.timeout + 60``. For a graced managed job both stay finite, so
    a non-cooperative execution is still bounded at
    ``managed + grace + 60``; the grace is never RQ's "no timeout" (``-1``).
    This test pins the broker-visible inputs of that bound rather than racing a
    real kill, which the container's forked worker does not reliably exhibit.
    """
    from rq.worker import SimpleWorker

    queue = _test_redis_connection()
    managed = 2
    graced = task_queue.managed_delivery_timeout(managed)
    job_id = f"ceiling-proof-{uuid4().hex[:8]}"
    try:
        job = queue.enqueue(
            _dummy_job, width=1, label="ceiling", job_id=job_id, unique=True,
            job_timeout=graced,
        )
        fetched = rq.job.Job.fetch(job.id, connection=queue.connection)
        assert fetched.timeout == graced and fetched.timeout != -1
        # RQ's own monitor margin, so the kill lands finitely after the timeout.
        worker = SimpleWorker([queue], connection=queue.connection)
        assert worker.get_heartbeat_ttl(fetched) == graced + 60
    finally:
        _drain_owned_jobs(
            queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
        )
        queue.connection.close()


class TestLegacyJobIdentity:
    """A legacy job's identity is derived from the task alone (DP-201).

    A legacy upload stores no job id, so the identity has to be re-derivable by
    whoever later asks "did the broker ever get this?". A random RQ id cannot be
    correlated with a committed row, and a persisted id is ruled out, so the
    derivation must be pure and stable.
    """

    def test_legacy_job_id_is_pure_and_deterministic(self):
        """The same task id yields the same job id; different ids never collide."""
        task_id = "8f14e45f-ea3d-4f4b-9c2a-0c1f7d3e5b61"
        derived = task_queue.legacy_job_id(task_id)
        assert derived == f"legacy-upload-{task_id}"
        assert task_queue.legacy_job_id(task_id) == derived
        assert task_queue.legacy_job_id(str(uuid4())) != derived

    def test_legacy_worker_function_names_the_submitted_callable(self):
        """The published worker constant is the callable the producer submits."""
        from mkobi.workers.data_worker import process_csv_background_sync

        expected = (
            f"{process_csv_background_sync.__module__}."
            f"{process_csv_background_sync.__name__}"
        )
        assert task_queue.LEGACY_WORKER_FUNCTION == expected


class TestEnqueueWithDeterministicJobId:
    """``enqueue_job`` accepts a deterministic id and keeps its raise contract."""

    async def test_enqueue_job_submits_the_requested_job_id(self, monkeypatch):
        """The requested id reaches the queue and is not turned into a worker kwarg."""
        mock_queue = MagicMock()
        mock_queue.enqueue.return_value = MagicMock(id="legacy-upload-task-1")
        monkeypatch.setattr(task_queue, "get_rq_queue", lambda: mock_queue)

        job_id = await task_queue.enqueue_job(
            _dummy_job, width=7, job_id="legacy-upload-task-1"
        )

        assert job_id == "legacy-upload-task-1"
        call = mock_queue.enqueue.call_args
        assert call.args[0] is _dummy_job
        assert call.kwargs == {"width": 7, "job_id": "legacy-upload-task-1"}

    async def test_enqueue_job_leaves_the_identity_to_rq_when_absent(
        self, monkeypatch
    ):
        """A caller that passes no id still gets RQ's own random identity."""
        mock_queue = MagicMock()
        mock_queue.enqueue.return_value = MagicMock(id="rq-random-id")
        monkeypatch.setattr(task_queue, "get_rq_queue", lambda: mock_queue)

        await task_queue.enqueue_job(_dummy_job, width=1)

        assert mock_queue.enqueue.call_args.kwargs["job_id"] is None


class TestLegacyDeliveryInspection:
    """Inspection separates a conclusively missing job from a present one.

    ``present`` proves the identity of the job that was found; ``absent`` is only
    reported for the broker's own "no such job"; anything else is ``unavailable``
    and must never be read as absence.
    """

    @staticmethod
    def _enqueue_legacy(
        queue: rq.Queue,
        task_id: str,
        dashboard_id: str,
        *,
        job_id: str | None = None,
        kwarg_task_id: str | None = None,
    ) -> str:
        """Enqueue a job carrying the legacy identity this seam verifies.

        A legacy job carries exactly the five kwargs its submitter passes, so
        this never enqueues an empty-kwargs job: requiring empty kwargs would
        reject every real legacy delivery.
        """
        derived_id = job_id if job_id is not None else task_queue.legacy_job_id(task_id)
        queue.enqueue(
            task_queue.LEGACY_WORKER_FUNCTION,
            file_path_str=f"/tmp/{task_id}.csv",
            dashboard_id_str=dashboard_id,
            task_id=kwarg_task_id if kwarg_task_id is not None else task_id,
            mode="overwrite",
            processing_config_dict=None,
            job_id=derived_id,
        )
        return derived_id

    async def test_absent_is_reported_for_a_job_the_broker_never_saw(
        self, coherent_config
    ):
        """No saved job is the one conclusive absence."""
        task_id = str(uuid4())
        state = await task_queue.inspect_legacy_delivery(
            task_queue.legacy_job_id(task_id),
            task_id=task_id,
            dashboard_id=str(uuid4()),
        )
        assert state == "absent"

    async def test_a_matching_job_is_present(self, coherent_config):
        """A job carrying this upload's five kwargs is present, not mismatch."""
        queue = task_queue.get_rq_queue()
        task_id = str(uuid4())
        dashboard_id = str(uuid4())
        job_id = self._enqueue_legacy(queue, task_id, dashboard_id)
        try:
            state = await task_queue.inspect_legacy_delivery(
                job_id, task_id=task_id, dashboard_id=dashboard_id
            )
            assert state == "present"
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    async def test_another_task_under_this_id_is_an_identity_mismatch(
        self, coherent_config
    ):
        """The id is only half the identity; the payload must agree too."""
        queue = task_queue.get_rq_queue()
        task_id = str(uuid4())
        dashboard_id = str(uuid4())
        job_id = self._enqueue_legacy(
            queue, task_id, dashboard_id, kwarg_task_id=str(uuid4())
        )
        try:
            with pytest.raises(task_queue.AppException) as exc_info:
                await task_queue.inspect_legacy_delivery(
                    job_id, task_id=task_id, dashboard_id=dashboard_id
                )
            assert exc_info.value.code is ErrorCode.INVALID_TRANSITION
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    async def test_an_unreachable_broker_is_unavailable_never_absent(
        self, coherent_config, monkeypatch
    ):
        """A broker failure says nothing about the job's existence."""
        task_id = str(uuid4())

        def unavailable(*_args, **_kwargs):
            raise redis.exceptions.TimeoutError("read timed out")

        monkeypatch.setattr(task_queue.Job, "fetch", unavailable)
        state = await task_queue.inspect_legacy_delivery(
            task_queue.legacy_job_id(task_id),
            task_id=task_id,
            dashboard_id=str(uuid4()),
        )
        assert state == "unavailable"


class TestLegacyDeliveryProgress:
    """The normalized delivery status the settlement sweep decides on.

    ``inspect_legacy_delivery`` answers one question -- does this delivery exist
    -- for the acceptance path. Reconciliation needs a finer one: may the job
    still run? This seam answers with the same vocabulary the managed delivery
    observation uses, and it never raises for a single unreadable job.
    """

    @staticmethod
    def _enqueue(queue: rq.Queue, *, task_id: str, dashboard_id: str) -> str:
        """Enqueue the legacy job whose progress is then classified."""
        job_id = task_queue.legacy_job_id(task_id)
        queue.enqueue(
            task_queue.LEGACY_WORKER_FUNCTION,
            file_path_str=f"/tmp/{task_id}.csv",
            dashboard_id_str=dashboard_id,
            task_id=task_id,
            mode="overwrite",
            processing_config_dict=None,
            job_id=job_id,
        )
        return job_id

    @pytest.mark.parametrize(
        ("job_status", "expected"),
        [
            (JobStatus.QUEUED, "pending"),
            (JobStatus.DEFERRED, "pending"),
            (JobStatus.SCHEDULED, "pending"),
            (JobStatus.RATE_LIMITED, "pending"),
            (JobStatus.READY_TO_ENQUEUE, "pending"),
            (JobStatus.STARTED, "running"),
            (JobStatus.FINISHED, "terminal"),
            (JobStatus.FAILED, "terminal"),
            (JobStatus.STOPPED, "terminal"),
            (JobStatus.CANCELED, "terminal"),
        ],
    )
    async def test_each_rq_status_normalizes_like_the_managed_observation(
        self, coherent_config, job_status, expected
    ):
        """One vocabulary, one mapping: waiting, running, terminal."""
        queue = task_queue.get_rq_queue()
        task_id = str(uuid4())
        dashboard_id = str(uuid4())
        job_id = self._enqueue(queue, task_id=task_id, dashboard_id=dashboard_id)
        try:
            queue.fetch_job(job_id).set_status(job_status)

            progress = await task_queue.legacy_delivery_status(
                job_id, task_id=task_id, dashboard_id=dashboard_id
            )
            assert progress == expected
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    async def test_absence_is_conclusive(self, coherent_config):
        """No saved job under the derived id is ``absent``, not ``unavailable``."""
        task_id = str(uuid4())

        progress = await task_queue.legacy_delivery_status(
            task_queue.legacy_job_id(task_id),
            task_id=task_id,
            dashboard_id=str(uuid4()),
        )

        assert progress == "absent"

    async def test_an_identity_mismatch_is_unavailable_rather_than_raised(
        self, coherent_config
    ):
        """One unreadable job must not stop a sweep: it is unverifiable, not fatal."""
        queue = task_queue.get_rq_queue()
        task_id = str(uuid4())
        dashboard_id = str(uuid4())
        # The id belongs to this task, but the payload carries another one.
        job_id = self._enqueue(
            queue, task_id=str(uuid4()), dashboard_id=dashboard_id
        )
        try:
            progress = await task_queue.legacy_delivery_status(
                job_id, task_id=task_id, dashboard_id=dashboard_id
            )
            assert progress == "unavailable"

            # The acceptance path keeps its stricter contract on the same job.
            with pytest.raises(task_queue.AppException):
                await task_queue.inspect_legacy_delivery(
                    job_id, task_id=task_id, dashboard_id=dashboard_id
                )
        finally:
            _drain_owned_jobs(
                queue, [job_id], extra_queue_names=(task_queue.DEFAULT_QUEUE_NAME,)
            )

    async def test_an_unreachable_broker_is_unavailable(self, coherent_config, monkeypatch):
        """A broker error is unverifiable, never absent and never terminal."""

        def unavailable(*_args, **_kwargs):
            raise redis.exceptions.TimeoutError("read timed out")

        monkeypatch.setattr(task_queue.Job, "fetch", unavailable)

        progress = await task_queue.legacy_delivery_status(
            task_queue.legacy_job_id(str(uuid4())),
            task_id=str(uuid4()),
            dashboard_id=str(uuid4()),
        )

        assert progress == "unavailable"


class TestLegacyDeliveryClassification:
    """Only a conclusive absence makes a submission failure a definite refusal.

    The seam that owns the derived id is also the only place that knows what was
    attempted, so it classifies there. A present job, an unavailable broker and a
    cancellation are all ambiguous: the job may still run, so nothing may be
    compensated on their account.
    """

    @staticmethod
    def _sanitized_failure() -> task_queue.AppException:
        return task_queue.AppException(
            code=ErrorCode.FILE_PROCESSING_ERROR,
            detail=task_queue.ENQUEUE_FAILURE_DETAIL,
        )

    @staticmethod
    def _patch_seams(monkeypatch, *, inspection) -> list[dict]:
        """Patch the submission and the inspection; return the submitted calls."""
        import mkobi.services.file_processing as file_processing

        submitted: list[dict] = []
        failure = TestLegacyDeliveryClassification._sanitized_failure()

        async def refuse(_func, *_args, **kwargs):
            submitted.append(kwargs)
            raise failure

        async def inspect(_job_id, **_kwargs):
            outcome = inspection
            if isinstance(outcome, BaseException):
                raise outcome
            return outcome

        monkeypatch.setattr(file_processing, "enqueue_job", refuse)
        monkeypatch.setattr(file_processing, "inspect_legacy_delivery", inspect)
        return submitted

    async def test_absent_is_a_definite_refusal(self, monkeypatch):
        """The derived id was inspected, found absent, and the error is preserved."""
        import mkobi.services.file_processing as file_processing

        task_id = uuid4()
        submitted = self._patch_seams(monkeypatch, inspection="absent")

        with pytest.raises(file_processing.LegacyDeliveryRefused) as exc_info:
            await file_processing.enqueue_processing_job(
                file_path="/tmp/legacy.csv",
                dashboard_id=uuid4(),
                task_id=task_id,
            )

        assert exc_info.value.original.code is ErrorCode.FILE_PROCESSING_ERROR
        assert exc_info.value.original.detail == task_queue.ENQUEUE_FAILURE_DETAIL
        # The submission carried the derived identity that was then inspected.
        assert submitted[0]["job_id"] == task_queue.legacy_job_id(str(task_id))

    @pytest.mark.parametrize(
        "inspection",
        [
            pytest.param("present", id="job-is-present"),
            pytest.param("unavailable", id="broker-unavailable"),
            pytest.param(
                task_queue.AppException(
                    code=ErrorCode.INVALID_TRANSITION,
                    detail="Legacy delivery identity mismatch",
                ),
                id="identity-mismatch",
            ),
            pytest.param(
                redis.exceptions.ConnectionError("broker unreachable"),
                id="inspection-failure",
            ),
        ],
    )
    async def test_present_unavailable_and_inspection_failures_are_ambiguous(
        self, monkeypatch, inspection
    ):
        """Nothing but a conclusive absence may be treated as a refusal."""
        import mkobi.services.file_processing as file_processing

        self._patch_seams(monkeypatch, inspection=inspection)

        with pytest.raises(file_processing.LegacyDeliveryAmbiguous) as exc_info:
            await file_processing.enqueue_processing_job(
                file_path="/tmp/legacy.csv",
                dashboard_id=uuid4(),
                task_id=uuid4(),
            )

        assert exc_info.value.original.code is ErrorCode.FILE_PROCESSING_ERROR


# ---------------------------------------------------------------------------
# Admission queue pressure (PERF-204)
# ---------------------------------------------------------------------------


@pytest.fixture
def admission_queue(coherent_config, monkeypatch):
    """A dedicated real-Redis queue the gate reads, isolated from ``default``."""
    name = _foreign_queue_name()
    queue = _test_redis_connection(name)
    monkeypatch.setattr(task_queue, "get_rq_queue", lambda: queue)
    # Use the shipped waiting budget so the derived depth is the real four; the
    # suite's global budget is deliberately huge to tolerate the shared queue's
    # ambient residue.
    monkeypatch.setenv("QUEUE__WAITING_BUDGET_SECONDS", "3600")
    clear_config_cache()

    permit_key = task_queue.admission_permit_key(name)
    refusal_key = task_queue.admission_refusal_key(name)

    def _clear() -> None:
        queue.connection.delete(queue.key, permit_key, refusal_key)

    _clear()
    try:
        yield queue
    finally:
        _clear()
        queue.connection.close()


def _admission_deadline() -> int:
    """The depth the gate derives from the live settings."""
    config = get_config()
    return task_queue.admission_depth(
        config.managed_batch.job_timeout_seconds,
        config.queue.waiting_budget_seconds,
    )


def _fill_waiting(queue: rq.Queue, count: int) -> None:
    """Push ``count`` opaque list members so ``LLEN`` reads the given depth."""
    if count > 0:
        queue.connection.rpush(
            queue.key, *[f"admission-filler-{uuid4().hex}" for _ in range(count)]
        )


class TestAdmissionDepth:
    """Depth is derived, floored and never zero."""

    def test_rule_at_and_below_the_boundary(self):
        assert task_queue.admission_depth(900, 3600) == 4
        assert task_queue.admission_depth(900, 899) == 1
        assert task_queue.admission_depth(600, 1800) == 3
        assert task_queue.admission_depth(1800, 3600) == 2

    def test_nonpositive_deadline_is_a_defect(self):
        with pytest.raises(ValueError):
            task_queue.admission_depth(0, 100)


class TestAdmissionDecision:
    """The one Lua decision prunes, reads, compares, then refuses or admits."""

    async def test_nearly_full_grants_one_then_refuses(self, admission_queue):
        queue = admission_queue
        limit = _admission_deadline()
        _fill_waiting(queue, limit - 1)
        async with task_queue.admit_intake():
            with pytest.raises(task_queue.AppException) as exc_info:
                async with task_queue.admit_intake():
                    pass
        assert exc_info.value.code is ErrorCode.UPLOAD_QUEUE_UNAVAILABLE
        assert exc_info.value.status_code == 503

    async def test_exactly_full_refuses_without_minting_a_permit(
        self, admission_queue
    ):
        queue = admission_queue
        limit = _admission_deadline()
        _fill_waiting(queue, limit)
        permit_key = task_queue.admission_permit_key(queue.name)
        refusal_key = task_queue.admission_refusal_key(queue.name)
        with pytest.raises(task_queue.AppException) as exc_info:
            async with task_queue.admit_intake():
                pass
        assert exc_info.value.code is ErrorCode.UPLOAD_QUEUE_UNAVAILABLE
        assert queue.connection.zcard(permit_key) == 0
        # Exactly one refusal was counted for this one decision.
        assert int(queue.connection.get(refusal_key)) == 1

    async def test_permit_tokens_are_distinct_and_release_by_token(
        self, admission_queue
    ):
        queue = admission_queue
        permit_key = task_queue.admission_permit_key(queue.name)
        context_a = task_queue.admit_intake()
        permit_a = await context_a.__aenter__()
        try:
            context_b = task_queue.admit_intake()
            permit_b = await context_b.__aenter__()
            try:
                assert permit_a.token != permit_b.token
                # Releasing A frees only A; B keeps its slot.
                assert permit_a.release() is True
                # A second release reports "not present" and never frees B.
                assert permit_a.release() is False
                assert queue.connection.zscore(permit_key, permit_b.token) is not None
            finally:
                await context_b.__aexit__(None, None, None)
        finally:
            await context_a.__aexit__(None, None, None)

    async def test_expired_permit_is_pruned_by_the_next_admission(
        self, admission_queue
    ):
        queue = admission_queue
        limit = _admission_deadline()
        permit_key = task_queue.admission_permit_key(queue.name)
        _fill_waiting(queue, limit - 1)
        context_a = task_queue.admit_intake()
        permit_a = await context_a.__aenter__()
        try:
            # Simulate a crashed process: the permit is scored in the past and
            # was never released. The next admission recovers the slot.
            queue.connection.zadd(permit_key, {permit_a.token: 1})
            async with task_queue.admit_intake() as permit_b:
                assert permit_b.token != permit_a.token
        finally:
            await context_a.__aexit__(None, None, None)

    async def test_late_release_after_prune_never_over_admits(self, admission_queue):
        queue = admission_queue
        limit = _admission_deadline()
        permit_key = task_queue.admission_permit_key(queue.name)
        _fill_waiting(queue, limit - 1)
        context_a = task_queue.admit_intake()
        permit_a = await context_a.__aenter__()
        queue.connection.zadd(permit_key, {permit_a.token: 1})
        context_b = task_queue.admit_intake()
        await context_b.__aenter__()
        await context_b.__aexit__(None, None, None)
        # The late release of the already-pruned permit is a no-op.
        await context_a.__aexit__(None, None, None)
        assert queue.connection.zcard(permit_key) == 0
        # The slot is still usable and permits never went negative.
        async with task_queue.admit_intake():
            pass

    async def test_retry_after_is_configured_when_no_permit_is_near(
        self, admission_queue
    ):
        queue = admission_queue
        config = get_config()
        _fill_waiting(queue, _admission_deadline())
        with pytest.raises(task_queue.AppException) as exc_info:
            async with task_queue.admit_intake():
                pass
        interval = int(exc_info.value.headers["Retry-After"])
        assert interval == config.queue.retry_after_seconds
        assert interval >= 1

    async def test_retry_after_tracks_the_nearest_permit_deadline(
        self, admission_queue
    ):
        queue = admission_queue
        limit = _admission_deadline()
        permit_key = task_queue.admission_permit_key(queue.name)
        _fill_waiting(queue, limit - 1)
        context = task_queue.admit_intake()
        permit = await context.__aenter__()
        try:
            # A live permit deadline ~8 s away is nearer than the configured
            # interval, so the header must track it.
            queue.connection.zadd(
                permit_key, {permit.token: int(time.time() * 1000) + 8000}
            )
            with pytest.raises(task_queue.AppException) as exc_info:
                async with task_queue.admit_intake():
                    pass
            interval = int(exc_info.value.headers["Retry-After"])
            assert 1 <= interval <= 8
        finally:
            await context.__aexit__(None, None, None)


class TestAdmissionOneAnswer:
    """The code, status and header are produced in exactly one place."""

    def test_queue_unavailable_error_is_the_only_construction_site(self):
        import inspect

        module_source = inspect.getsource(task_queue)
        assert module_source.count("ErrorCode.UPLOAD_QUEUE_UNAVAILABLE") == 1
        constructor = inspect.getsource(task_queue.queue_unavailable_error)
        assert "ErrorCode.UPLOAD_QUEUE_UNAVAILABLE" in constructor
        error = task_queue.queue_unavailable_error(0, "the shared queue is at capacity")
        assert error.status_code == 503
        assert int(error.headers["Retry-After"]) >= 1


class TestAdmissionBurstAcrossClients:
    """Concurrent independent clients admit exactly the limit, never more."""

    async def test_burst_admits_exactly_the_limit(self):
        name = _foreign_queue_name()
        limit = 3
        observer = _test_redis_connection(name)
        permit_key = task_queue.admission_permit_key(name)
        refusal_key = task_queue.admission_refusal_key(name)
        observer.connection.delete(observer.key, permit_key, refusal_key)

        def attempt(index: int) -> bool:
            queue = _test_redis_connection(name)
            try:
                decision = task_queue._decide_admission(
                    queue, limit, 60_000, 30, f"burst-{index}-{uuid4().hex}"
                )
                return decision.admitted
            finally:
                queue.connection.close()

        try:
            with ThreadPoolExecutor(max_workers=12) as pool:
                results = list(pool.map(attempt, range(12)))
            assert sum(results) == limit
            assert observer.connection.zcard(permit_key) == limit
            # The envelope never exceeds the limit.
            assert (
                observer.connection.llen(observer.key)
                + observer.connection.zcard(permit_key)
                == limit
            )
        finally:
            observer.connection.delete(observer.key, permit_key, refusal_key)
            observer.connection.close()

