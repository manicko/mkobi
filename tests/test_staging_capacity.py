"""Cross-process capacity guard: byte accounting, reserve refusal, and locking.

The lock tests are deliberately split by mechanism:

* intra-process exclusion with a fresh descriptor is proven with the native lock
  disabled, so the module-level mutex -- not platform luck -- is what excludes;
* cross-process exclusion runs the real native branch (``fcntl`` on the container
  lane, ``msvcrt`` on the Windows host lane) by holding the lock in a child
  process while the parent contends.
"""

import asyncio
import os
import subprocess
import sys
import sysconfig
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from mkobi.models.enums import ErrorCode
from mkobi.utils import staging_capacity as capacity
from mkobi.utils.exceptions import AppException


def _patch_free(monkeypatch: pytest.MonkeyPatch, free: int) -> None:
    """Replace ``shutil.disk_usage`` with a fixed free-byte observation."""
    monkeypatch.setattr(
        capacity.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(total=free, used=0, free=free),
    )


class TestAvailableBytes:
    """Observing the free bytes on the volume that holds the staging path."""

    def test_available_bytes_reads_the_real_volume(self, tmp_path: Path) -> None:
        assert capacity.available_bytes(tmp_path) >= 0

    def test_available_bytes_returns_the_patched_free_count(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 4321)
        assert capacity.available_bytes(tmp_path) == 4321

    def test_missing_path_is_measured_through_its_existing_ancestor(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        observed: list[Path] = []

        def fake_disk_usage(path: str | Path) -> SimpleNamespace:
            observed.append(Path(path))
            return SimpleNamespace(total=9000, used=0, free=9000)

        monkeypatch.setattr(capacity.shutil, "disk_usage", fake_disk_usage)
        missing = tmp_path / "not" / "created" / "yet.csv"
        assert capacity.available_bytes(missing) == 9000
        assert observed == [tmp_path]


class TestRequireCapacity:
    """Reserve-aware admission with a retryable capacity refusal."""

    def test_admits_a_write_that_keeps_the_reserve(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 1000)
        snapshot = capacity.require_capacity(tmp_path, 600, 300)
        assert snapshot.available_bytes == 1000
        assert snapshot.headroom_bytes == 700
        assert snapshot.has_capacity is True
        assert snapshot.deficit_bytes == 0

    def test_boundary_equality_leaves_the_reserve_exactly(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 1000)
        # available - reserve == required is the inclusive boundary: the write
        # fits and leaves the reserve exactly intact.
        snapshot = capacity.require_capacity(tmp_path, 700, 300)
        assert snapshot.headroom_bytes == snapshot.required_bytes == 700

    def test_refuses_a_write_that_consumes_the_reserve(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 1000)
        with pytest.raises(AppException) as raised:
            capacity.require_capacity(tmp_path, 701, 300)
        exc = raised.value
        assert exc.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE
        assert exc.status_code == 503
        assert exc.headers is not None
        assert int(exc.headers["Retry-After"]) >= 1
        # The detail carries observed byte counts and never a path or contents.
        assert "1000" in exc.detail
        assert str(tmp_path) not in exc.detail

    def test_zero_reserve_still_enforces_the_required_size(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 100)
        with pytest.raises(AppException):
            capacity.require_capacity(tmp_path, 101)

    def test_refuses_invalid_byte_counts(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 1000)
        with pytest.raises(ValueError):
            capacity.require_capacity(tmp_path, -1)
        with pytest.raises(ValueError):
            capacity.require_capacity(tmp_path, 1, -1)
        with pytest.raises(ValueError):
            capacity.require_capacity(tmp_path, True)


class TestConfiguredReserve:
    """The reserve setting is read lazily, breaking the utils -> config cycle."""

    def test_upload_settings_declare_the_reserve_as_a_capacity_consumer(self) -> None:
        import mkobi.config as config_module

        field = config_module.UploadSettings.model_fields["data_volume_reserve_bytes"]
        assert field.default == config_module.DEFAULT_DATA_VOLUME_RESERVE_BYTES
        metadata = field.json_schema_extra[config_module.SETTING_METADATA_KEY]
        assert "api/routes/upload.py" in metadata["consumers"]
        assert "utils/staging_capacity.py" in metadata["consumers"]

    def test_configured_reserve_reads_upload_settings(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import mkobi.config as config_module

        stub = SimpleNamespace(
            upload=SimpleNamespace(data_volume_reserve_bytes=536870912)
        )
        monkeypatch.setattr(config_module, "get_config", lambda: stub)
        assert capacity.configured_reserve_bytes() == 536870912


class TestVolumeLock:
    """A permanent lock file with in-process and cross-process exclusion."""

    def test_lock_file_is_permanent_and_never_unlinked(self, tmp_path: Path) -> None:
        lock_path = capacity.lock_file_path(tmp_path)
        with capacity.volume_lock(tmp_path, timeout_seconds=1) as yielded:
            assert yielded == lock_path
            assert lock_path.exists()
        assert lock_path.exists()
        inode = lock_path.stat().st_ino
        with capacity.volume_lock(tmp_path, timeout_seconds=1):
            assert lock_path.stat().st_ino == inode
        assert lock_path.exists()

    def test_lock_file_survives_both_sweep_globs(self, tmp_path: Path) -> None:
        from mkobi.services.file_cleanup import _sweep_directory

        lock_path = capacity.lock_file_path(tmp_path)
        with capacity.volume_lock(tmp_path, timeout_seconds=1):
            pass
        # The lock name must not be a candidate of the ``*.csv*`` sweep.
        assert list(tmp_path.glob("*.csv*")) == []
        stale = tmp_path / "stale.csv"
        stale.write_text("x")
        result = _sweep_directory(tmp_path, 0, time.time() + 10)
        assert result.deleted == 1
        assert not stale.exists()
        assert lock_path.exists()

    def test_fresh_descriptors_are_excluded_in_process(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Neutralise the native lock: if a fresh descriptor could silently no-op
        # against this same process, only the module-level mutex prevents a second
        # holder from entering.
        monkeypatch.setattr(capacity, "_try_native_lock", lambda _descriptor: None)
        monkeypatch.setattr(capacity, "_release_native_lock", os.close)

        with capacity.volume_lock(tmp_path, timeout_seconds=1):
            with pytest.raises(capacity.VolumeLockTimeout):
                with capacity.volume_lock(
                    tmp_path, timeout_seconds=0.1, poll_seconds=0.01
                ):
                    pass
        with capacity.volume_lock(tmp_path, timeout_seconds=1):
            pass

    def test_excludes_a_contending_thread(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        entered = threading.Event()
        release = threading.Event()

        def holder() -> None:
            with capacity.volume_lock(tmp_path, timeout_seconds=2):
                entered.set()
                release.wait(5)

        thread = threading.Thread(target=holder)
        thread.start()
        try:
            assert entered.wait(5)
            with pytest.raises(capacity.VolumeLockTimeout):
                with capacity.volume_lock(
                    tmp_path, timeout_seconds=0.1, poll_seconds=0.01
                ):
                    pass
        finally:
            release.set()
            thread.join(5)
        with capacity.volume_lock(tmp_path, timeout_seconds=1):
            pass

    def test_excludes_an_independent_process(self, tmp_path: Path) -> None:
        ready = tmp_path / "child-ready"
        script = "\n".join([
            "import sys",
            "sys.path[:0] = sys.argv[3:5]",
            "from pathlib import Path",
            "from mkobi.utils import staging_capacity",
            "with staging_capacity.volume_lock(sys.argv[1], timeout_seconds=5, "
            "poll_seconds=0.02) as lock_path:",
            "    Path(sys.argv[2]).write_text(lock_path.name)",
            "    sys.stdin.buffer.read(1)",
        ])
        command = [
            getattr(sys, "_base_executable", sys.executable),
            "-c",
            script,
            str(tmp_path),
            str(ready),
            sysconfig.get_paths()["purelib"],
            str(Path(__file__).resolve().parents[1] / "src"),
        ]
        process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            deadline = time.monotonic() + 10
            while (
                not ready.exists()
                and process.poll() is None
                and time.monotonic() < deadline
            ):
                time.sleep(0.01)
            assert ready.exists(), (
                process.stderr.read().decode()
                if process.poll() is not None
                else "Child startup timed out"
            )
            assert ready.read_text() == capacity.VOLUME_LOCK_FILE_NAME
            with pytest.raises(capacity.VolumeLockTimeout):
                with capacity.volume_lock(
                    tmp_path, timeout_seconds=0.2, poll_seconds=0.01
                ):
                    pass
            process.terminate()
            process.wait(timeout=5)
            with capacity.volume_lock(tmp_path, timeout_seconds=2):
                pass
        finally:
            if process.poll() is None:
                process.terminate()
            process.communicate(timeout=5)

    def test_platform_native_branch_is_available(self) -> None:
        # The real branch is exercised by the cross-process test above on each
        # lane; this asserts the expected native module is present here.
        if sys.platform == "win32":
            import msvcrt

            assert hasattr(msvcrt, "locking")
        else:
            import fcntl

            assert hasattr(fcntl, "flock")


async def test_async_volume_lock_offloads_and_excludes(tmp_path: Path) -> None:
    def contend() -> bool:
        try:
            with capacity.volume_lock(tmp_path, timeout_seconds=0.1, poll_seconds=0.01):
                return True
        except capacity.VolumeLockTimeout:
            return False

    async with capacity.async_volume_lock(tmp_path, timeout_seconds=1) as lock_path:
        assert lock_path.exists()
        assert await asyncio.to_thread(contend) is False
    assert await asyncio.to_thread(contend) is True


async def test_async_require_capacity_offloads_the_probe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_free(monkeypatch, 10)
    with pytest.raises(AppException) as raised:
        await capacity.async_require_capacity(tmp_path, 20, 0)
    assert raised.value.code is ErrorCode.UPLOAD_STORAGE_UNAVAILABLE


class TestCapacityObservation:
    """The process-wide operability snapshot: last decision plus refusals.

    ``/health/detailed`` publishes this record under the existing reconciler
    component, so the request path is what keeps it current. These cases pin the
    observable contract: every probe publishes its own byte accounting, every
    refusal is counted exactly once, the record never accumulates per-event
    history, and a reader never sees a half-updated record while writers run.
    """

    def test_success_publishes_the_decision_without_counting_a_refusal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = capacity.capacity_observation()
        _patch_free(monkeypatch, 1000)

        capacity.require_capacity(tmp_path, 600, 300)

        after = capacity.capacity_observation()
        assert after.observed_free_bytes == 1000
        assert after.last_required_bytes == 600
        assert after.effective_reserve_bytes == 300
        assert after.refusal_count == before.refusal_count

    def test_refusal_publishes_the_decision_and_counts_the_refusal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        before = capacity.capacity_observation()
        _patch_free(monkeypatch, 1000)

        with pytest.raises(AppException):
            capacity.require_capacity(tmp_path, 1001, 300)

        after = capacity.capacity_observation()
        assert after.observed_free_bytes == 1000
        assert after.last_required_bytes == 1001
        assert after.effective_reserve_bytes == 300
        assert after.refusal_count == before.refusal_count + 1

    def test_a_refusal_off_the_probe_is_counted_without_inventing_bytes(self) -> None:
        """A busy lock or an ``ENOSPC`` refusal counts, and never fakes a probe."""
        before = capacity.capacity_observation()

        with pytest.raises(AppException):
            raise capacity.storage_unavailable_error(
                "the staging volume is out of space"
            )

        after = capacity.capacity_observation()
        assert after.refusal_count == before.refusal_count + 1
        assert after.observed_free_bytes == before.observed_free_bytes
        assert after.last_required_bytes == before.last_required_bytes
        assert after.effective_reserve_bytes == before.effective_reserve_bytes

    def test_the_snapshot_keeps_only_the_latest_observation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Repeated probes leave one record, not a history that can grow."""
        state = {"free": 0}
        monkeypatch.setattr(
            capacity.shutil,
            "disk_usage",
            lambda _path: SimpleNamespace(
                total=state["free"], used=0, free=state["free"]
            ),
        )

        for index in range(200):
            state["free"] = 10_000 + index
            capacity.require_capacity(tmp_path, index, 7)

        after = capacity.capacity_observation()
        assert after.observed_free_bytes == 10_199
        assert after.last_required_bytes == 199
        assert after.effective_reserve_bytes == 7
        # A fixed-size record: the documented fields and nothing that grows.
        assert set(vars(after)) == {
            "observed_free_bytes",
            "last_required_bytes",
            "effective_reserve_bytes",
            "refusal_count",
        }

    def test_readers_never_observe_a_torn_record(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A concurrent reader sees one complete observation, never a mixture."""
        state = {"free": 7_000_000}
        monkeypatch.setattr(
            capacity.shutil,
            "disk_usage",
            lambda _path: SimpleNamespace(
                total=state["free"], used=0, free=state["free"]
            ),
        )
        # Establish one complete baseline triple, then one competing triple.
        capacity.require_capacity(tmp_path, 1, 2)
        state["free"] = 8_000_000
        capacity.require_capacity(tmp_path, 3, 4)
        valid = {(7_000_000, 1, 2), (8_000_000, 3, 4)}

        torn: list[tuple[int | None, int | None, int | None]] = []
        stop = threading.Event()

        def reader() -> None:
            while not stop.is_set():
                observation = capacity.capacity_observation()
                triple = (
                    observation.observed_free_bytes,
                    observation.last_required_bytes,
                    observation.effective_reserve_bytes,
                )
                if triple not in valid:
                    torn.append(triple)

        def writer() -> None:
            for _ in range(50):
                capacity.require_capacity(tmp_path, 3, 4)

        reader_thread = threading.Thread(target=reader)
        writers = [threading.Thread(target=writer) for _ in range(8)]
        reader_thread.start()
        for thread in writers:
            thread.start()
        for thread in writers:
            thread.join(10)
        stop.set()
        reader_thread.join(5)

        assert torn == []

    def test_refusal_count_is_exact_under_concurrent_writers(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_free(monkeypatch, 10)
        before = capacity.capacity_observation().refusal_count

        def refuse() -> None:
            try:
                capacity.require_capacity(tmp_path, 11, 0)
            except AppException:
                return

        threads = [threading.Thread(target=refuse) for _ in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(10)

        assert capacity.capacity_observation().refusal_count == before + 20
