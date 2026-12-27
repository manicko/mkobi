"""Bounded fail-open-safe delivery recovery and durable namespace cleanup."""

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.config import Settings, get_config
from mkobi.core.reconciler_lease import ReconcilerStatus
from mkobi.core.task_queue import (
    effective_deadline,
    ensure_batch_delivery,
    inspect_batch_delivery,
)
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.ingestion_batch_repo import (
    TERMINAL,
    IngestionBatchRepository,
)
from mkobi.db.session import get_async_sessionlocal
from mkobi.models.enums import (
    ErrorCode,
    IngestionBatchStatus as State,
    IngestionCleanupStatus as Cleanup,
    IngestionDeliveryStatus as Delivery,
)
from mkobi.models.ingestion_batch import BatchFailure, CleanupClaim, RecoveryObservation
from mkobi.services.ingestion_batch_service import (
    _delivery_timeout_seconds,
    admitted_execution_policy,
    install_timeouts,
    observation,
)
from mkobi.utils import staging_capacity
from mkobi.utils.batch_staging import (
    LOCK_SUFFIX,
    BatchStaging,
    LockProof,
    LockRetirement,
)
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# Bounded historical lock sweep. The per-tick scan cap, the cursor and the
# re-verification budget are module constants owned here: no setting is added
# and no existing setting's documented meaning changes. The wall-clock bound of
# the pass reuses ``cleanup_pass_seconds``, the same budget the namespace walk
# already spends.
LOCK_SCAN_PER_TICK = 16
# The database proof is re-run with the locator stripe held, which serialises
# every opener of that batch. A much smaller statement budget than the shared
# ``db_statement_timeout_seconds`` keeps a slow query from stalling them.
LOCK_VERIFY_STATEMENT_TIMEOUT_MS = 1_000
LOCK_VERIFY_TIMEOUT_SECONDS = 2.0


@dataclass
class LockSweepCounts:
    """Per-tick lock-retirement totals, published through ``ReconcilerStatus``."""

    reclaimed: int = 0
    busy: int = 0
    unsafe: int = 0

    def record(self, outcome: LockRetirement) -> None:
        """Count one retirement outcome; retained and absent entries add nothing."""
        if outcome is LockRetirement.RECLAIMED:
            self.reclaimed += 1
        elif outcome is LockRetirement.BUSY:
            self.busy += 1
        elif outcome is LockRetirement.UNSAFE:
            self.unsafe += 1


class IngestionBatchReconciler:
    """Candidate cursors rotate between bounded ticks; SQL CAS owns correctness."""

    def __init__(self, config: Settings | None = None) -> None:
        self.config = config or get_config()
        self.repo = IngestionBatchRepository()
        self.recovery_after: tuple[datetime, UUID] | None = None
        self.cleanup_after: tuple[datetime, UUID] | None = None
        # The last lock file the bounded historical pass inspected. It is the
        # cursor that lets later entries be reached across ticks.
        self.lock_cursor: str | None = None

    async def _deliver(
        self, batch_id: UUID, maker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with maker() as db:
            await install_timeouts(db, self.config)
            batch = await self.repo.get(batch_id, db)
            if batch is None or batch.status != State.QUEUED:
                return
            # Recovery delivery derives its broker timeout from the accepted
            # snapshot, exactly like the initial delivery, and clamps it to the
            # remaining persisted lifetime through the shared deadline helper.
            policy = admitted_execution_policy(batch, self.config)
            now = await db.scalar(select(func.clock_timestamp()))
            now_mono = time.monotonic()
            deadline = effective_deadline(
                batch.expires_at, now, now_mono, policy.execution_duration_seconds
            )
            timeout_seconds = _delivery_timeout_seconds(deadline, now_mono)
            generation, job_id = batch.generation, batch.job_id
        await ensure_batch_delivery(batch_id, generation, job_id, timeout_seconds)

    async def recover(
        self, candidate: IngestionBatch, maker: async_sessionmaker[AsyncSession]
    ) -> None:
        observed = observation(candidate)
        async with maker() as db:
            await install_timeouts(db, self.config)
            now = await db.scalar(select(func.clock_timestamp()))
            expired = candidate.expires_at <= now or (
                candidate.status == State.ADMITTING
                and candidate.admission_deadline <= now
            )
            if expired:
                await self.repo.expire(observed, db)
                await db.commit()
                return
        if candidate.lease_deadline is not None and candidate.lease_deadline > now:
            return
        if candidate.status not in (State.QUEUED, State.PREPARING, State.PUBLISHING):
            return
        if observed.token is not None:
            await self._redeliver(observed, maker)
            return
        transport = await inspect_batch_delivery(
            candidate.id, candidate.generation, candidate.job_id
        )
        if transport.status in (Delivery.PENDING, Delivery.RUNNING):
            return
        if transport.status == Delivery.MISSING:
            await self._deliver(candidate.id, maker)
        elif transport.status == Delivery.TERMINAL:
            await self._redeliver(observed, maker)

    async def _redeliver(
        self, observed: RecoveryObservation, maker: async_sessionmaker[AsyncSession]
    ) -> None:
        async with maker() as db:
            await install_timeouts(db, self.config)
            won = await self.repo.revoke_and_redeliver(
                observed, self.config.managed_batch, db
            )
            await db.commit()
        if won:
            await self._deliver(observed.batch_id, maker)

    def _apply_removed_bytes(self, removed: int) -> None:
        """Decrement the shared counter by the bytes a cleanup actually unlinked.

        The counter is an upper bound on artefact bytes, so a decrement can never
        under-count. It is applied under the volume lock; a busy lock or an I/O
        fault is a probe failure that the next complete walk corrects.
        """
        if removed <= 0:
            return
        if int(getattr(self.config.upload, "data_volume_budget_bytes", 0) or 0) <= 0:
            return
        staging_root = self.config.upload.temp_dir
        try:
            with staging_capacity.volume_lock(staging_root):
                staging_capacity.decrement_staged(staging_root, removed)
        except (staging_capacity.VolumeLockTimeout, OSError):
            staging_capacity.record_budget_probe_failure()
            logger.error(
                "Could not decrement the staged-byte counter after cleanup; the "
                "next complete walk will correct it",
                exc_info=True,
            )

    async def _finish(
        self,
        claim: CleanupClaim,
        maker: async_sessionmaker[AsyncSession],
        detail: str | None = None,
        *,
        removed_bytes: int = 0,
    ) -> bool:
        async with maker() as db:
            await install_timeouts(db, self.config)
            result = await self.repo.finish_cleanup(
                claim,
                db,
                BatchFailure(code=ErrorCode.FILE_PROCESSING_ERROR, detail=detail)
                if detail
                else None,
            )
            await db.commit()
        if removed_bytes > 0:
            await asyncio.to_thread(self._apply_removed_bytes, removed_bytes)
        return result

    async def _lock_proof(
        self,
        batch_id: UUID,
        maker: async_sessionmaker[AsyncSession],
        *,
        crash_leftover: bool,
    ) -> LockProof:
        """Prove a per-batch mutex may be unlinked, or retain/flag it.

        A batch this replica owns is retirable only once it is terminal, its
        cleanup is durably ``COMPLETED`` and no execution lease remains. With
        ``crash_leftover`` a missing record is accepted only while the owned
        namespace is missing too, so a live namespace is never detached from a
        record that has merely not become visible yet.
        """
        try:
            async with maker() as db:
                await db.execute(
                    text("SELECT set_config('statement_timeout', :value, true)"),
                    {"value": f"{LOCK_VERIFY_STATEMENT_TIMEOUT_MS}ms"},
                )
                now = await db.scalar(select(func.clock_timestamp()))
                batch = await self.repo.get(batch_id, db)
            if batch is None:
                if not crash_leftover:
                    return LockProof.RETAINED
                namespace = BatchStaging(self.config.upload.temp_dir, batch_id).root
                return (
                    LockProof.ELIGIBLE if not namespace.exists() else LockProof.RETAINED
                )
            graceful = batch.lease_deadline is None or batch.lease_deadline <= now
            if (
                batch.status in TERMINAL
                and batch.cleanup_status == Cleanup.COMPLETED
                and graceful
            ):
                return LockProof.ELIGIBLE
            return LockProof.RETAINED
        except Exception:
            logger.warning(
                "Managed batch lock proof failed: batch_id=%s",
                batch_id,
                exc_info=True,
            )
            return LockProof.UNSAFE

    async def _retire_completed_lock(
        self,
        staging: BatchStaging,
        batch_id: UUID,
        maker: async_sessionmaker[AsyncSession],
        counts: LockSweepCounts | None,
        *,
        crash_leftover: bool,
    ) -> LockRetirement:
        """Run one retirement under the locator, counting its outcome.

        The proof is re-run by the staging layer while it holds the locator, on
        a worker thread, so the stripe is held for one small bounded database
        round-trip rather than the shared statement budget.
        """
        loop = asyncio.get_running_loop()

        def prove() -> LockProof:
            future = asyncio.run_coroutine_threadsafe(
                self._lock_proof(batch_id, maker, crash_leftover=crash_leftover),
                loop,
            )
            try:
                return future.result(timeout=LOCK_VERIFY_TIMEOUT_SECONDS)
            except BaseException:
                future.cancel()
                logger.warning(
                    "Managed batch lock re-verification failed: batch_id=%s",
                    batch_id,
                    exc_info=True,
                )
                return LockProof.UNSAFE

        try:
            outcome = await asyncio.to_thread(staging.retire_lock, prove)
        except (AppException, OSError):
            logger.warning(
                "Managed batch lock retirement failed: batch_id=%s",
                batch_id,
                exc_info=True,
            )
            outcome = LockRetirement.UNSAFE
        if counts is not None:
            counts.record(outcome)
        return outcome

    async def _retire_historical_locks(
        self,
        maker: async_sessionmaker[AsyncSession],
        counts: LockSweepCounts,
    ) -> None:
        """Reclaim crash leftovers in a bounded, cursored, thread-offloaded pass.

        The directory scan is offloaded; ``LOCK_SCAN_PER_TICK`` caps how many
        entries one tick inspects and ``lock_cursor`` carries the last inspected
        name across ticks, so a full page resumes after its predecessor instead
        of rescanning the first entries. The pass stops at the same wall-clock
        budget the namespace walk uses.
        """
        deadline = time.monotonic() + self.config.managed_batch.cleanup_pass_seconds
        # The zero UUID only addresses the shared lock root; the iterator never
        # enters a batch namespace and never creates one.
        scanner = BatchStaging(self.config.upload.temp_dir, UUID(int=0))
        names = await asyncio.to_thread(
            scanner.iter_lock_files, self.lock_cursor, LOCK_SCAN_PER_TICK
        )
        if not names:
            self.lock_cursor = None
            return
        for name in names:
            if time.monotonic() >= deadline:
                break
            batch_id = UUID(name[: -len(LOCK_SUFFIX)])
            proof = await self._lock_proof(batch_id, maker, crash_leftover=True)
            if proof is LockProof.UNSAFE:
                counts.unsafe += 1
            elif proof is LockProof.ELIGIBLE:
                staging = BatchStaging(self.config.upload.temp_dir, batch_id)
                await self._retire_completed_lock(
                    staging,
                    batch_id,
                    maker,
                    counts,
                    crash_leftover=True,
                )
            self.lock_cursor = name
        else:
            if len(names) < LOCK_SCAN_PER_TICK:
                self.lock_cursor = None

    async def cleanup(
        self,
        candidate: IngestionBatch,
        maker: async_sessionmaker[AsyncSession],
        *,
        counts: LockSweepCounts | None = None,
    ) -> bool:
        async with maker() as db:
            await install_timeouts(db, self.config)
            claim = await self.repo.claim_cleanup(
                candidate.id,
                self.config.managed_batch.execution_lease_seconds,
                db,
                observed_token=candidate.cleanup_token,
                observed_deadline=candidate.cleanup_deadline,
            )
            await db.commit()
        if claim is None:
            return False
        staging = BatchStaging(self.config.upload.temp_dir, candidate.id)
        loop = asyncio.get_running_loop()

        async def renew() -> None:
            async with maker() as db:
                await install_timeouts(db, self.config)
                live = await self.repo.renew_cleanup(
                    claim, self.config.managed_batch.execution_lease_seconds, db
                )
                await db.commit()
                if not live:
                    raise AppException(
                        ErrorCode.INVALID_TRANSITION, detail="Cleanup ownership elapsed"
                    )

        def check_live() -> None:
            future = asyncio.run_coroutine_threadsafe(renew(), loop)
            try:
                future.result(
                    timeout=self.config.managed_batch.db_statement_timeout_seconds + 1
                )
            except BaseException:
                future.cancel()
                raise

        try:
            with staging.namespace_lock() as acquired:
                if not acquired:
                    await self._finish(
                        claim,
                        maker,
                        "Batch artifacts are still in use; cleanup will retry",
                    )
                    return False
                async with maker() as db:
                    await install_timeouts(db, self.config)
                    live = await self.repo.renew_cleanup(
                        claim, self.config.managed_batch.execution_lease_seconds, db
                    )
                    await db.commit()
                if not live:
                    return False
                removal = asyncio.create_task(
                    asyncio.to_thread(
                        staging.cleanup_pass,
                        self.config.managed_batch.cleanup_entries_per_pass,
                        self.config.managed_batch.cleanup_pass_seconds,
                        check_live,
                    )
                )
                try:
                    complete = await asyncio.shield(removal)
                except asyncio.CancelledError:
                    while not removal.done():
                        try:
                            await asyncio.shield(removal)
                        except asyncio.CancelledError:
                            continue
                    removal.result()
                    raise
                # Consume the removed-byte total once. If a later exception
                # re-enters the handler below, ``take_removed_bytes`` returns 0,
                # so the counter is decremented exactly once per claim.
                finished = await self._finish(
                    claim,
                    maker,
                    None
                    if complete
                    else "Bounded cleanup pass is incomplete; cleanup will retry",
                    removed_bytes=staging.take_removed_bytes(),
                )
            # ``_finish`` committed the durable outcome and the execution
            # namespace lock is released here. Retiring the per-batch mutex
            # before either would race a holder or contradict the database.
            if finished and complete:
                await self._retire_completed_lock(
                    staging,
                    candidate.id,
                    maker,
                    counts,
                    crash_leftover=False,
                )
            return finished and complete
        except Exception:
            logger.warning(
                "Managed batch cleanup failed: batch_id=%s", candidate.id, exc_info=True
            )
            await self._finish(
                claim,
                maker,
                "Batch artifacts could not be removed; cleanup will retry",
                removed_bytes=staging.take_removed_bytes(),
            )
            return False

    async def tick(
        self,
        maker: async_sessionmaker[AsyncSession] | None = None,
        should_continue: Callable[[], bool] | None = None,
        *,
        status: ReconcilerStatus | None = None,
    ) -> tuple[int, int]:
        """Process one bounded recovery and cleanup page set.

        Args:
            maker: Session factory. The process-wide one is used when omitted.
            should_continue: Optional position check, consulted before every
                bounded unit of work. ``None`` keeps the unconditional
                behaviour. A ``False`` return stops dispatch without raising:
                the unit that already started has settled (or rolled back), the
                next one is not started, and the cursors stay at the last
                settled candidate so the following tick resumes there. It is a
                load-control check, not a correctness gate - the per-item state
                predicates still decide what each unit may do.
            status: Optional shared reconciler snapshot; the bounded
                lock-retirement pass accumulates its own counters on it when
                supplied.

        Returns:
            tuple[int, int]: candidate counts processed this tick (recovered,
                cleaned). A tick stopped early reports only the units that
                actually ran.
        """
        maker = maker or await get_async_sessionlocal()

        def may_dispatch() -> bool:
            return should_continue is None or should_continue()

        async with maker() as db:
            await install_timeouts(db, self.config)
            upper = await db.scalar(select(func.clock_timestamp()))
        recovered, cleaned = 0, 0
        counts = LockSweepCounts()
        for cleanup in (False, True):
            if not may_dispatch():
                break
            cap = (
                self.config.managed_batch.cleanup_candidates_per_tick
                if cleanup
                else self.config.managed_batch.recovery_candidates_per_tick
            )
            after = self.cleanup_after if cleanup else self.recovery_after
            processed = 0
            stop_early = False
            while processed < cap:
                if not may_dispatch():
                    stop_early = True
                    break
                async with maker() as db:
                    await install_timeouts(db, self.config)
                    query = (
                        self.repo.cleanup_candidates
                        if cleanup
                        else self.repo.recovery_candidates
                    )
                    candidates = await query(
                        db,
                        min(
                            self.config.managed_batch.reconciliation_page_size,
                            cap - processed,
                        ),
                        after=after,
                        upper=upper,
                    )
                if not candidates:
                    after = None
                    break
                for candidate in candidates:
                    if not may_dispatch():
                        # The previous unit has settled; start no new one and
                        # leave the cursor at it so the next tick resumes there.
                        stop_early = True
                        break
                    after = (candidate.updated_at, candidate.id)
                    processed += 1
                    try:
                        if cleanup:
                            cleaned += int(
                                await self.cleanup(candidate, maker, counts=counts)
                            )
                        else:
                            await self.recover(candidate, maker)
                            recovered += 1
                    except AppException as exc:
                        logger.warning(
                            "Managed batch reconciliation deferred: batch_id=%s",
                            candidate.id,
                            exc_info=True,
                        )
                        if exc.code == ErrorCode.INVALID_TRANSITION:
                            async with maker() as db:
                                await install_timeouts(db, self.config)
                                await self.repo.fail(
                                    observation(candidate),
                                    BatchFailure(
                                        code=ErrorCode.INVALID_TRANSITION,
                                        detail="Managed batch delivery identity mismatch",
                                    ),
                                    db,
                                )
                                await db.commit()
                    except Exception:
                        logger.warning(
                            "Managed batch reconciliation deferred: batch_id=%s",
                            candidate.id,
                            exc_info=True,
                        )
                if stop_early:
                    break
            if cleanup:
                self.cleanup_after = after
                await self._retire_historical_locks(maker, counts)
            else:
                self.recovery_after = after
            if stop_early:
                break
        if status is not None:
            status.record_lock_retirement(
                reclaimed=counts.reclaimed,
                busy=counts.busy,
                unsafe=counts.unsafe,
            )
        return recovered, cleaned
