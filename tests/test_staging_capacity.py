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
from contextlib import contextmanager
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
            "staged_bytes",
            "budget_bytes",
            "budget_reserved_bytes",
            "budget_refusal_count",
            "budget_probe_failures",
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


def _budget_config(root: Path, *, budget: int, log_file: str | None = None):
    """A minimal settings shape for the counter/walk/reservation helpers."""
    from types import SimpleNamespace

    return SimpleNamespace(
        upload=SimpleNamespace(
            data_volume_budget_bytes=budget,
            temp_dir=str(root),
            max_file_size_mb=100,
        ),
        managed_batch=SimpleNamespace(
            max_attempts=3,
            max_intermediate_bytes=128,
            max_members=64,
        ),
        logging=SimpleNamespace(log_file=log_file, file_retention_bytes=60),
        per_batch_ceiling_bytes=512,
    )


class TestStagedCounterAndWalk:
    """The shared counter, the accounting walk and the correction rules."""

    def _plant(self, root: Path) -> None:
        (root / "batches" / "b1" / "originals").mkdir(parents=True)
        (root / "batches" / "b1" / "originals" / "a.csv").write_bytes(b"0123456789")
        gen = root / "batches" / "b1" / "generations" / "1" / "token"
        gen.mkdir(parents=True)
        (gen / "part.parquet").write_bytes(b"x" * 20)
        (root / "legacy.csv").write_bytes(b"12345")
        user = root / "users" / "3f2a6c1e-4b7d-4e0a-9d2f-8c5b1a7e6f30"
        user.mkdir(parents=True)
        (user / "upload_1.csv.gz").write_bytes(b"abcdefg")
        (root / "batch_locks").mkdir()
        (root / "batch_locks" / "b1.lock").write_bytes(b"x")
        (root / capacity.VOLUME_LOCK_FILE_NAME).write_bytes(b"x")
        (root / capacity.STAGED_COUNTER_FILE_NAME).write_bytes(b"999")

    def test_walk_sums_artefacts_and_excludes_bookkeeping_and_logs(
        self, tmp_path: Path
    ) -> None:
        self._plant(tmp_path)
        log_dir = tmp_path / "logs"
        log_dir.mkdir()
        log_file = log_dir / "app.log"
        log_file.write_bytes(b"L" * 30)

        usage = capacity.staged_usage(
            tmp_path, log_file=str(log_file), entry_budget=10_000, seconds_budget=5
        )

        assert usage is not None
        assert usage.artefact_bytes == 10 + 20 + 5 + 7
        assert usage.log_bytes == 30
        assert usage.total_bytes == 72

    def test_a_foreign_users_directory_is_not_counted(self, tmp_path: Path) -> None:
        """Only UUID-named residences are owned; a foreign dir is ignored."""
        self._plant(tmp_path)
        foreign = tmp_path / "users" / "foo"
        foreign.mkdir()
        (foreign / "keep.csv").write_bytes(b"zz")

        usage = capacity.staged_usage(tmp_path, entry_budget=10_000, seconds_budget=5)

        assert usage is not None
        assert usage.artefact_bytes == 10 + 20 + 5 + 7

    def test_walk_skips_a_symlinked_file(self, tmp_path: Path) -> None:
        """A symlink is never counted, nor followed (container lane)."""
        self._plant(tmp_path)
        outside = tmp_path / "outside" / "target.csv"
        outside.parent.mkdir()
        outside.write_bytes(b"z" * 99)
        link = tmp_path / "batches" / "b1" / "originals" / "link.csv"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            pytest.skip("symlink creation is unavailable on this host")

        usage = capacity.staged_usage(tmp_path, entry_budget=10_000, seconds_budget=5)

        assert usage is not None
        assert usage.artefact_bytes == 10 + 20 + 5 + 7

    def test_walk_entry_budget_covers_the_planning_trees(self) -> None:
        """The derived entry budget covers the default and B07 planning trees."""
        from types import SimpleNamespace

        def config(ceiling: int, intermediate: int) -> SimpleNamespace:
            return SimpleNamespace(
                upload=SimpleNamespace(
                    data_volume_budget_bytes=53_687_091_200,
                    temp_dir=str(Path.cwd()),
                    max_file_size_mb=100,
                ),
                managed_batch=SimpleNamespace(
                    max_attempts=3,
                    max_intermediate_bytes=intermediate,
                    max_members=64,
                ),
                logging=SimpleNamespace(log_file=None, file_retention_bytes=0),
                per_batch_ceiling_bytes=ceiling,
            )

        default_budget = capacity.walk_entry_budget(config(939_524_096, 134_217_728))
        b07_budget = capacity.walk_entry_budget(config(6_845_104_128, 2_147_483_648))

        assert default_budget >= 1_400_000
        assert b07_budget >= 2_700_000

    def test_reserved_log_bytes_containment(self, tmp_path: Path) -> None:
        """L is the family ceiling only when the log resolves inside the root."""
        config = _budget_config(
            tmp_path, budget=1_000_000, log_file=str(tmp_path / "logs" / "app.log")
        )
        assert capacity.reserved_log_bytes(config, tmp_path) == 60

        config.logging.log_file = str(tmp_path.parent / "outside.log")
        assert capacity.reserved_log_bytes(config, tmp_path) == 0

        config.logging.log_file = None
        assert capacity.reserved_log_bytes(config, tmp_path) == 0

    def test_a_free_space_refusal_leaves_the_budget_counter_flat(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """S1: the free-space refusal advances refusal_count only."""
        _patch_free(monkeypatch, 1000)
        before = capacity.capacity_observation()

        with pytest.raises(AppException):
            capacity.require_capacity(tmp_path, 1001, 0)

        after = capacity.capacity_observation()
        assert after.refusal_count == before.refusal_count + 1
        assert after.budget_refusal_count == before.budget_refusal_count

    def test_a_measurement_preserves_the_last_reservation(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A tick/startup rewrite must not collapse budget_reserved_bytes to L."""
        _patch_free(monkeypatch, 10_000)
        config = _budget_config(tmp_path, budget=10_000)
        capacity.require_capacity(
            tmp_path,
            1,
            0,
            budget_bytes=10_000,
            staged_bytes=100,
            reservation_bytes=300,
            log_bytes=40,
        )
        before = capacity.capacity_observation()

        capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=10_000, seconds_budget=5
        )

        after = capacity.capacity_observation()
        assert after.budget_reserved_bytes == before.budget_reserved_bytes == 340
        assert after.budget_bytes == 10_000

    def test_publish_does_not_erase_an_inflight_charge(
        self, tmp_path: Path
    ) -> None:
        """F-01: a charge-before-write in flight must not be lowered away."""
        self._plant(tmp_path)
        capacity.rewrite_staged_bytes(tmp_path, 42)
        config = _budget_config(tmp_path, budget=1_000_000)
        charged = threading.Event()
        allow_write = threading.Event()

        def writer() -> None:
            with capacity.volume_lock(tmp_path, timeout_seconds=10):
                capacity.charge_staged(tmp_path, 1000)
                charged.set()
                allow_write.wait(10)
                (tmp_path / "batches" / "b1" / "originals" / "inflight.csv").write_bytes(
                    b"x" * 1000
                )

        writer_thread = threading.Thread(target=writer)
        writer_thread.start()
        assert charged.wait(10)

        baseline_thread = threading.Thread(
            target=lambda: capacity.ensure_staged_baseline(
                tmp_path, config, entry_budget=100_000, seconds_budget=10
            )
        )
        baseline_thread.start()
        time.sleep(0.1)
        allow_write.set()
        writer_thread.join(10)
        baseline_thread.join(10)

        assert capacity.read_staged_bytes(tmp_path) >= 42 + 1000

    def test_w_transient_against_a_nearly_full_budget(self, tmp_path: Path) -> None:
        """W=1: an uncharged attempt can exceed B but is bounded by C_attempt."""
        config = _budget_config(tmp_path, budget=1_000_000)
        config.managed_batch.max_attempts = 3
        config.managed_batch.max_intermediate_bytes = 2000
        attempt_cap = 3 * 2000
        originals = 1000
        residue = attempt_cap // 2

        original = tmp_path / "batches" / "b1" / "originals" / "a.csv"
        original.parent.mkdir(parents=True)
        original.write_bytes(b"o" * originals)
        generation = tmp_path / "batches" / "b1" / "generations" / "1" / "t" / "p.parquet"
        generation.parent.mkdir(parents=True)
        generation.write_bytes(b"g" * residue)
        # The attempt charge did not land: the counter holds originals only.
        capacity.rewrite_staged_bytes(tmp_path, originals)
        budget = originals + residue - 1

        usage = capacity.staged_usage(tmp_path, entry_budget=100_000, seconds_budget=5)
        assert usage is not None
        assert usage.artefact_bytes == originals + residue
        assert usage.artefact_bytes > budget
        assert usage.artefact_bytes <= budget + attempt_cap

        published = capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=100_000, seconds_budget=5
        )
        assert published == originals + residue

        # Managed cleanup removes the residue; a fresh measurement restores the
        # normal <= B bound. The rewrite alone publishes the measured truth.
        generation.unlink()
        published_after_cleanup = capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=100_000, seconds_budget=5
        )
        assert published_after_cleanup == originals <= budget

    def test_a_busy_lock_probe_is_a_probe_failure_not_a_raw_timeout(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """R-1: a busy probe lock must not escape as a raw VolumeLockTimeout."""
        config = _budget_config(tmp_path, budget=1000)
        before = capacity.capacity_observation().budget_probe_failures

        @contextmanager
        def _busy(*_args, **_kwargs):
            raise capacity.VolumeLockTimeout("held elsewhere")
            yield  # pragma: no cover - the acquisition never yields

        monkeypatch.setattr(capacity, "volume_lock", _busy)

        capacity.ensure_usable_counter(tmp_path, config)

        assert (
            capacity.capacity_observation().budget_probe_failures
            == before + 1
        )

    def test_counter_reads_charges_decrements_and_clamps(self, tmp_path: Path) -> None:
        assert capacity.read_staged_bytes(tmp_path) == 0
        assert capacity.charge_staged(tmp_path, 11) == 11
        assert capacity.read_staged_bytes(tmp_path) == 11
        assert capacity.decrement_staged(tmp_path, 20) == 0
        assert capacity.read_staged_bytes(tmp_path) == 0
        assert capacity.rewrite_staged_bytes(tmp_path, 7) == 7
        assert capacity.read_staged_bytes(tmp_path) == 7

    def test_a_complete_walk_publishes_exactly_when_quiescent(
        self, tmp_path: Path
    ) -> None:
        self._plant(tmp_path)
        observed_before = capacity.read_staged_bytes(tmp_path)
        usage = capacity.staged_usage(tmp_path, entry_budget=10_000, seconds_budget=5)
        assert usage is not None

        published = capacity.publish_walk(tmp_path, usage, observed_before)

        assert published == usage.artefact_bytes

    def test_publish_raises_when_a_charge_interleaved(self, tmp_path: Path) -> None:
        self._plant(tmp_path)
        capacity.rewrite_staged_bytes(tmp_path, 50)
        usage = capacity.StagedUsage(artefact_bytes=10, log_bytes=0, total_bytes=10)

        published = capacity.publish_walk(tmp_path, usage, observed_before=0)

        assert published == 50

    def test_an_incomplete_walk_leaves_the_counter_and_records_a_probe_failure(
        self, tmp_path: Path
    ) -> None:
        self._plant(tmp_path)
        capacity.rewrite_staged_bytes(tmp_path, 999)
        config = _budget_config(tmp_path, budget=1_000_000)
        before_failures = capacity.capacity_observation().budget_probe_failures

        result = capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=2, seconds_budget=5
        )

        assert result is None
        assert capacity.read_staged_bytes(tmp_path) == 999
        assert (
            capacity.capacity_observation().budget_probe_failures
            == before_failures + 1
        )

        lowered = capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=10_000, seconds_budget=5
        )
        assert lowered == 10 + 20 + 5 + 7

    def test_restart_rewrites_the_same_truth(self, tmp_path: Path) -> None:
        self._plant(tmp_path)
        config = _budget_config(tmp_path, budget=1_000_000)
        first = capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=10_000, seconds_budget=5
        )
        second = capacity.ensure_staged_baseline(
            tmp_path, config, entry_budget=10_000, seconds_budget=5
        )
        assert first == second == 42

    def test_a_disabled_budget_reads_nothing(self, tmp_path: Path, monkeypatch) -> None:
        config = _budget_config(tmp_path, budget=0)
        capacity.rewrite_staged_bytes(tmp_path, 3)

        def _must_not_walk(*_args, **_kwargs):
            raise AssertionError("a disabled budget must not walk the tree")

        monkeypatch.setattr(capacity, "staged_usage", _must_not_walk)
        assert capacity.ensure_staged_baseline(tmp_path, config) == 3

    def test_preparing_reservation_is_the_attempt_cap(self, tmp_path: Path) -> None:
        config = _budget_config(tmp_path, budget=1_000_000)
        assert capacity.preparing_reservation(1, config) == 3 * 128
        assert capacity.preparing_reservation(0, config) == 0

    async def test_unreadable_count_returns_the_running_maximum(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        try:
            import magic  # noqa: F401  (the service module imports libmagic)
        except ImportError:
            pytest.skip("libmagic is unavailable on this host")
        from mkobi.services import ingestion_batch_service as service_module

        monkeypatch.setattr(service_module, "_LAST_PREPARING_ROWS", 0)
        before = capacity.capacity_observation().budget_probe_failures

        async def _three(self, _db):
            return 3

        monkeypatch.setattr(
            service_module.IngestionBatchRepository, "count_preparing", _three
        )
        assert await service_module.preparing_batch_count(object()) == 3

        async def _boom(self, _db):
            raise RuntimeError("count unavailable")

        monkeypatch.setattr(
            service_module.IngestionBatchRepository, "count_preparing", _boom
        )
        assert await service_module.preparing_batch_count(object()) == 3

        async def _one(self, _db):
            return 1

        monkeypatch.setattr(
            service_module.IngestionBatchRepository, "count_preparing", _one
        )
        assert await service_module.preparing_batch_count(object()) == 1

        # A second fault must fall back to the running maximum (3), not the
        # latest successful drop (1), or the reservation could under-count.
        monkeypatch.setattr(
            service_module.IngestionBatchRepository, "count_preparing", _boom
        )
        assert await service_module.preparing_batch_count(object()) == 3
        assert (
            capacity.capacity_observation().budget_probe_failures == before + 2
        )
