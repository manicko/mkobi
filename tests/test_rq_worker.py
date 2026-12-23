"""Tests for RQ worker startup retry wrapper."""

import inspect
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import redis
import rq
from rq.job import Job, JobStatus
from rq.worker_registration import get_keys

from mkobi.core.task_queue import DEFAULT_QUEUE_NAME
from mkobi.rq_worker_wrapper import (
    BASE_DELAY_SECONDS,
    MAX_RETRIES,
    _build_redis_url,
    check_redis_connection,
    check_worker_registered,
    start_rq_worker,
)

logger = logging.getLogger(__name__)

_METRICS_URL = "http://127.0.0.1:9102/metrics"
_STAGE_HISTOGRAM_PREFIX = "mkobi_batch_stage_duration_seconds_"


def _record_worker_child_pid(pid_path: str) -> int:
    """Persist this work-horse process id for the integration evidence."""
    pid = os.getpid()
    Path(pid_path).write_text(str(pid), encoding="ascii")
    return pid


def _observe_stage(stage: str, duration_ms: object) -> None:
    from mkobi.core.operational_metrics import observe_stage_duration

    observe_stage_duration(stage=stage, duration_ms=duration_ms)


def _emit_first_stage_observations(pid_path: str) -> str:
    _record_worker_child_pid(pid_path)
    _observe_stage("preparation_completed", 125.0)
    _observe_stage("member_prepared", 15.5)
    return "first"


def _emit_second_stage_observations(pid_path: str) -> str:
    _record_worker_child_pid(pid_path)
    _observe_stage("preparation_completed", 225.5)
    _observe_stage("member_uploaded", 7.25)
    return "second"


def _emit_stage_then_fail(pid_path: str) -> None:
    _record_worker_child_pid(pid_path)
    _observe_stage("confirmed", 42.25)
    raise RuntimeError(f"task-546 intentional job failure pid={os.getpid()}")


def _emit_with_telemetry_failures(pid_path: str) -> str:
    _record_worker_child_pid(pid_path)
    from mkobi.core import operational_metrics

    original_writer = operational_metrics._STAGE_CHILD_WRITER_FD
    operational_metrics._STAGE_CHILD_WRITER_FD = -1
    try:
        operational_metrics.observe_stage_duration(
            stage="publication_committed", duration_ms=88.0
        )
    finally:
        operational_metrics._STAGE_CHILD_WRITER_FD = original_writer
    operational_metrics.observe_stage_duration(stage="unknown_stage", duration_ms=5.0)
    operational_metrics.observe_stage_duration(
        stage="finalizing_started", duration_ms=-1.0
    )
    operational_metrics.observe_stage_duration(
        stage="finalizing_started", duration_ms=float("nan")
    )
    operational_metrics.observe_stage_duration(
        stage="finalizing_started", duration_ms=True
    )
    operational_metrics.observe_stage_duration(
        stage="finalizing_started", duration_ms=33.5
    )
    return "isolated"


def _emit_negative_control_stage(pid_path: str) -> str:
    _record_worker_child_pid(pid_path)
    _observe_stage("settled", 456.0)
    return "negative"


def _direct_test_redis_connection() -> redis.Redis:
    """Build a direct connection to the configured test broker (never mocks)."""
    from mkobi.config import get_config

    settings = get_config().redis
    return redis.Redis(
        host=settings.host,
        port=settings.port,
        db=settings.db,
        password=settings.password,
        socket_connect_timeout=2,
        socket_timeout=2,
    )


def _default_queue(connection: redis.Redis) -> rq.Queue:
    return rq.Queue(DEFAULT_QUEUE_NAME, connection=connection)


def _metrics_scrape(timeout: float = 2.0) -> tuple[int, str]:
    with urllib.request.urlopen(_METRICS_URL, timeout=timeout) as response:
        return int(response.status), response.read().decode("utf-8")


def _stage_lines(text: str) -> list[str]:
    return sorted(
        line for line in text.splitlines() if line.startswith(_STAGE_HISTOGRAM_PREFIX)
    )


def _stage_line(text: str, suffix: str, stage: str, labels: str = "") -> str:
    prefix = f'{_STAGE_HISTOGRAM_PREFIX}{suffix}{{stage="{stage}"{labels}}} '
    matches = [line for line in text.splitlines() if line.startswith(prefix)]
    assert len(matches) == 1, f"expected one {prefix!r} line in scrape:\n{text}"
    return matches[0]


def _log_tail(path: Path, max_lines: int = 80) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return "<no worker log>"
    return "\n".join(lines[-max_lines:])


def _spawn_worker_subprocess(
    environment: dict[str, str],
    log_path: Path,
    *,
    disable_transport: bool = False,
) -> subprocess.Popen[bytes]:
    if disable_transport:
        script = (
            "import mkobi.rq_worker_wrapper as wrapper\n"
            "wrapper.start_stage_transport = lambda: None\n"
            "wrapper.start_rq_worker()\n"
        )
    else:
        script = (
            "from mkobi.rq_worker_wrapper import start_rq_worker\nstart_rq_worker()\n"
        )
    repo_root = Path(__file__).resolve().parents[1]
    with log_path.open("wb") as log_handle:
        return subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=str(repo_root),
            env=environment,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
        )


def _wait_for_worker_ready(
    process: subprocess.Popen[bytes],
    queue: rq.Queue,
    existing_worker_keys: set[str],
    log_path: Path,
    timeout: float = 30.0,
) -> tuple[str, set[str]]:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise AssertionError(
                f"worker exited before ready with {process.returncode}:\n"
                f"{_log_tail(log_path)}"
            )
        try:
            status, text = _metrics_scrape(timeout=1.0)
        except (urllib.error.URLError, OSError) as error:
            last_error = repr(error)
            time.sleep(0.1)
            continue
        if status == 200 and "mkobi_build_info" in text:
            new_keys = set(get_keys(queue=queue)) - existing_worker_keys
            if new_keys:
                return text, new_keys
        time.sleep(0.1)
    raise AssertionError(
        f"worker did not become ready ({last_error}):\n{_log_tail(log_path)}"
    )


def _enqueue_stage_job(
    queue: rq.Queue,
    function_path: str,
    pid_path: Path,
    job_ids: list[str],
) -> Job:
    job = queue.enqueue(function_path, pid_path=str(pid_path))
    job_ids.append(job.id)
    return job


def _wait_job_terminal(
    job_id: str, connection: redis.Redis, timeout: float = 20.0
) -> tuple[Job, JobStatus]:
    deadline = time.monotonic() + timeout
    status: JobStatus | None = None
    while time.monotonic() < deadline:
        job = Job.fetch(job_id, connection=connection)
        status = job.get_status(refresh=True)
        if status in (
            JobStatus.FINISHED,
            JobStatus.FAILED,
            JobStatus.STOPPED,
            JobStatus.CANCELED,
        ):
            return job, status
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish; last status {status}")


def _linux_process_alive(pid: int) -> bool:
    stat_path = Path(f"/proc/{pid}/stat")
    try:
        stat = stat_path.read_text(encoding="ascii")
    except OSError:
        return False
    fields = stat.rsplit(")", 1)[1].split()
    return bool(fields) and fields[0] != "Z"


def _wait_child_pid_exit(pid_path: Path, timeout: float = 10.0) -> int:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pid_path.exists():
            raw = pid_path.read_text(encoding="ascii").strip()
            if raw:
                pid = int(raw)
                while time.monotonic() < deadline and _linux_process_alive(pid):
                    time.sleep(0.05)
                assert not _linux_process_alive(pid), (
                    f"work horse pid {pid} did not exit"
                )
                return pid
        time.sleep(0.05)
    raise AssertionError(f"work horse pid file {pid_path} was not written")


def _stop_worker(process: subprocess.Popen[bytes], timeout: float = 15.0) -> int:
    if process.poll() is not None:
        return int(process.returncode)
    process.terminate()
    try:
        return int(process.wait(timeout=timeout))
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5.0)
        return int(process.returncode)


def _wait_for_metrics_port_release(timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", 9102), timeout=0.2):
                pass
        except OSError:
            return True
        time.sleep(0.05)
    return False


def _cleanup_owned_stage_jobs(queue: rq.Queue, job_ids: list[str]) -> None:
    if not job_ids:
        return
    connection = queue.connection
    finished_key = f"rq:finished:{queue.name}"
    failed_key = f"rq:failed:{queue.name}"
    with connection.pipeline() as pipeline:
        for job_id in job_ids:
            pipeline.lrem(queue.key, 0, job_id)
            for key in (
                finished_key,
                failed_key,
                f"rq:started:{queue.name}",
                f"rq:deferred:{queue.name}",
                f"rq:abandoned:{queue.name}",
                f"rq:canceled:{queue.name}",
            ):
                pipeline.zrem(key, job_id)
            pipeline.delete(f"rq:job:{job_id}")
            pipeline.delete(f"rq:results:{job_id}")
        pipeline.execute()
    # RQ never expires these sorted sets; remove ours to avoid run residue.
    for key in (finished_key, failed_key):
        if connection.zcard(key) == 0:
            connection.delete(key)


def _cleanup_owned_worker_registration(
    connection: redis.Redis, worker_keys: set[str]
) -> None:
    if not worker_keys:
        return
    with connection.pipeline() as pipeline:
        for key in worker_keys:
            pipeline.srem("rq:workers", key)
            pipeline.srem(f"rq:workers:{DEFAULT_QUEUE_NAME}", key)
            pipeline.delete(key)
            name = key.removeprefix("rq:worker:")
            pipeline.delete(f"rq:worker:{name}:executions")
        pipeline.execute()


@pytest.mark.asyncio
class TestRQWorkerRetry:
    """Tests for RQ worker connection retry logic."""

    async def test_check_redis_connection_succeeds_first_attempt(self, mocker):
        """Test that connection succeeds on first attempt without retry."""
        mock_client = MagicMock()
        mock_client.ping.return_value = True
        mock_client.close.return_value = None

        mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            return_value=mock_client,
        )

        result = await check_redis_connection("redis://localhost:6379/0")

        assert result is True
        mock_client.ping.assert_called_once()
        mock_client.close.assert_called_once()

    async def test_check_redis_connection_retries_on_failure(self, mocker):
        """Test that connection retries on failure with exponential backoff."""
        sleep_calls = []
        mocker.patch(
            "mkobi.rq_worker_wrapper.asyncio.sleep",
            side_effect=lambda d: sleep_calls.append(d),
        )

        # Make it fail 2 times, succeed on 3rd (MAX_RETRIES = 3)
        call_index = [0]

        def create_mock_client(url):
            client = MagicMock()
            if call_index[0] < MAX_RETRIES - 1:
                client.ping.side_effect = ConnectionError("Connection refused")
            else:
                client.ping.return_value = True
            client.close.return_value = None
            call_index[0] += 1
            return client

        mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            side_effect=create_mock_client,
        )

        result = await check_redis_connection("redis://localhost:6379/0")

        assert result is True
        # Should have slept for 2^0, 2^1 seconds (not after final attempt)
        assert len(sleep_calls) == MAX_RETRIES - 1
        assert sleep_calls[0] == 2**0  # 1 second
        assert sleep_calls[1] == 2**1  # 2 seconds

    async def test_check_redis_connection_stops_after_max_retries(self, mocker):
        """Test that retry stops after MAX_RETRIES failures without sleeping after final attempt."""
        sleep_calls = []

        mocker.patch(
            "mkobi.rq_worker_wrapper.asyncio.sleep",
            side_effect=lambda d: sleep_calls.append(d),
        )

        # Always fail
        mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            return_value=MagicMock(
                ping=MagicMock(side_effect=ConnectionError("Connection refused")),
                close=MagicMock(),
            ),
        )

        with pytest.raises(ConnectionError) as exc_info:
            await check_redis_connection("redis://localhost:6379/0")

        assert "Failed to connect to Redis after 3 attempts" in str(exc_info.value)
        # Should have slept for attempts 0 and 1 only (not after attempt 2, the final)
        assert len(sleep_calls) == MAX_RETRIES - 1
        assert sleep_calls == [1, 2]  # 2^0, 2^1

    async def test_check_redis_connection_exponential_backoff(self, mocker):
        """Test exponential backoff timing: delay = 2^attempt seconds."""
        sleep_calls = []

        mocker.patch(
            "mkobi.rq_worker_wrapper.asyncio.sleep",
            side_effect=lambda d: sleep_calls.append(d),
        )

        # Make it fail 2 times, succeed on 3rd
        call_index = [0]

        def create_mock_client(url):
            client = MagicMock()
            if call_index[0] < MAX_RETRIES - 1:
                client.ping.side_effect = ConnectionError("Connection refused")
            else:
                client.ping.return_value = True
            client.close.return_value = None
            call_index[0] += 1
            return client

        mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            side_effect=create_mock_client,
        )

        result = await check_redis_connection("redis://localhost:6379/0")

        assert result is True
        # Verify exponential backoff: 2^0, 2^1
        expected_delays = [BASE_DELAY_SECONDS**i for i in range(MAX_RETRIES - 1)]
        assert sleep_calls == expected_delays


class TestBuildRedisUrlCredentialParity:
    """B11: the consumer's derived URL carries the producer's credential.

    The producer authenticates via ``redis.Redis(host=..., password=...)`` in
    ``core.task_queue.get_rq_queue``; the consumer derives a URL. A password
    configured for the store must reach the consumer's derivation, and a
    password with URL-reserved characters must survive percent-encoding.
    """

    def _derive_with_config(self, monkeypatch, password: str | None) -> str:
        from mkobi.config import clear_config_cache

        monkeypatch.setenv("REDIS__HOST", "redishost")
        monkeypatch.setenv("REDIS__PORT", "6380")
        monkeypatch.setenv("REDIS__DB", "2")
        # The test stack exports REDIS__PASSWORD_FILE for its own consumers; this
        # helper controls the password source explicitly.
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)
        if password is None:
            monkeypatch.delenv("REDIS__PASSWORD", raising=False)
        else:
            monkeypatch.setenv("REDIS__PASSWORD", password)
        clear_config_cache()
        try:
            return _build_redis_url()
        finally:
            clear_config_cache()

    def test_url_carries_password_when_configured(self, monkeypatch):
        """A configured password appears in the derived URL's userinfo."""
        url = self._derive_with_config(monkeypatch, "s3cret")

        assert url == "redis://:s3cret@redishost:6380/2"
        # The producer reads the same setting through RedisSettings.
        assert (
            redis.Redis.from_url(url).connection_pool.connection_kwargs["password"]
            == "s3cret"
        )

    def test_url_has_no_userinfo_when_password_absent(self, monkeypatch):
        """With no password the URL has no userinfo section."""
        url = self._derive_with_config(monkeypatch, None)

        assert url == "redis://redishost:6380/2"
        assert "@" not in url

    def test_password_with_reserved_characters_round_trips(self, monkeypatch):
        """A password containing URL-reserved characters survives round-tripping.

        ``from_url`` must recover the exact original password, which only holds
        when the reserved characters were percent-encoded on the way in.
        """
        password = "p@ss:w/rd?#{}[]"
        url = self._derive_with_config(monkeypatch, password)

        # The raw password must not appear unescaped in the URL.
        assert password not in url
        assert (
            redis.Redis.from_url(url).connection_pool.connection_kwargs["password"]
            == password
        )

    def test_worker_queue_connection_uses_the_derived_url(self, mocker, monkeypatch):
        """start_rq_worker builds its queue connection from the derived URL.

        Patches ``from_url`` and asserts the password reaches it, so a future
        divergence between the producer's credential and the consumer's cannot
        pass unnoticed.
        """
        monkeypatch.setenv("REDIS__HOST", "redishost")
        monkeypatch.setenv("REDIS__PORT", "6380")
        monkeypatch.setenv("REDIS__DB", "2")
        monkeypatch.setenv("REDIS__PASSWORD", "queuesecret")
        monkeypatch.setenv("ENV", "test")
        monkeypatch.setenv("DATABASE__HOST", "localhost")
        monkeypatch.setenv("DATABASE__PORT", "5432")
        monkeypatch.setenv("DATABASE__DBNAME", "bidb_test")
        monkeypatch.setenv("DATABASE__USER", "mkobi_app")
        monkeypatch.setenv("DATABASE__PASSWORD", "test")
        monkeypatch.setenv("DATABASE__TEST_DBNAME", "bidb_test")
        monkeypatch.setenv("JWT__SECRET_KEY", "test_secret_key_for_testing_32_chars")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection", return_value=True
        )
        mock_from_url = mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            return_value=MagicMock(),
        )
        mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        mocker.patch("mkobi.rq_worker_wrapper.rq.Worker")

        start_rq_worker()

        assert (
            mock_from_url.call_args.args[0] == "redis://:queuesecret@redishost:6380/2"
        )


class TestQueueNameAgreement:
    """The producer and the worker must agree on a single queue name."""

    def test_producer_and_worker_share_one_queue_constant(self):
        """Both sides read the same constant rather than two literals.

        If the producer enqueued to one queue and the worker consumed another,
        every submission would sit unconsumed and - now that the healthcheck no
        longer inspects the worker's ``queues`` field - nothing would detect it.
        """
        import mkobi.rq_worker_wrapper as wrapper
        from mkobi.core.task_queue import DEFAULT_QUEUE_NAME

        assert wrapper.DEFAULT_QUEUE_NAME is DEFAULT_QUEUE_NAME

    def test_admission_keys_are_derived_from_the_shared_queue(self):
        """The gate, the queue and the exporter resolve the same key family."""
        from mkobi.core import task_queue
        from mkobi.queue_exporter import CONFIGURED_QUEUE_NAMES

        task_queue.get_rq_queue.cache_clear()
        queue = task_queue.get_rq_queue()

        assert queue.name == task_queue.DEFAULT_QUEUE_NAME
        assert queue.key == f"rq:queue:{task_queue.DEFAULT_QUEUE_NAME}"
        assert CONFIGURED_QUEUE_NAMES == (task_queue.DEFAULT_QUEUE_NAME,)
        # The permit and refusal keys are derived from the same queue name, so
        # producer, consumer, exporter and gate cannot drift apart.
        permit_key = task_queue.admission_permit_key(queue.name)
        refusal_key = task_queue.admission_refusal_key(queue.name)
        assert task_queue.DEFAULT_QUEUE_NAME in permit_key
        assert task_queue.DEFAULT_QUEUE_NAME in refusal_key
        assert permit_key != refusal_key
        # The gate never hands in a hand-written queue key: the Lua script reads
        # KEYS[1] (the real ``rq.Queue.key``).
        assert "rq:queue:" not in task_queue.QUEUE_ADMISSION_SCRIPT
        task_queue.get_rq_queue.cache_clear()

    def test_worker_subscribes_to_the_shared_queue_name(self, mocker, monkeypatch):
        """start_rq_worker builds its queue with the shared constant."""
        from mkobi.core.task_queue import DEFAULT_QUEUE_NAME

        monkeypatch.setenv("REDIS__HOST", "confighost")
        monkeypatch.setenv("REDIS__PORT", "6380")
        monkeypatch.setenv("REDIS__DB", "1")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection", return_value=True
        )
        mock_queue = mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        mock_worker = mocker.patch("mkobi.rq_worker_wrapper.rq.Worker")

        start_rq_worker("redis://localhost:6379/0")

        assert mock_queue.call_args.args[0] == DEFAULT_QUEUE_NAME
        assert mock_worker.call_args.args[0][0] is mock_queue.return_value


class TestStartRQWorker:
    """Tests for start_rq_worker function."""

    def test_start_rq_worker_exits_on_connection_failure(self, mocker):
        """Test that worker exits with code 1 when Redis connection fails."""
        mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection",
            side_effect=ConnectionError("Redis unavailable"),
        )
        mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        mocker.patch("mkobi.rq_worker_wrapper.rq.Worker")
        mock_exit = mocker.patch("sys.exit")

        start_rq_worker("redis://localhost:6379/0")

        mock_exit.assert_called_once_with(1)

    def test_start_rq_worker_uses_config_url_when_none(self, mocker, monkeypatch):
        """Test that worker uses Redis URL from config when None is passed."""
        monkeypatch.setenv("REDIS__HOST", "confighost")
        monkeypatch.setenv("REDIS__PORT", "6380")
        monkeypatch.setenv("REDIS__DB", "1")
        monkeypatch.setenv("ENV", "test")
        monkeypatch.delenv("REDIS__PASSWORD_FILE", raising=False)
        monkeypatch.setenv("DATABASE__HOST", "localhost")
        monkeypatch.setenv("DATABASE__PORT", "5432")
        monkeypatch.setenv("DATABASE__DBNAME", "bidb_test")
        monkeypatch.setenv("DATABASE__USER", "mkobi_app")
        monkeypatch.setenv("DATABASE__PASSWORD", "test")
        monkeypatch.setenv("JWT__SECRET_KEY", "test_secret_key_for_testing_32_chars")
        monkeypatch.setenv("DATABASE__TEST_DBNAME", "bidb_test")

        from mkobi.config import clear_config_cache

        clear_config_cache()

        mock_check = mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection",
            return_value=True,
        )
        mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        mocker.patch("mkobi.rq_worker_wrapper.rq.Worker")

        start_rq_worker()

        # Verify the URL was constructed from config
        expected_url = "redis://confighost:6380/1"
        mock_check.assert_called_once_with(expected_url)


class TestWorkerLoggingInstalled:
    """TOPO-102: start_rq_worker must install the application log handler."""

    _ENV = {
        "ENV": "test",
        "REDIS__HOST": "localhost",
        "REDIS__PORT": "6380",
        "REDIS__DB": "1",
        "DATABASE__HOST": "localhost",
        "DATABASE__PORT": "5432",
        "DATABASE__DBNAME": "bidb_test",
        "DATABASE__USER": "mkobi_app",
        "DATABASE__PASSWORD": "test",
        "DATABASE__TEST_DBNAME": "bidb_test",
        "JWT__SECRET_KEY": "test_secret_key_for_testing_32_chars",
    }

    @staticmethod
    def _apply_env(monkeypatch):
        from mkobi.config import clear_config_cache

        for key, value in TestWorkerLoggingInstalled._ENV.items():
            monkeypatch.setenv(key, value)
        # Let logging fall to its documented defaults so the spy asserts the mirrors.
        for key in (
            "REDIS__PASSWORD",
            "LOGGING__LEVEL",
            "LOGGING__LOG_FILE",
            "LOGGING__JSON_LOGGING",
        ):
            monkeypatch.delenv(key, raising=False)
        clear_config_cache()

    def test_setup_logging_called_before_connection_check(self, mocker, monkeypatch):
        """setup_logging runs once, before check_redis_connection, with app.py's kwargs."""
        self._apply_env(monkeypatch)

        order = []

        def _record_logging(*a, **k):
            order.append("setup_logging")

        def _record_check(redis_url):
            order.append("check_redis_connection")
            return True

        spy = mocker.patch(
            "mkobi.rq_worker_wrapper.setup_logging", side_effect=_record_logging
        )
        mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection", side_effect=_record_check
        )
        mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        mocker.patch("mkobi.rq_worker_wrapper.rq.Worker")

        start_rq_worker("redis://localhost:6379/0")

        assert spy.call_count == 1
        # Configured before validation, not after.
        assert order.index("setup_logging") < order.index("check_redis_connection")
        # Signature mirrors app.py:44-48.
        from mkobi.config import get_config

        config = get_config()
        kwargs = spy.call_args.kwargs
        assert kwargs["log_level"] == config.log_level
        assert kwargs["log_file"] == config.log_file
        assert kwargs["json_logging"] == config.logging.json_logging

    def test_setup_logging_runs_even_when_connection_fails(self, mocker, monkeypatch):
        """Logging is configured before the connection check can fail."""
        self._apply_env(monkeypatch)
        spy = mocker.patch("mkobi.rq_worker_wrapper.setup_logging")
        mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection",
            side_effect=ConnectionError("Redis down"),
        )
        mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        mocker.patch("mkobi.rq_worker_wrapper.rq.Worker")
        mock_exit = mocker.patch("sys.exit")

        start_rq_worker("redis://localhost:6379/0")

        assert spy.call_count == 1
        mock_exit.assert_called_once_with(1)


class TestRegisteredJobCallable:
    """The submission seam must point at the sync RQ callable, not the async one."""

    def test_enqueue_processing_job_submits_sync_callable(self):
        """The callable submitted is process_csv_background_sync, not the async one.

        A worker can only execute a sync callable; submitting the async
        ``process_csv_background`` would fail at execution time in the worker.
        """
        import mkobi.services.file_processing as fp

        source = inspect.getsource(fp.enqueue_processing_job)
        assert "process_csv_background_sync" in source
        assert "process_csv_background(" not in source

    def test_enqueue_job_kwargs_match_sync_callable_parameters(self):
        """The kwargs submitted are exactly the sync callable's parameters.

        A rename of a parameter would otherwise only surface as a
        NoSuchFunctionError/signature error inside a worker log at 03:00.
        """
        from mkobi.workers.data_worker import process_csv_background_sync

        expected = set(inspect.signature(process_csv_background_sync).parameters.keys())
        assert expected == {
            "file_path_str",
            "task_id",
            "dashboard_id_str",
            "processing_config_dict",
            "mode",
        }

        import mkobi.services.file_processing as fp

        source = inspect.getsource(fp.enqueue_processing_job)
        for name in expected:
            assert f"{name}=" in source


class TestCheckWorkerRegistered:
    """Unit tests for the worker-registry healthcheck."""

    def _patch_connection(self, mocker, workers: dict[str, dict[str, str]]):
        """Patch redis.Redis.from_url to serve a fixed registry.

        Args:
            mocker: pytest-mock fixture.
            workers: Mapping of worker key to its redis hash (string values).
        """
        mock_connection = MagicMock()
        mock_connection.smembers.return_value = {key.encode() for key in workers}

        def hget(key, field):
            raw = workers.get(key, {})
            value = raw.get(field)
            return value.encode() if value is not None else None

        mock_connection.hget.side_effect = hget
        mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            return_value=mock_connection,
        )
        return mock_connection

    @staticmethod
    def _heartbeat(age_seconds: int = 0) -> str:
        """Format a ``last_heartbeat`` value ``age_seconds`` in the past.

        RQ writes the heartbeat with ``utcformat`` (ISO-8601, ``Z`` suffix).
        """
        from datetime import UTC, datetime, timedelta

        return (datetime.now(UTC) - timedelta(seconds=age_seconds)).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )

    def test_empty_worker_set_is_not_healthy(self, mocker):
        """An empty registry fails the check."""
        self._patch_connection(mocker, {})

        assert check_worker_registered() is False

    def test_fresh_worker_on_a_different_queue_is_not_healthy(self, mocker):
        """A live worker on another queue must not satisfy the probe.

        The global ``rq:workers`` set still contains that worker, which is why
        the probe reads the per-queue ``rq:workers:<queue>`` set instead. This
        is the wrong-queue case: the broker is healthy and a worker is alive,
        but no worker consumes the configured queue.
        """
        mock_connection = MagicMock()
        mock_connection.smembers.side_effect = lambda key: (
            {b"rq:worker:abc"} if key == "rq:workers" else set()
        )
        mock_connection.hget.return_value = self._heartbeat(age_seconds=0).encode()
        mocker.patch(
            "mkobi.rq_worker_wrapper.redis.Redis.from_url",
            return_value=mock_connection,
        )

        assert check_worker_registered() is False

    def test_probe_reads_the_configured_queue_registry(self, mocker):
        """The probe queries the per-queue set, not the global registry."""
        from mkobi.core.task_queue import DEFAULT_QUEUE_NAME

        mock_connection = self._patch_connection(
            mocker,
            {"rq:worker:abc": {"last_heartbeat": self._heartbeat(age_seconds=0)}},
        )

        assert check_worker_registered() is True
        mock_connection.smembers.assert_called_once_with(
            f"rq:workers:{DEFAULT_QUEUE_NAME}"
        )

    def test_registry_member_with_fresh_heartbeat_is_healthy(self, mocker):
        """Regression: the real observed hash shape must pass the check.

        RQ's ``Worker.maintain_heartbeats`` resurrects an expired worker hash as
        a bare ``{last_heartbeat}`` hash and its recovery write is lost on the
        released pipeline, so a demonstrably live worker has exactly this hash.
        Before the fix the check required ``state``/``queues`` and reported
        ``unhealthy`` for this live worker.
        """
        self._patch_connection(
            mocker,
            {"rq:worker:abc": {"last_heartbeat": self._heartbeat(age_seconds=0)}},
        )

        assert check_worker_registered() is True

    def test_heartbeat_within_worker_ttl_plus_60_is_healthy(self, mocker):
        """A heartbeat past the bare worker TTL but inside worker_ttl + 60 is alive.

        RQ's ``heartbeat`` sets the hash TTL to ``worker_ttl + 60``, and an idle
        worker refreshes ``last_heartbeat`` only once per dequeue iteration whose
        timeout is ``worker_ttl - 15``. A heartbeat this old is therefore
        legitimate for a live idle worker and must not be reported unhealthy.
        """
        self._patch_connection(
            mocker,
            {"rq:worker:abc": {"last_heartbeat": self._heartbeat(age_seconds=450)}},
        )

        assert check_worker_registered() is True

    def test_stale_heartbeat_is_not_healthy(self, mocker):
        """A heartbeat older than the hash TTL fails the check."""
        self._patch_connection(
            mocker,
            {"rq:worker:abc": {"last_heartbeat": self._heartbeat(age_seconds=600)}},
        )

        assert check_worker_registered() is False

    def test_missing_heartbeat_is_not_healthy(self, mocker):
        """A registered key without a heartbeat field fails the check."""
        self._patch_connection(mocker, {"rq:worker:abc": {}})

        assert check_worker_registered() is False

    def test_malformed_heartbeat_is_not_healthy(self, mocker):
        """A non-ISO heartbeat value fails the check instead of crashing."""
        self._patch_connection(
            mocker,
            {"rq:worker:abc": {"last_heartbeat": "not-a-timestamp"}},
        )

        assert check_worker_registered() is False


class TestStartRQWorkerStageTransportWiring:
    """Task 546: the worker wrapper starts/stops the transport under the gate."""

    def _patch_worker_dependencies(
        self, mocker, *, work_error: Exception | None = None
    ):
        from unittest.mock import AsyncMock

        from mkobi.config import clear_config_cache

        clear_config_cache()
        mocker.patch("mkobi.rq_worker_wrapper.setup_logging")
        mocker.patch(
            "mkobi.rq_worker_wrapper.check_redis_connection",
            new=AsyncMock(return_value=True),
        )
        mocker.patch("mkobi.rq_worker_wrapper.rq.Queue")
        worker = mocker.patch("mkobi.rq_worker_wrapper.rq.Worker").return_value
        if work_error is not None:
            worker.work.side_effect = work_error
        return worker

    def test_metrics_enabled_starts_transport_before_work_and_stops_after(
        self, mocker, monkeypatch
    ):
        monkeypatch.setenv("ENV", "development")
        events: list[object] = []
        listener = mocker.patch(
            "mkobi.rq_worker_wrapper.start_process_metrics_thread",
            side_effect=lambda: events.append("listener"),
        )
        sentinel = object()
        start_transport = mocker.patch(
            "mkobi.rq_worker_wrapper.start_stage_transport",
            side_effect=lambda: events.append("start_transport") or sentinel,
        )
        stop_transport = mocker.patch(
            "mkobi.rq_worker_wrapper.stop_stage_transport",
            side_effect=lambda transport: events.append(("stop_transport", transport)),
        )
        worker = self._patch_worker_dependencies(mocker)
        worker.work.side_effect = lambda: events.append("work")

        start_rq_worker("redis://localhost:6379/0")

        assert listener.call_count == 1
        assert start_transport.call_count == 1
        assert stop_transport.call_count == 1
        assert events == [
            "listener",
            "start_transport",
            "work",
            ("stop_transport", sentinel),
        ]

    def test_transport_is_stopped_when_work_exits_with_exception(
        self, mocker, monkeypatch
    ):
        monkeypatch.setenv("ENV", "development")
        mocker.patch("mkobi.rq_worker_wrapper.start_process_metrics_thread")
        sentinel = object()
        mocker.patch(
            "mkobi.rq_worker_wrapper.start_stage_transport", return_value=sentinel
        )
        stop_transport = mocker.patch("mkobi.rq_worker_wrapper.stop_stage_transport")
        self._patch_worker_dependencies(
            mocker, work_error=RuntimeError("worker loop failed")
        )

        with pytest.raises(RuntimeError, match="worker loop failed"):
            start_rq_worker("redis://localhost:6379/0")

        stop_transport.assert_called_once_with(sentinel)

    def test_test_environment_starts_neither_listener_nor_transport(
        self, mocker, monkeypatch
    ):
        monkeypatch.setenv("ENV", "test")
        listener = mocker.patch("mkobi.rq_worker_wrapper.start_process_metrics_thread")
        start_transport = mocker.patch("mkobi.rq_worker_wrapper.start_stage_transport")
        stop_transport = mocker.patch("mkobi.rq_worker_wrapper.stop_stage_transport")
        worker = self._patch_worker_dependencies(mocker)

        start_rq_worker("redis://localhost:6379/0")

        listener.assert_not_called()
        start_transport.assert_not_called()
        stop_transport.assert_not_called()
        worker.work.assert_called_once_with()


@pytest.mark.skipif(
    not sys.platform.startswith("linux")
    or not hasattr(os, "fork")
    or not hasattr(os, "register_at_fork"),
    reason="task 546 fork transport integration requires Linux fork support",
)
class TestForkedRQStageObservationIntegration:
    """Task 546: real forked RQ work horses reach the parent HTTP scrape."""

    def test_stage_observations_reach_parent_scrape_once_without_duplicates(
        self, tmp_path
    ):
        connection = _direct_test_redis_connection()
        queue = _default_queue(connection)
        job_ids: list[str] = []
        worker_keys: set[str] = set()
        child_pids: list[int] = []
        process: subprocess.Popen[bytes] | None = None
        log_path = tmp_path / "worker-forked-stages.log"
        try:
            drained = queue.empty()
            existing_worker_keys = set(get_keys(queue=queue))
            environment = os.environ.copy()
            environment["ENV"] = "development"
            process = _spawn_worker_subprocess(environment, log_path)
            before_text, worker_keys = _wait_for_worker_ready(
                process, queue, existing_worker_keys, log_path
            )
            logger.info(
                "task546 positive worker_pid=%s worker_keys=%s drained_residual=%s"
                " before_stage_lines=%s",
                process.pid,
                sorted(worker_keys),
                drained,
                _stage_lines(before_text),
            )
            assert "mkobi_batch_stage_duration_seconds" not in before_text

            first_job = _enqueue_stage_job(
                queue,
                "tests.test_rq_worker._emit_first_stage_observations",
                tmp_path / "first.pid",
                job_ids,
            )
            first_fetched, first_status = _wait_job_terminal(first_job.id, connection)
            assert first_status == JobStatus.FINISHED
            first_result = first_fetched.latest_result()
            assert first_result is not None
            assert first_result.return_value == "first"
            first_pid = _wait_child_pid_exit(tmp_path / "first.pid")
            child_pids.append(first_pid)
            _, after_first = _metrics_scrape()
            _, repeated_first = _metrics_scrape()
            assert _stage_lines(after_first) == _stage_lines(repeated_first)
            assert (
                _stage_line(after_first, "count", "preparation_completed").rsplit(
                    " ", 1
                )[-1]
                == "1"
            )
            assert (
                _stage_line(after_first, "sum", "preparation_completed").rsplit(" ", 1)[
                    -1
                ]
                == "0.125000"
            )
            assert (
                _stage_line(
                    after_first,
                    "bucket",
                    "preparation_completed",
                    ',le="0.1"',
                ).rsplit(" ", 1)[-1]
                == "0"
            )
            assert (
                _stage_line(
                    after_first,
                    "bucket",
                    "preparation_completed",
                    ',le="0.25"',
                ).rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(
                    after_first, "bucket", "preparation_completed", ',le="+Inf"'
                ).rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(after_first, "count", "member_prepared").rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(after_first, "sum", "member_prepared").rsplit(" ", 1)[-1]
                == "0.015500"
            )
            assert (
                _stage_line(
                    after_first, "bucket", "member_prepared", ',le="0.01"'
                ).rsplit(" ", 1)[-1]
                == "0"
            )
            assert (
                _stage_line(
                    after_first, "bucket", "member_prepared", ',le="0.025"'
                ).rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(
                    after_first, "bucket", "member_prepared", ',le="+Inf"'
                ).rsplit(" ", 1)[-1]
                == "1"
            )
            logger.info(
                "task546 first_job job_id=%s horse_pid=%s repeated_stage_lines=%s",
                first_job.id,
                first_pid,
                _stage_lines(after_first),
            )

            second_job = _enqueue_stage_job(
                queue,
                "tests.test_rq_worker._emit_second_stage_observations",
                tmp_path / "second.pid",
                job_ids,
            )
            second_fetched, second_status = _wait_job_terminal(
                second_job.id, connection
            )
            assert second_status == JobStatus.FINISHED
            second_result = second_fetched.latest_result()
            assert second_result is not None
            assert second_result.return_value == "second"
            second_pid = _wait_child_pid_exit(tmp_path / "second.pid")
            child_pids.append(second_pid)
            _, after_second = _metrics_scrape()
            assert (
                _stage_line(after_second, "count", "preparation_completed").rsplit(
                    " ", 1
                )[-1]
                == "2"
            )
            assert (
                _stage_line(after_second, "sum", "preparation_completed").rsplit(
                    " ", 1
                )[-1]
                == "0.350500"
            )
            assert (
                _stage_line(
                    after_second,
                    "bucket",
                    "preparation_completed",
                    ',le="0.1"',
                ).rsplit(" ", 1)[-1]
                == "0"
            )
            assert (
                _stage_line(
                    after_second,
                    "bucket",
                    "preparation_completed",
                    ',le="0.25"',
                ).rsplit(" ", 1)[-1]
                == "2"
            )
            assert (
                _stage_line(
                    after_second, "bucket", "preparation_completed", ',le="+Inf"'
                ).rsplit(" ", 1)[-1]
                == "2"
            )
            assert (
                _stage_line(after_second, "count", "member_prepared").rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(after_second, "count", "member_uploaded").rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(after_second, "sum", "member_uploaded").rsplit(" ", 1)[-1]
                == "0.007250"
            )
            assert (
                _stage_line(
                    after_second, "bucket", "member_uploaded", ',le="0.005"'
                ).rsplit(" ", 1)[-1]
                == "0"
            )
            assert (
                _stage_line(
                    after_second, "bucket", "member_uploaded", ',le="0.01"'
                ).rsplit(" ", 1)[-1]
                == "1"
            )
            logger.info(
                "task546 second_job job_id=%s horse_pid=%s stage_lines=%s",
                second_job.id,
                second_pid,
                _stage_lines(after_second),
            )

            failed_job = _enqueue_stage_job(
                queue,
                "tests.test_rq_worker._emit_stage_then_fail",
                tmp_path / "failed.pid",
                job_ids,
            )
            _, failed_status = _wait_job_terminal(failed_job.id, connection)
            assert failed_status == JobStatus.FAILED
            failed_pid = _wait_child_pid_exit(tmp_path / "failed.pid")
            child_pids.append(failed_pid)
            _, after_failed = _metrics_scrape()
            assert (
                _stage_line(after_failed, "count", "confirmed").rsplit(" ", 1)[-1]
                == "1"
            )
            assert (
                _stage_line(after_failed, "sum", "confirmed").rsplit(" ", 1)[-1]
                == "0.042250"
            )
            assert (
                _stage_line(after_failed, "bucket", "confirmed", ',le="0.025"').rsplit(
                    " ", 1
                )[-1]
                == "0"
            )
            assert (
                _stage_line(after_failed, "bucket", "confirmed", ',le="0.05"').rsplit(
                    " ", 1
                )[-1]
                == "1"
            )
            assert (
                _stage_line(after_failed, "count", "preparation_completed").rsplit(
                    " ", 1
                )[-1]
                == "2"
            )
            logger.info(
                "task546 failed_job job_id=%s horse_pid=%s status=%s stage_lines=%s",
                failed_job.id,
                failed_pid,
                failed_status,
                _stage_lines(after_failed),
            )

            isolated_job = _enqueue_stage_job(
                queue,
                "tests.test_rq_worker._emit_with_telemetry_failures",
                tmp_path / "isolated.pid",
                job_ids,
            )
            isolated_fetched, isolated_status = _wait_job_terminal(
                isolated_job.id, connection
            )
            assert isolated_status == JobStatus.FINISHED
            isolated_result = isolated_fetched.latest_result()
            assert isolated_result is not None
            assert isolated_result.return_value == "isolated"
            isolated_pid = _wait_child_pid_exit(tmp_path / "isolated.pid")
            child_pids.append(isolated_pid)
            _, after_isolated = _metrics_scrape()
            _, repeated_isolated = _metrics_scrape()
            assert _stage_lines(after_isolated) == _stage_lines(repeated_isolated)
            assert (
                _stage_line(after_isolated, "count", "finalizing_started").rsplit(
                    " ", 1
                )[-1]
                == "1"
            )
            assert (
                _stage_line(after_isolated, "sum", "finalizing_started").rsplit(" ", 1)[
                    -1
                ]
                == "0.033500"
            )
            assert (
                _stage_line(
                    after_isolated, "bucket", "finalizing_started", ',le="0.05"'
                ).rsplit(" ", 1)[-1]
                == "1"
            )
            assert 'stage="publication_committed"' not in after_isolated
            assert "unknown_stage" not in after_isolated
            assert (
                _stage_line(after_isolated, "count", "preparation_completed").rsplit(
                    " ", 1
                )[-1]
                == "2"
            )
            logger.info(
                "task546 isolated_job job_id=%s horse_pid=%s status=%s stage_lines=%s",
                isolated_job.id,
                isolated_pid,
                isolated_status,
                _stage_lines(after_isolated),
            )

            returncode = _stop_worker(process)
            process = None
            assert returncode == 0, _log_tail(log_path)
            assert _wait_for_metrics_port_release()
            for pid in child_pids:
                assert not _linux_process_alive(pid)
            logger.info(
                "task546 positive stopped returncode=%s child_pids=%s"
                " port_released=True",
                returncode,
                child_pids,
            )
        finally:
            if process is not None:
                _stop_worker(process)
            _cleanup_owned_stage_jobs(queue, job_ids)
            _cleanup_owned_worker_registration(connection, worker_keys)
            connection.close()

    def test_disabled_transport_leaves_child_stage_out_of_parent_scrape(self, tmp_path):
        connection = _direct_test_redis_connection()
        queue = _default_queue(connection)
        job_ids: list[str] = []
        worker_keys: set[str] = set()
        process: subprocess.Popen[bytes] | None = None
        log_path = tmp_path / "worker-no-transport.log"
        try:
            drained = queue.empty()
            existing_worker_keys = set(get_keys(queue=queue))
            environment = os.environ.copy()
            environment["ENV"] = "development"
            process = _spawn_worker_subprocess(
                environment, log_path, disable_transport=True
            )
            before_text, worker_keys = _wait_for_worker_ready(
                process, queue, existing_worker_keys, log_path
            )
            assert "mkobi_batch_stage_duration_seconds" not in before_text

            negative_job = _enqueue_stage_job(
                queue,
                "tests.test_rq_worker._emit_negative_control_stage",
                tmp_path / "negative.pid",
                job_ids,
            )
            negative_fetched, negative_status = _wait_job_terminal(
                negative_job.id, connection
            )
            assert negative_status == JobStatus.FINISHED
            negative_result = negative_fetched.latest_result()
            assert negative_result is not None
            assert negative_result.return_value == "negative"
            negative_pid = _wait_child_pid_exit(tmp_path / "negative.pid")
            _, after_negative = _metrics_scrape()
            _, repeated_negative = _metrics_scrape()
            assert _stage_lines(after_negative) == []
            assert _stage_lines(repeated_negative) == []
            assert "mkobi_batch_stage_duration_seconds" not in after_negative
            assert 'stage="settled"' not in after_negative
            logger.info(
                "task546 negative worker_pid=%s worker_keys=%s drained_residual=%s"
                " job_id=%s horse_pid=%s status=%s stage_lines=%s",
                process.pid if process is not None else None,
                sorted(worker_keys),
                drained,
                negative_job.id,
                negative_pid,
                negative_status,
                _stage_lines(after_negative),
            )

            returncode = _stop_worker(process)
            process = None
            assert returncode == 0, _log_tail(log_path)
            assert _wait_for_metrics_port_release()
            assert not _linux_process_alive(negative_pid)
            logger.info(
                "task546 negative stopped returncode=%s horse_pid=%s port_released=True",
                returncode,
                negative_pid,
            )
        finally:
            if process is not None:
                _stop_worker(process)
            _cleanup_owned_stage_jobs(queue, job_ids)
            _cleanup_owned_worker_registration(connection, worker_keys)
            connection.close()
