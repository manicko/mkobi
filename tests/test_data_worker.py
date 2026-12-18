"""Tests for data worker background functions."""

import asyncio
import os
import threading
from collections.abc import Callable
from contextlib import ExitStack
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import polars as pl
import pytest
from redis.exceptions import RedisError
from sqlalchemy.exc import DBAPIError

from mkobi.core.reconciler_lease import (
    HEARTBEAT_KEY,
    HOLDER_KEY,
    LEASE_KEY,
    MAX_OPERATION_ERROR_CATEGORY_LENGTH,
    ReconcilerLease,
    ReconcilerStatus,
)
from mkobi.db.advisory_lock import LOCK_TIMEOUT_SQLSTATE
from mkobi.models.data import ProcessingConfig
from mkobi.models.enums import (
    AggregationFunctionEnum,
    FilterType,
    LeaseAcquisitionResult,
    ProcessingStatus,
    ReconcilerLeaseState,
    ReconcilerOperation,
)
from mkobi.models.types import ProcessingSettingsModel
from mkobi.services.file_cleanup import CleanupResult
from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler
from mkobi.utils.exceptions import AppException, ErrorCode
from mkobi.workers.data_worker import (
    DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES,
    _durable_failure_message,
    _map_processing_error_to_code,
    _store_aggregates,
    _update_processing_log_status,
    _validate_processing_config,
    cleanup_stale_processing_logs,
    mark_orphaned_uploaded_logs_failed,
    process_csv_background,
    start_stale_processing_cleanup_task,
)
from tests.template_release_support import THEISS_RELEASE_ID


def test_the_harness_volume_budget_is_still_zero_after_earlier_modules() -> None:
    """The volume budget is a harness constant that no module may leave raised.

    ``tests/test_config.py`` raises ``UPLOAD__DATA_VOLUME_BUDGET_BYTES`` to its
    guarded-tier value for its own cases. A raw ``os.environ`` write there once
    survived that module's teardown, so this module's reconciler took the
    budgeted sweep path and the stubs below raised ``TypeError`` on every tick -
    the six pressure-looking failures, a 135/s traceback storm and the OOM.
    The fixture now restores through ``monkeypatch``; this assertion is the
    post-condition and has teeth exactly in a mixed session, because a selected
    run starts from the harness value.
    """
    import os

    from mkobi.config import get_config

    assert os.environ.get("UPLOAD__DATA_VOLUME_BUDGET_BYTES") == "0"
    assert get_config().upload.data_volume_budget_bytes == 0


class FakeAsyncRedis:
    """Minimal in-memory async Redis double for lease tests.

    Implements only the commands the lease uses (``set`` with ``nx``/``ex`` and
    server-side ``eval``) plus a ``ttls`` map so ownership and TTL behaviour can
    be asserted directly. Setting ``fail_mode`` makes every command raise, which
    models an unreachable Redis.
    """

    def __init__(self) -> None:
        self._data: dict[str, str] = {}
        self._ttls: dict[str, int] = {}
        self.fail_mode = False
        self.closed = False
        self.eval_calls = 0

    def _check(self) -> None:
        if self.fail_mode:
            raise OSError("redis unavailable")

    async def set(self, key, value, nx=False, ex=None):
        self._check()
        if nx and key in self._data:
            return None
        self._data[key] = value
        if ex is not None:
            self._ttls[key] = ex
        return True

    async def get(self, key):
        self._check()
        return self._data.get(key)

    async def eval(self, script, numkeys, *args):
        self._check()
        self.eval_calls += 1
        keys = args[:numkeys]
        argv = args[numkeys:]
        if "DEL" in script:
            # release: token-checked, then delete lease, holder and heartbeat.
            if self._data.get(keys[0]) != argv[0]:
                return 0
            for key in keys:
                self._data.pop(key, None)
                self._ttls.pop(key, None)
            return 1
        if "EXISTS" in script:
            # renew: extend the lease, (re)bind the holder id (a token match
            # proves ownership), and extend the heartbeat only when it already
            # belongs to this replica.
            lease_key, holder_key, heartbeat_key = keys
            if self._data.get(lease_key) != argv[0]:
                return 0
            self._ttls[lease_key] = int(argv[1])
            previous_owner = self._data.get(holder_key)
            self._data[holder_key] = argv[2]
            self._ttls[holder_key] = int(argv[1])
            if previous_owner == argv[2] and heartbeat_key in self._data:
                self._ttls[heartbeat_key] = int(argv[3])
            return 1
        # heartbeat: owner-checked write of the aggregate payload.
        holder_key, heartbeat_key = keys
        if self._data.get(holder_key) != argv[0]:
            return 0
        self._data[heartbeat_key] = argv[1]
        self._ttls[heartbeat_key] = int(argv[2])
        return 1

    async def aclose(self) -> None:
        self.closed = True

    def expire_ttl(self, key=LEASE_KEY) -> None:
        """Simulate the key's TTL lapsing."""
        self._data.pop(key, None)
        self._ttls.pop(key, None)


async def _instant_sleep(_seconds: float) -> None:
    """Test time source: yields to the event loop without waiting."""
    await asyncio.sleep(0)


async def _run_for(ticks: int) -> None:
    """Yield the event loop a fixed number of times."""
    for _ in range(ticks):
        await asyncio.sleep(0.005)


async def _run_until(predicate, ticks: int = 200) -> bool:
    """Yield until ``predicate`` is true or the tick budget runs out."""
    for _ in range(ticks):
        if predicate():
            return True
        await asyncio.sleep(0.005)
    return predicate()


async def _stop_task(task) -> None:
    """Cancel a loop task and join it."""
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


class _VirtualClock:
    """Deterministic time source: nothing sleeps in real time.

    A future is registered for every sleep and only resolved when the driver
    advances virtual time to its deadline, so renewal and work interleave as
    they would against a real clock.
    """

    def __init__(self) -> None:
        self.now = 0.0
        self._waiters: list[tuple[float, asyncio.Future[None]]] = []

    async def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            await asyncio.sleep(0)
            return
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append((self.now + seconds, future))
        try:
            await future
        except asyncio.CancelledError:
            self._waiters = [
                waiter for waiter in self._waiters if waiter[1] is not future
            ]
            raise

    def pending(self) -> bool:
        return bool(self._waiters)

    def advance(self) -> bool:
        """Jump to the earliest deadline and wake every sleeper due by then."""
        if not self._waiters:
            return False
        deadline = min(deadline for deadline, _ in self._waiters)
        self.now = deadline
        due = [waiter for waiter in self._waiters if waiter[0] <= deadline]
        self._waiters = [waiter for waiter in self._waiters if waiter[0] > deadline]
        for _, future in due:
            if not future.done():
                future.set_result(None)
        return True


async def _drive_clock_until(
    clock: _VirtualClock, predicate, max_steps: int = 20000
) -> bool:
    """Yield and advance the virtual clock until ``predicate`` holds.

    Several yields are given before each advance so every participant has had a
    chance to register its next wake-up; advancing the moment a single sleeper
    exists would let one task's long wait overtake another task's shorter one.
    """
    idle = 0
    for _ in range(max_steps):
        if predicate():
            return True
        await asyncio.sleep(0)
        idle += 1
        if idle < 10:
            continue
        clock.advance()
        idle = 0
    return predicate()


class _ExpiringRedis(FakeAsyncRedis):
    """Fake Redis whose TTLs actually lapse as virtual time advances.

    ``expired_observed`` counts every access that found the key already gone,
    which is what proves a renewal kept ownership rather than simply re-electing
    after a lapse; ``renewals`` counts successful compare-and-expires.
    """

    def __init__(self, clock: _VirtualClock) -> None:
        super().__init__()
        self.clock = clock
        self._expiries: dict[str, float] = {}
        self.expired_observed = 0
        self.renewals = 0

    def _expire_if_due(self, key: str) -> None:
        deadline = self._expiries.get(key)
        if deadline is not None and self.clock.now >= deadline:
            self.expired_observed += 1
            self._data.pop(key, None)
            self._expiries.pop(key, None)

    async def set(self, key, value, nx=False, ex=None):
        self._check()
        self._expire_if_due(key)
        if nx and key in self._data:
            return None
        self._data[key] = value
        if ex is not None:
            self._expiries[key] = self.clock.now + ex
        return True

    async def get(self, key):
        self._check()
        self._expire_if_due(key)
        return self._data.get(key)

    async def eval(self, script, numkeys, *args):
        self._check()
        self.eval_calls += 1
        keys = args[:numkeys]
        argv = args[numkeys:]
        self._expire_if_due(keys[0])
        if "DEL" in script:
            # release: token-checked, then delete lease, holder and heartbeat.
            if self._data.get(keys[0]) != argv[0]:
                return 0
            for key in keys:
                self._data.pop(key, None)
                self._expiries.pop(key, None)
            return 1
        if "EXISTS" in script:
            # renew: extend the lease, (re)bind the holder id (a token match
            # proves ownership), and extend the heartbeat only when it already
            # belongs to this replica.
            lease_key, holder_key, heartbeat_key = keys
            if self._data.get(lease_key) != argv[0]:
                return 0
            self.renewals += 1
            self._data[lease_key] = argv[0]
            self._expiries[lease_key] = self.clock.now + int(argv[1])
            previous_owner = self._data.get(holder_key)
            self._data[holder_key] = argv[2]
            self._expiries[holder_key] = self.clock.now + int(argv[1])
            if previous_owner == argv[2] and heartbeat_key in self._data:
                self._expiries[heartbeat_key] = self.clock.now + int(argv[3])
            return 1
        # heartbeat: owner-checked write of the aggregate payload.
        holder_key, heartbeat_key = keys
        if self._data.get(holder_key) != argv[0]:
            return 0
        self._data[heartbeat_key] = argv[1]
        self._expiries[heartbeat_key] = self.clock.now + int(argv[2])
        return 1


class _WorkUnitRecorder:
    """Deterministic doubles for every unit of work one reconciler tick runs.

    Entered as a context manager, it patches the three module-level sweeps and
    the managed reconciler factory, so the loop never opens a database session
    or touches the filesystem and the counters record exactly what it
    dispatched. ``sweep_hook`` and ``sweep_error`` let a test model a long unit
    or a unit that fails once; ``file_hook`` does the same for the filesystem
    sweep, which runs on a worker thread and is therefore the only unit a test
    can park independently of the event loop.
    """

    def __init__(self) -> None:
        self.sweeps = 0
        self.orphans = 0
        self.files = 0
        self.managed_ticks = 0
        self.managed_candidates = 0
        self.sweep_hook = None
        self.sweep_error = None
        self.file_hook: Callable[[], None] | None = None
        self._stack = ExitStack()

    def _snapshot(self) -> tuple[int, int, int, int]:
        return (self.sweeps, self.orphans, self.files, self.managed_ticks)

    async def _sweep(self, timeout_minutes=5, session=None):
        if self.sweep_hook is not None:
            await self.sweep_hook()
        if self.sweep_error is not None:
            error, self.sweep_error = self.sweep_error, None
            raise error
        self.sweeps += 1
        return 0

    async def _orphan_sweep(self, timeout_minutes=None, session=None):
        self.orphans += 1
        return 0

    def _file_sweep(self, max_age_hours=None):
        if self.file_hook is not None:
            self.file_hook()
        self.files += 1
        return CleanupResult()

    def _make_reconciler(self):
        recorder = self

        class _Reconciler:
            async def tick(self, maker=None, should_continue=None, *, status=None):
                recorder.managed_ticks += 1
                for _ in range(3):
                    if should_continue is not None and not should_continue():
                        break
                    recorder.managed_candidates += 1
                return 0, 0

        return _Reconciler()

    def __enter__(self) -> "_WorkUnitRecorder":
        self._stack.enter_context(
            patch(
                "mkobi.workers.data_worker.cleanup_stale_processing_logs",
                new=self._sweep,
            )
        )
        self._stack.enter_context(
            patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=self._orphan_sweep,
            )
        )
        self._stack.enter_context(
            patch(
                "mkobi.workers.data_worker.cleanup_stale_temp_files",
                new=self._file_sweep,
            )
        )
        self._stack.enter_context(
            patch(
                "mkobi.services.ingestion_batch_reconciliation.IngestionBatchReconciler",
                new=self._make_reconciler,
            )
        )
        return self

    def __exit__(self, *exc_info) -> None:
        self._stack.__exit__(*exc_info)


@pytest.mark.asyncio
class TestReconcilerLoop:
    """Lease-guarded behaviour of the stale-processing reconciler loop."""

    @pytest.fixture
    def status(self):
        return ReconcilerStatus()

    @pytest.fixture
    def sweep_recorder(self):
        """Sweep double plus its call recorder.

        Patches the module-level ``cleanup_stale_processing_logs``, the
        legacy-delivery settlement sweep and the temp-file sweep for the whole
        fixture lifetime, so the loop never opens a real database session, never
        touches the broker through the settlement path and never touches a real
        upload directory, and the tick behaviour is deterministic. The loop is
        driven with ``interval_seconds=0`` (a real, yielding ``asyncio.sleep(0)``)
        rather than by patching ``asyncio.sleep`` - patching that attribute is
        global to the ``asyncio`` module and would also neutralise the test's own
        yields.
        """
        calls: list[int] = []
        settlements: list[int] = []

        async def sweep(timeout_minutes=5, session=None):
            calls.append(len(calls))
            return 0

        async def settlement_sweep(*, status=None, session=None, now=None):
            settlements.append(len(settlements))
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            return CleanupResult()

        with (
            patch("mkobi.workers.data_worker.cleanup_stale_processing_logs", new=sweep),
            patch(
                "mkobi.workers.data_worker.settle_abandoned_legacy_deliveries",
                new=settlement_sweep,
            ),
            patch("mkobi.workers.data_worker.cleanup_stale_temp_files", new=file_sweep),
        ):
            yield calls

    @pytest.fixture
    def reconciler_recorder(self):
        """All four reconciler sweeps patched together, with per-sweep recorders.

        ``PB-13`` moved the orphan reclamation onto the periodic loop, FAB-4
        moved the temp-file sweep there too and B07 added the legacy-delivery
        settlement sweep, so the sweeps must be observed together: an assertion
        that one ran is not an assertion that another did. All are patched for
        the whole fixture lifetime so the loop never opens a real database
        session, never opens a broker client through the settlement path and
        never touches a real upload directory.
        """
        sweeps: list[int] = []
        orphans: list[int] = []
        settlements: list[int] = []
        files: list[int] = []

        async def sweep(timeout_minutes=5, session=None):
            sweeps.append(len(sweeps))
            return 0

        async def orphan_sweep(timeout_minutes=None, session=None):
            orphans.append(len(orphans))
            return 0

        async def settlement_sweep(*, status=None, session=None, now=None):
            settlements.append(len(settlements))
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            files.append(len(files))
            return CleanupResult()

        with patch(
            "mkobi.workers.data_worker.cleanup_stale_processing_logs", new=sweep
        ):
            with patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ):
                with patch(
                    "mkobi.workers.data_worker.settle_abandoned_legacy_deliveries",
                    new=settlement_sweep,
                ):
                    with patch(
                        "mkobi.workers.data_worker.cleanup_stale_temp_files",
                        new=file_sweep,
                    ):
                        yield sweeps, orphans, settlements, files

    async def _run_for(self, ticks: int) -> None:
        """Drive the zero-interval loop forward by yielding the event loop.

        A real (tiny) timer rather than a bare ``sleep(0)``: the loop's own
        ``await`` competes with the test's, so a fixed number of zero-delay
        yields is not enough to guarantee a tick per yield.
        """
        for _ in range(ticks):
            await asyncio.sleep(0.005)

    async def _run_until(self, predicate, ticks: int = 200) -> bool:
        """Yield until ``predicate`` is true or the tick budget runs out."""
        for _ in range(ticks):
            if predicate():
                return True
            await asyncio.sleep(0.005)
        return predicate()

    async def _wait_thread_event(self, event, ticks: int = 200) -> bool:
        """Yield until a thread-side ``threading.Event`` is set, or give up.

        The sweep doubles below park inside the worker thread, so the test must
        wait from the event loop without blocking it: a plain ``event.wait()``
        here would freeze the very loop the assertions are about.
        """
        for _ in range(ticks):
            if event.is_set():
                return True
            await asyncio.sleep(0.005)
        return event.is_set()

    async def _stop(self, task) -> None:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    async def test_two_contenders_exactly_one_sweeps(self, status, sweep_recorder):
        """Two independent contenders: exactly one wins and only it sweeps."""
        client = FakeAsyncRedis()
        winner_lease = ReconcilerLease(client)
        loser_lease = ReconcilerLease(client)

        contender_results: list[LeaseAcquisitionResult] = [
            await winner_lease.acquire(),
            await loser_lease.acquire(),
        ]
        assert contender_results.count(LeaseAcquisitionResult.ACQUIRED) == 1
        assert winner_lease.is_holder
        assert not loser_lease.is_holder

        # The winner's loop sweeps.
        winner_task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0, lease=winner_lease, status=status
            )
        )
        try:
            assert await self._run_until(lambda: bool(sweep_recorder))
            assert status.lease_state == ReconcilerLeaseState.HOLDER
        finally:
            await self._stop(winner_task)

        # Start the loser against the still-held key with a clean recorder. It
        # reaches Redis but never owns the lease, so it must not sweep at all.
        sweep_recorder.clear()
        loser_task = asyncio.create_task(
            start_stale_processing_cleanup_task(interval_seconds=0, lease=loser_lease)
        )
        try:
            await self._run_for(60)
            assert sweep_recorder == [], "NOT_ACQUIRED must not sweep"
        finally:
            await self._stop(loser_task)

    async def test_recovery_after_holder_loss(self, status, sweep_recorder):
        """After the holder's lease lapses, another contender acquires - the loop is not wedged."""
        client = FakeAsyncRedis()
        first_lease = ReconcilerLease(client)
        second_lease = ReconcilerLease(client)

        assert await first_lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        assert await second_lease.acquire() == LeaseAcquisitionResult.NOT_ACQUIRED

        # Holder stops renewing; after the TTL the key is gone and the second
        # contender wins on its next attempt.
        client.expire_ttl()
        assert await second_lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0, lease=second_lease, status=status
            )
        )
        try:
            assert await self._run_until(lambda: bool(sweep_recorder))
            assert sweep_recorder, "recovered holder must sweep"
        finally:
            await self._stop(task)

    async def test_not_acquired_skips_but_unreachable_sweeps(
        self, status, sweep_recorder
    ):
        """The ruling: NOT_ACQUIRED skips the sweep, UNREACHABLE sweeps - as a pair."""
        # They are distinct values; the forbidden collapse cannot happen.
        assert LeaseAcquisitionResult.NOT_ACQUIRED != LeaseAcquisitionResult.UNREACHABLE

        holder_client = FakeAsyncRedis()
        assert (
            await ReconcilerLease(holder_client).acquire()
            == LeaseAcquisitionResult.ACQUIRED
        )

        # Share the held key with a contender that will reach Redis and lose.
        contender_lease = ReconcilerLease(holder_client)
        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0, lease=contender_lease, status=status
            )
        )
        try:
            await self._run_for(60)
            assert sweep_recorder == [], "NOT_ACQUIRED must not sweep"
            assert status.lease_state == ReconcilerLeaseState.NOT_HOLDER
        finally:
            await self._stop(task)

        # Now make Redis unreachable: the loop must fail open and sweep.
        unreachable_client = FakeAsyncRedis()
        unreachable_client.fail_mode = True
        unprotected_status = ReconcilerStatus()

        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0,
                lease=ReconcilerLease(unreachable_client),
                status=unprotected_status,
            )
        )
        try:
            assert await self._run_until(lambda: bool(sweep_recorder))
            assert sweep_recorder, "UNREACHABLE must fail open and sweep"
            assert unprotected_status.lease_state == ReconcilerLeaseState.UNPROTECTED
        finally:
            await self._stop(task)

    async def test_renewal_failure_does_not_kill_loop(self, status, sweep_recorder):
        """Consecutive renewal failures: the sweep count still increments and the task lives."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        # Elect this replica before the failure is injected, so the case under
        # test is renewal, not the initial acquisition.
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        with patch.object(lease, "renew", new=AsyncMock(return_value=False)):
            # A failed renewal re-elects with ``SET NX``. Leaving that probe
            # reachable lets this replica re-take its own key and legitimately
            # republish ``HOLDER``, so waiting for ``UNPROTECTED`` would be a
            # race rather than a fail-open proof. Make only the re-election
            # unreachable: ``renew_or_reelect`` then takes its documented
            # Redis-error branch and returns ``UNPROTECTED`` on every attempt.
            with patch.object(
                client,
                "set",
                new=AsyncMock(side_effect=RedisError("redis unavailable")),
            ):
                task = asyncio.create_task(
                    start_stale_processing_cleanup_task(
                        interval_seconds=0,
                        lease=lease,
                        status=status,
                        sleep=_instant_sleep,
                    )
                )
                try:
                    # A large budget only bounds a failure: `_run_until` returns
                    # as soon as the predicate holds, so a green run costs
                    # nothing extra, while a full-suite load spike cannot turn
                    # the wait into a false negative.
                    assert await self._run_until(
                        lambda: len(sweep_recorder) >= 3, ticks=4000
                    )
                    assert len(sweep_recorder) >= 3, (
                        "sweep must keep running after renewal failure"
                    )
                    assert not task.done(), "renewal failure must not kill the loop"
                    assert await self._run_until(
                        lambda: status.lease_state == ReconcilerLeaseState.UNPROTECTED,
                        ticks=4000,
                    ), "renewal failure must publish the fail-open state"
                    assert status.lease_state == ReconcilerLeaseState.UNPROTECTED
                finally:
                    await self._stop(task)

    async def test_unexpected_lease_error_fails_open_and_is_marked(
        self, status, sweep_recorder
    ):
        """A non-Redis exception in the lease stage fails open and is marked.

        The marker stores only the exception class name, so plan 10 can tell "the
        lease code raised" apart from the deliberate Redis-unreachable fail-open.
        """
        lease = ReconcilerLease(FakeAsyncRedis())

        with patch.object(
            lease, "acquire", new=AsyncMock(side_effect=RuntimeError("lease boom"))
        ):
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0, lease=lease, status=status
                )
            )
            try:
                assert await self._run_until(lambda: bool(sweep_recorder))
                assert sweep_recorder, (
                    "an unexpected lease-stage error must still sweep (fail open)"
                )
                assert status.lease_state == ReconcilerLeaseState.UNPROTECTED
                assert status.lease_error_category == "RuntimeError"
            finally:
                await self._stop(task)

    async def test_redis_unreachable_fail_open_leaves_no_lease_error_marker(
        self, status, sweep_recorder
    ):
        """The deliberate UNREACHABLE fail-open is not reported as a lease error.

        The marker must stay ``None`` so the two ``UNPROTECTED`` causes remain
        distinguishable on the snapshot.
        """
        client = FakeAsyncRedis()
        client.fail_mode = True

        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0, lease=ReconcilerLease(client), status=status
            )
        )
        try:
            assert await self._run_until(lambda: bool(sweep_recorder))
            assert sweep_recorder, "UNREACHABLE must fail open and sweep"
            assert status.lease_state == ReconcilerLeaseState.UNPROTECTED
            assert status.lease_error_category is None
        finally:
            await self._stop(task)

    async def test_lost_lease_returns_to_election_and_stops_sweeping(
        self, status, sweep_recorder
    ):
        """After the lease is taken by another replica, the loop re-elects and stops.

        Regression guard for the never-re-entering latch. The lease is held, then
        a foreign replica replaces the key and this replica's renewal fails
        (``renew`` -> False). The loop must resolve whether it still owns the
        lease: since it does not, it must stop sweeping and report ``NOT_HOLDER``
        instead of sweeping unprotected forever while believing it is the holder.
        """
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0,
                lease=lease,
                status=status,
                sleep=_instant_sleep,
            )
        )
        try:
            # Let it take at least one real tick as the holder.
            assert await self._run_until(lambda: bool(sweep_recorder))

            # Another replica now owns the key, and this replica's renew fails.
            client._data[LEASE_KEY] = "foreign-token"
            with patch.object(lease, "renew", new=AsyncMock(return_value=False)):
                assert await self._run_until(
                    lambda: status.lease_state == ReconcilerLeaseState.NOT_HOLDER
                ), "the loop must detect that it lost the lease"
                assert status.lease_state == ReconcilerLeaseState.NOT_HOLDER
                assert not lease.is_holder
                # From the moment it detected the loss it must stop sweeping.
                settled_sweeps = len(sweep_recorder)
                await self._run_for(40)
                assert len(sweep_recorder) == settled_sweeps, (
                    "a replica that lost the lease must stop sweeping"
                )
                assert not task.done()
        finally:
            await self._stop(task)

    async def test_zero_row_tick_still_updates_last_success(
        self, status, sweep_recorder, setup_test_database
    ):
        """A tick that marked 0 rows still advances last_success_at.

        The loop runs the real ``cleanup_stale_processing_logs`` (patched here)
        and the real ``mark_orphaned_uploaded_logs_failed``, which opens a
        database session through ``get_session()``. Requesting
        ``setup_test_database`` makes this test self-sufficient: the run
        database is created even when this module is selected alone, instead of
        relying on another test in the selection to create it.
        """
        assert status.last_success_at is None
        lease = ReconcilerLease(FakeAsyncRedis())

        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0, lease=lease, status=status
            )
        )
        try:
            assert await self._run_until(lambda: status.last_success_at is not None)
            assert status.last_success_at is not None
            assert status.last_swept_count == 0
            assert status.sweep_count >= 1
        finally:
            await self._stop(task)

    async def test_tick_publishes_files_failed_in_its_own_field(
        self, status, setup_test_database
    ):
        """The tick's ``files.failed`` reaches ``last_failed_count``, not the sweep.

        The temp-file sweep returns a real ``CleanupResult`` with a non-zero
        ``failed`` and some ``deleted``. The tick must carry the failure count
        in its own field while ``last_swept_count`` keeps its "disposed of"
        meaning -- the failure is never summed into it. The settlement sweep is
        patched so the tick cannot depend on a broker or on the cohort setting.
        """

        async def sweep(timeout_minutes=5, session=None):
            return 0

        async def orphan_sweep(timeout_minutes=None, session=None):
            return 0

        async def settlement_sweep(*, status=None, session=None, now=None):
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            return CleanupResult(deleted=2, failed=3)

        lease = ReconcilerLease(FakeAsyncRedis())
        with patch(
            "mkobi.workers.data_worker.cleanup_stale_processing_logs", new=sweep
        ):
            with patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ):
                with patch(
                    "mkobi.workers.data_worker.settle_abandoned_legacy_deliveries",
                    new=settlement_sweep,
                ):
                    with patch(
                        "mkobi.workers.data_worker.cleanup_stale_temp_files",
                        new=file_sweep,
                    ):
                        task = asyncio.create_task(
                            start_stale_processing_cleanup_task(
                                interval_seconds=0, lease=lease, status=status
                            )
                        )
                        try:
                            assert await self._run_until(
                                lambda: status.last_success_at is not None
                            )
                        finally:
                            await self._stop(task)

        assert status.last_failed_count == 3
        assert status.last_swept_count == 2

    async def test_orphan_sweep_runs_on_the_periodic_tick_not_only_at_boot(
        self, status, reconciler_recorder
    ):
        """PB-13: the orphan reclamation runs on the loop, repeatedly.

        The old pin asserted the marker ran once at boot. This replaces it: with
        the marker patched at loop scope and nothing at boot, the loop must call
        it on a tick - and more than once, which is what "not only at boot"
        actually means. FAB-4 adds the temp-file sweep to the same tick and B07
        adds the legacy-delivery settlement sweep, so both are asserted here too:
        all four sweeps ride one loop.
        """
        sweeps, orphans, settlements, files = reconciler_recorder
        lease = ReconcilerLease(FakeAsyncRedis())

        task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=0, lease=lease, status=status
            )
        )
        try:
            assert await self._run_until(lambda: len(orphans) >= 2), (
                "the orphan sweep must run on the periodic loop, not only at boot"
            )
            assert len(orphans) >= 2
            # The four sweeps ride the same tick: all ran, and the orphan,
            # settlement and temp-file sweeps not fewer times than the
            # PROCESSING sweep. The temp-file sweep now runs on a worker thread,
            # so its recorder entry can land just after the database sweeps of
            # the same tick; wait for it to catch up rather than snapshotting a
            # tick that is still in flight.
            assert sweeps, "the PROCESSING sweep must still run on the loop"
            assert len(orphans) >= len(sweeps)
            assert settlements, "the settlement sweep must run on the loop"
            assert len(settlements) >= len(sweeps)
            assert await self._run_until(lambda: len(files) >= len(sweeps)), (
                "the temp-file sweep must run on the loop, repeatedly"
            )
            assert files, "the temp-file sweep must run on the loop"
            assert len(files) >= len(sweeps)
        finally:
            await self._stop(task)

    async def test_orphan_sweep_is_skipped_for_a_non_holder(self):
        """PB-13 / D-05-I(a): a non-holder performs NEITHER sweep.

        This is the half of the old behaviour that changes: when Redis is
        reachable and another replica holds the lease, the orphan reclamation
        must not run here. The boot path did not sweep either (the loop is the
        only sweeper now), so a contender that loses the lease must leave all
        recorders empty.
        """
        holder_client = FakeAsyncRedis()
        assert (
            await ReconcilerLease(holder_client).acquire()
            == LeaseAcquisitionResult.ACQUIRED
        )

        sweeps: list[int] = []
        orphans: list[int] = []
        settlements: list[int] = []
        files: list[int] = []

        async def sweep(timeout_minutes=5, session=None):
            sweeps.append(len(sweeps))
            return 0

        async def orphan_sweep(timeout_minutes=None, session=None):
            orphans.append(len(orphans))
            return 0

        async def settlement_sweep(*, status=None, session=None, now=None):
            settlements.append(len(settlements))
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            files.append(len(files))
            return CleanupResult()

        contender_status = ReconcilerStatus()
        with patch(
            "mkobi.workers.data_worker.cleanup_stale_processing_logs", new=sweep
        ):
            with patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ):
                with patch(
                    "mkobi.workers.data_worker.settle_abandoned_legacy_deliveries",
                    new=settlement_sweep,
                ):
                    with patch(
                        "mkobi.workers.data_worker.cleanup_stale_temp_files",
                        new=file_sweep,
                    ):
                        task = asyncio.create_task(
                            start_stale_processing_cleanup_task(
                                interval_seconds=0,
                                lease=ReconcilerLease(holder_client),
                                status=contender_status,
                            )
                        )
                        try:
                            await self._run_for(60)
                            assert sweeps == [], (
                                "a non-holder must not run the PROCESSING sweep"
                            )
                            assert orphans == [], (
                                "a non-holder must not run the orphan sweep"
                            )
                            assert settlements == [], (
                                "a non-holder must not run the settlement sweep"
                            )
                            assert files == [], "a non-holder must not sweep temp files"
                            assert (
                                contender_status.lease_state
                                == ReconcilerLeaseState.NOT_HOLDER
                            )
                        finally:
                            await self._stop(task)

    async def test_one_failing_sweep_does_not_skip_the_others(self, status):
        """TOPO-204: an earlier failure must not skip the operations after it."""
        calls: list[str] = []

        async def failing_sweep(timeout_minutes=5, session=None):
            # The message carries a path-like value on purpose: it must never
            # reach the stored outcome.
            raise RuntimeError("db sweep failed at /tmp/secret-path")

        async def orphan_sweep(timeout_minutes=None, session=None):
            calls.append("orphan")
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            calls.append("files")
            return CleanupResult()

        async def managed_tick(self_, maker=None, should_continue=None, *, status=None):
            calls.append("managed")
            return (0, 0)

        lease = ReconcilerLease(FakeAsyncRedis())
        with patch(
            "mkobi.workers.data_worker.cleanup_stale_processing_logs",
            new=failing_sweep,
        ):
            with patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ):
                with patch(
                    "mkobi.workers.data_worker.cleanup_stale_temp_files",
                    new=file_sweep,
                ):
                    with patch.object(
                        IngestionBatchReconciler, "tick", new=managed_tick
                    ):
                        task = asyncio.create_task(
                            start_stale_processing_cleanup_task(
                                interval_seconds=0, lease=lease, status=status
                            )
                        )
                        try:
                            assert await self._run_until(lambda: "managed" in calls), (
                                "the last operation must run despite an earlier failure"
                            )
                            await self._run_for(10)
                        finally:
                            await self._stop(task)

        # In order, on the tick whose first operation failed.
        assert calls[:3] == ["orphan", "files", "managed"]

        processing = status.operations[
            ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS
        ]
        assert processing.ok is False
        assert processing.error_category == "RuntimeError"
        assert "secret-path" not in (processing.error_category or "")
        for succeeded in (
            ReconcilerOperation.MARK_ORPHANED_UPLOADED_LOGS_FAILED,
            ReconcilerOperation.CLEANUP_STALE_TEMP_FILES,
            ReconcilerOperation.RECONCILE_MANAGED_BATCHES,
        ):
            assert status.operations[succeeded].ok is True
        # The attempt advanced but no tick fully succeeded.
        assert status.last_tick_at is not None
        assert status.last_success_at is None
        assert status.sweep_count == 0

    async def test_partial_tick_advances_attempt_but_not_full_success(self, status):
        """A partial tick advances the attempt marker, not full success.

        The first tick fails the PROCESSING operation after the file sweep has
        already counted work; the snapshot must show the attempt and the failed
        operation without advancing ``last_success_at`` or the totals. The next
        fully-successful (idle) tick then advances full success and publishes the
        totals established during the partial tick.
        """
        state = {"fail_once": True}
        file_calls = {"n": 0}
        managed_calls = {"n": 0}
        partial_gate = asyncio.Event()
        partial_release = asyncio.Event()
        success_gate = asyncio.Event()
        success_release = asyncio.Event()

        async def processing_sweep(timeout_minutes=5, session=None):
            if state["fail_once"]:
                state["fail_once"] = False
                raise RuntimeError("transient statement failure")
            return 0

        async def orphan_sweep(timeout_minutes=None, session=None):
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            file_calls["n"] += 1
            if file_calls["n"] == 1:
                return CleanupResult(deleted=3, failed=1)
            return CleanupResult()

        async def managed_tick(self_, maker=None, should_continue=None, *, status=None):
            managed_calls["n"] += 1
            call = managed_calls["n"]
            if call == 1:
                # Hold the first tick open after its first three operations have
                # run, so the partial state can be observed deterministically.
                partial_gate.set()
                await partial_release.wait()
            elif call == 3:
                # Hold the third tick open after full success has been recorded,
                # so the retained totals can be observed without being overwritten.
                success_gate.set()
                await success_release.wait()
            return (0, 0)

        lease = ReconcilerLease(FakeAsyncRedis())
        with patch(
            "mkobi.workers.data_worker.cleanup_stale_processing_logs",
            new=processing_sweep,
        ):
            with patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ):
                with patch(
                    "mkobi.workers.data_worker.cleanup_stale_temp_files",
                    new=file_sweep,
                ):
                    with patch.object(
                        IngestionBatchReconciler, "tick", new=managed_tick
                    ):
                        task = asyncio.create_task(
                            start_stale_processing_cleanup_task(
                                interval_seconds=0, lease=lease, status=status
                            )
                        )
                        try:
                            assert await self._run_until(partial_gate.is_set)
                            assert status.last_tick_at is not None
                            assert status.last_success_at is None
                            assert status.sweep_count == 0
                            assert status.last_swept_count == 0
                            assert status.last_failed_count == 0
                            assert (
                                status.operations[
                                    ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS
                                ].ok
                                is False
                            )
                            partial_release.set()

                            assert await self._run_until(success_gate.is_set), (
                                "a fully-successful tick must advance full success"
                            )
                            assert status.last_success_at is not None
                            assert status.sweep_count == 1
                            # The counts established during the partial tick are
                            # retained, not reset by the idle successful tick.
                            assert status.last_swept_count == 3
                            assert status.last_failed_count == 1
                        finally:
                            success_release.set()
                            await self._stop(task)

    async def test_cancellation_propagates_during_an_operation(self, status):
        """Shutdown cancellation must propagate through the failure boundaries."""
        started = asyncio.Event()
        never = asyncio.Event()

        async def blocking_sweep(timeout_minutes=5, session=None):
            started.set()
            await never.wait()
            return 0

        lease = ReconcilerLease(FakeAsyncRedis())
        with patch(
            "mkobi.workers.data_worker.cleanup_stale_processing_logs",
            new=blocking_sweep,
        ):
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0, lease=lease, status=status
                )
            )
            try:
                assert await self._run_until(started.is_set)
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            finally:
                await self._stop(task)

    async def test_slow_file_sweep_does_not_block_the_event_loop(
        self, status, setup_test_database
    ):
        """PERF-205: a blocked filesystem sweep must not stall other coroutines.

        The sweep double parks its worker thread until the test releases it.
        While it is parked, the heartbeat coroutine below - which shares this
        event loop with the reconciler - must keep running, and the tick must
        not have recorded success yet. Once the sweep returns, the tick reports
        the unchanged result contract: ``deleted`` plus the two database sweep
        counts in ``last_swept_count``, and ``files.failed`` alone in
        ``last_failed_count``.

        The settlement sweep and the managed-batch reconciler ride the same tick
        as the file sweep (the loop runs five operations), so they are stubbed
        here too: this test isolates the filesystem sweep's off-loop behaviour,
        not a real broker or database reconciliation.
        """
        started = threading.Event()
        release = threading.Event()

        async def sweep(timeout_minutes=5, session=None):
            return 1

        async def orphan_sweep(timeout_minutes=None, session=None):
            return 2

        async def settlement_sweep(*, status=None, session=None, now=None):
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            started.set()
            assert release.wait(timeout=10), "the test never released the sweep"
            return CleanupResult(deleted=4, failed=3)

        def make_reconciler():
            class _Reconciler:
                async def tick(self, maker=None, should_continue=None, *, status=None):
                    return 0, 0

            return _Reconciler()

        beats = 0

        async def heartbeat() -> None:
            nonlocal beats
            while not release.is_set():
                beats += 1
                await asyncio.sleep(0.001)

        lease = ReconcilerLease(FakeAsyncRedis())
        heartbeat_task = asyncio.create_task(heartbeat())
        with (
            patch("mkobi.workers.data_worker.cleanup_stale_processing_logs", new=sweep),
            patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ),
            patch(
                "mkobi.workers.data_worker.settle_abandoned_legacy_deliveries",
                new=settlement_sweep,
            ),
            patch(
                "mkobi.workers.data_worker.cleanup_stale_temp_files",
                new=file_sweep,
            ),
            patch(
                "mkobi.services.ingestion_batch_reconciliation.IngestionBatchReconciler",
                new=make_reconciler,
            ),
        ):
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0, lease=lease, status=status
                )
            )
            try:
                assert await self._wait_thread_event(started)
                # The sweep is parked in its worker thread. This coroutine and
                # the heartbeat share the loop, so both advancing proves the loop
                # was not blocked by the filesystem work.
                for _ in range(20):
                    await asyncio.sleep(0.002)
                assert beats > 0, "the heartbeat must run during the sweep"
                assert not task.done()
                assert status.last_success_at is None, (
                    "the tick must not report success before its sweep ends"
                )
                assert status.last_swept_count == 0
                release.set()
                assert await self._run_until(lambda: status.last_success_at is not None)
            finally:
                release.set()
                await heartbeat_task
                await self._stop(task)

        assert status.last_swept_count == 7
        assert status.last_failed_count == 3

    async def test_shutdown_waits_for_the_offloaded_sweep_before_the_lease_is_released(
        self,
    ):
        """PERF-205: a cancelled loop does not outlive the offloaded sweep.

        The sweep parks its worker thread and records its completion. Cancelling
        the loop task models the lifespan's shutdown: the task must stay running
        - and the lease held - until the thread exits, so the owner cannot
        release the lease while the sweep is still touching the filesystem.

        The settlement sweep and the managed-batch reconciler ride the same tick,
        so they are stubbed as well; only the filesystem sweep is exercised.
        """
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()
        calls: list[int] = []

        async def sweep(timeout_minutes=5, session=None):
            return 0

        async def orphan_sweep(timeout_minutes=None, session=None):
            return 0

        async def settlement_sweep(*, status=None, session=None, now=None):
            return 0

        def file_sweep(
            max_age_hours=None,
            *,
            budget_bytes=None,
            staged=None,
            entry_budget=None,
            seconds_budget=None,
        ):
            calls.append(len(calls))
            started.set()
            try:
                assert release.wait(timeout=10), "the test never released the sweep"
            finally:
                finished.set()
            return CleanupResult()

        def make_reconciler():
            class _Reconciler:
                async def tick(self, maker=None, should_continue=None, *, status=None):
                    return 0, 0

            return _Reconciler()

        with (
            patch("mkobi.workers.data_worker.cleanup_stale_processing_logs", new=sweep),
            patch(
                "mkobi.workers.data_worker.mark_orphaned_uploaded_logs_failed",
                new=orphan_sweep,
            ),
            patch(
                "mkobi.workers.data_worker.settle_abandoned_legacy_deliveries",
                new=settlement_sweep,
            ),
            patch(
                "mkobi.workers.data_worker.cleanup_stale_temp_files",
                new=file_sweep,
            ),
            patch(
                "mkobi.services.ingestion_batch_reconciliation.IngestionBatchReconciler",
                new=make_reconciler,
            ),
        ):
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(interval_seconds=0, lease=lease)
            )
            try:
                assert await self._wait_thread_event(started)
                task.cancel()
                # Give the cancellation time to be delivered; the task must then
                # be waiting for the parked thread, not gone.
                for _ in range(50):
                    await asyncio.sleep(0.002)
                assert not task.done(), "shutdown must wait for the offloaded sweep"
                assert not finished.is_set()
                assert calls == [0], "the tick awaits exactly one sweep"
                assert lease.is_holder
                assert LEASE_KEY in client._data
            finally:
                release.set()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        assert finished.is_set()
        # The loop never released the lease; the lifespan owner releases it, and
        # only now that the offloaded sweep has exited.
        assert lease.is_holder
        assert LEASE_KEY in client._data


class TestReconcilerStatusSnapshot:
    """The bounded per-operation snapshot plan 10 will serialize."""

    def test_record_operation_marks_attempt_only(self):
        """A per-operation outcome advances the attempt, never full success."""
        observed = datetime(2024, 1, 1, tzinfo=UTC)
        status = ReconcilerStatus()
        status.record_operation(
            ReconcilerOperation.CLEANUP_STALE_TEMP_FILES,
            ok=False,
            observed_at=observed,
            error_category="OSError",
        )

        assert status.last_tick_at == observed
        assert status.last_success_at is None
        assert status.sweep_count == 0
        outcome = status.operations[ReconcilerOperation.CLEANUP_STALE_TEMP_FILES]
        assert outcome.ok is False
        assert outcome.error_category == "OSError"
        assert outcome.count == 0
        assert outcome.failed_count == 0

    def test_record_success_advances_full_success_and_totals(self):
        """record_success keeps its totals semantics for current consumers."""
        observed = datetime(2024, 1, 1, tzinfo=UTC)
        status = ReconcilerStatus()
        status.record_success(2, 1, observed_at=observed)

        assert status.last_success_at == observed
        assert status.last_tick_at == observed
        assert status.last_swept_count == 2
        assert status.last_failed_count == 1
        assert status.sweep_count == 1

    def test_error_category_is_bounded(self):
        """The stored error category is capped so it stays safe and small."""
        status = ReconcilerStatus()
        status.record_operation(
            ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS,
            ok=False,
            error_category="X" * (MAX_OPERATION_ERROR_CATEGORY_LENGTH + 20),
        )
        outcome = status.operations[ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS]
        assert outcome.error_category is not None
        assert len(outcome.error_category) == MAX_OPERATION_ERROR_CATEGORY_LENGTH


@pytest.mark.asyncio
class TestReconcilerLeaseRenewalThroughoutTick:
    """Renewal across a whole tick and stop-dispatch on a known ownership loss."""

    async def test_long_tick_with_renewal_keeps_ownership(self):
        """A tick longer than the TTL keeps the lease while renewal runs.

        The tick's first unit is made to occupy 200 virtual seconds against a
        90-second TTL. Without a renewal job running during that work the key
        would lapse; with it, every access still finds this replica's token and
        the lease is never observed expired. No filesystem sweep is involved:
        this is the renewal/ownership half of the acceptance criterion. The
        sweep-inclusive variant is
        :meth:`test_long_tick_including_the_filesystem_sweep_keeps_ownership`.
        """
        clock = _VirtualClock()
        client = _ExpiringRedis(clock)
        lease = ReconcilerLease(client, ttl_seconds=90)
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()
        recorder.sweep_hook = lambda: clock.sleep(200)

        with recorder:
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=1000,
                    lease=lease,
                    status=status,
                    sleep=clock.sleep,
                )
            )
            try:
                assert await _drive_clock_until(
                    clock, lambda: status.sweep_count >= 1
                ), "the long tick must complete"
            finally:
                await _stop_task(task)

        assert recorder.sweeps == 1
        assert client.renewals >= 5, (
            "renewal must run throughout the work, not only while idle"
        )
        assert client.expired_observed == 0, "the lease must never be observed expired"
        assert lease.is_holder
        assert status.lease_state == ReconcilerLeaseState.HOLDER
        assert client.closed is False

    async def test_ownership_loss_stops_dispatch_after_the_current_unit(self):
        """A provable loss is published and no new unit is dispatched."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()

        with recorder:
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0,
                    lease=lease,
                    status=status,
                    sleep=_instant_sleep,
                )
            )
            try:
                assert await _run_until(lambda: recorder.managed_ticks >= 1)
                # Another replica now owns the key. This replica's renewal can no
                # longer extend it, and the probe resolves the loss.
                client._data[LEASE_KEY] = "another-replica-token"
                assert await _run_until(
                    lambda: status.lease_state == ReconcilerLeaseState.NOT_HOLDER
                ), "the loop must report the ownership loss"
                assert not lease.is_holder
                # Let anything already started settle, then prove that no new
                # unit is dispatched while the lease is known to be lost.
                await _run_for(20)
                settled = recorder._snapshot()
                await _run_for(40)
                assert recorder._snapshot() == settled, (
                    "a replica that lost the lease must stop dispatching"
                )
                assert not task.done()
            finally:
                await _stop_task(task)

    async def test_redis_outage_sweeps_unprotected_then_reelects(self):
        """Fail open while Redis is unreachable, and re-elect once it returns."""
        client = FakeAsyncRedis()
        client.fail_mode = True
        lease = ReconcilerLease(client)
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()

        with recorder:
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0,
                    lease=lease,
                    status=status,
                    sleep=_instant_sleep,
                )
            )
            try:
                assert await _run_until(lambda: recorder.sweeps >= 1), (
                    "an unreachable Redis must not stop the sweep"
                )
                assert status.lease_state == ReconcilerLeaseState.UNPROTECTED
                assert not lease.is_holder

                client.fail_mode = False
                assert await _run_until(
                    lambda: status.lease_state == ReconcilerLeaseState.HOLDER
                ), "recovery must re-elect this replica"
                assert lease.is_holder
            finally:
                await _stop_task(task)

    async def test_shutdown_joins_renewal_then_releases(self):
        """Cancelling the loop joins the renewal job, then release is the caller's."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()

        with recorder:
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0,
                    lease=lease,
                    status=status,
                    sleep=_instant_sleep,
                )
            )
            assert await _run_until(
                lambda: status.lease_state == ReconcilerLeaseState.HOLDER
            )
            assert client.eval_calls > 0

            # Shutdown: the loop's own teardown joins the renewal job, so the
            # token-checked release that follows cannot race a renewal.
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            evals_at_shutdown = client.eval_calls
            await _run_for(20)
            assert client.eval_calls == evals_at_shutdown, (
                "the renewal job must be joined, not left running"
            )

            assert lease.is_holder, "the loop must not release on its own"
            assert await lease.release() is True
            assert LEASE_KEY not in client._data
            assert client.closed is False, "the shared Redis client must not be closed"

    async def test_renewal_error_does_not_kill_the_job_or_spin(self):
        """A raising renewal is contained, keeps retrying, and always waits first."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()
        sleeps: list[float] = []
        attempts = 0

        async def failing_renew() -> ReconcilerLeaseState:
            nonlocal attempts
            attempts += 1
            raise RuntimeError("lease backend exploded")

        async def counting_sleep(seconds: float) -> None:
            sleeps.append(seconds)
            await asyncio.sleep(0)

        with recorder, patch.object(lease, "renew_or_reelect", new=failing_renew):
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0,
                    lease=lease,
                    status=status,
                    sleep=counting_sleep,
                )
            )
            try:
                assert await _run_until(lambda: attempts >= 3)
                await _run_for(10)
                assert not task.done(), "a raising renewal must not kill the loop"
                assert attempts >= 3, "renewal must keep retrying"
            finally:
                await _stop_task(task)

        renewal_waits = [seconds for seconds in sleeps if seconds >= 1.0]
        assert len(renewal_waits) >= attempts, (
            "every renewal attempt must follow an awaited interval, not a spin"
        )

    async def test_exception_in_one_unit_does_not_stop_loop_or_leak_lease(self):
        """A failing bounded unit is logged; the loop and the lease survive."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()
        recorder.sweep_error = RuntimeError("one unit failed")

        with recorder:
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=0,
                    lease=lease,
                    status=status,
                    sleep=_instant_sleep,
                )
            )
            try:
                assert await _run_until(lambda: recorder.sweeps >= 2), (
                    "the loop must keep running after one unit raised"
                )
                assert not task.done()
                assert lease.is_holder, "the lease must not be leaked by a failure"
                assert LEASE_KEY in client._data
                assert status.lease_state == ReconcilerLeaseState.HOLDER
            finally:
                await _stop_task(task)

    async def test_long_tick_including_the_filesystem_sweep_keeps_ownership(self):
        """A sweep-inclusive tick longer than the TTL never lets the lease lapse.

        PERF-205, re-opening plan 03's deferred ``DF5``: B01 moved the blocking
        filesystem sweep off the event loop, so a tick that includes it can now
        be proven to renew. The sweep double parks its worker thread while the
        virtual clock is driven to three lease TTLs, so the tick stays open for
        the whole window. Renewal must run beside the parked thread - not after
        it - and the lease must still be this replica's when the thread exits.

        ``finished`` is the discriminator, and it is set from inside the worker
        thread. Renewals and a zero ``expired_observed`` observed while it is
        still clear prove renewal ran *during* the sweep. If the sweep ran
        inline again, it would block the event loop (and therefore the clock
        driver) until its own wait gave up, so ``finished`` would already be set
        by the time the drive returned and the assertions below fail.
        """
        clock = _VirtualClock()
        client = _ExpiringRedis(clock)
        ttl_seconds = 90
        lease = ReconcilerLease(client, ttl_seconds=ttl_seconds)
        status = ReconcilerStatus()
        recorder = _WorkUnitRecorder()
        started = threading.Event()
        release = threading.Event()
        finished = threading.Event()

        def parked_sweep() -> None:
            started.set()
            try:
                assert release.wait(timeout=10), "the test never released the sweep"
            finally:
                finished.set()

        recorder.file_hook = parked_sweep

        with recorder:
            task = asyncio.create_task(
                start_stale_processing_cleanup_task(
                    interval_seconds=1000,
                    lease=lease,
                    status=status,
                    sleep=clock.sleep,
                )
            )
            try:
                assert await _run_until(started.is_set), (
                    "the tick must reach its filesystem sweep"
                )
                # Only the renewal job is sleeping now, so every advance of the
                # virtual clock is one renewal window beside the parked thread.
                assert await _drive_clock_until(
                    clock, lambda: clock.now >= 3 * ttl_seconds
                ), "the virtual clock must advance past three lease TTLs"
                assert not finished.is_set(), (
                    "the sweep must still be parked in its worker thread"
                )
                assert client.renewals >= 5, (
                    "renewal must run beside the blocked sweep, not after it"
                )
                assert client.expired_observed == 0, (
                    "the lease must never be observed expired"
                )
                assert lease.is_holder
                assert LEASE_KEY in client._data

                release.set()
                assert await _run_until(lambda: status.sweep_count >= 1), (
                    "the tick must report success once the sweep exits"
                )
            finally:
                release.set()
                await _stop_task(task)

        assert finished.is_set()
        assert recorder.files == 1, "the tick awaits exactly one filesystem sweep"
        assert status.last_success_at is not None
        assert lease.is_holder, "the loop must not release its own lease"
        assert LEASE_KEY in client._data
        assert client.expired_observed == 0


@pytest.mark.asyncio
class TestReconcilerLeaseOwnership:
    """Owner-checked renewal and release of the Redis lease."""

    async def test_renew_extends_owned_lease_and_is_owner_checked(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client, ttl_seconds=90)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        assert client._ttls[LEASE_KEY] == 90

        # Foreign token in the key: renew must leave both key and TTL intact.
        client._data[LEASE_KEY] = "foreign-token"
        client._ttls[LEASE_KEY] = 11
        assert await lease.renew() is False
        assert client._data[LEASE_KEY] == "foreign-token"
        assert client._ttls[LEASE_KEY] == 11

    async def test_renew_with_correct_token_extends_ttl(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client, ttl_seconds=90)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        client._ttls[LEASE_KEY] = 5  # model a partially elapsed TTL
        assert await lease.renew() is True
        assert client._ttls[LEASE_KEY] == 90

    async def test_release_is_owner_checked(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        # A foreign replica now owns the key.
        client._data[LEASE_KEY] = "foreign-token"
        assert await lease.release() is False
        assert client._data[LEASE_KEY] == "foreign-token"

    async def test_release_deletes_owned_key_immediately(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        assert await lease.release() is True
        assert LEASE_KEY not in client._data

    async def test_release_never_raises_on_redis_error(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        client.fail_mode = True
        assert await lease.release() is False

    async def test_position_tracks_acquire_renewal_and_loss(self):
        """The position is resolved only where Redis is actually consulted."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert lease.position is ReconcilerLeaseState.UNKNOWN

        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        assert lease.position is ReconcilerLeaseState.HOLDER
        assert await lease.renew_or_reelect() is ReconcilerLeaseState.HOLDER

        # Another replica replaces the key: the renewal cannot extend it and the
        # probe resolves the provable loss.
        client._data[LEASE_KEY] = "foreign-token"
        assert await lease.renew_or_reelect() is ReconcilerLeaseState.NOT_HOLDER
        assert lease.position is ReconcilerLeaseState.NOT_HOLDER

    async def test_position_reports_unprotected_when_redis_is_unreachable(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        client.fail_mode = True
        assert await lease.acquire() == LeaseAcquisitionResult.UNREACHABLE
        assert lease.position is ReconcilerLeaseState.UNPROTECTED
        assert not lease.is_holder

    async def test_release_ends_the_ownership_position(self):
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client)
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        assert lease.position is ReconcilerLeaseState.HOLDER
        assert await lease.release() is True
        assert lease.position is ReconcilerLeaseState.NOT_HOLDER

    async def test_acquire_publishes_a_non_secret_holder_identity(self):
        """Winning the lease publishes a holder id distinct from the token."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client, holder_id="replica-a")
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        assert client._data[HOLDER_KEY] == "replica-a"
        assert client._data[HOLDER_KEY] != client._data[LEASE_KEY]
        # The holder id is not the credential: it cannot renew the lease.
        intruder = ReconcilerLease(client, holder_id="replica-a")
        intruder._token = client._data[HOLDER_KEY]
        assert await intruder.renew() is False

    async def test_publish_heartbeat_requires_current_ownership(self):
        """Only the current holder can write the heartbeat, and release clears it."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client, holder_id="replica-a")
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED

        status = ReconcilerStatus()
        status.record_success(0)
        assert await lease.publish_heartbeat(status) is True
        assert HEARTBEAT_KEY in client._data
        assert client._ttls[HEARTBEAT_KEY] == lease.ttl_seconds

        # Ownership turns over: another replica now owns the holder key.
        client._data[HOLDER_KEY] = "replica-b"
        assert await lease.publish_heartbeat(status) is False

    async def test_release_removes_holder_and_heartbeat_together(self):
        """Release deletes the lease, the holder id and the heartbeat as one unit."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client, holder_id="replica-a")
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        status = ReconcilerStatus()
        status.record_success(0)
        assert await lease.publish_heartbeat(status) is True

        assert await lease.release() is True
        assert LEASE_KEY not in client._data
        assert HOLDER_KEY not in client._data
        assert HEARTBEAT_KEY not in client._data

    async def test_renew_extends_heartbeat_ttl_with_the_lease(self):
        """Renewal keeps the heartbeat alive in lockstep with the lease."""
        client = FakeAsyncRedis()
        lease = ReconcilerLease(client, ttl_seconds=90, holder_id="replica-a")
        assert await lease.acquire() == LeaseAcquisitionResult.ACQUIRED
        status = ReconcilerStatus()
        status.record_success(0)
        assert await lease.publish_heartbeat(status) is True

        client._ttls[LEASE_KEY] = 5
        client._ttls[HOLDER_KEY] = 5
        client._ttls[HEARTBEAT_KEY] = 5
        assert await lease.renew() is True
        assert client._ttls[LEASE_KEY] == 90
        assert client._ttls[HOLDER_KEY] == 90
        assert client._ttls[HEARTBEAT_KEY] == 90


@pytest.mark.asyncio
class TestReconcilerLoopTask:
    """Tests for the worker module-level reconciler entry point."""


@pytest.mark.asyncio
class TestDataWorker:
    """Tests for data worker background functions."""

    @pytest.fixture
    def mock_session(self):
        """Create a mock AsyncSession."""
        session = AsyncMock()
        session.execute = AsyncMock()
        session.commit = AsyncMock()
        session.rollback = AsyncMock()
        return session

    # --- _update_processing_log_status tests ---

    async def test_update_processing_log_status_started(self, mock_session):
        """Test updating status to PROCESSING adds started_at."""
        task_id = str(uuid4())
        mock_result = MagicMock()
        mock_result.rowcount = None
        mock_session.execute.return_value = mock_result

        test_started_at = datetime(2024, 1, 1, 12, 0, 0)
        await _update_processing_log_status(
            task_id=task_id,
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            started_at=test_started_at,
            session=mock_session,
        )

        # Verify execute was called once
        mock_session.execute.assert_called_once()

        # Verify the SQL statement contains correct values
        call_args = mock_session.execute.call_args
        stmt = call_args[0][0]

        # Check it's an UPDATE statement on ProcessingLog table
        assert stmt.is_update is True
        assert str(stmt.table.name) == "processing_logs"

        # Verify the values being set in the UPDATE statement
        stmt_values = dict(stmt._values)
        # Extract column name and value from BindParameter objects
        values_dict = {k.key: v.value for k, v in stmt_values.items()}
        assert values_dict["status"] == ProcessingStatus.PROCESSING
        assert values_dict["message"] == "Processing started"
        assert values_dict["started_at"] == test_started_at

        # Verify no commit in test mode (caller manages transaction)
        mock_session.commit.assert_not_called()

    async def test_update_processing_log_status_completed(self, mock_session):
        """Test updating status to COMPLETED sets finished_at.

        In test mode (session provided), no commit happens - caller manages transaction.
        """
        task_id = str(uuid4())
        mock_result = MagicMock()
        mock_result.rowcount = 1
        mock_session.execute.return_value = mock_result

        await _update_processing_log_status(
            task_id=task_id,
            status=ProcessingStatus.COMPLETED,
            message="Processing completed",
            session=mock_session,
        )

        # Verify execute was called once
        mock_session.execute.assert_called_once()

        # Verify the SQL statement contains correct values
        call_args = mock_session.execute.call_args
        stmt = call_args[0][0]

        # Check it's an UPDATE statement on ProcessingLog table
        assert stmt.is_update is True
        assert str(stmt.table.name) == "processing_logs"

        # Verify the values being set in the UPDATE statement
        stmt_values = dict(stmt._values)
        values_dict = {k.key: v.value for k, v in stmt_values.items()}
        assert values_dict["status"] == ProcessingStatus.COMPLETED
        assert values_dict["message"] == "Processing completed"
        # finished_at should be set (auto-generated by function)
        assert "finished_at" in values_dict
        assert values_dict["finished_at"] is not None

        # No commit in test mode - caller (SAVEPOINT) manages transaction
        mock_session.commit.assert_not_called()

    async def test_update_processing_log_status_failed(self, mock_session):
        """Test updating status to FAILED sets finished_at.

        In test mode (session provided), no commit happens - caller manages transaction.
        """
        task_id = str(uuid4())
        mock_result = MagicMock()
        mock_result.rowcount = 1
        mock_session.execute.return_value = mock_result

        await _update_processing_log_status(
            task_id=task_id,
            status=ProcessingStatus.FAILED,
            message="Processing failed",
            session=mock_session,
        )

        mock_session.execute.assert_called_once()
        # No commit in test mode - caller (SAVEPOINT) manages transaction
        mock_session.commit.assert_not_called()

    async def test_update_processing_log_status_with_provided_finished_at(
        self, mock_session
    ):
        """Test finished_at can be explicitly provided."""
        task_id = str(uuid4())
        mock_result = MagicMock()
        mock_result.rowcount = 1
        mock_session.execute.return_value = mock_result

        explicit_time = datetime(2024, 1, 1, 12, 0, 0)
        await _update_processing_log_status(
            task_id=task_id,
            status=ProcessingStatus.COMPLETED,
            message="Done",
            finished_at=explicit_time,
            session=mock_session,
        )

        mock_session.execute.assert_called_once()

    async def test_update_processing_log_status_raises_on_zero_row_update(
        self, mock_session, caplog
    ):
        """A status UPDATE that matches no row is a loud failure, not a warning.

        The consumer's terminal status write must be attributable: a task id with
        no row would otherwise leave the aggregates replaced while the log claims
        the run completed. The helper must raise an already-mapped ErrorCode and
        must not log the success line; the test-mode contract (no commit) holds.
        """
        import logging

        from mkobi.utils.exceptions import AppException, ErrorCode

        task_id = str(uuid4())
        mock_result = MagicMock()
        mock_result.rowcount = 0
        mock_session.execute.return_value = mock_result

        with caplog.at_level(logging.INFO), pytest.raises(AppException) as exc_info:
            await _update_processing_log_status(
                task_id=task_id,
                status=ProcessingStatus.COMPLETED,
                message="Processing completed",
                session=mock_session,
            )

        assert exc_info.value.code == ErrorCode.NOT_FOUND
        assert "Processing log updated" not in caplog.text, (
            "a zero-row update must not log the success line"
        )
        # Still a non-committing helper (the three commit.assert_not_called
        # assertions elsewhere pin this shape).
        mock_session.commit.assert_not_called()

    # --- cleanup_stale_processing_logs tests ---

    async def test_cleanup_stale_processing_logs_finds_stale_entries(
        self, mock_session
    ):
        """Test cleanup finds and marks stale PROCESSING entries."""
        mock_result = MagicMock()
        mock_result.rowcount = 3
        mock_session.execute.return_value = mock_result

        count = await cleanup_stale_processing_logs(
            timeout_minutes=30,
            session=mock_session,
        )

        assert count == 3
        mock_session.execute.assert_called_once()

    async def test_cleanup_stale_processing_logs_no_entries(self, mock_session):
        """Test cleanup returns 0 when no stale entries found."""
        mock_result = MagicMock()
        mock_result.rowcount = 0
        mock_session.execute.return_value = mock_result

        count = await cleanup_stale_processing_logs(session=mock_session)

        assert count == 0

    async def test_cleanup_stale_processing_logs_custom_timeout(self, mock_session):
        """Test cleanup with custom timeout value."""
        mock_result = MagicMock()
        mock_result.rowcount = 5
        mock_session.execute.return_value = mock_result

        count = await cleanup_stale_processing_logs(
            timeout_minutes=60,
            session=mock_session,
        )

        assert count == 5

    # --- mark_orphaned_uploaded_logs_failed tests ---

    async def test_mark_orphaned_uploaded_logs_failed_finds_orphaned(
        self, mock_session
    ):
        """Test marking orphaned UPLOADED entries as FAILED."""
        mock_result = MagicMock()
        mock_result.rowcount = 2
        mock_session.execute.return_value = mock_result

        count = await mark_orphaned_uploaded_logs_failed(session=mock_session)

        assert count == 2
        mock_session.execute.assert_called_once()

    async def test_mark_orphaned_uploaded_logs_failed_no_entries(self, mock_session):
        """Test marking returns 0 when no orphaned entries found."""
        mock_result = MagicMock()
        mock_result.rowcount = 0
        mock_session.execute.return_value = mock_result

        count = await mark_orphaned_uploaded_logs_failed(session=mock_session)

        assert count == 0

    # --- mark_orphaned_uploaded_logs_failed horizon tests ---

    @staticmethod
    def _cutoff_from_compiled_values(stmt) -> datetime:
        """Extract the bound ``started_at < cutoff`` value from the marker's UPDATE.

        ``cutoff`` is the right-hand operand of the WHERE comparison, not a
        column being set, so it is read from the clause comparing ``started_at``.
        """
        clauses = list(getattr(stmt.whereclause, "clauses", [stmt.whereclause]))
        for clause in clauses:
            left = getattr(clause, "left", None)
            if getattr(left, "key", None) == "started_at":
                return clause.right.value
        raise AssertionError(
            "no started_at comparison found in the marker WHERE clause"
        )

    async def test_mark_orphaned_uploaded_logs_failed_uses_the_configured_stale_processing_horizon(
        self, mock_session
    ):
        """No-argument call resolves its cutoff from the configured horizon.

        The cutoff must be ``Settings.stale_processing_timeout_minutes``, not the
        sweep's own ``DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES`` nor the retired
        one-minute literal. Those candidates are checked only when they actually
        differ from the configured value, so a developer environment that sets
        the horizon to 1 or 5 does not make this test fail.
        """
        from mkobi.config import get_config

        mock_result = MagicMock()
        mock_result.rowcount = 0
        mock_session.execute.return_value = mock_result

        configured = get_config().stale_processing_timeout_minutes
        # Candidates the cutoff must NOT be, minus any that coincide with the
        # configured value (the configured value is the only correct answer).
        stale_candidates = {
            candidate
            for candidate in (
                1,
                DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES,
                configured + 1,
            )
            if candidate != configured
        }

        before = datetime.now(UTC)
        await mark_orphaned_uploaded_logs_failed(session=mock_session)
        after = datetime.now(UTC)

        stmt = mock_session.execute.call_args[0][0]
        cutoff = self._cutoff_from_compiled_values(stmt)

        assert (
            before - timedelta(minutes=configured)
            <= cutoff
            <= after - timedelta(minutes=configured)
        )
        for candidate in stale_candidates:
            assert not (
                before - timedelta(minutes=candidate)
                <= cutoff
                <= after - timedelta(minutes=candidate)
            ), f"cutoff matched stale candidate {candidate}, not the configured horizon"

    async def test_mark_orphaned_uploaded_logs_failed_explicit_override_wins(
        self, mock_session
    ):
        """An explicit ``timeout_minutes`` overrides the configured horizon."""
        mock_result = MagicMock()
        mock_result.rowcount = 0
        mock_session.execute.return_value = mock_result

        before = datetime.now(UTC)
        await mark_orphaned_uploaded_logs_failed(
            timeout_minutes=7, session=mock_session
        )
        after = datetime.now(UTC)

        stmt = mock_session.execute.call_args[0][0]
        cutoff = self._cutoff_from_compiled_values(stmt)

        assert before - timedelta(minutes=7) <= cutoff <= after - timedelta(minutes=7)


# --- _map_processing_error_to_code tests ---


class TestProcessingErrorClassification:
    """Classification of processing failures by the worker's error mapper.

    The mapper is type-first: an exception carrying a usable ``ErrorCode`` is
    classified by that code (DP-209). A code-less exception (a driver's
    ``SQLAlchemyError``, a Polars exception, a bare ``ValueError``) degrades to
    the single generic ``PROCESSING_FAILED`` fallback; a contended rebuild is
    reported as ``PROCESSING_IN_PROGRESS`` and a missing input file as
    ``FILE_UPLOAD_ERROR``. No substring table over exception text remains.
    """

    @staticmethod
    def _dbapi_error(sqlstate: str) -> DBAPIError:
        """Build a DBAPIError whose driver error carries ``sqlstate``."""
        orig = MagicMock()
        orig.sqlstate = sqlstate
        return DBAPIError("stmt", {}, orig, connection_invalidated=False)

    def test_lock_timeout_maps_to_processing_in_progress(self):
        """A contended rebuild (55P03) is reported as in-progress, not failed."""
        error = self._dbapi_error(LOCK_TIMEOUT_SQLSTATE)
        assert (
            _map_processing_error_to_code(error)
            == ErrorCode.PROCESSING_IN_PROGRESS.value
        )

    def test_other_dbapi_error_still_maps_to_processing_failed(self):
        """Another sqlstate is untouched: the new branch is narrow."""
        error = self._dbapi_error("23505")
        assert _map_processing_error_to_code(error) == ErrorCode.PROCESSING_FAILED.value

    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            # The finding: _validate_processing_config raises this AppException,
            # and the subclass's default detail ("Validation error") carries no
            # substring the old table matched, so it was overwritten with
            # PROCESSING_FAILED. Type-first must report the code it carries.
            pytest.param(
                AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has empty groupby column name",
                ),
                ErrorCode.VALIDATION_ERROR,
                id="app_exception_validation_error",
            ),
            # Typed file failures decided at the source keep their code.
            pytest.param(
                AppException(code=ErrorCode.FILE_TOO_LARGE, detail="nope"),
                ErrorCode.FILE_TOO_LARGE,
                id="app_exception_file_too_large",
            ),
            pytest.param(
                AppException(code=ErrorCode.FILE_PROCESSING_ERROR, detail="bad text"),
                ErrorCode.FILE_PROCESSING_ERROR,
                id="app_exception_file_processing_error",
            ),
            pytest.param(
                AppException(code=ErrorCode.INVALID_FILE_TYPE, detail="png"),
                ErrorCode.INVALID_FILE_TYPE,
                id="app_exception_invalid_file_type",
            ),
            # A missing file is a typed structural case, not a text match.
            pytest.param(
                FileNotFoundError("File not found: /tmp/x.csv"),
                ErrorCode.FILE_UPLOAD_ERROR,
                id="file_not_found_error",
            ),
            # A code-less exception no longer selects a class from its text: size
            # and encoding are typed at the source, so a bare ``ValueError`` (even
            # one whose text says "File too large") is the generic fallback.
            pytest.param(
                ValueError("File too large: 200MB exceeds limit"),
                ErrorCode.PROCESSING_FAILED,
                id="value_error_size_text_not_classified",
            ),
            pytest.param(
                ValueError("encoding problem while reading csv"),
                ErrorCode.PROCESSING_FAILED,
                id="value_error_encoding_text_not_classified",
            ),
            # Nothing to go on: default.
            pytest.param(
                RuntimeError("something went sideways"),
                ErrorCode.PROCESSING_FAILED,
                id="unclassifiable_default",
            ),
        ],
    )
    def test_map_processing_error_is_code_first_then_fallback(self, error, expected):
        """Every row of the (exception, code) table classifies as expected."""
        assert _map_processing_error_to_code(error) == expected.value

    def test_map_processing_error_emitted_codes_are_error_code_members(self):
        """Classifier output can never drift from the ErrorCode enum.

        Every code the mapper can emit is enumerated here explicitly; the test
        fails if the classifier grows a branch that returns a string which is
        not a member of ErrorCode. The set is the typed source vocabulary plus
        the lock-timeout, missing-file and generic cases.
        """
        emitted = [
            _map_processing_error_to_code(self._dbapi_error(LOCK_TIMEOUT_SQLSTATE)),
            _map_processing_error_to_code(
                AppException(code=ErrorCode.VALIDATION_ERROR, detail="x")
            ),
            _map_processing_error_to_code(
                AppException(code=ErrorCode.FILE_TOO_LARGE, detail="x")
            ),
            _map_processing_error_to_code(
                AppException(code=ErrorCode.FILE_PROCESSING_ERROR, detail="x")
            ),
            _map_processing_error_to_code(
                AppException(code=ErrorCode.INVALID_FILE_TYPE, detail="x")
            ),
            _map_processing_error_to_code(FileNotFoundError("x")),
            _map_processing_error_to_code(ValueError("unclassified text")),
            _map_processing_error_to_code(RuntimeError("unknown")),
        ]
        valid = {code.value for code in ErrorCode}
        assert set(emitted) <= valid, f"Unmapped codes emitted: {set(emitted) - valid}"

    def test_every_emitted_non_generic_code_has_a_class_sentence(self):
        """No typed code degrades to the bare "Processing failed" sentence.

        The durable message is chosen per class; a code with no sentence would
        fall back to the generic text and hide the failure class from operators.
        """
        emitted_codes = [
            ErrorCode.VALIDATION_ERROR,
            ErrorCode.FILE_TOO_LARGE,
            ErrorCode.FILE_PROCESSING_ERROR,
            ErrorCode.INVALID_FILE_TYPE,
            ErrorCode.FILE_UPLOAD_ERROR,
            ErrorCode.PROCESSING_IN_PROGRESS,
        ]
        for code in emitted_codes:
            message = _durable_failure_message(AppException(code=code, detail="x"))
            assert message != "Processing failed", code
            assert code.value not in message


class TestDurableFailureMessage:
    """SECB-8: the durable message names the class and never the exception text.

    The exception text can carry a file path, a host or a query, which would
    become permanent, queryable data in ``processing_logs.message``. The class
    goes to ``ProcessingLog.error_code``; the text stays in the log.
    """

    def test_message_is_a_fixed_sentence_without_exception_text(self):
        """A raw exception's text does not reach the durable message."""
        error = RuntimeError("boom at /app/data/tmp_uploads/secret.csv on host db:5432")

        message = _durable_failure_message(error)

        assert message == "Processing failed"
        for fragment in ("/app/data", "secret.csv", "db:5432", "boom"):
            assert fragment not in message

    def test_message_is_fixed_per_failure_class(self):
        """The message is chosen by class, not interpolated from the error."""
        assert _durable_failure_message(FileNotFoundError("x")) == (
            "Processing failed: upload file not found"
        )
        # The loader now raises FILE_TOO_LARGE typed at the source, so the
        # durable sentence is chosen by the carried code, not by message text.
        assert (
            _durable_failure_message(
                AppException(code=ErrorCode.FILE_TOO_LARGE, detail="999MB")
            )
            == "Processing failed: file too large"
        )
        assert (
            _durable_failure_message(
                AppException(code=ErrorCode.INVALID_FILE_TYPE, detail="png")
            )
            == "Processing failed: the upload is not a supported file type"
        )
        assert (
            _durable_failure_message(
                AppException(code=ErrorCode.PROCESSING_IN_PROGRESS, detail="lock")
            )
            == "Processing failed: another run holds the dashboard"
        )

    def test_durable_failure_message_empty_selection(self):
        """DP-104: the empty-selection class gets a DISTINCT fixed sentence.

        The chart-name detail lives in ``processing_logs.detail``; the durable
        ``message`` is the class sentence and never carries a chart name (or any
        exception text).
        """
        err = AppException(
            code=ErrorCode.PROCESSING_EMPTY_SELECTION,
            detail="graph(s): Foo",
        )

        message = _durable_failure_message(err)

        assert message == (
            "Processing failed: no aggregates produced for one or more charts"
        )
        assert message != "Processing failed"
        assert "Foo" not in message

    @pytest.mark.asyncio
    async def test_failure_update_writes_fixed_message_and_error_code(
        self, async_db_session
    ):
        """The durable row carries the fixed message and the machine class.

        The full exception text stays in the operator log, where ``logger``
        records it, and never in the queryable row.
        """
        import logging

        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        log = await ProcessingLogRepository().create_log(
            dashboard_id=None,
            status=ProcessingStatus.PROCESSING,
            message="Processing started",
            db=async_db_session,
        )

        # The loader now raises a typed FILE_PROCESSING_ERROR; its detail can
        # still carry internal context (a path), which is exactly what must stay
        # out of the durable message. Classification no longer depends on the
        # text, so a typed exception carries the same class the old substring
        # table inferred.
        raw_error = AppException(
            code=ErrorCode.FILE_PROCESSING_ERROR,
            detail="failed to read csv parse at /tmp/leaky/path.csv",
        )
        raw_text = str(raw_error)
        error_code = _map_processing_error_to_code(raw_error)

        # Capture the module logger directly: the suite's logging setup does not
        # guarantee propagation into ``caplog``.
        captured: list[str] = []

        class _Recorder(logging.Handler):
            def __init__(self) -> None:
                super().__init__()

            def emit(self, record: logging.LogRecord) -> None:
                captured.append(record.getMessage())

        worker_logger = logging.getLogger("mkobi.workers.data_worker")
        handler = _Recorder()
        original_level = worker_logger.level
        original_disabled = worker_logger.disabled
        worker_logger.addHandler(handler)
        worker_logger.setLevel(logging.ERROR)
        worker_logger.disabled = False
        try:
            worker_logger.error("Processing failed: %s", raw_text)
            await _update_processing_log_status(
                task_id=str(log.id),
                status=ProcessingStatus.FAILED,
                message=_durable_failure_message(raw_error),
                session=async_db_session,
                error_code=error_code,
            )
        finally:
            worker_logger.removeHandler(handler)
            worker_logger.setLevel(original_level)
            worker_logger.disabled = original_disabled

        refreshed = await ProcessingLogRepository().get_by_id(log.id, async_db_session)
        assert refreshed is not None
        assert refreshed.message == "Processing failed: could not read the upload"
        assert refreshed.error_code == ErrorCode.FILE_PROCESSING_ERROR.value
        # The durable message carries no exception text.
        assert raw_text not in (refreshed.message or "")
        assert "/tmp/leaky/path.csv" not in (refreshed.message or "")
        # The log still carries the exception text.
        assert any(raw_text in line for line in captured)


# --- _validate_processing_config tests ---


class TestValidateProcessingConfig:
    """Tests for _validate_processing_config function.

    Note: Pydantic models already validate required fields. These tests focus on
    custom validation for empty string values that pass Pydantic but are invalid
    for processing logic.
    """

    def test_valid_config_no_fields(self):
        """Test that config with no optional fields passes validation."""
        config = ProcessingConfig()
        _validate_processing_config(config)  # Should not raise

    def test_valid_config_with_valid_fields(self):
        """Test that config with valid fields passes validation."""
        config = ProcessingConfig(
            groupby=["category", "region"],
            sort_by=["year"],
            aggregations=[
                {"column": "revenue", "function": AggregationFunctionEnum.SUM},
            ],
            yoy_config={"year_column": "year", "value_column": "revenue_sum"},
            share_config={"value_column": "revenue_sum"},
            custom_metrics=[{"name": "profit", "expr": "revenue - cost"}],
        )
        _validate_processing_config(config)  # Should not raise

    def test_valid_config_with_dict_aggregations(self):
        """Test that config with dict-style aggregations passes validation."""
        config = ProcessingConfig(
            aggregations=[
                {"column": "revenue", "function": AggregationFunctionEnum.SUM},
            ],
        )
        _validate_processing_config(config)  # Should not raise

    def test_invalid_groupby_empty_string(self):
        """Test that groupby with empty string raises error."""
        config = ProcessingConfig(
            groupby=["category", ""],
        )
        with pytest.raises(AppException) as exc_info:
            _validate_processing_config(config)
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "groupby" in exc_info.value.detail.lower()

    def test_invalid_sort_by_empty_string(self):
        """Test that sort_by with empty string raises error."""
        config = ProcessingConfig(
            sort_by=["year", ""],
        )
        with pytest.raises(AppException) as exc_info:
            _validate_processing_config(config)
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "sort_by" in exc_info.value.detail.lower()

    def test_valid_metrics(self):
        """Test that metrics with valid entries passes validation."""
        config = ProcessingConfig(
            metrics=[{"name": "revenue", "type": "sum"}],
        )
        _validate_processing_config(config)  # Should not raise

    def test_invalid_metrics_empty_value(self):
        """Test that metrics with empty values raises error."""
        config = ProcessingConfig(
            metrics=[{"name": "", "type": "sum"}],
        )
        with pytest.raises(AppException) as exc_info:
            _validate_processing_config(config)
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR


# --- _store_aggregates tests ---


@pytest.mark.asyncio
class TestStoreAggregates:
    """Tests for _store_aggregates function."""

    @pytest.fixture
    def mock_session(self):
        """Create a mock AsyncSession."""
        session = AsyncMock()
        session.execute = AsyncMock()
        return session

    async def test_store_aggregates_no_graphs(self, mock_session):
        """A graph-less dashboard fails; it does not return and report COMPLETED.

        DP-105: the zero-graph early return was removed and folded into the
        empty-selection guard. ``_store_aggregates`` now raises
        ``PROCESSING_EMPTY_SELECTION`` with a non-empty detail and performs no
        aggregate write.
        """
        df = pl.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        # Mock result with no graphs
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_session.execute.return_value = mock_result

        with (
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_manager_instance = AsyncMock()
            mock_storage.return_value = mock_manager_instance
            mock_repo_instance = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            with pytest.raises(AppException) as exc_info:
                await _store_aggregates(
                    df=df,
                    dashboard_id=dashboard_id,
                    task_id=task_id,
                    mode="overwrite",
                    db_session=mock_session,
                )

            assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert exc_info.value.detail  # non-empty, clear message
            # No aggregate write happened: neither clear was reached.
            mock_manager_instance.save_aggregates.assert_not_called()
            mock_repo_instance.clear_dashboard_values.assert_not_called()

    async def test_store_aggregates_with_graphs(self, mock_session):
        """Test _store_aggregates processes data when graphs exist."""
        from mkobi.models.enums import GraphType

        df = pl.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        # Create mock Graph with valid type
        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        # Create mock Filter with valid type
        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "Test Filter"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        # Create mock results for the execute calls (graph query, filter query)
        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]

        # For OVERWRITE mode, no get_aggregates call is needed
        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result]

        # Patch the classes that are imported inside the function
        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[
                    {
                        "graph_id": mock_graph.id,
                        "dims": {"category": "Alpha"},
                        "metrics": {"revenue": 1234},
                    }
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(return_value={})
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=5)
            # Both write modes rebuild the filter vocabulary from the bounded
            # DISTINCT read (DP-207), so OVERWRITE exercises it as well.
            mock_manager_instance.get_distinct_dim_values = AsyncMock(return_value={})
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo_instance.save_filter_values = AsyncMock()
            mock_repo_instance.clear_dashboard_values = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=task_id,
                mode="overwrite",
                db_session=mock_session,
            )

            # Verify aggregate_for_dashboard called with correct arguments
            agg_call = mock_service_instance.aggregate_for_dashboard.call_args
            assert agg_call is not None, (
                "aggregate_for_dashboard should have been called"
            )
            assert agg_call[0][0] is df, (
                "aggregate_for_dashboard should receive the DataFrame"
            )
            assert agg_call[1]["metric_agg"] == "sum", (
                "aggregate_for_dashboard should use default metric_agg='sum'"
            )

            # Verify save_aggregates called with correct arguments
            save_call = mock_manager_instance.save_aggregates.call_args
            assert save_call is not None, "save_aggregates should have been called"
            assert save_call[1]["dashboard_id"] == dashboard_id, (
                "save_aggregates should receive dashboard_id"
            )
            assert save_call[1]["clear_old"] is True, (
                "OVERWRITE mode should set clear_old=True"
            )
            assert "aggregates" in save_call[1], (
                "save_aggregates should receive aggregates list"
            )
            aggregates_arg = save_call[1]["aggregates"]

            # Assert the WHOLE translated record, not merely its length. The
            # seeded payload is deliberately non-round-trip (a distinctive dim
            # value and a distinctive metric value), so a rename of the
            # ``metrics`` key to anything else (or dropping ``graph_id``) fails
            # here even though every shipped assertion would still pass.
            expected = [
                {
                    "graph_id": mock_graph.id,
                    "dims": {"category": "Alpha"},
                    "metrics": {"revenue": 1234},
                }
            ]
            assert aggregates_arg == expected, (
                "_store_aggregates must translate each record to "
                "{'graph_id', 'dims', 'metrics'} verbatim"
            )

    async def test_store_aggregates_append_mode(self, mock_session):
        """Test _store_aggregates uses append mode correctly (clear_old=False).

        Per SPEC.md, filter values are rebuilt on each upload (idempotent overwrite),
        so clear_dashboard_values must be called regardless of mode.
        """
        from mkobi.models.enums import GraphType

        df = pl.DataFrame({"a": [1, 2], "b": ["x", "y"]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "Test Filter"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]

        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result] * 3

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[
                    {
                        "graph_id": mock_graph.id,
                        "dims": {"category": "Beta"},
                        "metrics": {"sales": 5678},
                    }
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(return_value={})
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=3)
            # The APPEND filter-value rebuild reads per-key distinct values
            # through this manager method (DP-109), not ``get_aggregates``.
            mock_manager_instance.get_distinct_dim_values = AsyncMock(return_value={})
            # The APPEND measure-key contract probes the stored rows of every
            # affected chart before writing (DP-212). This mocked graph declares
            # no metrics, so the expected set is empty and any stored row would be
            # refused; stub the probe as "no stored rows". The probe's own
            # behaviour is covered by the DB-backed cases below.
            mock_manager_instance.find_measure_key_mismatches = AsyncMock(
                return_value=[]
            )
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo_instance.save_filter_values = AsyncMock()
            mock_repo_instance.clear_dashboard_values = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=task_id,
                mode="append",
                db_session=mock_session,
            )

            # Check that clear_old was False (append mode)
            call_kwargs = mock_manager_instance.save_aggregates.call_args
            assert call_kwargs[1]["clear_old"] is False

            # The whole translated record, with a non-round-trip payload, so a
            # renamed ``metrics`` key (or a dropped ``graph_id``) fails here too.
            assert call_kwargs[1]["aggregates"] == [
                {
                    "graph_id": mock_graph.id,
                    "dims": {"category": "Beta"},
                    "metrics": {"sales": 5678},
                }
            ], "_store_aggregates must emit the {'graph_id', 'dims', 'metrics'} shape"

            # Verify filter values are cleared in append mode (idempotent rebuild per SPEC.md)
            mock_repo_instance.clear_dashboard_values.assert_called_once()

            # The measure-key contract is derived from the graph's DECLARED
            # metrics (here none) and the resolved aggregation, and is compared
            # against the dashboard's stored rows before anything is written.
            probe_args = mock_manager_instance.find_measure_key_mismatches.call_args
            assert probe_args is not None, "APPEND must probe the stored measure keys"
            assert probe_args[0][0] == dashboard_id
            assert probe_args[0][1] == {mock_graph.id: set()}, (
                "expected keys must come from the declared graph metrics"
            )

    async def test_append_expected_keys_come_from_the_shared_builder(
        self, mock_session
    ):
        """The APPEND expected set is the shared builder's keys, alias dropped.

        The probe receives exactly ``build_measure_key`` output for the declared
        metrics, minus the ``_``-prefixed helper alias -- the same spelling the
        aggregation service writes. Changing either side alone fails here.
        """
        from mkobi.models.enums import GraphType
        from mkobi.models.measure_keys import build_measure_key

        df = pl.DataFrame({"a": [1], "b": ["x"]})
        dashboard_id = uuid4()

        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Revenue"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = ["sales", "profit", "_helper"]

        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "region"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]
        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]
        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result] * 3

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[
                    {"graph_id": mock_graph.id, "dims": {}, "metrics": {"sales": 1}}
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(return_value={})
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=1)
            mock_manager_instance.get_distinct_dim_values = AsyncMock(return_value={})
            mock_manager_instance.find_measure_key_mismatches = AsyncMock(
                return_value=[]
            )
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=str(uuid4()),
                mode="append",
                db_session=mock_session,
                processing_config_dict={"metric_agg": "mean"},
            )

            probe_args = mock_manager_instance.find_measure_key_mismatches.call_args
            assert probe_args is not None, "APPEND must probe the stored measure keys"
            expected = {
                build_measure_key("sales", "mean"),
                build_measure_key("profit", "mean"),
            }
            assert probe_args[0][1] == {mock_graph.id: expected}
            assert (
                build_measure_key("_helper", "mean")
                not in probe_args[0][1][mock_graph.id]
            ), "the _-prefixed helper alias must be excluded from the stored set"

    async def test_store_aggregates_reads_metric_agg_from_producer_shape(
        self, mock_session
    ):
        """DP-002: the worker reads ``metric_agg`` from the shape the producer writes.

        ``DataService._execute_upload`` builds ``dict(config_response.settings)``,
        so ``metric_agg`` sits at the **top level** of the dict handed to the
        worker. Before the fix the worker read ``["settings"]["metric_agg"]``,
        which never exists, so ``_agg_fn_map`` always received ``"sum"`` and a
        dashboard configured for ``mean`` stored a sum under ``revenue_mean``.
        This asserts both the key and the value: the stored value reaches the
        service unchanged, as a plain string, not a worker-built enum.
        """
        from mkobi.models.enums import GraphType

        df = pl.DataFrame({"category": ["A", "A", "B"], "sales": [100, 200, 400]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "Test Filter"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]

        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result] * 3

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[{"graph_id": mock_graph.id, "dims": {}, "metrics": {}}]
            )
            mock_service_instance.extract_filter_values = AsyncMock(return_value={})
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=1)
            # OVERWRITE now reads the vocabulary through the same bounded
            # DISTINCT path as APPEND (DP-207).
            mock_manager_instance.get_distinct_dim_values = AsyncMock(return_value={})
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo_instance.save_filter_values = AsyncMock()
            mock_repo_instance.clear_dashboard_values = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            # The producer's shape: settings at the top level, metric_agg a key
            # of that same dict -- exactly what DataService._execute_upload passes.
            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=task_id,
                mode="overwrite",
                db_session=mock_session,
                processing_config_dict={"metric_agg": "mean"},
            )

            agg_call = mock_service_instance.aggregate_for_dashboard.call_args
            assert agg_call is not None, (
                "aggregate_for_dashboard should have been called"
            )
            handed = agg_call[1]["metric_agg"]
            assert handed == "mean", (
                "metric_agg must be read from the top-level producer shape, not ['settings']"
            )
            assert type(handed) is str, (
                "the stored value is handed to the service unchanged, not as a "
                "worker-built AggregationFunctionEnum"
            )

    async def test_store_aggregates_invalid_metric_agg_fails_typed_by_the_service(
        self, mock_session
    ):
        """An invalid stored ``metric_agg`` fails through the service resolver.

        The worker no longer normalises ``metric_agg``, so an unrecognised
        stored value reaches ``AggregationService.aggregate_for_dashboard``
        unchanged and the service's ``resolve_metric_agg`` raises
        ``AppException`` with ``VALIDATION_ERROR``. The worker never inspects or
        translates it, and the existing code-first classifier reports
        ``validation_error`` for it. The typed classification owned by plan 05
        is absent; this pins today's code-first path only.
        """
        from mkobi.models.enums import GraphType

        df = pl.DataFrame({"category": ["A"], "sales": [10]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = ["category"]
        mock_graph.metrics = ["sales"]

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.scalars.return_value.all.return_value = []

        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result]

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=task_id,
                mode="overwrite",
                db_session=mock_session,
                processing_config_dict={"metric_agg": "not_a_function"},
            )

        # The failure is the service resolver's own typed error, not text the
        # worker produced.
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "Unsupported aggregation function" in exc_info.value.detail
        assert _map_processing_error_to_code(exc_info.value) == (
            ErrorCode.VALIDATION_ERROR.value
        )

    async def test_store_aggregates_logs_processed_count(self, mock_session):
        """Test _store_aggregates saves filter values when present."""
        from mkobi.models.enums import GraphType

        df = pl.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "Test Filter"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]

        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result] * 3

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[
                    {"graph_id": mock_graph.id, "dims": {"a": [1]}, "metrics": {"b": 1}}
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(
                return_value={"b": ["x", "y"]}
            )
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=3)
            mock_manager_instance.get_distinct_dim_values = AsyncMock(return_value={})
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo_instance.save_filter_values = AsyncMock()
            mock_repo_instance.clear_dashboard_values = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=task_id,
                mode="overwrite",
                db_session=mock_session,
            )

            mock_repo_instance.save_filter_values.assert_called_once()


# --- Concurrent APPEND upload tests (unit tests with mocks) ---


@pytest.mark.asyncio
class TestConcurrentAppendUploads:
    """Tests for concurrent APPEND mode uploads in _store_aggregates.

    Verifies that concurrent uploads to the same dashboard in APPEND mode
    do not cause data corruption or loss. Tests the UPSERT mechanism's
    thread-safety and transaction isolation.
    """

    @pytest.fixture
    def mock_session(self):
        """Create a mock AsyncSession for concurrent upload tests."""
        session = AsyncMock()
        session.execute = AsyncMock()
        return session

    async def test_concurrent_append_uploads_completes_successfully(self, mock_session):
        """Verify two concurrent APPEND uploads complete without errors.

        Both uploads use clear_old=False (append mode) and should complete
        successfully without race conditions or deadlocks. The aggregation mock
        returns a record so these uploads exercise the append path; the
        empty-selection failure case is covered by TestEmptySelectionGuard.
        """
        from mkobi.models.enums import GraphType

        graph_id = uuid4()
        dashboard_id = uuid4()

        df1 = pl.DataFrame({"a": [1], "b": ["x"]})
        df2 = pl.DataFrame({"a": [2], "b": ["y"]})
        task_id1 = str(uuid4())
        task_id2 = str(uuid4())

        mock_graph = MagicMock()
        mock_graph.id = graph_id
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "region"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]

        mock_session.execute.side_effect = (
            [mock_graph_result, mock_filter_result] * 3
        )[:6]

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[
                    {
                        "graph_id": graph_id,
                        "dims": {"region": "North"},
                        "metrics": {"a_sum": 1},
                    }
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(return_value={})
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=1)
            mock_manager_instance.get_distinct_dim_values = AsyncMock(return_value={})
            # APPEND probes each affected chart's stored measure keys first
            # (DP-212); these mocked graphs declare no metrics, so stub "no
            # stored rows" and assert the probe once below.
            mock_manager_instance.find_measure_key_mismatches = AsyncMock(
                return_value=[]
            )
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo_instance.save_filter_values = AsyncMock()
            mock_repo_instance.clear_dashboard_values = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            results = await asyncio.gather(
                _store_aggregates(
                    df=df1,
                    dashboard_id=dashboard_id,
                    task_id=task_id1,
                    mode="append",
                    db_session=mock_session,
                ),
                _store_aggregates(
                    df=df2,
                    dashboard_id=dashboard_id,
                    task_id=task_id2,
                    mode="append",
                    db_session=mock_session,
                ),
                return_exceptions=True,
            )

            # Both uploads must complete without raising. Under DP-106 each call
            # now RETURNS its stored count (the mocked save_aggregates value of
            # 1), rather than None, so the check is on a successful return of the
            # authoritative figure, not on a None result.
            assert all(not isinstance(r, BaseException) for r in results), (
                f"Both uploads should complete without exceptions, got: {results}"
            )
            assert all(r == 1 for r in results), (
                f"Each call must return its stored count, got: {results}"
            )

            assert mock_manager_instance.save_aggregates.call_count == 2
            for call in mock_manager_instance.save_aggregates.call_args_list:
                assert call[1]["clear_old"] is False, (
                    "APPEND mode should use clear_old=False"
                )

            # Each APPEND run consulted the stored measure keys before writing.
            assert mock_manager_instance.find_measure_key_mismatches.call_count == 2, (
                "every APPEND run must probe the stored measure keys"
            )

    async def test_concurrent_append_uploads_data_integrity(self, mock_session):
        """Verify data from both concurrent APPEND uploads is preserved.

        Tests that the UPSERT mechanism correctly handles concurrent calls
        and both uploads' data is processed.
        """
        from mkobi.models.enums import GraphType

        graph_id = uuid4()
        dashboard_id = uuid4()

        mock_graph = MagicMock()
        mock_graph.id = graph_id
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        mock_filter = MagicMock()
        mock_filter.id = uuid4()
        mock_filter.name = "Test Filter"
        mock_filter.type = FilterType.SELECT
        mock_filter.config = {}
        mock_filter.created_at = datetime.now(UTC)

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = [mock_filter]

        mock_session.execute.side_effect = [mock_graph_result, mock_filter_result] * 3

        df1 = pl.DataFrame({"a": [1], "b": ["A"]})
        df2 = pl.DataFrame({"a": [2], "b": ["B"]})
        task_id1 = str(uuid4())
        task_id2 = str(uuid4())

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_repo,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                side_effect=[
                    [
                        {
                            "graph_id": graph_id,
                            "dims": {"category": "A"},
                            "metrics": {"revenue_sum": 100},
                        }
                    ],
                    [
                        {
                            "graph_id": graph_id,
                            "dims": {"category": "B"},
                            "metrics": {"revenue_sum": 200},
                        }
                    ],
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(
                return_value={"category": ["A", "B"]}
            )
            mock_agg_service.return_value = mock_service_instance

            processed_counts = []

            async def save_aggregates_side_effect(*args, **kwargs):
                aggregates = kwargs.get("aggregates", [])
                processed_counts.append(len(aggregates))
                return len(aggregates)

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(
                side_effect=save_aggregates_side_effect
            )
            # The APPEND filter-value rebuild reads per-key distinct values
            # through this manager method (DP-109), not ``get_aggregates``.
            mock_manager_instance.get_distinct_dim_values = AsyncMock(
                return_value={"category": ["A", "B"]}
            )
            # APPEND probes each affected chart's stored measure keys before
            # writing (DP-212). These mocked graphs declare no metrics, so the
            # probe is stubbed "no stored rows" -- the contract itself is covered
            # by the DB-backed cases below.
            mock_manager_instance.find_measure_key_mismatches = AsyncMock(
                return_value=[]
            )
            mock_storage.return_value = mock_manager_instance

            mock_repo_instance = AsyncMock()
            mock_repo_instance.save_filter_values = AsyncMock()
            mock_repo_instance.clear_dashboard_values = AsyncMock()
            mock_repo.return_value = mock_repo_instance

            await asyncio.gather(
                _store_aggregates(
                    df=df1,
                    dashboard_id=dashboard_id,
                    task_id=task_id1,
                    mode="append",
                    db_session=mock_session,
                ),
                _store_aggregates(
                    df=df2,
                    dashboard_id=dashboard_id,
                    task_id=task_id2,
                    mode="append",
                    db_session=mock_session,
                ),
            )

            total_records = sum(processed_counts)
            assert total_records == 2, f"Expected 2 total records, got {total_records}"


# --- Integration tests for concurrent APPEND uploads with real database ---


@pytest.mark.asyncio
class TestConcurrentAppendUploadsIntegration:
    """Integration tests for concurrent APPEND mode uploads with real database.

    Verifies that concurrent uploads to the same dashboard in APPEND mode
    correctly persist both datasets using the UPSERT mechanism without
    data corruption or loss.
    """

    @pytest.fixture
    async def test_dashboard(self, async_db_session, test_user: dict):
        """Create a test dashboard for integration tests."""
        from mkobi.db.repositories.access_repo import AccessRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.models.enums import DashboardPermission

        repo = DashboardRepository()
        dashboard = await repo.create(
            db=async_db_session,
            name=f"integration_test_dashboard_{uuid4().hex[:8]}",
            description="Dashboard for concurrent upload integration tests",
            template_release_id=THEISS_RELEASE_ID,
        )

        # Grant edit access to test user
        access_repo = AccessRepository()
        await access_repo.grant_access(
            db=async_db_session,
            user_id=test_user["id"],
            dashboard_id=dashboard.id,
            permission=DashboardPermission.EDIT,
        )
        await async_db_session.commit()

        return dashboard

    @pytest.fixture
    async def graph_for_dashboard(self, async_db_session, test_dashboard):
        """Create a graph for the dashboard."""
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import GraphType

        graph_repo = GraphRepository()
        graph = await graph_repo.create(
            db=async_db_session,
            dashboard_id=test_dashboard.id,
            name="Test Graph",
            type=GraphType.BAR,
            dimensions=["category"],
            metrics=["sales"],
        )
        await async_db_session.commit()
        return graph

    async def test_concurrent_append_uploads(
        self,
        async_db_session,
        test_dashboard,
        graph_for_dashboard,
    ):
        """Verify concurrent APPEND uploads complete successfully and data is preserved.

        Two sequential uploads in APPEND mode should both complete without errors,
        and the final aggregated data should contain records from both uploads.
        """
        from mkobi.data.storage.manager import StorageManager
        from mkobi.models.enums import GraphType
        from mkobi.models.filters import FilterRead
        from mkobi.models.graph import GraphRead
        from mkobi.services.aggregation_service import AggregationService

        dashboard_id = test_dashboard.id
        graph_id = graph_for_dashboard.id

        # Build graph_reads and filter_reads for aggregation
        graph_reads = [
            GraphRead(
                id=graph_id,
                name="Test Graph",
                type=GraphType.BAR,
                dashboard_id=dashboard_id,
                config={},
                dimensions=["category"],
                metrics=["sales"],
                created_at=datetime.now(UTC),
            )
        ]
        filter_reads: list[
            FilterRead
        ] = []  # No filters to avoid duplicate column names in groupby

        # Initialize services with real database session
        agg_service = AggregationService()
        storage_manager = StorageManager(async_db_session)

        # Create test data for two uploads
        df1 = pl.DataFrame({"category": ["A", "B"], "sales": [100, 200]})
        df2 = pl.DataFrame({"category": ["C", "D"], "sales": [300, 400]})

        # First upload in APPEND mode
        records1 = await agg_service.aggregate_for_dashboard(
            df1, graph_reads, filter_reads, metric_agg="sum"
        )
        aggregates1 = [
            {"graph_id": r["graph_id"], "dims": r["dims"], "metrics": r["metrics"]}
            for r in records1
        ]
        await storage_manager.save_aggregates(
            dashboard_id=dashboard_id,
            aggregates=aggregates1,
            clear_old=False,
        )

        # Second upload in APPEND mode
        records2 = await agg_service.aggregate_for_dashboard(
            df2, graph_reads, filter_reads, metric_agg="sum"
        )
        aggregates2 = [
            {"graph_id": r["graph_id"], "dims": r["dims"], "metrics": r["metrics"]}
            for r in records2
        ]
        await storage_manager.save_aggregates(
            dashboard_id=dashboard_id,
            aggregates=aggregates2,
            clear_old=False,
        )

        # Commit to persist data within the SAVEPOINT transaction
        # (async_db_session fixture handles SAVEPOINT, rollback happens after test)

        # Verify both datasets are present in the database
        all_records = await storage_manager.get_aggregates(dashboard_id)

        categories_found = {rec["dims"].get("category") for rec in all_records}
        assert "A" in categories_found, "Data from first upload should be present"
        assert "B" in categories_found, "Data from first upload should be present"
        assert "C" in categories_found, "Data from second upload should be present"
        assert "D" in categories_found, "Data from second upload should be present"

        # Verify no data corruption - all 4 records should exist
        assert len(all_records) == 4, f"Expected 4 records, got {len(all_records)}"


# --- DP-005 dtype matrix ---


@pytest.mark.asyncio
class TestStoreAggregatesDtypeMatrix:
    """DP-005: the filter-value write coerces native scalars to text.

    ``asyncpg`` refuses a Python ``int`` / ``float`` / ``bool`` at parameter
    binding, before SQLAlchemy or PostgreSQL coercion, so a dashboard whose
    filter dimension carries a year, amount or flag value cannot ingest. The
    landed fix (commit ``8953bf7``) is
    ``str_values = [str(value) for value in fvalues]`` in ``_store_aggregates``
    before each ``save_filter_values`` call. This matrix exercises that boundary
    for every native scalar type and asserts the write also stays readable
    through ``get_by_graph_id``'s ``dims[key].astext == str(value)`` comparison,
    which applies the same ``str()`` on the read side.

    Residual read-path divergence found while building this matrix, recorded and
    not fixed here (out of DP-005's write-boundary scope): a Polars Boolean
    dimension is written to ``dims`` as a JSONB boolean, whose ``astext``
    renders lower-case (``true``), while the filter-value list stores
    ``str(True)`` = ``"True"``. ``get_by_graph_id(filters={"value": "True"})``
    therefore matches nothing; only the lower-case ``"true"`` matches. Text,
    integer and float round-trip through the same comparison; a ``None``
    dimension (DP-103: a JSON ``null`` identity) round-trips through the
    read-path null arm instead. The boolean write-boundary is still exercised
    below -- that is DP-005's reach -- and the read-side mismatch is reported,
    not papered over.
    """

    @pytest.fixture
    async def matrix_dashboard(self, async_db_session):
        """Create a dashboard, graph and bound filter for the dtype matrix."""
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import FilterType, GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"dtype_matrix_{uuid4().hex[:8]}",
            description="dtype matrix dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Matrix Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["value"],
            metrics=["sales"],
        )
        matrix_filter = await FilterRepository().get_by_name("value", async_db_session)
        if matrix_filter is None:
            matrix_filter = await FilterRepository().create(
                db=async_db_session,
                name="value",
                type=FilterType.SELECT,
                config={"field": "value"},
            )
        await DashboardFilterRepository().bind_filter(
            dashboard_id=dashboard.id,
            filter_id=matrix_filter.id,
            db=async_db_session,
        )
        await async_db_session.commit()
        return dashboard, graph

    async def test_native_dtypes_do_not_raise_at_repository_boundary(
        self, async_db_session, matrix_dashboard
    ):
        """Every native scalar dimension dtype round-trips without raising.

        ``asyncpg`` rejects a non-``str`` parameter at binding, so each row's
        write exercises the ``str_values`` coercion before
        ``save_filter_values``. The stored filter value is the ``str()`` form.
        A ``None`` dimension (DP-103: a JSON ``null`` identity) is skipped by
        ``extract_filter_values``, so it contributes no filter value at all --
        it is neither ``""`` nor ``"None"``.
        """
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        dashboard, graph = matrix_dashboard
        cases: list[tuple[pl.DataFrame, str]] = [
            (pl.DataFrame({"value": ["Electronics"], "sales": [100]}), "Electronics"),
            (pl.DataFrame({"value": [2026], "sales": [100]}), "2026"),
            (pl.DataFrame({"value": [19.5], "sales": [100]}), "19.5"),
            (pl.DataFrame({"value": [True], "sales": [100]}), "True"),
        ]

        for frame, expected_value in cases:
            await _store_aggregates(
                df=frame,
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="overwrite",
                db_session=async_db_session,
            )

            values = await DashboardFilterValuesRepository().get_filter_values(
                dashboard_id=dashboard.id,
                filter_name="value",
                db=async_db_session,
            )
            assert all(isinstance(value, str) for value in values), (
                "filter values are stored as text; asyncpg rejects native scalars"
            )
            assert expected_value in values, (
                f"expected the str() form {expected_value!r} in {values!r}"
            )

        # The null identity contributes no filter value: the missing category is
        # not a selectable label and must not become "" or "None" (DP-103).
        await _store_aggregates(
            df=pl.DataFrame({"value": [None], "sales": [100]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        null_values = await DashboardFilterValuesRepository().get_filter_values(
            dashboard_id=dashboard.id,
            filter_name="value",
            db=async_db_session,
        )
        assert "" not in null_values
        assert "None" not in null_values

    async def test_native_dtypes_match_via_get_by_graph_id(
        self, async_db_session, matrix_dashboard
    ):
        """Each stored scalar matches through the read path's astext comparison.

        ``get_by_graph_id`` compares ``dims[key].astext == str(value)``. The
        stored aggregate dim for text/int/float renders in JSONB as the same
        text ``str(value)`` produces, so the same coercion fixes the write and
        the read direction. A ``None`` dimension stores a JSON ``null`` and is
        matched by a ``None`` filter through the read-path null arm (DP-103),
        not by the empty string.
        """
        from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository

        dashboard, graph = matrix_dashboard
        cases: list[tuple[pl.DataFrame, object]] = [
            (pl.DataFrame({"value": ["Electronics"], "sales": [100]}), "Electronics"),
            (pl.DataFrame({"value": [2026], "sales": [100]}), "2026"),
            (pl.DataFrame({"value": [19.5], "sales": [100]}), "19.5"),
            (pl.DataFrame({"value": [None], "sales": [100]}), None),
        ]

        for frame, read_value in cases:
            await _store_aggregates(
                df=frame,
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="overwrite",
                db_session=async_db_session,
            )

            rows = await AggregatedDataRepository().get_by_graph_id(
                graph_id=graph.id,
                db=async_db_session,
                filters={"value": read_value},
            )
            assert rows, (
                f"get_by_graph_id should match the stored dim for {read_value!r} "
                f"through the read-path predicate"
            )


# --- DP-206 / DP-207: one bounded vocabulary rebuild, cleared unconditionally ---


@pytest.mark.asyncio
class TestFilterVocabularyRebuild:
    """The filter vocabulary is cleared unconditionally and rebuilt from one path.

    DP-206: the clear used to sit inside the ``if filter_names`` guard, so a
    dashboard whose filters were all removed kept its previous option list
    forever and reusing a filter name later exposed those stale values.
    DP-207: APPEND rebuilt from a bounded DISTINCT query while OVERWRITE rebuilt
    from the in-memory record list, so the two modes could publish different
    option membership for identical stored data.
    """

    @staticmethod
    async def _create_dashboard_with_filter(
        async_db_session, *, bind_filter: bool = True
    ):
        """Create a dashboard, a ``category`` graph and (optionally) its filter."""
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import FilterType, GraphType

        suffix = uuid4().hex[:8]
        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"vocabulary_{suffix}",
            description="filter vocabulary rebuild",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name=f"vocabulary_graph_{suffix}",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        category_filter = await FilterRepository().get_by_name(
            "category", async_db_session
        )
        if category_filter is None:
            category_filter = await FilterRepository().create(
                db=async_db_session,
                name="category",
                type=FilterType.SELECT,
                config={"field": "category"},
            )
        if bind_filter:
            await DashboardFilterRepository().bind_filter(
                dashboard_id=dashboard.id,
                filter_id=category_filter.id,
                db=async_db_session,
            )
        await async_db_session.commit()
        return dashboard, graph, category_filter

    @pytest.mark.parametrize(
        ("cap", "expected"),
        [
            (4, ["alpha", "beta", "gamma"]),
            (3, ["alpha", "beta", "gamma"]),
            (2, ["alpha", "beta"]),
        ],
        ids=["under-cap", "at-cap", "over-cap"],
    )
    async def test_filter_value_list_is_identical_for_both_write_modes(
        self, async_db_session, monkeypatch, cap, expected
    ):
        """APPEND and OVERWRITE publish the same bounded option membership.

        The three cases cover a value count under, at and over the configured
        per-filter cap: both modes read the same bounded, deterministic DISTINCT
        path, so neither the mode nor the cap boundary can make them diverge.
        """
        from mkobi.config import get_config
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        # The rebuild is bounded by the configured per-filter cap; override the
        # live setting for this test only.
        monkeypatch.setattr(get_config().data, "max_filter_dim_values", cap)

        frame = pl.DataFrame({
            "category": ["alpha", "beta", "gamma"],
            "sales": [1, 2, 3],
        })

        overwrite_dashboard, _, _ = await self._create_dashboard_with_filter(
            async_db_session
        )
        await _store_aggregates(
            df=frame,
            dashboard_id=overwrite_dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )

        append_dashboard, _, _ = await self._create_dashboard_with_filter(
            async_db_session
        )
        await _store_aggregates(
            df=frame,
            dashboard_id=append_dashboard.id,
            task_id=str(uuid4()),
            mode="append",
            db_session=async_db_session,
        )

        repo = DashboardFilterValuesRepository()
        overwrite_values = await repo.get_filter_values(
            dashboard_id=overwrite_dashboard.id,
            filter_name="category",
            db=async_db_session,
        )
        append_values = await repo.get_filter_values(
            dashboard_id=append_dashboard.id,
            filter_name="category",
            db=async_db_session,
        )

        assert overwrite_values == expected, (
            f"OVERWRITE must publish {expected}, got {overwrite_values}"
        )
        assert append_values == expected, (
            f"APPEND must publish {expected}, got {append_values}"
        )
        assert overwrite_values == append_values, (
            "identical stored data must publish identical option membership"
        )
        assert len(overwrite_values) <= cap, "the rebuild must stay capped"

    async def test_upload_to_dashboard_without_filters_clears_stale_filter_values(
        self, async_db_session
    ):
        """Removing every filter and uploading leaves zero stale option values.

        The vocabulary clear must not be guarded by the presence of filters: a
        dashboard with a previously populated option list, no bound filters and
        a fresh upload ends with no values, and reusing the filter name later
        does not resurrect the old list.
        """
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        dashboard, _, category_filter = await self._create_dashboard_with_filter(
            async_db_session
        )
        repo = DashboardFilterValuesRepository()

        # Stale option values from the previous filter configuration.
        await repo.save_filter_values(
            dashboard.id, "category", ["Legacy"], async_db_session
        )
        await async_db_session.commit()
        assert await repo.get_filter_values(
            dashboard.id, "category", async_db_session
        ) == ["Legacy"]

        # Remove every filter from the dashboard, then upload.
        await DashboardFilterRepository().unbind_filter(
            dashboard.id, category_filter.id, async_db_session
        )
        await async_db_session.commit()

        await _store_aggregates(
            df=pl.DataFrame({"category": ["alpha"], "sales": [1]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )

        assert (
            await repo.get_filter_values(dashboard.id, "category", async_db_session)
            == []
        ), "the stale option list must be cleared even with no filters"

        # Reusing the filter name exposes zero stale values.
        await DashboardFilterRepository().bind_filter(
            dashboard_id=dashboard.id,
            filter_id=category_filter.id,
            db=async_db_session,
        )
        await async_db_session.commit()
        assert (
            await repo.get_filter_values(dashboard.id, "category", async_db_session)
            == []
        ), "a reused filter name must not resurrect stale values"

    async def test_option_rebuild_failure_rolls_back_aggregates_and_options(
        self, async_db_session
    ):
        """A failure while rebuilding options rolls the aggregate write back too.

        Aggregates, the option rebuild and the caller's terminal status share one
        transaction, so an injected failure at the option-persist step must leave
        the previously published aggregate row and option value exactly intact.
        """
        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.models.dashboard_filter_values import DashboardFilterValue
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        dashboard, graph, _ = await self._create_dashboard_with_filter(async_db_session)
        # ``rollback()`` expires loaded instances; keep the plain identifiers so
        # the assertions after the failure never trigger a lazy refresh.
        dashboard_id = dashboard.id
        graph_id = graph.id

        # Previously published state that must survive the failed run.
        async_db_session.add(
            AggregatedData(
                dashboard_id=dashboard_id,
                graph_id=graph_id,
                dims={"category": "Alpha"},
                metrics={"sales_sum": 100},
            )
        )
        async_db_session.add(
            DashboardFilterValue(
                dashboard_id=dashboard_id,
                filter_name="category",
                filter_value="Alpha",
            )
        )
        await async_db_session.commit()

        with patch.object(
            DashboardFilterValuesRepository,
            "save_filter_values",
            AsyncMock(side_effect=RuntimeError("injected option rebuild failure")),
        ):
            with pytest.raises(RuntimeError, match="injected option rebuild failure"):
                await _store_aggregates(
                    df=pl.DataFrame({"category": ["beta"], "sales": [7]}),
                    dashboard_id=dashboard_id,
                    task_id=str(uuid4()),
                    mode="overwrite",
                    db_session=async_db_session,
                )
        # The caller owns the transaction boundary (``session.begin()`` in
        # production); the failure rolls the whole unit back -- aggregate write,
        # option clear/rebuild and the terminal status together.
        await async_db_session.rollback()

        stored = await async_db_session.execute(
            select(AggregatedData).where(AggregatedData.dashboard_id == dashboard_id)
        )
        stored_rows = list(stored.scalars().all())
        assert [(row.dims, row.metrics) for row in stored_rows] == [
            ({"category": "Alpha"}, {"sales_sum": 100})
        ], "the aggregate write must be rolled back with the option rebuild"

        values = await DashboardFilterValuesRepository().get_filter_values(
            dashboard_id=dashboard_id,
            filter_name="category",
            db=async_db_session,
        )
        assert values == ["Alpha"], "the option mutations must be rolled back too"


# --- DP-212: the APPEND measure-key contract ---


@pytest.mark.asyncio
class TestAppendMeasureContract:
    """DP-212: APPEND refuses an incompatible stored measure-key set.

    An APPEND upserts only the rows for the incoming dimension keys, so a metric
    addition, a metric removal or an aggregation-function change would leave
    every row it does not touch serving measure names the configuration no longer
    produces. Every stored row of every affected chart is compared with the
    expected key set before anything is written; only an explicit full OVERWRITE
    from complete inputs replaces the keys.
    """

    @staticmethod
    async def _create_dashboard(
        async_db_session,
        graph_names,
        *,
        metrics,
        dimensions=("category",),
    ):
        """Create a dashboard and one chart per name; return ``(dashboard, graphs)``."""
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"measure_contract_{uuid4().hex[:8]}",
            description="append measure contract",
            template_release_id=THEISS_RELEASE_ID,
        )
        graphs = [
            await GraphRepository().create(
                db=async_db_session,
                dashboard_id=dashboard.id,
                name=name,
                type=GraphType.TABLE,
                config={},
                dimensions=list(dimensions),
                metrics=list(metrics),
            )
            for name in graph_names
        ]
        await async_db_session.commit()
        return dashboard, graphs

    @staticmethod
    async def _seed_row(async_db_session, dashboard_id, graph_id, dims, metrics):
        """Insert one stored aggregate row directly, bypassing the service."""
        from mkobi.db.models.aggregated_data import AggregatedData

        async_db_session.add(
            AggregatedData(
                dashboard_id=dashboard_id,
                graph_id=graph_id,
                dims=dims,
                metrics=metrics,
            )
        )
        await async_db_session.commit()

    @staticmethod
    async def _stored_rows(async_db_session, dashboard_id):
        """Read the stored ``(dims, metrics)`` pairs, normalised for comparison."""
        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData

        result = await async_db_session.execute(
            select(AggregatedData).where(AggregatedData.dashboard_id == dashboard_id)
        )
        return sorted(
            (tuple(sorted(row.dims.items())), tuple(sorted(row.metrics.items())))
            for row in result.scalars().all()
        )

    @staticmethod
    async def _seed_option_value(async_db_session, dashboard_id, value="Legacy"):
        """Store one filter option value that a clear would wipe."""
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        await DashboardFilterValuesRepository().save_filter_values(
            dashboard_id, "category", [value], async_db_session
        )
        await async_db_session.commit()

    @staticmethod
    async def _option_values(async_db_session, dashboard_id):
        """Read the dashboard's stored ``category`` option values."""
        from mkobi.db.repositories.dashboard_filter_values_repo import (
            DashboardFilterValuesRepository,
        )

        return await DashboardFilterValuesRepository().get_filter_values(
            dashboard_id=dashboard_id,
            filter_name="category",
            db=async_db_session,
        )

    async def test_append_after_metric_agg_change_does_not_mix_measure_names(
        self, async_db_session
    ):
        """An aggregation-function change is refused before any mutation.

        The stored rows carry ``sales_sum``; the configured ``mean`` would emit
        ``sales_mean`` on the incoming rows only, leaving one chart with two
        measure-name vocabularies. The refusal names the chart, directs the
        operator to a full OVERWRITE, and leaves both the aggregate rows and the
        filter options exactly as they were.
        """
        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales"]
        )
        await _store_aggregates(
            df=pl.DataFrame({"category": ["A", "B"], "sales": [10, 20]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        await self._seed_option_value(async_db_session, dashboard.id)
        stored_before = await self._stored_rows(async_db_session, dashboard.id)
        assert stored_before == [
            ((("category", "A"),), (("sales_sum", 10),)),
            ((("category", "B"),), (("sales_sum", 20),)),
        ]

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=pl.DataFrame({"category": ["A"], "sales": [30]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="append",
                db_session=async_db_session,
                processing_config_dict={"metric_agg": "mean"},
            )

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "Revenue" in exc_info.value.detail
        assert "OVERWRITE" in exc_info.value.detail

        # No aggregate row changed and no option value was cleared.
        assert await self._stored_rows(async_db_session, dashboard.id) == stored_before
        assert await self._option_values(async_db_session, dashboard.id) == ["Legacy"]

    async def test_append_after_metric_addition_is_refused(self, async_db_session):
        """Adding a metric makes every stored row incompatible."""
        from mkobi.db.repositories.graph_repo import GraphRepository

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales"]
        )
        await _store_aggregates(
            df=pl.DataFrame({"category": ["A"], "sales": [10]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        stored_before = await self._stored_rows(async_db_session, dashboard.id)

        # The chart gains a second metric: the stored row has no ``profit_sum``.
        await GraphRepository().update(
            id=graph.id, db=async_db_session, metrics=["sales", "profit"]
        )
        await async_db_session.commit()

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=pl.DataFrame({"category": ["B"], "sales": [5], "profit": [1]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="append",
                db_session=async_db_session,
            )

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "Revenue" in exc_info.value.detail
        assert await self._stored_rows(async_db_session, dashboard.id) == stored_before

    async def test_append_after_metric_removal_is_refused(self, async_db_session):
        """Removing a metric leaves an orphaned measure key on every stored row."""
        from mkobi.db.repositories.graph_repo import GraphRepository

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales", "profit"]
        )
        await _store_aggregates(
            df=pl.DataFrame({"category": ["A"], "sales": [10], "profit": [1]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        stored_before = await self._stored_rows(async_db_session, dashboard.id)

        await GraphRepository().update(
            id=graph.id, db=async_db_session, metrics=["sales"]
        )
        await async_db_session.commit()

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=pl.DataFrame({"category": ["B"], "sales": [5]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="append",
                db_session=async_db_session,
            )

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "Revenue" in exc_info.value.detail
        assert await self._stored_rows(async_db_session, dashboard.id) == stored_before

    async def test_append_is_refused_when_the_union_of_mixed_rows_would_match(
        self, async_db_session
    ):
        """Per-row comparison: a matching union of mixed rows is still refused."""
        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales", "profit"]
        )
        # Row A carries both measures, row B only one. The union of the stored
        # keys equals the expected set, so only a per-row comparison refuses.
        await self._seed_row(
            async_db_session,
            dashboard.id,
            graph.id,
            {"category": "A"},
            {"sales_sum": 1, "profit_sum": 2},
        )
        await self._seed_row(
            async_db_session,
            dashboard.id,
            graph.id,
            {"category": "B"},
            {"sales_sum": 3},
        )
        stored_before = await self._stored_rows(async_db_session, dashboard.id)

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=pl.DataFrame({"category": ["C"], "sales": [4], "profit": [5]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="append",
                db_session=async_db_session,
            )

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert "Revenue" in exc_info.value.detail
        assert await self._stored_rows(async_db_session, dashboard.id) == stored_before

    async def test_initial_append_on_a_chart_with_no_stored_rows_succeeds(
        self, async_db_session
    ):
        """A chart with no stored row is not a mismatch: the first append lands."""
        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales"]
        )

        processed = await _store_aggregates(
            df=pl.DataFrame({"category": ["A", "B"], "sales": [10, 20]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="append",
            db_session=async_db_session,
        )

        assert processed == 2
        assert await self._stored_rows(async_db_session, dashboard.id) == [
            ((("category", "A"),), (("sales_sum", 10),)),
            ((("category", "B"),), (("sales_sum", 20),)),
        ]

    async def test_append_with_the_same_keys_in_a_different_order_succeeds(
        self, async_db_session
    ):
        """Key order alone is not a change; the managed coverage key is excluded."""
        from mkobi.models.ingestion_batch import COVERAGE_KEY

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales", "profit"]
        )
        # The same key set, stored in a different order and beside the managed
        # coverage key that publication bookkeeping adds.
        await self._seed_row(
            async_db_session,
            dashboard.id,
            graph.id,
            {"category": "A"},
            {"profit_sum": 2, COVERAGE_KEY: 1, "sales_sum": 1},
        )

        processed = await _store_aggregates(
            df=pl.DataFrame({"category": ["B"], "sales": [3], "profit": [4]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="append",
            db_session=async_db_session,
        )

        assert processed == 1
        keys_by_dim = {
            dims[0][1]: {key for key, _ in metrics}
            for dims, metrics in await self._stored_rows(async_db_session, dashboard.id)
        }
        assert keys_by_dim == {
            "A": {"profit_sum", "sales_sum", COVERAGE_KEY},
            "B": {"profit_sum", "sales_sum"},
        }

    @pytest.mark.parametrize("case", ["coverage-key-only", "empty-metrics"])
    async def test_stored_row_without_measures_is_refused(self, async_db_session, case):
        """A stored row with no measure key is a mismatch, not "no stored rows"."""
        from mkobi.models.ingestion_batch import COVERAGE_KEY

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales"]
        )
        stored_metrics = {COVERAGE_KEY: 1} if case == "coverage-key-only" else {}
        await self._seed_row(
            async_db_session,
            dashboard.id,
            graph.id,
            {"category": "A"},
            stored_metrics,
        )

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=pl.DataFrame({"category": ["B"], "sales": [5]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="append",
                db_session=async_db_session,
            )

        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR, case
        assert "Revenue" in exc_info.value.detail
        assert "OVERWRITE" in exc_info.value.detail

    async def test_multiple_affected_charts_are_named_deterministically(
        self, async_db_session
    ):
        """Every affected chart is named, bounded, and sorted by name."""
        dashboard, graphs = await self._create_dashboard(
            async_db_session, ["Zulu", "Mike", "Alpha"], metrics=["sales"]
        )
        for index, graph in enumerate(graphs):
            # Each stored row lacks the ``profit_sum`` key the chart now declares.
            await self._seed_row(
                async_db_session,
                dashboard.id,
                graph.id,
                {"category": f"cat{index}"},
                {"sales_sum": index},
            )

        from mkobi.db.repositories.graph_repo import GraphRepository

        for graph in graphs:
            await GraphRepository().update(
                id=graph.id, db=async_db_session, metrics=["sales", "profit"]
            )
        await async_db_session.commit()

        with pytest.raises(AppException) as exc_info:
            await _store_aggregates(
                df=pl.DataFrame({"category": ["Z"], "sales": [1], "profit": [2]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="append",
                db_session=async_db_session,
            )

        detail = exc_info.value.detail
        assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
        assert all(name in detail for name in ("'Alpha'", "'Mike'", "'Zulu'")), detail
        assert (
            detail.index("'Alpha'") < detail.index("'Mike'") < detail.index("'Zulu'")
        ), "affected charts must be named in a deterministic (sorted) order"

    async def test_full_overwrite_replaces_keys_then_same_contract_appends_preserve(
        self, async_db_session
    ):
        """OVERWRITE repairs the keys; later same-contract appends leave rows alone."""
        from mkobi.db.repositories.graph_repo import GraphRepository

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales"]
        )
        await _store_aggregates(
            df=pl.DataFrame({"category": ["A"], "sales": [10]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        await GraphRepository().update(
            id=graph.id, db=async_db_session, metrics=["sales", "profit"]
        )
        await async_db_session.commit()

        # The operator's repair: a full OVERWRITE from complete inputs.
        repaired = await _store_aggregates(
            df=pl.DataFrame({
                "category": ["A", "B"],
                "sales": [10, 20],
                "profit": [1, 2],
            }),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="overwrite",
            db_session=async_db_session,
        )
        assert repaired == 2
        assert await self._stored_rows(async_db_session, dashboard.id) == [
            (
                (("category", "A"),),
                (("profit_sum", 1), ("sales_sum", 10)),
            ),
            (
                (("category", "B"),),
                (("profit_sum", 2), ("sales_sum", 20)),
            ),
        ]

        # A same-contract append adds its own row and leaves A and B untouched.
        appended = await _store_aggregates(
            df=pl.DataFrame({"category": ["C"], "sales": [30], "profit": [3]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="append",
            db_session=async_db_session,
        )
        assert appended == 1
        assert await self._stored_rows(async_db_session, dashboard.id) == [
            (
                (("category", "A"),),
                (("profit_sum", 1), ("sales_sum", 10)),
            ),
            (
                (("category", "B"),),
                (("profit_sum", 2), ("sales_sum", 20)),
            ),
            (
                (("category", "C"),),
                (("profit_sum", 3), ("sales_sum", 30)),
            ),
        ]

    async def test_overwrite_never_probes_the_stored_measures(self, async_db_session):
        """OVERWRITE replaces the rows outright, so the APPEND probe never runs."""
        from mkobi.data.storage.manager import StorageManager

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales"]
        )
        await self._seed_row(
            async_db_session, dashboard.id, graph.id, {}, {"legacy": 1}
        )

        with patch.object(
            StorageManager,
            "find_measure_key_mismatches",
            AsyncMock(side_effect=AssertionError("OVERWRITE must not probe")),
        ):
            processed = await _store_aggregates(
                df=pl.DataFrame({"category": ["A"], "sales": [10]}),
                dashboard_id=dashboard.id,
                task_id=str(uuid4()),
                mode="overwrite",
                db_session=async_db_session,
            )

        assert processed == 1
        assert await self._stored_rows(async_db_session, dashboard.id) == [
            ((("category", "A"),), (("sales_sum", 10),)),
        ]

    async def test_published_measure_keys_match_the_declared_metrics(
        self, async_db_session
    ):
        """The chart API serves exactly the declared measure keys, no coverage key."""
        from mkobi.db.repositories.aggregated_data_repo import (
            AggregatedDataRepository,
        )
        from mkobi.models.ingestion_batch import COVERAGE_KEY

        dashboard, (graph,) = await self._create_dashboard(
            async_db_session, ["Revenue"], metrics=["sales", "profit"]
        )
        await self._seed_row(
            async_db_session,
            dashboard.id,
            graph.id,
            {"category": "A"},
            {"profit_sum": 2, COVERAGE_KEY: 1, "sales_sum": 1},
        )
        await _store_aggregates(
            df=pl.DataFrame({"category": ["B"], "sales": [3], "profit": [4]}),
            dashboard_id=dashboard.id,
            task_id=str(uuid4()),
            mode="append",
            db_session=async_db_session,
        )

        rows = await AggregatedDataRepository().get_by_graph_id(
            graph_id=graph.id, db=async_db_session
        )
        published_keys = {
            key for row in rows for key in row.metrics if key != COVERAGE_KEY
        }
        assert published_keys == {"profit_sum", "sales_sum"}


# --- DP-004 empty-selection guard ---


@pytest.mark.asyncio
class TestEmptySelectionGuard:
    """DP-004 / D-05-N(a): a zero-row selection fails the run, keeping state.

    The guard here covers the shape where a chart's declared fields are all
    present but the transformed/filtered frame yields no rows for it (the
    declared-field-absent preflight is a separate, earlier failure). The run is
    written FAILED, the previous aggregate rows and filter values are preserved,
    and the message names the skipped charts via ``_empty_selection_detail``.
    """

    async def test_empty_overwrite_selection_fails_and_preserves_state(
        self, async_db_session
    ):
        import tempfile
        from pathlib import Path

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.models.dashboard_filter_values import DashboardFilterValue
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import FilterType, GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"empty_selection_{uuid4().hex[:8]}",
            description="empty selection dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Skipped Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        empty_filter = await FilterRepository().get_by_name(
            "category", async_db_session
        )
        if empty_filter is None:
            empty_filter = await FilterRepository().create(
                db=async_db_session,
                name="category",
                type=FilterType.SELECT,
                config={"field": "category"},
            )
        await DashboardFilterRepository().bind_filter(
            dashboard_id=dashboard.id,
            filter_id=empty_filter.id,
            db=async_db_session,
        )

        # Previous state that must survive the failed overwrite.
        async_db_session.add(
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"category": "Alpha"},
                metrics={"sales": 100},
            )
        )
        async_db_session.add(
            DashboardFilterValue(
                dashboard_id=dashboard.id,
                filter_name="category",
                filter_value="Alpha",
            )
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        # A frame that carries the graph's declared columns (so the declared-field
        # preflight passes) but whose rows are all removed by a configured filter,
        # so the aggregation produces zero records for the graph. This keeps
        # ``_empty_selection_detail`` as the exercised guard path (declared fields
        # present, zero post-filter rows), distinct from the declared-field-absent
        # preflight.
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\nAlpha,10\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException) as exc_info:
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict={
                        "filters": [
                            {
                                "column": "category",
                                "operator": "==",
                                "value": "__no_match__",
                            }
                        ]
                    },
                    mode="overwrite",
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert "Skipped Graph" in exc_info.value.detail

            # Ruled status and message: FAILED with the DISTINCT
            # PROCESSING_EMPTY_SELECTION sentence (not the generic "Processing
            # failed"). The chart-name detail IS durable now: it lands in
            # ``processing_logs.detail`` (DP-104) and is surfaced on the response.
            refreshed_log = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed_log is not None
            assert refreshed_log.status == ProcessingStatus.FAILED
            assert refreshed_log.message == (
                "Processing failed: no aggregates produced for one or more charts"
            )
            assert (
                refreshed_log.error_code == ErrorCode.PROCESSING_EMPTY_SELECTION.value
            )
            assert "Skipped Graph" in (refreshed_log.detail or "")

            # Previous aggregate rows are preserved, never silently cleared.
            from sqlalchemy import select

            stored = await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
            stored_rows = list(stored.scalars().all())
            assert len(stored_rows) == 1
            assert stored_rows[0].dims == {"category": "Alpha"}

            # Previous filter values are preserved too.
            stored_filters = await async_db_session.execute(
                select(DashboardFilterValue).where(
                    DashboardFilterValue.dashboard_id == dashboard.id
                )
            )
            filter_rows = list(stored_filters.scalars().all())
            assert len(filter_rows) == 1
            assert filter_rows[0].filter_value == "Alpha"
        finally:
            csv_path.unlink(missing_ok=True)

    async def test_empty_selection_detail_reaches_the_client(
        self, async_db_session, test_user
    ):
        """DP-104: the skipped-graph detail reaches the read-path response.

        The durable row carries the chart names; ``DataService.get_processing_status``
        surfaces the same detail on ``ProcessingStatusResponse.detail`` alongside
        ``error_code``. This closes the "reaches a client-visible surface"
        acceptance criterion.
        """
        import tempfile
        from pathlib import Path

        from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType
        from mkobi.services.data_service import DataService

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"empty_selection_client_{uuid4().hex[:8]}",
            description="empty selection client dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Skipped Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            # Declared columns present; a configured filter removes every row so
            # the graph produces zero records and the empty-selection guard runs.
            handle.write(b"category,sales\nAlpha,10\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException):
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict={
                        "filters": [
                            {
                                "column": "category",
                                "operator": "==",
                                "value": "__no_match__",
                            }
                        ]
                    },
                    mode="overwrite",
                    db_session=async_db_session,
                )

            service = DataService(
                agg_repo=AggregatedDataRepository(),
                log_repo=ProcessingLogRepository(),
                graph_repo=GraphRepository(),
            )
            response = await service.get_processing_status(
                log.id, test_user["id"], async_db_session
            )

            assert response.status == ProcessingStatus.FAILED
            assert response.error_code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert "Skipped Graph" in (response.detail or "")
        finally:
            csv_path.unlink(missing_ok=True)

    async def test_graph_less_dashboard_fails_and_stores_nothing(
        self, async_db_session
    ):
        """DP-105: a graph-less dashboard fails, it does not silently COMPLETE.

        End-to-end through ``process_csv_background`` with ZERO graphs seeded:
        the run is FAILED with ``PROCESSING_EMPTY_SELECTION``, and no
        ``aggregated_data`` rows exist for the dashboard.
        """
        import tempfile
        from pathlib import Path

        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"graphless_{uuid4().hex[:8]}",
            description="graph-less dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\nAlpha,10\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException) as exc_info:
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict=None,
                    mode="overwrite",
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert exc_info.value.detail  # clear, non-empty message

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.FAILED
            assert refreshed.error_code == ErrorCode.PROCESSING_EMPTY_SELECTION.value
            assert refreshed.detail  # durable detail present

            # Nothing was stored for the dashboard.
            stored = await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
            assert list(stored.scalars().all()) == []
        finally:
            csv_path.unlink(missing_ok=True)


class TestGraphPreflightBeforePersistence:
    """DP-202: declared graph grain and measures are a precondition of persistence.

    A declared dimension or metric absent from the transformed frame fails the
    run with ``PROCESSING_EMPTY_SELECTION`` naming the chart and the missing
    fields, before either write table is cleared. A chart with no declared
    dimensions is valid; when no filter supplies a grain it is skipped and the
    worker guard refuses publication both as the only chart and alongside a
    chart that does produce rows.
    """

    @pytest.mark.parametrize("mode", ["overwrite", "append"])
    async def test_graph_dimension_absent_from_frame_fails_the_run(
        self, async_db_session, mode
    ):
        """A declared dimension absent from the frame fails before any write.

        Proves both write modes fail before the previous aggregate rows and the
        filter values are touched: a prior aggregate row and a prior filter value
        survive the failed run.
        """
        import tempfile
        from pathlib import Path

        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.models.dashboard_filter_values import DashboardFilterValue
        from mkobi.db.repositories.dashboard_filter_repo import (
            DashboardFilterRepository,
        )
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.filter_repo import FilterRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import FilterType, GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"preflight_dim_{uuid4().hex[:8]}",
            description="declared dimension preflight",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Declared Dimension Chart",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        # Bind a filter whose column IS present, so a clear_dashboard_values call
        # would run if the guard were reached.
        region_filter = await FilterRepository().get_by_name("region", async_db_session)
        if region_filter is None:
            region_filter = await FilterRepository().create(
                db=async_db_session,
                name="region",
                type=FilterType.SELECT,
                config={"field": "region"},
            )
        await DashboardFilterRepository().bind_filter(
            dashboard_id=dashboard.id,
            filter_id=region_filter.id,
            db=async_db_session,
        )

        # Previous state that must survive the failed run.
        async_db_session.add(
            AggregatedData(
                dashboard_id=dashboard.id,
                graph_id=graph.id,
                dims={"category": "Alpha"},
                metrics={"sales_sum": 100},
            )
        )
        async_db_session.add(
            DashboardFilterValue(
                dashboard_id=dashboard.id,
                filter_name="region",
                filter_value="North",
            )
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        # The declared dimension `category` is absent; `region` and `sales` are
        # present.
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"region,sales\nNorth,10\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException) as exc_info:
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict=None,
                    mode=mode,
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert "Declared Dimension Chart" in exc_info.value.detail
            assert "category" in exc_info.value.detail

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.FAILED
            assert refreshed.error_code == ErrorCode.PROCESSING_EMPTY_SELECTION.value
            assert "Declared Dimension Chart" in (refreshed.detail or "")

            # Previous aggregate rows are untouched.
            stored = await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
            stored_rows = list(stored.scalars().all())
            assert len(stored_rows) == 1
            assert stored_rows[0].dims == {"category": "Alpha"}

            # Previous filter values are untouched (the clear was never reached).
            stored_filters = await async_db_session.execute(
                select(DashboardFilterValue).where(
                    DashboardFilterValue.dashboard_id == dashboard.id
                )
            )
            filter_rows = list(stored_filters.scalars().all())
            assert len(filter_rows) == 1
            assert filter_rows[0].filter_value == "North"
        finally:
            csv_path.unlink(missing_ok=True)

    async def test_graph_metric_absent_from_frame_fails_the_run(self, async_db_session):
        """A declared metric absent from the frame fails before any write."""
        import tempfile
        from pathlib import Path

        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"preflight_metric_{uuid4().hex[:8]}",
            description="declared metric preflight",
            template_release_id=THEISS_RELEASE_ID,
        )
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Declared Metric Chart",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        # The declared metric `sales` is absent; `category` is present.
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,amount\nAlpha,10\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException) as exc_info:
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict=None,
                    mode="overwrite",
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert "Declared Metric Chart" in exc_info.value.detail
            assert "sales" in exc_info.value.detail

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.FAILED
            assert refreshed.error_code == ErrorCode.PROCESSING_EMPTY_SELECTION.value

            # Nothing was stored for the dashboard.
            stored = await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
            assert list(stored.scalars().all()) == []
        finally:
            csv_path.unlink(missing_ok=True)

    @pytest.mark.parametrize("include_producing_chart", [False, True])
    async def test_dimensionless_graph_without_grouping_is_refused(
        self, async_db_session, include_producing_chart
    ):
        """A chart with no effective grouping is skipped and the run is refused.

        Covers both the "only chart" shape and the "alongside a chart that
        produces rows" shape: the worker guard fails the run whenever ANY
        configured chart produces no rows, and does so before the overwrite
        clear (a prior producing-chart aggregate row survives).
        """
        import tempfile
        from pathlib import Path

        from sqlalchemy import select

        from mkobi.db.models.aggregated_data import AggregatedData
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"dimensionless_{uuid4().hex[:8]}",
            description="dimensionless without grouping",
            template_release_id=THEISS_RELEASE_ID,
        )
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Dimensionless Chart",
            type=GraphType.TABLE,
            config={},
            dimensions=[],
            metrics=["sales"],
        )
        producing_graph = None
        if include_producing_chart:
            producing_graph = await GraphRepository().create(
                db=async_db_session,
                dashboard_id=dashboard.id,
                name="Producing Chart",
                type=GraphType.TABLE,
                config={},
                dimensions=["category"],
                metrics=["sales"],
            )
            # A prior aggregate row that must survive the refused overwrite.
            async_db_session.add(
                AggregatedData(
                    dashboard_id=dashboard.id,
                    graph_id=producing_graph.id,
                    dims={"category": "Alpha"},
                    metrics={"sales_sum": 100},
                )
            )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\nAlpha,10\nBeta,20\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException) as exc_info:
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict=None,
                    mode="overwrite",
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.PROCESSING_EMPTY_SELECTION
            assert "Dimensionless Chart" in exc_info.value.detail

            stored = await async_db_session.execute(
                select(AggregatedData).where(
                    AggregatedData.dashboard_id == dashboard.id
                )
            )
            stored_rows = list(stored.scalars().all())
            if producing_graph is not None:
                # The producing chart's prior row survived the refused run.
                assert len(stored_rows) == 1
                assert stored_rows[0].graph_id == producing_graph.id
                assert stored_rows[0].dims == {"category": "Alpha"}
            else:
                assert stored_rows == []
        finally:
            csv_path.unlink(missing_ok=True)


class TestCeilingComesFromConfiguration:
    """Test 3: the loader ceiling is the configured value, not the 100 MiB literal.

    The worker used to construct ``CSVLoader()`` with no argument, so
    ``LoaderConfig.max_file_size`` fell back to a hard-coded 100 MiB that the
    environment cannot move. Patching the config the worker reads to a small
    ceiling and feeding a file above it must fail the run as FILE_TOO_LARGE.
    """

    async def test_worker_ceiling_is_configuration_driven(self, async_db_session):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"ceiling_{uuid4().hex[:8]}",
            description="ceiling dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Sales",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        # A valid CSV larger than the patched ceiling (4096 bytes).
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\n" + b"A,1\n" * 2000)
            csv_path = Path(handle.name)
        assert csv_path.stat().st_size > 4096

        try:
            with patch(
                "mkobi.workers.data_worker.get_config",
                return_value=SimpleNamespace(max_file_size=4096),
            ):
                with pytest.raises(AppException) as exc_info:
                    await process_csv_background(
                        file_path_str=str(csv_path),
                        task_id=task_id,
                        dashboard_id_str=str(dashboard.id),
                        processing_config_dict=None,
                        mode="overwrite",
                        db_session=async_db_session,
                    )

            assert exc_info.value.code == ErrorCode.FILE_TOO_LARGE

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.FAILED
            assert refreshed.error_code == ErrorCode.FILE_TOO_LARGE.value
        finally:
            csv_path.unlink(missing_ok=True)


class TestInvalidStoredMetricAggFailsDurably:
    """QLT-009: an invalid stored ``metric_agg`` fails with a typed durable row.

    The type-first chain is pinned end-to-end here, from the stored job payload
    to the row an operator reads. An unrecognised aggregation name in the
    stored ``processing_config`` reaches ``AggregationService`` unchanged, the
    service's ``resolve_metric_agg`` raises its typed ``AppException`` with
    ``VALIDATION_ERROR``, and the worker's failure handler writes that same
    classification to ``processing_logs``.

    Every assertion names a value the resolver produced rather than a generic
    failure: ``error_code`` is the type-first code, not the ``PROCESSING_FAILED``
    fallback a code-less exception would report; ``message`` is the fixed
    validation sentence; ``detail`` is the resolver's own sentence, so a
    text-matched or worker-composed classification would not satisfy it.
    """

    async def test_invalid_stored_metric_agg_fails_typed_durably(
        self, async_db_session
    ):
        """A worker run over an invalid stored ``metric_agg`` fails with the code.

        The dashboard and its log row are real, and the CSV is valid, so the run
        reaches the aggregate write. The stored payload carries the producer's
        top-level shape (DP-002) with an unrecognised value; preparation never
        reads ``metric_agg``, so the value arrives at the service untouched.
        """
        import tempfile
        from pathlib import Path

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        invalid_metric_agg = "not_a_function"

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"invalid_metric_agg_{uuid4().hex[:8]}",
            description="invalid metric_agg dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        # The graph's declared columns exist in the CSV, so the failure is the
        # aggregation-name resolution and not the empty-selection guard.
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Sales",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\nA,10\nA,20\nB,30\n")
            csv_path = Path(handle.name)

        try:
            with pytest.raises(AppException) as exc_info:
                await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict={"metric_agg": invalid_metric_agg},
                    mode="overwrite",
                    db_session=async_db_session,
                )

            # The raised failure is the service resolver's, carried unchanged.
            assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
            resolver_detail = (
                f"Unsupported aggregation function: '{invalid_metric_agg}'"
            )
            assert exc_info.value.detail == resolver_detail
            # The type-first classifier reports the code the resolver raised.
            assert _map_processing_error_to_code(exc_info.value) == (
                ErrorCode.VALIDATION_ERROR.value
            )

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.FAILED
            # The durable column carries the ``ErrorCode`` value ("VALIDATION_ERROR").
            assert refreshed.error_code == ErrorCode.VALIDATION_ERROR.value
            assert refreshed.error_code != ErrorCode.PROCESSING_FAILED.value, (
                "a code-less exception would report the generic fallback; the "
                "stored classification must be the resolver's own code"
            )
            assert refreshed.message == "Processing failed: validation error"
            assert refreshed.detail == resolver_detail, (
                "the durable detail must be the resolver's sentence, not a "
                "worker-composed or text-matched message"
            )
        finally:
            csv_path.unlink(missing_ok=True)


class TestNullableProcessingSettingsAreCoerced:
    """DP-101: the producer's ``dict(model)`` shape carries a present ``None``.

    ``DataService._execute_upload`` builds ``processing_config = dict(
    config_response.settings)``, i.e. ``dict()`` of a ``ProcessingSettingsModel``.
    ``dict(model)`` emits EVERY declared field, so a nullable field whose stored
    value is absent arrives as a PRESENT key carrying ``None`` -- not as an
    absent key. The worker read those values through ``.get(key, default)``,
    whose default only applies when the key is ABSENT, so it returned the
    present ``None``. For ``required_columns`` that ``None`` reached
    ``LoaderConfig.required_columns`` (``list[str]``, non-nullable) and raised
    ``ValidationError``; for ``metric_agg`` it reached
    ``AggregationFunctionEnum(str(None).strip().lower())`` and raised.

    The mapping below is model-derived, NOT a literal, so the present-``None``
    premise is genuinely exercised -- the gap the validation report recorded.
    """

    @staticmethod
    def _default_settings_mapping() -> dict:
        """The producer's shape, derived through the model, not a literal.

        ``dict(ProcessingSettingsModel.model_validate({...}))`` includes every
        declared nullable field; an unset one arrives PRESENT and ``None``.
        """
        return dict(ProcessingSettingsModel.model_validate({"metric_agg": "mean"}))

    def test_model_derived_mapping_carries_a_present_none(self) -> None:
        """The defect premise itself, pinned independently of the worker.

        If ``dict(model)`` ever stopped emitting unset fields, these assertions
        fail loudly and the coercions this class guards would become untested.
        """
        settings = self._default_settings_mapping()

        assert "required_columns" in settings, "required_columns must be present"
        assert settings.get("required_columns", "SENTINEL") is None, (
            "a present None, not the 'SENTINEL' default, is the defect premise"
        )
        assert "metric_agg" in settings
        assert settings["metric_agg"] == "mean"

    async def test_run_with_transaction_completes_with_present_none(
        self, async_db_session
    ) -> None:
        """An upload with a present-None ``required_columns`` completes.

        Against the unfixed code this raises the ``LoaderConfig``
        ``ValidationError`` for ``required_columns`` and the run never reaches
        COMPLETED.
        """
        import tempfile
        from pathlib import Path

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"nullable-settings-{uuid4().hex[:8]}",
            description="nullable settings dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        # The graph's dimension/metric columns must exist in the CSV so the run
        # reaches a successful store.
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Sales",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        settings = self._default_settings_mapping()

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\nA,10\nA,20\nB,30\n")
            csv_path = Path(handle.name)

        try:
            await process_csv_background(
                file_path_str=str(csv_path),
                task_id=task_id,
                dashboard_id_str=str(dashboard.id),
                processing_config_dict=settings,
                mode="overwrite",
                db_session=async_db_session,
            )

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.COMPLETED, (
                "a present-None required_columns must not fail the run"
            )
        finally:
            csv_path.unlink(missing_ok=True)


class TestStoreAggregatesCoercesPresentNoneMetricAgg:
    """DP-101 companion: ``_store_aggregates`` falls back to ``"sum"`` on ``None``.

    ``metric_agg`` is the second live instance of the same ``dict(model)``
    nullable-key class: ``ProcessingSettingsModel.model_validate({})`` derives a
    mapping whose ``metric_agg`` is PRESENT and ``None``. Read through
    ``.get("metric_agg", "sum")`` the present ``None`` bypasses the default and
    would reach the service resolver, which raises.
    """

    @pytest.fixture
    def mock_session(self):
        """Create a mock AsyncSession."""
        session = AsyncMock()
        session.execute = AsyncMock()
        return session

    async def test_store_aggregates_defaults_metric_agg_to_sum_on_none(
        self, mock_session
    ):
        """A model-derived mapping with ``metric_agg=None`` uses the ``sum`` default."""
        from mkobi.models.enums import GraphType

        settings = dict(ProcessingSettingsModel.model_validate({}))
        assert settings.get("metric_agg", "SENTINEL") is None, (
            "metric_agg must be PRESENT and None -- the defect premise"
        )

        df = pl.DataFrame({"category": ["A", "A", "B"], "sales": [100, 200, 400]})
        dashboard_id = uuid4()
        task_id = str(uuid4())

        mock_graph = MagicMock()
        mock_graph.id = uuid4()
        mock_graph.name = "Test Graph"
        mock_graph.type = GraphType.BAR
        mock_graph.dashboard_id = dashboard_id
        mock_graph.config = {}
        mock_graph.dimensions = []
        mock_graph.metrics = []

        mock_graph_result = MagicMock()
        mock_graph_result.scalars.return_value.all.return_value = [mock_graph]

        mock_filter_result = MagicMock()
        mock_filter_result.all.return_value = []

        # The vocabulary clear is unconditional now (DP-206/DP-207), so a
        # filter-less run issues one DELETE after the graph and filter reads.
        mock_clear_result = MagicMock()
        mock_clear_result.rowcount = 0

        mock_session.execute.side_effect = [
            mock_graph_result,
            mock_filter_result,
            mock_clear_result,
        ]

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
        ):
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[{"graph_id": mock_graph.id, "dims": {}, "metrics": {}}]
            )
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=1)
            mock_storage.return_value = mock_manager_instance

            await _store_aggregates(
                df=df,
                dashboard_id=dashboard_id,
                task_id=task_id,
                mode="overwrite",
                db_session=mock_session,
                processing_config_dict=settings,
            )

            agg_call = mock_service_instance.aggregate_for_dashboard.call_args
            assert agg_call is not None
            handed = agg_call[1]["metric_agg"]
            assert handed == "sum", (
                "a present-None metric_agg must fall back to the sum default"
            )
            assert type(handed) is str, (
                "the fallback is handed to the service as the plain stored value, "
                "not a worker-built AggregationFunctionEnum"
            )


class TestAuthoritativeStoredRowsFigure:
    """DP-106: the stored count is the single authoritative "rows processed" figure.

    ``StorageManager.save_aggregates`` returns the number of aggregate rows
    stored. That value is threaded through the run as the one authoritative
    "rows processed" figure: ``_store_aggregates`` returns it, the completion
    sentence reports it, and the flow returns it as ``rows_processed`` -- while
    ``result_data["rows"]`` (the post-transform frame height) stays a separate,
    distinct figure carried under ``data`` and is never the reported count.
    """

    @staticmethod
    def _settings_mapping() -> dict:
        """The producer's settings shape (``dict(model)``), as the worker reads it."""
        return dict(ProcessingSettingsModel.model_validate({}))

    async def test_store_aggregates_returns_stored_count(
        self, async_db_session
    ) -> None:
        """``_store_aggregates`` returns the count ``save_aggregates`` produced."""
        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"rows-figure-{uuid4().hex[:8]}",
            description="rows figure dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Sales",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        await async_db_session.commit()

        df = pl.DataFrame({"category": ["A", "A", "B"], "sales": [10, 20, 30]})
        task_id = str(uuid4())
        stored_count = 7

        with (
            patch(
                "mkobi.services.aggregation_service.AggregationService"
            ) as mock_agg_service,
            patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
            patch(
                "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
            ) as mock_filter_values_repository,
        ):
            # The vocabulary clear is unconditional now (DP-206/DP-207).
            mock_filter_values_repository.return_value.clear_dashboard_values = (
                AsyncMock(return_value=0)
            )
            mock_service_instance = AsyncMock()
            mock_service_instance.aggregate_for_dashboard = AsyncMock(
                return_value=[
                    {"graph_id": graph.id, "dims": {"category": "A"}, "metrics": {}}
                ]
            )
            mock_service_instance.extract_filter_values = AsyncMock(return_value={})
            mock_agg_service.return_value = mock_service_instance

            mock_manager_instance = AsyncMock()
            mock_manager_instance.save_aggregates = AsyncMock(return_value=stored_count)
            mock_storage.return_value = mock_manager_instance

            returned = await _store_aggregates(
                df=df,
                dashboard_id=dashboard.id,
                task_id=task_id,
                db_session=async_db_session,
                mode="overwrite",
                processing_config_dict=None,
            )

        assert returned == stored_count, (
            "_store_aggregates must return the stored aggregate count, not None"
        )

    async def test_flow_reports_stored_count_not_frame_height(
        self, async_db_session
    ) -> None:
        """The completion message and ``rows_processed`` carry the stored count.

        ``save_aggregates`` is mocked to a count that differs from the frame
        height, so a run that still reported the post-transform frame height
        would fail these assertions. ``result_data["rows"]`` must still carry the
        frame height under ``data``.
        """
        import tempfile
        from pathlib import Path

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=async_db_session,
            name=f"rows-figure-flow-{uuid4().hex[:8]}",
            description="rows figure flow dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        await GraphRepository().create(
            db=async_db_session,
            dashboard_id=dashboard.id,
            name="Sales",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=["sales"],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=async_db_session,
        )
        await async_db_session.commit()
        task_id = str(log.id)

        # Three input rows; the stored count is deliberately different so the two
        # figures cannot be confused in the assertions below.
        stored_count = 2

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,sales\nA,10\nA,20\nB,30\n")
            csv_path = Path(handle.name)

        try:
            with (
                patch("mkobi.data.storage.manager.StorageManager") as mock_storage,
                patch(
                    "mkobi.db.repositories.dashboard_filter_values_repo.DashboardFilterValuesRepository"
                ) as mock_filter_values_repository,
            ):
                # The vocabulary clear is unconditional now (DP-206/DP-207).
                mock_filter_values_repository.return_value.clear_dashboard_values = (
                    AsyncMock(return_value=0)
                )
                mock_manager_instance = AsyncMock()
                mock_manager_instance.save_aggregates = AsyncMock(
                    return_value=stored_count
                )
                mock_manager_instance.get_aggregates = AsyncMock(return_value=[])
                mock_storage.return_value = mock_manager_instance

                result = await process_csv_background(
                    file_path_str=str(csv_path),
                    task_id=task_id,
                    dashboard_id_str=str(dashboard.id),
                    processing_config_dict=self._settings_mapping(),
                    mode="overwrite",
                    db_session=async_db_session,
                )

            assert result["success"] is True
            assert result["rows_processed"] == stored_count, (
                "rows_processed must be the stored count, not the frame height"
            )
            # The post-transform frame height is preserved separately.
            assert result["data"]["rows"] == 3
            assert result["data"]["rows"] != stored_count

            refreshed = await ProcessingLogRepository().get_by_id(
                log.id, async_db_session
            )
            assert refreshed is not None
            assert refreshed.status == ProcessingStatus.COMPLETED
            assert f"{stored_count} rows processed" in (refreshed.message or ""), (
                "the completion sentence must report the stored count"
            )
        finally:
            csv_path.unlink(missing_ok=True)


class TestAggregateRebuildLockWaitPolicy:
    """The aggregate rebuild's only lock bound is ``DATABASE__LOCK_TIMEOUT_MS``.

    The rebuild calls ``acquire_dashboard_rebuild_lock`` with no per-call timeout,
    so the bound is the transaction-wide ``lock_timeout`` derived from that
    setting. ``0`` is PostgreSQL's unbounded sentinel: legal globally, refused at
    this one call site (task 226, R-17).
    """

    @staticmethod
    def _settings(monkeypatch: pytest.MonkeyPatch, lock_timeout_ms: int):
        """Real ``Settings`` from isolated ENV, with a pinned lock timeout."""
        from mkobi.config import Settings

        for key in list(os.environ):
            if key.startswith(("DATABASE__", "MANAGED_BATCH__", "UPLOAD__")):
                monkeypatch.delenv(key, raising=False)
        for key in ("ENV", "DEBUG"):
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("DATABASE__LOCK_TIMEOUT_MS", str(lock_timeout_ms))
        return Settings(_env_file=None)

    def test_helper_refuses_the_unbounded_sentinel(self, monkeypatch):
        from mkobi.workers.data_worker import require_finite_rebuild_lock_wait

        with pytest.raises(AppException) as raised:
            require_finite_rebuild_lock_wait(self._settings(monkeypatch, 0))

        assert raised.value.code == ErrorCode.INTERNAL_ERROR
        assert "DATABASE__LOCK_TIMEOUT_MS" in (raised.value.detail or "")

    def test_helper_accepts_a_finite_bound(self, monkeypatch):
        from mkobi.workers.data_worker import require_finite_rebuild_lock_wait

        assert (
            require_finite_rebuild_lock_wait(self._settings(monkeypatch, 180_000))
            is None
        )

    async def test_production_path_refuses_before_the_lock_and_any_session(
        self, monkeypatch, tmp_path
    ):
        """The refusal precedes the lock, the session and any status transition."""
        import mkobi.workers.data_worker as data_worker

        config = self._settings(monkeypatch, 0)
        lock = AsyncMock()
        status_calls: list[dict] = []

        async def spy_status(**kwargs):
            status_calls.append(kwargs)

        with (
            patch.object(data_worker, "get_config", return_value=config),
            patch.object(data_worker, "acquire_dashboard_rebuild_lock", new=lock),
            patch.object(data_worker, "_update_processing_log_status", new=spy_status),
        ):
            with pytest.raises(AppException) as raised:
                await data_worker._process_csv_file_async(
                    file_path_str=str(tmp_path / "absent.csv"),
                    task_id=str(uuid4()),
                    dashboard_id_str=str(uuid4()),
                )

        assert raised.value.code == ErrorCode.INTERNAL_ERROR
        assert "DATABASE__LOCK_TIMEOUT_MS" in (raised.value.detail or "")
        assert lock.await_count == 0, "the refusal must precede the rebuild lock"
        # The compensation still records the terminal state, and nothing else ran.
        assert [call["status"] for call in status_calls] == [ProcessingStatus.FAILED]


class TestGraphReadProjection:
    """``_to_graph_read`` loads the declared model, not a hand-built field list.

    Task 297 replaces the eight-field constructor with ``GraphRead.model_validate``
    so a field added to the model is projected without editing the worker.
    """

    @staticmethod
    def _stored_graph(config):
        """Build a ``Graph``-shaped object carrying the declared fields."""
        from types import SimpleNamespace

        from mkobi.models.enums import GraphType

        return SimpleNamespace(
            id=uuid4(),
            name="Seeded chart",
            type=GraphType.BAR,
            dashboard_id=uuid4(),
            config=config,
            dimensions=["month"],
            metrics=["sales"],
            created_at=datetime.now(UTC),
        )

    @pytest.mark.parametrize(
        "config",
        [
            {"x": "month", "color": "brand", "metrics": ["sales"]},
            {},
            {"xaxis": {"title": "Month"}, "yaxis": {"title": "Sales"}},
        ],
    )
    def test_accepts_every_stored_config_shape(self, config):
        """The seeded dev shape, an empty config and reserved keys all validate."""
        from mkobi.workers.data_worker import _to_graph_read

        projected = _to_graph_read(self._stored_graph(config))

        assert projected.config == config
        assert projected.dimensions == ["month"]
        assert projected.metrics == ["sales"]

    def test_a_field_added_to_the_model_is_projected_without_editing_the_worker(
        self, monkeypatch
    ):
        """A field declared on the model appears with no change to the worker."""
        import mkobi.workers.data_worker as data_worker
        from mkobi.models.graph import GraphRead

        class ExtendedGraphRead(GraphRead):
            served_measure: str

        graph = self._stored_graph({"x": "month"})
        graph.served_measure = "sales_sum"
        monkeypatch.setattr(data_worker, "GraphRead", ExtendedGraphRead)

        projected = data_worker._to_graph_read(graph)

        assert isinstance(projected, ExtendedGraphRead)
        assert projected.served_measure == "sales_sum"


class TestCompareAndSetDeclaration:
    """The deliberate ``QUEUED -> FAILED`` bypass is declared once (task 297)."""

    def test_declaration_is_the_single_bypass_edge(self):
        """The one CAS edge is declared apart from the closed state machine."""
        assert ProcessingStatus.compare_and_set_transitions() == frozenset({
            (ProcessingStatus.QUEUED, ProcessingStatus.FAILED)
        })
        # The closed map must NOT carry the edge; the bypass is declared apart.
        assert (
            ProcessingStatus.FAILED
            not in ProcessingStatus.valid_transitions()[ProcessingStatus.QUEUED]
        )

    async def test_settlement_refuses_an_undeclared_edge(self, monkeypatch):
        """Emptying the declaration breaks the worker's write with a typed code."""
        import mkobi.workers.data_worker as data_worker

        monkeypatch.setattr(
            ProcessingStatus,
            "compare_and_set_transitions",
            classmethod(lambda cls: frozenset()),
        )

        with pytest.raises(AppException) as raised:
            await data_worker._settle_queued_legacy_row(uuid4(), session=None)

        assert raised.value.code == ErrorCode.INVALID_TRANSITION

    async def test_repository_refuses_an_undeclared_edge(self):
        """Emptying the declaration breaks the repository's write too."""
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        db = AsyncMock()

        with pytest.raises(AppException) as raised:
            await ProcessingLogRepository().update_status_if_current(
                uuid4(),
                current=ProcessingStatus.PROCESSING,
                status=ProcessingStatus.COMPLETED,
                message=None,
                db=db,
            )

        assert raised.value.code == ErrorCode.INVALID_TRANSITION
        db.execute.assert_not_awaited()

    async def test_repository_applies_the_declared_edge(self):
        """The declared edge still runs the unchanged conditional UPDATE."""
        from types import SimpleNamespace

        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        db = AsyncMock()
        db.execute = AsyncMock(return_value=SimpleNamespace(rowcount=1))
        db.flush = AsyncMock()

        won = await ProcessingLogRepository().update_status_if_current(
            uuid4(),
            current=ProcessingStatus.QUEUED,
            status=ProcessingStatus.FAILED,
            message=None,
            db=db,
        )

        assert won is True
