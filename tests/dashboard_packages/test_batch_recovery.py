"""Durable crash windows, finite recovery and retryable cleanup."""

import asyncio
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from rq.job import Job
from sqlalchemy import func, update

from mkobi.core import task_queue
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.enums import (
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus as State,
    IngestionCleanupStatus as Cleanup,
    IngestionDeliveryStatus as Delivery,
    IngestionMemberStatus as MemberState,
)
from mkobi.models.ingestion_batch import (
    BatchCreateRequest,
    BatchInput,
    DeliveryObservation,
)
from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import test_batch_publication as publication
from tests.dashboard_packages import test_batch_transport as transport
from tests.dashboard_packages.test_theiss_preprocessing import source_row

coherent_config = transport.coherent_config
managed_case = publication.managed_case
package_env = publication.package_env
admit = publication.admit
run = publication.run
status_of = publication.status_of


async def candidate(case, batch_id):
    async with case[0]() as db:
        return await IngestionBatchRepository().get(batch_id, db)


@pytest.mark.parametrize("checkpoint", ["before_write", "rename_before_record"])
async def test_interrupted_admission_expires_and_cleans_only_owned_namespace(
    managed_case, monkeypatch, checkpoint
):
    maker, service, activated, config = managed_case
    async with maker() as db:
        batch = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(filename="member.csv", extension=FileExtensionEnum.CSV),
                )
            ),
            db,
        )
        member = (await service.repo.members(batch.id, db))[0]
        member_id, reference = member.id, member.original_reference
    staging = BatchStaging(config.upload.temp_dir, batch.id)
    original = staging.resolve(reference)
    sentinel = BatchStaging(config.upload.temp_dir, uuid4()).create_parent(
        "originals/sentinel.csv"
    )
    sentinel.write_bytes(b"unrelated batch")
    payload = publication.input_bytes([source_row()])
    interrupted = False

    def before_write(stage, partial):
        nonlocal interrupted
        assert stage.batch_id == batch.id and partial == reference + ".partial"
        assert not stage.root.exists()
        interrupted = True
        raise asyncio.CancelledError

    async def rename_before_record(identity, member_identity, size, db):
        nonlocal interrupted
        assert (identity, member_identity, size) == (batch.id, member_id, len(payload))
        assert original.read_bytes() == payload
        assert not staging.resolve(reference + ".partial").exists()
        interrupted = True
        raise asyncio.CancelledError

    async def chunks():
        for offset in range(0, len(payload), 8192):
            yield payload[offset : offset + 8192]

    with monkeypatch.context() as scoped:
        if checkpoint == "before_write":
            scoped.setattr(BatchStaging, "create_parent", before_write)
        else:
            scoped.setattr(service.repo, "record_uploaded_member", rename_before_record)
        async with maker() as db:
            with pytest.raises(asyncio.CancelledError):
                await service.upload_member(
                    activated.dashboard_id,
                    batch.id,
                    member_id,
                    chunks(),
                    "text/csv",
                    db,
                )
    assert interrupted
    assert original.exists() == (checkpoint == "rename_before_record")
    async with maker() as db:
        persisted = await service.repo.get(batch.id, db)
        members = await service.repo.members(batch.id, db)
        assert persisted is not None and persisted.status == State.ADMITTING
        assert len(members) == 1 and members[0].id == member_id
        assert members[0].status == MemberState.DECLARED
        assert members[0].compressed_bytes is None
        with pytest.raises(AppException) as refused:
            await service.finalize(activated.dashboard_id, batch.id, db)
        assert refused.value.code == ErrorCode.INVALID_TRANSITION
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == batch.id)
            .values(admission_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
    reconciler = IngestionBatchReconciler(config)
    await reconciler.recover(await candidate(managed_case, batch.id), maker)
    expired = await candidate(managed_case, batch.id)
    assert expired.status == State.EXPIRED
    assert await reconciler.cleanup(expired, maker)
    current = await candidate(managed_case, batch.id)
    assert current.status == State.EXPIRED and current.cleanup_status == Cleanup.COMPLETED
    assert not staging.root.exists()
    assert sentinel.read_bytes() == b"unrelated batch"


async def test_successful_enqueue_lost_response_reconciles_same_job_and_completes(
    coherent_config, managed_case, monkeypatch
):
    maker, _, _, config = managed_case
    queue = task_queue.get_rq_queue()
    enqueue = queue.enqueue
    owned_job_id = None
    enqueue_calls = 0

    def lose_response(*args, **kwargs):
        nonlocal owned_job_id, enqueue_calls
        job = enqueue(*args, **kwargs)
        owned_job_id = job.id
        enqueue_calls += 1
        if enqueue_calls == 1:
            raise ConnectionError("Enqueue response lost after Redis accepted the job")
        return job

    monkeypatch.setattr(queue, "enqueue", lose_response)
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery",
        task_queue.ensure_batch_delivery,
    )
    try:
        batch = await admit(managed_case, [[source_row()]])
        assert batch.status == State.QUEUED and batch.delivery_uncertain
        persisted = await candidate(managed_case, batch.id)
        identity = (persisted.id, persisted.generation, persisted.job_id)
        assert owned_job_id == persisted.job_id and enqueue_calls == 1
        async with maker() as db:
            member = (await IngestionBatchRepository().members(batch.id, db))[0]
        original = BatchStaging(config.upload.temp_dir, batch.id).resolve(
            member.original_reference
        )
        assert original.is_file()
        assert (await task_queue.inspect_batch_delivery(*identity)).status == Delivery.PENDING
        await IngestionBatchReconciler(config).recover(persisted, maker)
        current = await candidate(managed_case, batch.id)
        assert (current.id, current.generation, current.job_id) == identity
        assert current.status == State.QUEUED and original.is_file()
        delivery = await task_queue.ensure_batch_delivery(
            *identity, config.managed_batch.job_timeout_seconds
        )
        assert delivery.status == Delivery.PENDING
        assert (delivery.batch_id, delivery.generation, delivery.job_id) == identity
        assert enqueue_calls == 1 and queue.job_ids.count(owned_job_id) == 1
        job = Job.fetch(owned_job_id, connection=queue.connection)
        assert job.func_name == task_queue.BATCH_WORKER_FUNCTION
        assert job.args == (str(batch.id), batch.generation) and job.kwargs == {}
        assert (await run(managed_case, batch)).status == State.COMPLETED
    finally:
        if owned_job_id is not None:
            queue.remove(owned_job_id)
            if queue.connection.exists(Job.key_for(owned_job_id)):
                Job.fetch(owned_job_id, connection=queue.connection).delete()


async def test_committed_acceptance_survives_broker_failure_and_missing_job_recovers(
    managed_case, monkeypatch
):
    maker, _, _, config = managed_case

    async def unavailable(*args, **kwargs):
        raise AppException(ErrorCode.FILE_PROCESSING_ERROR, detail="Broker unavailable")

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", unavailable
    )
    batch = await admit(managed_case, [[source_row()]])
    assert batch.status == State.QUEUED and batch.delivery_uncertain
    row = await candidate(managed_case, batch.id)
    delivered = []

    async def missing(identity, generation, job_id):
        return DeliveryObservation(
            batch_id=identity,
            generation=generation,
            job_id=job_id,
            status=Delivery.MISSING,
        )

    async def deliver(*args):
        delivered.append(args)

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.inspect_batch_delivery", missing
    )
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    await IngestionBatchReconciler(config).recover(row, maker)
    assert delivered[0][:3] == (batch.id, batch.generation, row.job_id)
    assert (await run(managed_case, batch)).status == State.COMPLETED


@pytest.mark.parametrize(
    "broker", [Delivery.PENDING, Delivery.RUNNING, Delivery.TERMINAL]
)
async def test_matching_pending_running_protected_terminal_generation_advances(
    managed_case, monkeypatch, broker
):
    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])

    async def observed(identity, generation, job_id):
        return DeliveryObservation(
            batch_id=identity, generation=generation, job_id=job_id, status=broker
        )

    async def deliver(*args):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.inspect_batch_delivery", observed
    )
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    await IngestionBatchReconciler(config).recover(
        await candidate(managed_case, batch.id), maker
    )
    current = await candidate(managed_case, batch.id)
    assert current.generation == batch.generation + (broker == Delivery.TERMINAL)


async def test_live_db_lease_ignores_missing_redis_then_expiry_fences_old_claim(
    managed_case, monkeypatch
):
    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    repo = IngestionBatchRepository()
    async with maker() as db:
        claim = await repo.claim_execution(batch.id, 1, config.managed_batch, db)
        await db.commit()

    async def forbidden(*args):
        raise AssertionError("Redis must not override a live execution")

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.inspect_batch_delivery",
        forbidden,
    )
    reconciler = IngestionBatchReconciler(config)
    await reconciler.recover(await candidate(managed_case, batch.id), maker)
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == batch.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()

    async def deliver(*args):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    await reconciler.recover(await candidate(managed_case, batch.id), maker)
    async with maker() as db:
        assert not await repo.renew_execution(claim, 120, db)
        current = await repo.get(batch.id, db)
        assert current.generation == 2 and current.execution_token is None


async def test_completed_cleanup_busy_failure_partial_retry_never_rewrites_result(
    managed_case, monkeypatch
):
    maker, _, _, config = managed_case
    completed = await run(managed_case, await admit(managed_case, [[source_row()]]))
    staging = BatchStaging(config.upload.temp_dir, completed.id)
    staging.create_parent(
        staging.generation_reference(1, uuid4(), "unregistered.partial")
    ).write_text("owned")
    reconciler = IngestionBatchReconciler(config)
    with staging.namespace_lock() as acquired:
        assert acquired
        assert not await reconciler.cleanup(
            await candidate(managed_case, completed.id), maker
        )
    assert (await status_of(managed_case, completed.id)).cleanup_status == "failed"
    original = Path.unlink

    def fail_remove(path, *args, **kwargs):
        if path.is_relative_to(staging.root):
            raise PermissionError("injected")
        return original(path, *args, **kwargs)

    with monkeypatch.context() as scoped:
        scoped.setattr(Path, "unlink", fail_remove)
        assert not await reconciler.cleanup(
            await candidate(managed_case, completed.id), maker
        )
    config.managed_batch.cleanup_entries_per_pass = 1
    for _ in range(50):
        if await reconciler.cleanup(await candidate(managed_case, completed.id), maker):
            break
    else:
        pytest.fail("Cleanup did not make bounded progress")
    status = await status_of(managed_case, completed.id)
    assert status.status == State.COMPLETED and status.result == completed.result
    assert status.cleanup_status == "completed" and not staging.root.exists()


async def test_cleanup_expired_token_stops_before_second_unlink(
    managed_case, monkeypatch
):
    import threading

    maker, service, activated, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    async with maker() as db:
        await service.cancel(activated.dashboard_id, batch.id, db)
    staging = BatchStaging(config.upload.temp_dir, batch.id)
    sentinel = staging.create_parent("originals/second.csv")
    sentinel.write_text("keep until new cleanup claim")
    entered, release = threading.Event(), threading.Event()
    original = Path.unlink
    calls = 0

    def pause(path, *args, **kwargs):
        nonlocal calls
        if path.is_relative_to(staging.root):
            calls += 1
            if calls == 1:
                entered.set()
                release.wait(5)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", pause)
    task = asyncio.create_task(
        IngestionBatchReconciler(config).cleanup(
            await candidate(managed_case, batch.id), maker
        )
    )
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        async with maker() as db:
            await db.execute(
                update(IngestionBatch)
                .where(IngestionBatch.id == batch.id)
                .values(cleanup_deadline=func.clock_timestamp() - timedelta(seconds=1))
            )
            await db.commit()
    finally:
        release.set()
    assert not await task
    assert calls == 1
    assert len(list((staging.root / "originals").iterdir())) == 1
    current = await candidate(managed_case, batch.id)
    assert current.cleanup_status == "running"
    assert await IngestionBatchReconciler(config).cleanup(current, maker)


async def test_recovery_upper_bound_and_rotating_tick_caps(managed_case, monkeypatch):
    maker, service, activated, config = managed_case
    from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput

    request = BatchCreateRequest(
        members=(BatchInput(filename="x.csv", extension="csv"),)
    )
    identities = []
    async with maker() as db:
        for _ in range(5):
            identities.append(
                (await service.create(activated.dashboard_id, request, db)).id
            )
    config.managed_batch.recovery_candidates_per_tick = 2
    config.managed_batch.reconciliation_page_size = 1
    reconciler = IngestionBatchReconciler(config)
    seen = []

    async def touch(row, factory):
        seen.append(row.id)
        async with factory() as db:
            await db.execute(
                update(IngestionBatch)
                .where(IngestionBatch.id == row.id)
                .values(updated_at=func.clock_timestamp())
            )
            await db.commit()

    monkeypatch.setattr(reconciler, "recover", touch)
    for _ in range(4):
        prior = len(seen)
        await reconciler.tick(maker)
        assert len(seen) - prior <= 2
    assert set(identities) <= set(seen)


async def test_duplicate_late_worker_and_stale_writer_after_cleanup_do_not_write(
    managed_case, monkeypatch
):
    import threading
    from contextlib import contextmanager
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    maker, service, activated, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    staging = BatchStaging(config.upload.temp_dir, batch.id)
    waiting, release = threading.Event(), threading.Event()
    original = BatchStaging.namespace_lock

    @contextmanager
    def delayed(stage):
        if threading.current_thread() is not threading.main_thread():
            waiting.set()
            release.wait(8)
        with original(stage) as acquired:
            yield acquired

    monkeypatch.setattr(BatchStaging, "namespace_lock", delayed)
    execution = asyncio.create_task(
        run_ingestion_batch(batch.id, batch.generation, maker=maker, config=config)
    )
    try:
        assert await asyncio.to_thread(waiting.wait, 5)
        await run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
        async with maker() as db:
            await service.cancel(activated.dashboard_id, batch.id, db)
        assert await IngestionBatchReconciler(config).cleanup(
            await candidate(managed_case, batch.id), maker
        )
        assert not staging.root.exists()
    finally:
        release.set()
    await execution
    assert not staging.root.exists()
    assert (await status_of(managed_case, batch.id)).status == State.CANCELLED


async def test_cancelled_worker_drains_actual_writer_before_cleanup_can_delete(
    managed_case, monkeypatch
):
    import threading
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    entered, stopped, release = threading.Event(), threading.Event(), threading.Event()
    original = worker.prepare_batch

    def paused(*args, **kwargs):
        entered.set()
        while not release.wait(0.02):
            try:
                kwargs["check_cancelled"]()
            except AppException:
                stopped.set()
        return original(*args, **kwargs)

    monkeypatch.setattr(worker, "prepare_batch", paused)
    task = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )
    staging = BatchStaging(config.upload.temp_dir, batch.id)
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        task.cancel()
        assert await asyncio.to_thread(stopped.wait, 5)
        assert not task.done()
        with staging.namespace_lock() as acquired:
            assert not acquired
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    with staging.namespace_lock() as acquired:
        assert acquired

async def test_stale_terminal_broker_observation_cannot_revoke_new_db_claim(managed_case, monkeypatch):
    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    stale = await candidate(managed_case, batch.id)
    claim = None
    async def observe(identity, generation, job_id):
        nonlocal claim
        async with maker() as db:
            claim = await IngestionBatchRepository().claim_execution(identity, generation, config.managed_batch, db)
            await db.commit()
        return DeliveryObservation(batch_id=identity, generation=generation, job_id=job_id, status=Delivery.TERMINAL)
    monkeypatch.setattr("mkobi.services.ingestion_batch_reconciliation.inspect_batch_delivery", observe)
    await IngestionBatchReconciler(config).recover(stale, maker)
    current = await candidate(managed_case, batch.id)
    assert current.status == State.PREPARING and current.execution_token == claim.token and current.generation == 1


async def test_concurrent_expired_claim_sweepers_have_one_redelivery_winner(managed_case, monkeypatch):
    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    async with maker() as db:
        await IngestionBatchRepository().claim_execution(batch.id, 1, config.managed_batch, db)
        await db.execute(update(IngestionBatch).where(IngestionBatch.id == batch.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1)))
        await db.commit()
    stale = await candidate(managed_case, batch.id)
    delivered = []
    async def deliver(*args):
        delivered.append(args)
    monkeypatch.setattr("mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver)
    await asyncio.gather(IngestionBatchReconciler(config).recover(stale, maker), IngestionBatchReconciler(config).recover(stale, maker))
    current = await candidate(managed_case, batch.id)
    assert current.status == State.QUEUED and current.generation == 2 and len(delivered) == 1
