"""Durable batch transitions are exercised with independent root sessions."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.config import ManagedBatchSettings
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import (
    IngestionBatch as Batch,
    IngestionBatchMember as Member,
)
from mkobi.db.models.user import User
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus as State,
    IngestionCleanupStatus as Cleanup,
    IngestionMemberStatus as MemberState,
)
from mkobi.models.ingestion_batch import (
    BatchAdmission,
    BatchCounts,
    BatchFailure,
    BatchMemberDeclaration,
    BatchPreparation,
    BatchPublicationResult,
    FrozenBatchContext,
    RecoveryObservation,
    execution_policy_snapshot,
    overlap_report_digest,
)
from tests.dashboard_packages import test_package_lifecycle as lifecycle

package_env = lifecycle.package_env


@asynccontextmanager
async def _blocked_contender[ResultT](
    maker: async_sessionmaker[AsyncSession],
    holder: AsyncSession,
    contender: AsyncSession,
    operation: Callable[[], Awaitable[ResultT]],
) -> AsyncIterator[asyncio.Future[ResultT]]:
    """Yield after a third PostgreSQL connection observes the expected blocker."""
    holder_pid = await holder.scalar(select(func.pg_backend_pid()))
    contender_pid = await contender.scalar(select(func.pg_backend_pid()))
    assert holder_pid is not None and contender_pid is not None
    assert holder_pid != contender_pid
    pending = asyncio.ensure_future(operation())
    try:
        async with maker() as observer:
            try:
                async with asyncio.timeout(5):
                    while True:
                        if pending.done():
                            await pending
                            pytest.fail("The contender completed before blocking")
                        blockers = await observer.scalar(
                            select(func.pg_blocking_pids(contender_pid))
                        )
                        if blockers is not None and holder_pid in blockers:
                            break
                        await asyncio.sleep(0.01)
            except TimeoutError:
                pytest.fail(
                    f"PostgreSQL did not report {contender_pid} blocked by {holder_pid}"
                )
        yield pending
    finally:
        if not pending.done():
            pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)


async def _wait_for_database_deadline(
    maker: async_sessionmaker[AsyncSession],
    deadline: datetime,
) -> None:
    """Wait until the database clock reaches the old committed lease deadline."""
    async with maker() as observer, asyncio.timeout(5):
        while not await observer.scalar(select(func.clock_timestamp() >= deadline)):
            await asyncio.sleep(0.01)


@pytest.fixture
async def batch_case(package_env):
    maker, actor, _ = package_env
    activated = await lifecycle.activate(package_env)
    repo, settings = IngestionBatchRepository(), ManagedBatchSettings()
    admission = BatchAdmission(
        id=uuid4(),
        context=FrozenBatchContext(
            dashboard_id=activated.dashboard_id,
            uploader_id=actor,
            binding=activated.binding,
            reset_epoch=0,
        ),
        members=tuple(
            BatchMemberDeclaration(
                id=uuid4(),
                ordinal=i,
                filename=f"part{i}.csv.gz",
                extension=FileExtensionEnum.CSV_GZ,
            )
            for i in range(2)
        ),
        policy=execution_policy_snapshot(settings),
    )
    async with maker() as db:
        await repo.create_admission(admission, settings, db)
        await db.commit()
    try:
        yield maker, repo, admission, settings
    finally:
        async with maker() as db:
            await db.execute(delete(Batch).where(Batch.id == admission.id))
            await db.commit()


async def queued(case):
    maker, repo, admission, _ = case
    async with maker() as db:
        for member in admission.members:
            assert await repo.record_uploaded_member(admission.id, member.id, 25, db)
        assert await repo.accept_admission(admission.id, db)
        await db.commit()


async def claimed(case):
    await queued(case)
    maker, repo, admission, settings = case
    async with maker() as db:
        claim = await repo.claim_execution(admission.id, 1, settings, db)
        assert claim is not None
        await db.commit()
        return claim


def preparation(claim, member_id):
    return BatchPreparation(
        references=(
            f"generations/{claim.generation}/{claim.token}/{member_id}.parquet",
        ),
        expanded_bytes=50,
        intermediate_bytes=100,
        counts=BatchCounts(
            source_rows=4, eligible_rows=3, excluded_rows=1, aggregate_rows=2
        ),
    )


async def prepared(case):
    claim = await claimed(case)
    maker, repo, admission, _ = case
    async with maker() as db:
        for member in admission.members:
            assert await repo.start_member(claim, member.id, db)
            assert await repo.record_prepared_member(
                claim, member.id, preparation(claim, member.id), db
            )
        await db.commit()
    return claim


def observation(batch):
    return RecoveryObservation(
        batch_id=batch.id,
        generation=batch.generation,
        status=batch.status,
        token=batch.execution_token,
        lease_deadline=batch.lease_deadline,
    )


async def test_frozen_inventory_and_commit_free_rollback(batch_case):
    maker, repo, admission, _ = batch_case
    async with maker() as writer:
        assert await repo.record_uploaded_member(
            admission.id, admission.members[0].id, 42, writer
        )
        async with maker() as observer:
            members = await repo.members(admission.id, observer)
            assert members[0].status == MemberState.DECLARED
        await writer.rollback()
    async with maker() as db:
        batch = await repo.get(admission.id, db)
        assert FrozenBatchContext.model_validate(batch.context) == admission.context
        assert [m.id for m in await repo.members(admission.id, db)] == [
            m.id for m in admission.members
        ]
        assert not await repo.accept_admission(admission.id, db)
    await queued(batch_case)
    async with maker() as db:
        assert not await repo.record_uploaded_member(
            admission.id, admission.members[0].id, 99, db
        )
        assert not await repo.accept_admission(admission.id, db)
        members = await repo.members(admission.id, db)
        assert [m.compressed_bytes for m in members] == [25, 25]


async def test_two_sessions_claim_exactly_once(batch_case):
    await queued(batch_case)
    maker, repo, admission, settings = batch_case
    async with maker() as first, maker() as second:
        winner = await repo.claim_execution(admission.id, 1, settings, first)
        assert winner is not None
        async with _blocked_contender(
            maker,
            first,
            second,
            lambda: repo.claim_execution(admission.id, 1, settings, second),
        ) as task:
            await first.commit()
            assert await asyncio.wait_for(task, 5) is None
            await second.commit()
    async with maker() as db:
        stored = await repo.get(admission.id, db)
        assert stored is not None
        assert stored.attempts == 1
        assert stored.execution_token == winner.token


async def test_old_state_observation_cannot_fail_or_requeue_same_generation(batch_case):
    maker, repo, admission, settings = batch_case
    async with maker() as observer:
        stale = observation(await repo.get(admission.id, observer))
    await queued(batch_case)
    async with maker() as db:
        assert not await repo.fail(
            stale,
            BatchFailure(code=ErrorCode.PROCESSING_FAILED, detail="Rejected input"),
            db,
        )
        assert not await repo.revoke_and_redeliver(stale, settings, db)
        assert (await repo.get(admission.id, db)).status == State.QUEUED


@pytest.mark.parametrize("phase", ["preparing", "publishing"])
async def test_expired_unrevoked_claim_cannot_write_or_publish(batch_case, phase):
    claim = await prepared(batch_case)
    maker, repo, admission, _ = batch_case
    async with maker() as db:
        if phase == "publishing":
            assert await repo.enter_publication(claim, db)
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
    async with maker() as db:
        assert not await repo.renew_execution(claim, 30, db)
        assert not await repo.start_member(claim, admission.members[0].id, db)
        assert not await repo.record_prepared_member(
            claim,
            admission.members[0].id,
            preparation(claim, admission.members[0].id),
            db,
        )
        assert not await repo.enter_publication(claim, db)
        assert not await repo.complete_publication(
            claim, BatchPublicationResult(counts=BatchCounts()), db
        )


@pytest.mark.parametrize("operation", ["start", "prepared", "failure"])
async def test_member_write_rechecks_time_after_parent_fence(
    batch_case, monkeypatch, operation
):
    claim = await claimed(batch_case)
    maker, repo, admission, _ = batch_case
    member = admission.members[0]
    if operation != "start":
        async with maker() as db:
            assert await repo.start_member(claim, member.id, db)
            await db.commit()
    change = repo._change

    async def expire_after_parent(db, predicate, **values):
        value = await change(db, predicate, **values)
        if value is not None:
            await db.execute(
                update(Batch)
                .where(Batch.id == admission.id)
                .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
            )
        return value

    monkeypatch.setattr(repo, "_change", expire_after_parent)
    async with maker() as db:
        if operation == "start":
            result = await repo.start_member(claim, member.id, db)
        elif operation == "prepared":
            result = await repo.record_prepared_member(
                claim, member.id, preparation(claim, member.id), db
            )
        else:
            result = await repo.record_member_failure(
                claim,
                member.id,
                BatchFailure(code=ErrorCode.PROCESSING_FAILED, detail="Invalid input"),
                db,
            )
        assert not result
        await db.commit()
    async with maker() as db:
        stored = (await repo.members(admission.id, db))[0]
        assert stored.status == (
            MemberState.UPLOADED if operation == "start" else MemberState.PREPARING
        )


async def test_foreign_execution_artifact_is_refused_before_any_write(batch_case):
    """A preparation that belongs to another execution cannot be recorded at all."""
    claim = await claimed(batch_case)
    maker, repo, admission, _ = batch_case
    member = admission.members[0]
    async with maker() as db:
        assert await repo.start_member(claim, member.id, db)
        await db.commit()
    foreign = BatchPreparation(
        references=(f"generations/{claim.generation}/deadbeef/{member.id}.parquet",),
        expanded_bytes=1,
        intermediate_bytes=2,
        counts=BatchCounts(
            source_rows=1, eligible_rows=1, excluded_rows=0, aggregate_rows=1
        ),
    )
    async with maker() as db:
        with pytest.raises(ValueError, match="must belong to the current execution"):
            await repo.record_prepared_member(claim, member.id, foreign, db)
        await db.rollback()
    async with maker() as db:
        stored = (await repo.members(admission.id, db))[0]
        assert stored.status == MemberState.PREPARING
        assert not stored.prepared_references


async def test_renewal_defeats_stale_revoke_then_revocation_defeats_late_renewal(
    batch_case,
):
    claim = await claimed(batch_case)
    maker, repo, admission, settings = batch_case
    async with maker() as renewer, maker() as reconciler:
        old_row = await renewer.scalar(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(lease_deadline=func.clock_timestamp() + timedelta(seconds=2))
            .returning(Batch)
        )
        assert old_row is not None
        stale = observation(old_row)
        assert stale.lease_deadline is not None
        await renewer.commit()
        assert await repo.renew_execution(claim, 300, renewer)
        await _wait_for_database_deadline(maker, stale.lease_deadline)
        async with _blocked_contender(
            maker,
            renewer,
            reconciler,
            lambda: repo.revoke_and_redeliver(stale, settings, reconciler),
        ) as task:
            await renewer.commit()
            assert not await asyncio.wait_for(task, 5)
            await reconciler.commit()

    async with maker() as observer:
        renewed = await repo.get(admission.id, observer)
        assert renewed is not None
        assert renewed.execution_token == claim.token
        assert renewed.lease_deadline is not None
        assert renewed.lease_deadline > stale.lease_deadline

    async with maker() as reconciler, maker() as renewer:
        expired_row = await reconciler.scalar(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
            .returning(Batch)
        )
        assert expired_row is not None
        expired = observation(expired_row)
        # The contender sees the last committed live lease and waits on this lock.
        async with _blocked_contender(
            maker,
            reconciler,
            renewer,
            lambda: repo.renew_execution(claim, 300, renewer),
        ) as task:
            assert await repo.revoke_and_redeliver(expired, settings, reconciler)
            await reconciler.commit()
            assert not await asyncio.wait_for(task, 5)
            await renewer.commit()
    async with maker() as db:
        stored = await repo.get(admission.id, db)
        assert stored is not None
        assert stored.status == State.QUEUED
        assert stored.generation == 2
        assert stored.execution_token is None
        assert not await repo.start_member(claim, admission.members[0].id, db)
        assert await repo.claim_execution(admission.id, 1, settings, db) is None
        assert await repo.claim_execution(admission.id, 2, settings, db) is not None


async def test_warning_confirmation_invalidates_old_outputs_preserves_originals(
    batch_case,
):
    claim = await prepared(batch_case)
    maker, repo, admission, _ = batch_case
    report = {
        "level": "key_overlap",
        "confirmation_required": True,
        "incoming_dates": ["2026-01-01"],
        "overlapping_dates": ["2026-01-01"],
        "aggregate_rows": {
            "incoming": 1,
            "matching": 1,
            "new": 0,
            "identical": 0,
            "per_graph": [],
        },
        "excluded_chart_ids": [],
    }
    digest = overlap_report_digest(report)
    async with maker() as db:
        assert await repo.await_confirmation(
            claim, (date(2026, 1, 1),), 4, db, overlap_report=report
        )
        await db.commit()
    async with maker() as db:
        # A wrong revision, a missing digest and a stale digest all confirm nothing.
        assert not await repo.confirm_load(admission.id, 1, 3, digest, db)
        assert not await repo.confirm_load(admission.id, 1, 4, None, db)
        assert not await repo.confirm_load(admission.id, 1, 4, "stale", db)
        assert await repo.confirm_load(admission.id, 1, 4, digest, db)
        assert not await repo.start_member(claim, admission.members[0].id, db)
        members = await repo.members(admission.id, db)
        assert all(
            m.status == MemberState.UPLOADED
            and m.preparation_generation is None
            and not m.prepared_references
            for m in members
        )
        assert all(m.retired_references for m in members)
        assert [m.original_reference for m in members] == [
            m.original_reference for m in admission.members
        ]
        await db.commit()


async def test_claim_boundary_blocks_a_token_holder_and_a_completed_batch(batch_case):
    """At-most-once is at the batch/generation level, not per write.

    A batch already holding an execution token cannot be claimed again, and a
    completed batch is terminal: neither its own nor a later generation can be
    reclaimed, so a redelivery can never re-run its merge.
    """
    claim = await prepared(batch_case)
    maker, repo, admission, settings = batch_case
    async with maker() as db:
        assert await repo.claim_execution(admission.id, 1, settings, db) is None
        await db.commit()
    async with maker() as db:
        assert await repo.enter_publication(claim, db)
        await db.commit()
    async with maker() as db:
        assert await repo.complete_publication(
            claim,
            BatchPublicationResult(
                counts=BatchCounts(
                    source_rows=8, eligible_rows=6, excluded_rows=2, aggregate_rows=4
                ),
                published_revision=1,
                incoming_dates=(),
            ),
            db,
        )
        await db.commit()
    async with maker() as db:
        assert await repo.claim_execution(admission.id, 1, settings, db) is None
        assert await repo.claim_execution(admission.id, 2, settings, db) is None
        await db.commit()


async def test_append_date_overlap_report_confirms_and_emits_date_level(batch_case):
    """A date warning report confirms through the same digest and CAS fence."""
    claim = await prepared(batch_case)
    maker, repo, admission, _ = batch_case
    report = {
        "level": "date_overlap",
        "confirmation_required": True,
        "incoming_dates": ["2026-01-01"],
        "overlapping_dates": ["2026-01-01"],
        "aggregate_rows": {
            "incoming": 0,
            "matching": 0,
            "new": 0,
            "identical": 0,
            "per_graph": [],
        },
        "excluded_chart_ids": ["views-by-brand", "views-share"],
    }
    digest = overlap_report_digest(report)
    async with maker() as db:
        assert await repo.await_confirmation(
            claim, (date(2026, 1, 1),), 4, db, overlap_report=report
        )
        await db.commit()
    async with maker() as db:
        paused = await repo.get(admission.id, db)
        assert paused is not None
        assert paused.status == State.AWAITING_CONFIRMATION
        assert paused.warning_revision == 4
        assert paused.overlap_report == report
    async with maker() as db:
        assert not await repo.confirm_load(admission.id, 1, 4, "stale", db)
        assert not await repo.confirm_load(admission.id, 1, 4, None, db)
        assert await repo.confirm_load(admission.id, 1, 4, digest, db)
        await db.commit()
    async with maker() as db:
        confirmed = await repo.get(admission.id, db)
        assert confirmed is not None
        assert confirmed.status == State.QUEUED
        assert confirmed.confirmed_revision == 4
        assert confirmed.confirmed_report_digest == digest
        assert not await repo.confirm_load(admission.id, 1, 4, digest, db)


async def test_repeated_load_with_the_same_tuple_is_refused(batch_case):
    """A Load is a one-shot compare-and-set: the same tuple cannot confirm twice."""
    claim = await prepared(batch_case)
    maker, repo, admission, _ = batch_case
    report = {
        "level": "key_overlap",
        "confirmation_required": True,
        "incoming_dates": ["2026-01-01"],
        "overlapping_dates": ["2026-01-01"],
        "aggregate_rows": {
            "incoming": 1,
            "matching": 1,
            "new": 0,
            "identical": 0,
            "per_graph": [],
        },
        "excluded_chart_ids": [],
    }
    digest = overlap_report_digest(report)
    async with maker() as db:
        assert await repo.await_confirmation(
            claim, (date(2026, 1, 1),), 4, db, overlap_report=report
        )
        await db.commit()
    async with maker() as db:
        assert await repo.confirm_load(admission.id, 1, 4, digest, db)
        await db.commit()
    async with maker() as db:
        # The first Load minted generation 2 and left AWAITING_CONFIRMATION; the
        # same tuple is now stale and can never confirm again.
        assert not await repo.confirm_load(admission.id, 1, 4, digest, db)
        current = await repo.get(admission.id, db)
        assert current is not None
        assert current.generation == 2 and current.status == State.QUEUED
        await db.commit()


async def test_member_failure_is_attributed_and_fenced(batch_case):
    claim = await claimed(batch_case)
    maker, repo, admission, _ = batch_case
    failure = BatchFailure(
        code=ErrorCode.PROCESSING_FAILED, detail="Invalid retained date"
    )
    async with maker() as db:
        assert await repo.record_member_failure(
            claim, admission.members[1].id, failure, db
        )
        assert not await repo.record_member_failure(
            claim.model_copy(update={"token": uuid4()}),
            admission.members[0].id,
            failure,
            db,
        )
        await db.commit()
    async with maker() as db:
        members = await repo.members(admission.id, db)
        assert members[0].error is None and members[0].status == MemberState.UPLOADED
        assert (
            members[1].error == failure.model_dump(mode="json")
            and members[1].status == MemberState.FAILED
        )
        assert not await repo.enter_publication(claim, db)


async def test_publication_completion_rolls_back_and_terminal_results_are_immutable(
    batch_case,
):
    claim = await prepared(batch_case)
    maker, repo, admission, _ = batch_case
    result = BatchPublicationResult(
        counts=BatchCounts(
            source_rows=8, eligible_rows=6, excluded_rows=2, aggregate_rows=3
        ),
        published_revision=1,
    )
    async with maker() as db:
        assert await repo.enter_publication(claim, db)
        await db.commit()
    async with maker() as writer:
        assert await repo.complete_publication(claim, result, writer)
        async with maker() as observer:
            assert (await repo.get(admission.id, observer)).status == State.PUBLISHING
        await writer.rollback()
    async with maker() as db:
        assert await repo.complete_publication(claim, result, db)
        await db.commit()
    async with maker() as db:
        batch = await repo.get(admission.id, db)
        assert all(
            m.status == MemberState.COMPLETED
            for m in await repo.members(admission.id, db)
        )
        assert not await repo.fail(
            observation(batch),
            BatchFailure(code=ErrorCode.PROCESSING_FAILED, detail="Late failure"),
            db,
        )
        cleanup = await repo.claim_cleanup(admission.id, 30, db)
        assert cleanup is not None
        assert await repo.finish_cleanup(
            cleanup,
            db,
            BatchFailure(code=ErrorCode.FILE_PROCESSING_ERROR, detail="Removal failed"),
        )
        await db.commit()
    async with maker() as db:
        cleanup = await repo.claim_cleanup(admission.id, 30, db)
        assert cleanup is not None and await repo.finish_cleanup(cleanup, db)
        batch = await repo.get(admission.id, db)
        assert batch.status == State.COMPLETED and batch.result == result.model_dump(
            mode="json"
        )
        assert batch.cleanup_status == Cleanup.COMPLETED
        await db.commit()


@pytest.mark.parametrize("deleted", ["dashboard", "uploader"])
async def test_deletion_retains_ownership_and_refuses_publication(batch_case, deleted):
    claim = await prepared(batch_case)
    maker, repo, admission, _ = batch_case
    async with maker() as db:
        if deleted == "dashboard":
            await db.execute(
                delete(Dashboard).where(Dashboard.id == admission.context.dashboard_id)
            )
        else:
            await db.execute(
                delete(User).where(User.id == admission.context.uploader_id)
            )
        await db.commit()
    async with maker() as db:
        batch = await repo.get(admission.id, db)
        assert (
            batch.dashboard_id if deleted == "dashboard" else batch.uploader_id
        ) is None
        assert batch.context == admission.context.model_dump(mode="json")
        assert all(m.original_reference for m in await repo.members(admission.id, db))
        assert not await repo.enter_publication(claim, db)
        assert not await repo.complete_publication(
            claim, BatchPublicationResult(counts=BatchCounts()), db
        )


async def test_database_and_contract_constraints(batch_case):
    maker, repo, admission, _ = batch_case
    with pytest.raises(ValidationError):
        BatchCounts(source_rows=-1)
    with pytest.raises(ValidationError):
        admission.model_copy().model_validate({
            **admission.model_dump(),
            "members": [admission.members[0], admission.members[0]],
        })
    async with maker() as db:
        with pytest.raises(IntegrityError):
            await db.execute(
                update(Member)
                .where(Member.id == admission.members[0].id)
                .values(compressed_bytes=-1)
            )
        await db.rollback()
        with pytest.raises(IntegrityError):
            await db.execute(
                update(Member)
                .where(Member.id == admission.members[1].id)
                .values(ordinal=0)
            )
        await db.rollback()


async def test_admission_deadline_and_absolute_lifetime_are_authoritative(batch_case):
    maker, repo, admission, settings = batch_case
    async with maker() as db:
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(admission_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
    async with maker() as db:
        assert not await repo.record_uploaded_member(
            admission.id, admission.members[0].id, 1, db
        )
        assert not await repo.accept_admission(admission.id, db)
        assert await repo.expire(observation(await repo.get(admission.id, db)), db)
        await db.commit()
    async with maker() as db:
        assert (await repo.get(admission.id, db)).status == State.EXPIRED
        assert await repo.claim_execution(admission.id, 1, settings, db) is None
        cleanup = await repo.claim_cleanup(admission.id, 30, db)
        assert cleanup is not None


async def test_absolute_expiry_rejects_a_still_unexpired_execution_lease(batch_case):
    claim = await claimed(batch_case)
    maker, repo, admission, _ = batch_case
    async with maker() as db:
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(
                created_at=func.clock_timestamp() - timedelta(seconds=100),
                admission_deadline=func.clock_timestamp() - timedelta(seconds=2),
                expires_at=func.clock_timestamp() - timedelta(seconds=1),
            )
        )
        await db.commit()
    async with maker() as db:
        assert not await repo.renew_execution(claim, 30, db)
        assert not await repo.start_member(claim, admission.members[0].id, db)
        assert not await repo.enter_publication(claim, db)
        assert await repo.expire(observation(await repo.get(admission.id, db)), db)


async def test_retry_bound_terminal_failure_and_cleanup_lease_reclamation(batch_case):
    claim = await claimed(batch_case)
    maker, repo, admission, settings = batch_case
    async with maker() as db:
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(
                attempts=settings.max_attempts,
                lease_deadline=func.clock_timestamp() - timedelta(seconds=1),
            )
        )
        await db.commit()
    async with maker() as db:
        assert await repo.revoke_and_redeliver(
            observation(await repo.get(admission.id, db)), settings, db
        )
        first = await repo.claim_cleanup(admission.id, 30, db)
        assert first is not None
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(cleanup_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
    async with maker() as db:
        batch = await repo.get(admission.id, db)
        assert batch.status == State.FAILED
        assert not await repo.renew_execution(claim, 30, db)
        assert not await repo.finish_cleanup(first, db)
        assert (
            await repo.claim_cleanup(
                admission.id,
                30,
                db,
                observed_token=uuid4(),
                observed_deadline=batch.cleanup_deadline,
            )
            is None
        )
        replacement = await repo.claim_cleanup(
            admission.id,
            30,
            db,
            observed_token=first.token,
            observed_deadline=batch.cleanup_deadline,
        )
        assert replacement is not None
        assert not await repo.finish_cleanup(first, db)
        assert await repo.finish_cleanup(replacement, db)
        await db.commit()


async def test_bounded_scan_cursor_moves_beyond_protected_first_row(batch_case):
    maker, repo, admission, _ = batch_case
    async with maker() as db:
        first = await repo.recovery_candidates(db, limit=1)
        assert first
        cursor = (first[0].updated_at, first[0].id)
        later = await repo.recovery_candidates(db, limit=1, after=cursor)
        assert not later or (later[0].updated_at, later[0].id) > cursor
        assert await repo.cancel(observation(await repo.get(admission.id, db)), db)
        await db.commit()
    async with maker() as db:
        first = await repo.cleanup_candidates(db, limit=1)
        assert first
        cursor = (first[0].updated_at, first[0].id)
        assert await repo.cleanup_candidates(db, limit=1, after=cursor) == []


async def test_admission_post_mutex_fence_is_exact_member_and_deadline(batch_case):
    maker, repo, admission, _ = batch_case
    async with maker() as db:
        assert await repo.admission_is_live(admission.id, admission.members[0].id, db)
        assert not await repo.admission_is_live(admission.id, uuid4(), db)
        assert await repo.record_uploaded_member(
            admission.id, admission.members[0].id, 10, db
        )
        assert not await repo.admission_is_live(
            admission.id, admission.members[0].id, db
        )
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(admission_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        assert not await repo.admission_is_live(
            admission.id, admission.members[1].id, db
        )
        await db.rollback()


async def test_cleanup_renewal_cannot_revive_expired_or_replaced_claim(batch_case):
    maker, repo, admission, settings = batch_case
    async with maker() as db:
        batch = await repo.get(admission.id, db)
        assert await repo.cancel(observation(batch), db)
        claim = await repo.claim_cleanup(admission.id, 120, db)
        assert claim is not None and await repo.renew_cleanup(claim, 120, db)
        await db.commit()
        await db.execute(
            update(Batch)
            .where(Batch.id == admission.id)
            .values(cleanup_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
        assert not await repo.renew_cleanup(claim, 120, db)
        expired = await repo.get(admission.id, db)
        replacement = await repo.claim_cleanup(
            admission.id,
            120,
            db,
            observed_token=expired.cleanup_token,
            observed_deadline=expired.cleanup_deadline,
        )
        assert replacement is not None
        assert not await repo.renew_cleanup(claim, 120, db)
        assert await repo.renew_cleanup(replacement, 120, db)
        await db.rollback()
