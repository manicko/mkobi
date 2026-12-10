"""Position-check behaviour of the bounded ingestion batch reconciler tick.

The reconciler is driven with duck-typed sessions and a recording repository so
the tick's dispatch boundaries are observable without a database. The ownership
check is a callback the worker supplies; the service must remain free of any
worker import.
"""

from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler


class _FakeSession:
    """Minimal AsyncSession double: the tick only sets timeouts and reads now."""

    def __init__(self, now: datetime) -> None:
        self._now = now
        self.commits = 0

    async def __aenter__(self) -> "_FakeSession":
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False

    async def execute(self, *args, **kwargs) -> None:
        return None

    async def scalar(self, *args, **kwargs):
        return self._now

    async def commit(self) -> None:
        self.commits += 1


class _SessionMaker:
    """Callable session factory shaped like ``async_sessionmaker``."""

    def __init__(self, now: datetime) -> None:
        self._now = now

    def __call__(self) -> _FakeSession:
        return _FakeSession(self._now)


def _reconciler() -> IngestionBatchReconciler:
    config = MagicMock()
    config.managed_batch.recovery_candidates_per_tick = 10
    config.managed_batch.cleanup_candidates_per_tick = 10
    config.managed_batch.reconciliation_page_size = 10
    config.managed_batch.db_statement_timeout_seconds = 5
    config.managed_batch.db_lock_timeout_seconds = 5
    return IngestionBatchReconciler(config=config)


def _candidate(index: int):
    candidate = MagicMock()
    candidate.updated_at = datetime(2026, 1, 1, 0, 0, index, tzinfo=UTC)
    candidate.id = uuid4()
    return candidate


@pytest.mark.asyncio
class TestCleanupDecrementIsOncePerClaim:
    """F-03: a retirement failure after a successful finish decrements once."""

    async def test_a_retirement_failure_does_not_decrement_twice(
        self, tmp_path, monkeypatch
    ):
        from contextlib import contextmanager

        from mkobi.utils import staging_capacity
        from mkobi.utils.batch_staging import BatchStaging

        config = MagicMock()
        config.upload.temp_dir = str(tmp_path)
        config.upload.data_volume_budget_bytes = 1000
        config.managed_batch.execution_lease_seconds = 60
        config.managed_batch.cleanup_entries_per_pass = 10
        config.managed_batch.cleanup_pass_seconds = 5
        config.managed_batch.db_statement_timeout_seconds = 5
        config.managed_batch.db_lock_timeout_seconds = 5
        reconciler = IngestionBatchReconciler(config=config)
        candidate = _candidate(0)
        claim = MagicMock()

        async def claim_cleanup(*_args, **_kwargs):
            return claim

        async def renew_cleanup(*_args, **_kwargs):
            return True

        async def finish_cleanup(*_args, **_kwargs):
            return True

        reconciler.repo.claim_cleanup = claim_cleanup
        reconciler.repo.renew_cleanup = renew_cleanup
        reconciler.repo.finish_cleanup = finish_cleanup

        @contextmanager
        def _lock(_self):
            yield True

        def _cleanup_pass(self, *_args, **_kwargs):
            self.last_removed_bytes = 100
            return True

        async def _retire(*_args, **_kwargs):
            raise RuntimeError("retirement failed after a successful finish")

        monkeypatch.setattr(BatchStaging, "namespace_lock", _lock)
        monkeypatch.setattr(BatchStaging, "cleanup_pass", _cleanup_pass)
        monkeypatch.setattr(
            IngestionBatchReconciler, "_retire_completed_lock", _retire
        )
        staging_capacity.rewrite_staged_bytes(tmp_path, 500)

        result = await reconciler.cleanup(
            candidate, _SessionMaker(datetime.now(UTC))
        )

        assert result is False
        assert staging_capacity.read_staged_bytes(tmp_path) == 400


@pytest.mark.asyncio
class TestTickOwnershipCheck:
    """The tick consults the supplied position before every bounded unit."""

    async def test_position_check_stops_before_the_next_candidate(self):
        reconciler = _reconciler()
        candidates = [_candidate(index) for index in range(3)]

        async def recovery_candidates(db, limit, after=None, upper=None):
            return candidates if after is None else []

        reconciler.repo.recovery_candidates = recovery_candidates
        reconciler.repo.cleanup_candidates = AsyncMock(return_value=[])

        allowed = True
        seen = []

        async def recover(candidate, maker):
            seen.append(candidate)
            # Ownership is lost once the first unit has settled.
            nonlocal allowed
            allowed = False

        reconciler.recover = recover

        recovered, cleaned = await reconciler.tick(
            _SessionMaker(datetime.now(UTC)),
            should_continue=lambda: allowed,
        )

        assert recovered == 1
        assert cleaned == 0
        assert seen == [candidates[0]]
        # The cursor stays at the last settled unit, so the next tick resumes
        # there instead of skipping the candidates it never dispatched.
        assert reconciler.recovery_after == (
            candidates[0].updated_at,
            candidates[0].id,
        )
        assert reconciler.cleanup_after is None
        reconciler.repo.cleanup_candidates.assert_not_awaited()

    async def test_position_check_can_stop_before_the_first_unit(self):
        reconciler = _reconciler()
        reconciler.repo.recovery_candidates = AsyncMock(return_value=[])
        reconciler.repo.cleanup_candidates = AsyncMock(return_value=[])
        reconciler.recover = AsyncMock()

        recovered, cleaned = await reconciler.tick(
            _SessionMaker(datetime.now(UTC)),
            should_continue=lambda: False,
        )

        assert (recovered, cleaned) == (0, 0)
        reconciler.repo.recovery_candidates.assert_not_awaited()
        reconciler.repo.cleanup_candidates.assert_not_awaited()
        reconciler.recover.assert_not_awaited()

    async def test_exception_in_one_unit_does_not_stop_the_tick(self):
        reconciler = _reconciler()
        candidates = [_candidate(index) for index in range(2)]

        async def recovery_candidates(db, limit, after=None, upper=None):
            return candidates if after is None else []

        reconciler.repo.recovery_candidates = recovery_candidates
        reconciler.repo.cleanup_candidates = AsyncMock(return_value=[])

        seen = []

        async def recover(candidate, maker):
            seen.append(candidate)
            if candidate is candidates[0]:
                raise RuntimeError("one bounded unit failed")

        reconciler.recover = recover

        recovered, cleaned = await reconciler.tick(_SessionMaker(datetime.now(UTC)))

        assert seen == candidates, "the failing unit must not stop the next one"
        assert (recovered, cleaned) == (1, 0)
        # The page was exhausted, which resets the cycle cursor; the point here
        # is that the failure did not abort the tick.
        assert reconciler.recovery_after is None

    async def test_no_callback_keeps_the_unconditional_behaviour(self):
        reconciler = _reconciler()
        candidates = [_candidate(index) for index in range(2)]

        async def recovery_candidates(db, limit, after=None, upper=None):
            return candidates if after is None else []

        reconciler.repo.recovery_candidates = recovery_candidates
        reconciler.repo.cleanup_candidates = AsyncMock(return_value=[])
        reconciler.recover = AsyncMock()

        recovered, cleaned = await reconciler.tick(_SessionMaker(datetime.now(UTC)))

        assert (recovered, cleaned) == (2, 0)
        assert reconciler.recover.await_count == 2
