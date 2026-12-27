"""Durable crash windows, finite recovery and retryable cleanup."""

import asyncio
import gzip
import json
import shutil
import time
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from rq.job import Job
from sqlalchemy import delete, func, select, update

from mkobi.core import task_queue
from mkobi.core.reconciler_lease import ReconcilerStatus
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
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
from mkobi.services.ingestion_batch_reconciliation import (
    LOCK_SCAN_PER_TICK,
    IngestionBatchReconciler,
    LockSweepCounts,
)
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import (
    test_batch_publication as publication,
    test_batch_transport as transport,
)
from tests.dashboard_packages.test_theiss_preprocessing import source_row

coherent_config = transport.coherent_config
managed_case = publication.managed_case
package_env = publication.package_env
admit = publication.admit
run = publication.run
status_of = publication.status_of
snapshot = publication.snapshot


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
    assert (
        current.status == State.EXPIRED and current.cleanup_status == Cleanup.COMPLETED
    )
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
        assert (
            await task_queue.inspect_batch_delivery(*identity)
        ).status == Delivery.PENDING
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
        stripe = staging.locator_path
        stripe_identity = stripe.stat().st_ino
        # The cleanup below is re-entrant: this thread already holds the same
        # batch mutex, so it must report the busy namespace and return instead
        # of waiting on the helper, which would deadlock against itself.
        started = time.monotonic()
        assert not await reconciler.cleanup(
            await candidate(managed_case, completed.id), maker
        )
        assert time.monotonic() - started < 10
        # A busy namespace is never retired from under the holder that owns it.
        assert staging.lock_path.exists()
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
    # Durable cleanup is complete, so the per-batch mutex is retired; the
    # permanent locator stripe is not.
    assert not staging.lock_path.exists()
    # The locator stripe is permanent lock metadata: neither the busy attempt
    # nor the completed cleanup removes or replaces that file.
    assert stripe.stat().st_ino == stripe_identity and stripe.stat().st_size == 1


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


async def test_stale_terminal_broker_observation_cannot_revoke_new_db_claim(
    managed_case, monkeypatch
):
    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    stale = await candidate(managed_case, batch.id)
    claim = None

    async def observe(identity, generation, job_id):
        nonlocal claim
        async with maker() as db:
            claim = await IngestionBatchRepository().claim_execution(
                identity, generation, config.managed_batch, db
            )
            await db.commit()
        return DeliveryObservation(
            batch_id=identity,
            generation=generation,
            job_id=job_id,
            status=Delivery.TERMINAL,
        )

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.inspect_batch_delivery", observe
    )
    await IngestionBatchReconciler(config).recover(stale, maker)
    current = await candidate(managed_case, batch.id)
    assert (
        current.status == State.PREPARING
        and current.execution_token == claim.token
        and current.generation == 1
    )


async def test_concurrent_expired_claim_sweepers_have_one_redelivery_winner(
    managed_case, monkeypatch
):
    maker, _, _, config = managed_case
    batch = await admit(managed_case, [[source_row()]])
    async with maker() as db:
        await IngestionBatchRepository().claim_execution(
            batch.id, 1, config.managed_batch, db
        )
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == batch.id)
            .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
        )
        await db.commit()
    stale = await candidate(managed_case, batch.id)
    delivered = []

    async def deliver(*args):
        delivered.append(args)

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery", deliver
    )
    await asyncio.gather(
        IngestionBatchReconciler(config).recover(stale, maker),
        IngestionBatchReconciler(config).recover(stale, maker),
    )
    current = await candidate(managed_case, batch.id)
    assert (
        current.status == State.QUEUED
        and current.generation == 2
        and len(delivered) == 1
    )


async def _rows_by_key(case):
    """Stored aggregates keyed by ``(stored graph key, dims)``, dashboard-agnostic."""
    maker, _, activated, _ = case
    inverse = {
        identity: key for key, identity in activated.binding.runtime_ids.graphs.items()
    }
    async with maker() as db:
        rows = (
            await db.execute(
                select(
                    AggregatedData.graph_id,
                    AggregatedData.dims,
                    AggregatedData.metrics,
                ).where(AggregatedData.dashboard_id == activated.dashboard_id)
            )
        ).all()
    return {
        (inverse[row.graph_id], json.dumps(row.dims, sort_keys=True)): json.dumps(
            row.metrics, sort_keys=True
        )
        for row in rows
    }


async def test_rolled_back_publication_redelivers_and_merges_exactly_once(
    managed_case, package_env, monkeypatch
):
    """A publication that fails before commit leaves no merge; redelivery merges once.

    A worker claims the batch, writes part of the merge, then dies before the
    transaction commits. The write is rolled back, the expired lease is
    redelivered at the next generation, and the re-run applies exactly one merge
    whose stored rows equal one clean publication of the same input.
    """
    maker, service, activated, config = managed_case
    batch = await admit(managed_case, [[source_row(RtgPerSum="100")]])
    repo = IngestionBatchRepository()
    base_graph = activated.binding.runtime_ids.graphs["annual-brand-volume"]

    # A claimed worker that never commits its partial merge.
    async with maker() as db:
        claim = await repo.claim_execution(batch.id, 1, config.managed_batch, db)
        assert claim is not None
        await db.commit()
    async with maker() as db:
        await StorageManager(db).save_aggregates(
            activated.dashboard_id,
            [
                {
                    "graph_id": base_graph,
                    "dims": {
                        "date": "2024-01-03",
                        "audience": "Adults",
                        "category": "Clean category",
                        "advertiser": "Clean advertiser",
                        "brand": "Clean brand",
                    },
                    "metrics": {"RtgPerSum": 999.0},
                }
            ],
            clear_old=False,
        )
        await db.rollback()  # the publication never commits

    # The crashed lease expires and the reconciler redelivers the next generation.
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
    await IngestionBatchReconciler(config).recover(
        await candidate(managed_case, batch.id), maker
    )
    redelivered = await status_of(managed_case, batch.id)
    assert redelivered.generation == 2 and redelivered.status == State.QUEUED

    completed = await run(managed_case, redelivered)
    assert completed.status == State.COMPLETED

    # One clean publication of the same input on a fresh dashboard.
    clean_maker, _actor, package_service = package_env
    async with clean_maker() as db:
        clean = await package_service.apply(
            "theiss",
            DashboardPackageApplyRequest(name="Clean publication control"),
            db,
        )
        await db.commit()
    clean_case = (maker, service, clean, config)
    try:
        clean_batch = await admit(clean_case, [[source_row(RtgPerSum="100")]])
        assert (await run(clean_case, clean_batch)).status == State.COMPLETED
        assert await _rows_by_key(managed_case) == await _rows_by_key(clean_case)
    finally:
        # ``managed_case`` only owns its own dashboard's batches; remove this
        # control batch so a later reconciler tick never adopts it.
        async with maker() as db:
            await db.execute(
                delete(IngestionBatch).where(
                    IngestionBatch.context["dashboard_id"].astext
                    == str(clean.dashboard_id)
                )
            )
            await db.commit()


async def test_redelivered_generation_rechecks_against_the_current_store(
    managed_case, monkeypatch
):
    """A redelivered generation re-runs detection against the store as it is now.

    The preparation is discarded and re-derived; the publication decision is
    recomputed against the current store, so a key that matches still stops for
    confirmation instead of publishing on the pre-redelivery state.
    """
    maker, _service, _activated, config = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    batch = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    repo = IngestionBatchRepository()
    async with maker() as db:
        claim = await repo.claim_execution(batch.id, 1, config.managed_batch, db)
        assert claim is not None
        await db.commit()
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
    await IngestionBatchReconciler(config).recover(
        await candidate(managed_case, batch.id), maker
    )
    redelivered = await status_of(managed_case, batch.id)
    assert redelivered.generation == 2 and redelivered.status == State.QUEUED

    rerun = await run(managed_case, redelivered)
    # Detection re-ran against the current store and still found the shared date.
    assert rerun.status == State.AWAITING_CONFIRMATION
    assert rerun.overlap is not None and rerun.overlap.level == "date_overlap"


async def test_reset_between_confirmation_and_rerun_is_refused_by_frozen_epoch(
    managed_case,
):
    """A reset after confirmation invalidates the batch's frozen data epoch."""
    from mkobi.models.ingestion_batch import BatchLoadRequest

    maker, service, activated, _ = managed_case
    first = await run(
        managed_case, await admit(managed_case, [[source_row(RtgPerSum="100")]])
    )
    assert first.status == State.COMPLETED
    incoming = await admit(managed_case, [[source_row(RtgPerSum="50")]])
    warned = await run(managed_case, incoming)
    assert warned.status == State.AWAITING_CONFIRMATION and warned.overlap is not None
    async with maker() as db:
        queued = await service.load(
            activated.dashboard_id,
            incoming.id,
            BatchLoadRequest(
                generation=warned.generation,
                warning_revision=warned.warning_revision,
                report_digest=warned.overlap.digest,
            ),
            db,
        )
    # A reset bumps the frozen epoch before the confirmed re-run.
    async with maker() as db:
        cleared = await service.clear(activated.dashboard_id, db)
    assert cleared.data_state.reset_epoch == 1
    result = await run(managed_case, queued)
    assert result.status == State.FAILED
    assert result.error is not None
    assert result.error.code == ErrorCode.INVALID_TRANSITION
    # The reset cleared the data; the refused batch added nothing back.
    rows, state, _ = await snapshot(managed_case)
    assert not rows and state.reset_epoch == 1


# --- Admitted timing: delivery and execution (task 221) ----------------------


async def _admitted_gzip_batch(service, activated, maker, config, admitted_seconds):
    """Create and upload one member while the admitted duration is ``admitted_seconds``."""
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": admitted_seconds}
    )
    async with maker() as db:
        created = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(
                        filename="member.csv.gz",
                        extension=FileExtensionEnum.CSV_GZ,
                    ),
                )
            ),
            db,
        )
    payload = gzip.compress(publication.input_bytes([source_row()]))

    async def chunks():
        for offset in range(0, len(payload), 8192):
            yield payload[offset : offset + 8192]

    async with maker() as db:
        await service.upload_member(
            activated.dashboard_id,
            created.id,
            created.members[0].id,
            chunks(),
            "application/gzip",
            db,
        )
    return created


def _delivery_recorder(calls):
    async def record(batch_id, generation, job_id, timeout_seconds):
        calls.append((batch_id, timeout_seconds))
        return DeliveryObservation(
            batch_id=batch_id,
            generation=generation,
            job_id=job_id,
            status=Delivery.PENDING,
        )

    return record


@pytest.mark.parametrize("admitted_seconds", [30, 900, 2400])
async def test_delivery_uses_the_admitted_duration_not_live_settings(
    managed_case, monkeypatch, admitted_seconds
):
    """Supported short and long admitted durations drive the broker timeout."""
    maker, service, activated, config = managed_case
    created = await _admitted_gzip_batch(
        service, activated, maker, config, admitted_seconds
    )
    # The live value is narrowed after admission and must not change delivery.
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 1}
    )
    calls = []
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery",
        _delivery_recorder(calls),
    )
    async with maker() as db:
        finalized = await service.finalize(activated.dashboard_id, created.id, db)
    assert finalized.status == State.QUEUED
    assert calls[-1][1] == admitted_seconds


async def test_delivery_keeps_the_admitted_duration_across_the_float_round_trip(
    managed_case, monkeypatch
):
    """A 2400 s admission stays 2400 s when the monotonic sum rounds down.

    ``effective_deadline`` returns ``now_monotonic + budget``. At the pinned
    instant below, adding 2400 s rounds down by one ulp, so the previous
    ``int(deadline - now_monotonic)`` conversion delivered 2399 s. The broker
    timeout must be the admitted second itself, not its truncation.
    """
    instant = 1696.123
    assert int((instant + 2400.0) - instant) == 2399
    maker, service, activated, config = managed_case
    created = await _admitted_gzip_batch(service, activated, maker, config, 2400)
    calls = []
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery",
        _delivery_recorder(calls),
    )
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.time",
        SimpleNamespace(monotonic=lambda: instant, time=time.time),
    )
    async with maker() as db:
        finalized = await service.finalize(activated.dashboard_id, created.id, db)
    assert finalized.status == State.QUEUED
    assert calls[-1][1] == 2400


def test_delivery_timeout_conversion_pins_the_admitted_whole_second():
    """The conversion yields the admitted whole second at any monotonic instant.

    ``effective_deadline`` returns ``now + budget``. At an instant where that sum
    rounds up, a bare ``ceil`` overshoots an admitted 2400 s to 2401 s; where it
    rounds down, a bare truncation undershoots to 2399 s. The conversion is exact
    at both, and a fractional remaining lifetime still rounds up, so the timeout
    is never shorter than the admitted duration or the remaining persisted
    lifetime and never a whole second longer. This pins the conversion contract
    rather than the ``[2400]`` symptom, and it does not restate the truncation
    regression.
    """
    from mkobi.services.ingestion_batch_service import _delivery_timeout_seconds

    overshoot = 2306.8578294211125
    # The float round trip really does push the admitted 2400 s above its value.
    assert (overshoot + 2400.0) - overshoot > 2400.0
    assert _delivery_timeout_seconds(overshoot + 2400.0, overshoot) == 2400

    # A fractional remaining lifetime is the binding deadline and rounds up, so
    # the timeout never runs shorter than the lifetime it must cover.
    instant = 512.25
    assert _delivery_timeout_seconds(instant + 1234.5, instant) == 1235
    assert _delivery_timeout_seconds(instant + 0.2, instant) == 1


async def test_recovery_delivery_timeout_conversion_pins_the_admitted_whole_second(
    managed_case, monkeypatch
):
    """The recovery path delivers the admitted whole second when the sum rounds down.

    At the pinned instant ``(instant + 900.0) - instant`` rounds down, so a bare
    ``int(deadline - now_mono)`` truncates an admitted 900 s to 899 s. Recovery
    delivery must derive its broker timeout through the one shared conversion
    and deliver the same 900 s as the initial path.
    """
    from mkobi.services.ingestion_batch_service import _delivery_timeout_seconds

    instant = 124.003
    deadline = instant + 900.0
    # The float round trip really does push the admitted 900 s below its value.
    assert int(deadline - instant) == 899
    assert _delivery_timeout_seconds(deadline, instant) == 900
    maker, service, activated, config = managed_case
    created = await _admitted_gzip_batch(service, activated, maker, config, 900)
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 1}
    )
    calls = []
    recorder = _delivery_recorder(calls)
    clock = SimpleNamespace(monotonic=lambda: instant, time=time.time)
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", recorder
    )
    monkeypatch.setattr("mkobi.services.ingestion_batch_service.time", clock)
    async with maker() as db:
        finalized = await service.finalize(activated.dashboard_id, created.id, db)
    assert finalized.status == State.QUEUED
    assert calls[-1][1] == 900
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery",
        recorder,
    )
    monkeypatch.setattr("mkobi.services.ingestion_batch_reconciliation.time", clock)
    await IngestionBatchReconciler(config)._deliver(created.id, maker)
    assert [timeout for _batch, timeout in calls] == [900, 900]


async def test_initial_and_recovery_delivery_have_the_same_admitted_timeout(
    managed_case, monkeypatch
):
    """Initial and recovery delivery clamp identically through one helper."""
    maker, service, activated, config = managed_case
    created = await _admitted_gzip_batch(service, activated, maker, config, 900)
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 1}
    )
    calls = []
    recorder = _delivery_recorder(calls)
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", recorder
    )
    async with maker() as db:
        await service.finalize(activated.dashboard_id, created.id, db)
    assert calls[-1][1] == 900
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery",
        recorder,
    )
    await IngestionBatchReconciler(config)._deliver(created.id, maker)
    assert [timeout for _batch, timeout in calls] == [900, 900]


async def test_delivery_timeout_is_clamped_to_the_remaining_lifetime(
    managed_case, monkeypatch
):
    """A short persisted lifetime wins over the longer admitted duration."""
    maker, service, activated, config = managed_case
    created = await _admitted_gzip_batch(service, activated, maker, config, 900)
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == created.id)
            .values(
                admission_deadline=func.clock_timestamp() + timedelta(seconds=3),
                expires_at=func.clock_timestamp() + timedelta(seconds=5),
            )
        )
        await db.commit()
    calls = []
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery",
        _delivery_recorder(calls),
    )
    async with maker() as db:
        finalized = await service.finalize(activated.dashboard_id, created.id, db)
    assert finalized.status == State.QUEUED
    assert 0 < calls[-1][1] <= 5


async def test_worker_settles_the_admitted_deadline_after_a_live_change(
    managed_case, monkeypatch
):
    """A restarted worker stops and settles at the admitted, not the live, duration."""
    import threading

    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 2}
    )
    batch = await admit(managed_case, [[source_row()]])
    # A longer live value after acceptance would let the worker run for 900 s if
    # it read live settings; it must stop near the admitted 2 s instead.
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 900}
    )
    entered, release = threading.Event(), threading.Event()
    original = worker.prepare_batch

    def paused(*args, **kwargs):
        entered.set()
        while not release.wait(0.02):
            kwargs["check_cancelled"]()
        return original(*args, **kwargs)

    monkeypatch.setattr(worker, "prepare_batch", paused)
    started = time.monotonic()
    task = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        await asyncio.wait_for(task, timeout=30)
    finally:
        release.set()
    assert time.monotonic() - started < 15
    settled = await status_of(managed_case, batch.id)
    assert settled.status == State.FAILED
    assert settled.result is None and settled.error is not None
    async with maker() as db:
        row = await IngestionBatchRepository().get(batch.id, db)
    assert row.generation == batch.generation
    assert row.execution_token is None and row.lease_deadline is None


async def test_worker_completes_under_the_admitted_long_duration(
    managed_case, monkeypatch
):
    """A longer admitted duration is not shortened by a narrowed live setting."""
    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 2400}
    )
    batch = await admit(managed_case, [[source_row()]])
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 1}
    )
    original = worker.prepare_batch

    def slow(*args, **kwargs):
        time.sleep(2)
        return original(*args, **kwargs)

    monkeypatch.setattr(worker, "prepare_batch", slow)
    result = await run(managed_case, batch)
    assert result.status == State.COMPLETED


async def test_worker_deadline_is_clamped_to_the_persisted_lifetime(
    managed_case, monkeypatch
):
    """A short lifetime stops preparation long before the admitted duration."""
    import threading

    from mkobi.workers import ingestion_batch_worker as worker

    maker, _, _, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 900}
    )
    batch = await admit(managed_case, [[source_row()]])
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == batch.id)
            .values(
                created_at=func.clock_timestamp() - timedelta(minutes=1),
                admission_deadline=func.clock_timestamp() - timedelta(seconds=1),
                expires_at=func.clock_timestamp() + timedelta(seconds=2),
            )
        )
        await db.commit()
    entered, release = threading.Event(), threading.Event()
    original = worker.prepare_batch

    def paused(*args, **kwargs):
        entered.set()
        while not release.wait(0.02):
            kwargs["check_cancelled"]()
        return original(*args, **kwargs)

    monkeypatch.setattr(worker, "prepare_batch", paused)
    started = time.monotonic()
    task = asyncio.create_task(
        worker.run_ingestion_batch(
            batch.id, batch.generation, maker=maker, config=config
        )
    )
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        await asyncio.wait_for(task, timeout=20)
    finally:
        release.set()
    # The admitted 900 s would not finish here; the persisted 2 s lifetime did.
    assert time.monotonic() - started < 15
    stopped = await status_of(managed_case, batch.id)
    assert stopped.status != State.COMPLETED and stopped.result is None
    # Expiry settles through the existing reconciler lifecycle path.
    await asyncio.sleep(1.0)
    current = await candidate(managed_case, batch.id)
    await IngestionBatchReconciler(config).recover(current, maker)
    expired = await candidate(managed_case, batch.id)
    assert expired.status in (State.FAILED, State.EXPIRED)
    assert expired.result is None


async def test_legacy_null_policy_follows_the_live_duration_for_delivery(
    managed_case, monkeypatch
):
    """A row without a snapshot resolves timing through the explicit legacy path."""
    maker, service, activated, config = managed_case
    created = await _admitted_gzip_batch(service, activated, maker, config, 300)
    async with maker() as db:
        await service.finalize(activated.dashboard_id, created.id, db)
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == created.id)
            .values(accepted_execution_policy=None)
        )
        await db.commit()
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 7}
    )
    calls = []
    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_reconciliation.ensure_batch_delivery",
        _delivery_recorder(calls),
    )
    await IngestionBatchReconciler(config)._deliver(created.id, maker)
    assert calls[-1][1] == 7


# --- Per-batch lock retirement and the bounded historical pass --------------


async def test_lock_file_is_reclaimed_after_batch_cleanup_completes(managed_case):
    """A mutex is retired only after durable cleanup COMPLETED, never before."""
    maker, _, _, config = managed_case
    completed = await run(managed_case, await admit(managed_case, [[source_row()]]))
    staging = BatchStaging(config.upload.temp_dir, completed.id)
    staging.create_parent(
        staging.generation_reference(1, uuid4(), "unregistered.partial")
    ).write_text("owned")
    assert staging.lock_path.exists()
    stripe_identity = staging.locator_path.stat().st_ino
    counts = LockSweepCounts()
    assert await IngestionBatchReconciler(config).cleanup(
        await candidate(managed_case, completed.id), maker, counts=counts
    )
    current = await status_of(managed_case, completed.id)
    assert current.cleanup_status == "completed" and not staging.root.exists()
    assert not staging.lock_path.exists()
    assert counts.reclaimed == 1 and counts.busy == 0 and counts.unsafe == 0
    assert staging.locator_path.stat().st_ino == stripe_identity


async def test_historical_pass_reclaims_a_crash_leftover_after_namespace_removal(
    managed_case,
):
    """A lock whose namespace is gone is reclaimed; a present namespace is kept."""
    maker, _, _, config = managed_case
    orphan = BatchStaging(config.upload.temp_dir, uuid4())
    retained = BatchStaging(config.upload.temp_dir, uuid4())
    for staging in (orphan, retained):
        with staging.namespace_lock() as acquired:
            assert acquired
    retained.create_parent("originals/left.csv").write_text("owned")
    status = ReconcilerStatus()
    reconciler = IngestionBatchReconciler(config)
    await reconciler.tick(maker, status=status)
    assert not orphan.lock_path.exists()
    assert retained.lock_path.exists()
    assert status.locks_reclaimed_count == 1
    shutil.rmtree(retained.root)
    for _ in range(3):
        await reconciler.tick(maker, status=status)
        if not retained.lock_path.exists():
            break
    assert not retained.lock_path.exists()
    assert status.locks_reclaimed_count == 2


async def test_historical_pass_preserves_a_busy_holder_foreign_file_and_stripe(
    managed_case,
):
    """A contending holder, a foreign name and the permanent stripe are untouched."""
    import threading

    maker, _, _, config = managed_case
    holder = BatchStaging(config.upload.temp_dir, uuid4())
    entered, release = threading.Event(), threading.Event()

    def hold() -> None:
        with holder.namespace_lock() as acquired:
            assert acquired
            entered.set()
            release.wait(10)

    thread = threading.Thread(target=hold)
    thread.start()
    try:
        assert await asyncio.to_thread(entered.wait, 5)
        foreign = holder.lock_root / "unexpected.lock"
        foreign.write_bytes(b"\0")
        stripe = holder.locator_path
        stripe_identity = stripe.stat().st_ino
        status = ReconcilerStatus()
        await IngestionBatchReconciler(config).tick(maker, status=status)
        assert holder.lock_path.exists()
        assert foreign.read_bytes() == b"\0"
        assert stripe.stat().st_ino == stripe_identity and stripe.stat().st_size == 1
        assert status.locks_busy_count >= 1
    finally:
        release.set()
        thread.join(15)


async def test_bounded_historical_pass_resumes_across_ticks(managed_case):
    """A page-sized pass resumes from its cursor instead of rescanning."""
    maker, _, _, config = managed_case
    reconciler = IngestionBatchReconciler(config)
    created: list[BatchStaging] = []
    for _ in range(LOCK_SCAN_PER_TICK + 3):
        staging = BatchStaging(config.upload.temp_dir, uuid4())
        with staging.namespace_lock() as acquired:
            assert acquired
        created.append(staging)
    status = ReconcilerStatus()
    await reconciler.tick(maker, status=status)
    assert status.locks_reclaimed_count == LOCK_SCAN_PER_TICK
    assert sum(1 for staging in created if staging.lock_path.exists()) == 3
    for _ in range(3):
        await reconciler.tick(maker, status=status)
    assert not [staging for staging in created if staging.lock_path.exists()]
    assert status.locks_reclaimed_count == len(created)


async def test_lock_count_returns_to_active_batches_under_churn(managed_case):
    """Churn leaves only the mutexes of batches that are still active."""
    maker, _, _, config = managed_case
    active = await admit(managed_case, [[source_row()]])
    active_staging = BatchStaging(config.upload.temp_dir, active.id)
    with active_staging.namespace_lock() as acquired:
        assert acquired
    leftovers: list[BatchStaging] = []
    for _ in range(LOCK_SCAN_PER_TICK + 2):
        staging = BatchStaging(config.upload.temp_dir, uuid4())
        with staging.namespace_lock() as acquired:
            assert acquired
        leftovers.append(staging)
    status = ReconcilerStatus()
    reconciler = IngestionBatchReconciler(config)
    for _ in range(5):
        await reconciler.tick(maker, status=status)
    assert active_staging.lock_path.exists()
    assert not [staging for staging in leftovers if staging.lock_path.exists()]
    assert status.locks_reclaimed_count == len(leftovers)
