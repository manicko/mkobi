"""Fenced managed execution, actual-writer ownership and atomic publication."""

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable, Coroutine, Iterator, Set as AbstractSet
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.config import Settings, get_config
from mkobi.core.operational_metrics import observe_stage_duration
from mkobi.core.task_queue import effective_deadline
from mkobi.dashboard_packages.models import resolve_period_source_chart
from mkobi.data.processing.package_batch import (
    iter_prepared_graph_chunks,
    prepare_batch,
)
from mkobi.data.storage.manager import StorageManager
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.db.session import dispose_engine, get_async_sessionlocal
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageDataState,
)
from mkobi.models.enums import (
    AggregateMergePolicy,
    ErrorCode,
    FileExtensionEnum,
    IngestionMemberStatus as MemberState,
    OverlapLevel,
    PackageAppendPolicy,
    PackageDataStatus,
)
from mkobi.models.ingestion_batch import (
    AcceptedExecutionPolicy,
    BatchAdmission,
    BatchFailure,
    BatchMemberDeclaration,
    BatchPublicationResult,
    ExecutionClaim,
    FrozenBatchContext,
    PreparedBatch,
    PreparedMember,
    effective_chunk_rows,
    overlap_report_digest,
)
from mkobi.services.ingestion_batch_service import (
    IngestionBatchService,
    admitted_execution_policy,
    install_timeouts,
    observation,
    preparing_batch_count,
    require_transition,
)
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    owned_name,
    package_data_state,
)
from mkobi.utils import staging_capacity
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException, ManagedExpandedLimitError

logger = logging.getLogger(__name__)

#: Rows one publication write may carry, across the prepared parts of one graph.
#:
#: The prepared loop yields one chunk per Parquet part (``chunk_rows`` rows), so
#: writing per chunk issued one storage write and three lease renewals for every
#: part -- ``ceil(R / chunk_rows)`` writes for ``R`` aggregate rows. Buffering the
#: chunks of a graph and flushing at this ceiling reduces that to
#: ``ceil(R / PUBLICATION_ROWS_PER_WRITE)`` calls. The ceiling is deliberately
#: below :attr:`StorageManager.ROWS_PER_STATEMENT`, so every coalesced write is
#: still one bounded statement: one ``INSERT ... SELECT`` over the typed JSON
#: recordset document the storage writer binds.
PUBLICATION_ROWS_PER_WRITE = 8000

if PUBLICATION_ROWS_PER_WRITE >= StorageManager.ROWS_PER_STATEMENT:  # pragma: no cover
    raise AssertionError(
        "The publication ceiling must stay below the storage statement bound"
    )


def process_ingestion_batch(batch_id: str, generation: int) -> None:
    """The trusted RQ callable; one loop also owns engine disposal."""

    async def run() -> None:
        try:
            await run_ingestion_batch(UUID(batch_id), generation)
        finally:
            await dispose_engine()

    asyncio.run(run())


async def drain_thread[T](task: asyncio.Task[T], stop: threading.Event) -> T:
    """Preserve cancellation while draining the actual writer and its native mutex."""
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        stop.set()
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                continue
            except BaseException:
                break
        try:
            task.result()
        except BaseException:
            pass
        raise


async def execution_heartbeat(
    claim: ExecutionClaim,
    maker: async_sessionmaker[AsyncSession],
    config: Settings,
    stopped: asyncio.Event,
    cancelled: threading.Event,
) -> None:
    repo = IngestionBatchRepository()
    try:
        while not stopped.is_set():
            try:
                await asyncio.wait_for(
                    stopped.wait(), config.managed_batch.heartbeat_seconds
                )
                return
            except TimeoutError:
                pass
            async with asyncio.timeout(
                config.managed_batch.db_statement_timeout_seconds + 1
            ):
                async with maker() as db:
                    await install_timeouts(db, config)
                    require_transition(
                        await repo.renew_execution(
                            claim, config.managed_batch.execution_lease_seconds, db
                        )
                    )
                    batch = await repo.get(claim.batch_id, db)
                    assert batch is not None
                    context = FrozenBatchContext.model_validate(batch.context)
                    service = IngestionBatchService(
                        ManagedDashboardGuard(context.uploader_id), repo, config
                    )
                    await service.managed_target(
                        context.dashboard_id, db, frozen=context
                    )
                    await db.commit()
    except BaseException:
        cancelled.set()
        raise


async def stop_heartbeat(
    task: asyncio.Task[None], stopped: asyncio.Event, config: Settings
) -> None:
    """Join before taking the publication row lock; database waits are bounded."""
    stopped.set()
    try:
        await asyncio.wait_for(
            asyncio.shield(task), config.managed_batch.db_statement_timeout_seconds + 2
        )
    except TimeoutError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise AppException(
            ErrorCode.PROCESSING_FAILED,
            detail="Execution heartbeat did not stop safely",
        ) from None


async def renew_publication(
    claim: ExecutionClaim, db: AsyncSession, config: Settings
) -> None:
    """Same-session renewal never revives an expired execution lease."""
    require_transition(
        await IngestionBatchRepository().renew_execution(
            claim, config.managed_batch.execution_lease_seconds, db
        )
    )


async def rebuild_options(
    admission: BatchAdmission, claim: ExecutionClaim, db: AsyncSession, config: Settings
) -> None:
    """Retain all canonical option values, with explicit cardinality refusal."""
    binding, dashboard_id = admission.context.binding, admission.context.dashboard_id
    repo = DashboardFilterValuesRepository()
    limit = config.data.max_filter_dim_values
    for control in binding.snapshot.filters:
        if control.field is None or control.id not in binding.runtime_ids.filters:
            continue
        field = "date" if control.field == "year" else control.field
        chart = next(
            (c for c in binding.snapshot.charts if field in c.dimensions), None
        )
        if chart is None:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Imported option has no retained base",
            )
        value = AggregatedData.dims[field].astext
        if control.field == "year":
            value = func.substr(AggregatedData.dims["date"].astext, 1, 4)
        await renew_publication(claim, db, config)
        values = list(
            await db.scalars(
                select(value)
                .where(
                    AggregatedData.dashboard_id == dashboard_id,
                    AggregatedData.graph_id
                    == binding.runtime_ids.graphs[chart.stored_graph_key],
                    value.is_not(None),
                )
                .distinct()
                .order_by(value)
                .limit(limit + 1)
            )
        )
        if len(values) > limit:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Imported filter option cardinality exceeds limit",
            )
        await renew_publication(claim, db, config)
        await repo.save_filter_values(
            dashboard_id,
            owned_name(dashboard_id, control.id),
            [str(v) for v in values],
            db,
        )
        await renew_publication(claim, db, config)


def next_chunk[T](iterator: Iterator[T]) -> tuple[bool, T | None]:
    try:
        return True, next(iterator)
    except StopIteration:
        return False, None


@dataclass(frozen=True)
class AppendOverlap:
    """Classified date overlap: a warning input, never a refusal."""

    overlapping_dates: tuple[date, ...]
    report: dict[str, Any]


def resolve_append_policy(binding: DashboardPackageBinding) -> PackageAppendPolicy:
    """Resolve the frozen release's APPEND policy and fail closed when absent.

    The policy travels with the frozen binding snapshot, never with a package
    key branch or a request value. A pre-policy snapshot or an unsupported
    policy settles as an owned processing failure instead of silently falling
    back to a key probe.
    """
    policy = binding.snapshot.manifest.append_policy
    if policy is None:
        raise AppException(
            ErrorCode.PROCESSING_FAILED,
            detail="Managed batch APPEND policy is not declared",
        )
    if policy is not PackageAppendPolicy.DATE_ONLY:
        raise AppException(
            ErrorCode.PROCESSING_FAILED,
            detail=f"APPEND policy {policy.value!r} is not supported for this batch",
        )
    return policy


def overlap_confirmation_required(policy: PackageAppendPolicy, level: str) -> bool:
    """Gate a proven overlap level for the policy declared by the template.

    ``date_only`` warns solely on a represented shared date. A future full-key
    policy would gate on a key match; until then a non-date policy is refused
    before any report is persisted.
    """
    if policy is PackageAppendPolicy.DATE_ONLY:
        return level == OverlapLevel.DATE_OVERLAP.value
    raise AppException(
        ErrorCode.PROCESSING_FAILED,
        detail=f"APPEND policy {policy.value!r} is not supported for this batch",
    )


async def detect_append_overlap(
    target: Dashboard,
    binding: DashboardPackageBinding,
    prepared: PreparedBatch,
    db: AsyncSession,
    *,
    on_chunk: Callable[[], Awaitable[None]] | None = None,
) -> AppendOverlap:
    """Classify date-only APPEND overlap in two bounded stages.

    The frozen package's declared ``date_only`` policy is resolved first; a
    missing or unsupported policy fails closed and never falls back to the
    legacy segment probe. Empty incoming dates perform no SQL. Otherwise stage
    one reads the stored base graph's inclusive date bounds in one scalar
    aggregate; an empty store or disjoint incoming bounds exits with
    ``level="none"`` and no exact-date query. When the bounds intersect, stage
    two reads the distinct stored dates inside the bounds intersection and
    intersects them with the incoming dates in Python. A non-empty exact
    intersection yields ``level="date_overlap"`` and raw
    ``confirmation_required=True``; ``publish_prepared`` narrows the gate for
    the declared policy.

    The base graph is the canonical period-source chart resolved by the shared
    package contract: the first declared chart whose dimension set equals the
    package's ``base_grain`` set with the canonical date field present. Every
    packaged chart retains that common daily base grain, so it is the date
    source. Strict-superset charts are never the period source. No aggregate-key
    probe runs and no prepared-chunk stream is opened. ``on_chunk`` is awaited
    once between the two bounded statements when the bounds intersect, so the
    publication's execution-lease renewal covers both stages; it changes no
    classification.

    Date-mode report totals are zero with an empty ``per_graph`` because no
    aggregate-key rows were probed, and ``excluded_chart_ids`` names every chart
    as outside that probe. The digest is unchanged: level, dates, excluded
    charts, confirmation requirement and the zero aggregate totals are its
    decision inputs.
    """
    definition = binding.snapshot
    resolve_append_policy(binding)
    graph_ids = binding.runtime_ids.graphs
    repository = AggregatedDataRepository()
    incoming_dates = tuple(sorted(prepared.incoming_dates))
    overlapping: set[date] = set()
    if incoming_dates:
        base = resolve_period_source_chart(definition)
        if base is None:
            raise AppException(
                ErrorCode.PROCESSING_FAILED,
                detail=(
                    "Managed batch has no canonical date period source for base "
                    f"grain {list(definition.processing.base_grain)!r}"
                ),
            )
        base_graph_id = graph_ids[base.stored_graph_key]
        stored_min, stored_max = await repository.stored_period_bounds(
            target.id, base_graph_id, db
        )
        if stored_min is not None and stored_max is not None:
            incoming_min, incoming_max = incoming_dates[0], incoming_dates[-1]
            if stored_min <= incoming_max and incoming_min <= stored_max:
                if on_chunk is not None:
                    await on_chunk()
                overlapping = await repository.represented_dates_in_range(
                    target.id,
                    base_graph_id,
                    db,
                    max(stored_min, incoming_min),
                    min(stored_max, incoming_max),
                    incoming_dates,
                )
    level = "date_overlap" if overlapping else "none"
    totals = {"incoming": 0, "matching": 0, "new": 0, "identical": 0}
    report: dict[str, Any] = {
        "level": level,
        "confirmation_required": bool(overlapping),
        "incoming_dates": sorted(item.isoformat() for item in incoming_dates),
        "overlapping_dates": sorted(item.isoformat() for item in overlapping),
        "aggregate_rows": {**totals, "per_graph": []},
        "excluded_chart_ids": sorted(chart.id for chart in definition.charts),
    }
    return AppendOverlap(overlapping_dates=tuple(sorted(overlapping)), report=report)


async def graphs_empty_at_start(
    db: AsyncSession,
    dashboard_id: UUID,
    graph_ids: AbstractSet[UUID],
) -> frozenset[UUID]:
    """Return the batch graph ids that held zero stored rows at publication start.

    Evaluated exactly once per publication, inside the transaction that already
    holds the per-dashboard rebuild advisory lock (``managed_target(lock=True)``
    in ``publish_prepared`` -> :func:`dashboard_rebuild_lock_key`). The gate is a
    statement about the transactional present -- "zero rows when this publication
    began" -- so no concurrent writer can insert a row for this dashboard between
    this check and the flushes: the legacy rebuilder takes the same advisory key
    for its whole transaction.

    A graph with any stored row is *not* returned, so its additive probe still
    runs and its contributions still merge; the skip is gated on the publication's
    emptiness proof, never on a graph that merely looks empty later. One statement
    covers the whole batch graph set, so the cost is one query per publication
    rather than one per 8,000-row flush.

    A writer that touched ``aggregated_data`` without taking that lock would
    invalidate the argument and make the skip unsafe; the managed publisher and
    the legacy rebuilder are the only writers, and both take the key.

    Args:
        db: The publication's transaction-scoped session.
        dashboard_id: The dashboard being published.
        graph_ids: The batch's whole graph set.

    Returns:
        The subset of ``graph_ids`` with no stored row for this dashboard.
    """
    if not graph_ids:
        return frozenset()
    populated = set(
        (
            await db.scalars(
                select(AggregatedData.graph_id)
                .where(
                    AggregatedData.dashboard_id == dashboard_id,
                    AggregatedData.graph_id.in_(graph_ids),
                )
                .distinct()
            )
        ).all()
    )
    return frozenset(graph_id for graph_id in graph_ids if graph_id not in populated)


async def publish_prepared(
    admission: BatchAdmission,
    claim: ExecutionClaim,
    prepared: PreparedBatch,
    staging: BatchStaging,
    maker: async_sessionmaker[AsyncSession],
    config: Settings,
    heartbeat: asyncio.Task[None],
    heartbeat_stop: asyncio.Event,
) -> None:
    """Aggregate, option, revision and completion changes commit exactly once."""
    repo = IngestionBatchRepository()
    service = IngestionBatchService(
        ManagedDashboardGuard(admission.context.uploader_id), repo, config
    )
    async with maker() as db:
        try:
            target = await service.managed_target(
                admission.context.dashboard_id, db, lock=True, frozen=admission.context
            )
            await stop_heartbeat(heartbeat, heartbeat_stop, config)
            await renew_publication(claim, db, config)
            batch = await repo.get(claim.batch_id, db)
            assert batch is not None
            state, binding = (
                package_data_state(target.config),
                admission.context.binding,
            )
            # The three publication substeps are measured in process because they
            # must not commit separately; the stage event below reports them once,
            # after the single atomic commit.
            overlap_started = time.perf_counter()
            # The date overlap pass is two bounded stages with no loop of its own
            # in this function. Renew the same-session lease between the stages so
            # the pass cannot run past the lease between the renewals that
            # bracket it.
            overlap_renewals = 0
            overlap_renewed_at = time.monotonic()

            async def renew_overlap_stage() -> None:
                nonlocal overlap_renewals, overlap_renewed_at
                await renew_publication(claim, db, config)
                renewed_at = time.monotonic()
                overlap_renewals += 1
                logger.debug(
                    "append_overlap_lease_renewal ordinal=%d gap_ms=%.3f",
                    overlap_renewals,
                    (renewed_at - overlap_renewed_at) * 1000.0,
                )
                overlap_renewed_at = renewed_at

            overlap = await detect_append_overlap(
                target,
                binding,
                prepared,
                db,
                on_chunk=renew_overlap_stage,
            )
            overlap_ms = round((time.perf_counter() - overlap_started) * 1000.0, 3)
            await renew_publication(claim, db, config)
            # Narrow the gate by the frozen package's declared policy: a
            # date_only batch stops for confirmation on a represented shared
            # date, while a future key-checking policy would stop on key overlap.
            # No level refuses the batch; a confirmed Append anyway runs the
            # additive merge of task 327.
            policy = resolve_append_policy(binding)
            confirmation_required = overlap_confirmation_required(
                policy, overlap.report["level"]
            )
            report = {**overlap.report, "confirmation_required": confirmation_required}
            current_revision = state.published_revision or 0
            # Revalidate the confirmation against the state under the lock. The
            # confirmation binds to the prepared batch and the published
            # revision, and its digest is derived from the decision-relevant
            # report content only, so a drifting `identical` count can never
            # invalidate it. A moved revision re-checks the recomputed
            # intersections: a warning is re-requested only when a shared
            # represented date still overlaps, otherwise the batch publishes
            # silently. `identical` never decides a level and a digit drift is
            # not a staleness input.
            revision_moved = (
                batch.confirmed_revision is None
                or batch.confirmed_revision != current_revision
            )
            digest_moved = (
                batch.confirmed_report_digest is not None
                and batch.confirmed_report_digest != overlap_report_digest(report)
            )
            if confirmation_required and (revision_moved or digest_moved):
                require_transition(
                    await repo.await_confirmation(
                        claim,
                        overlap.overlapping_dates,
                        current_revision,
                        db,
                        overlap_report=report,
                    )
                )
                await db.commit()
                return
            require_transition(await repo.store_overlap_report(claim, report, db))
            require_transition(await repo.enter_publication(claim, db))
            revision = state.published_revision
            store_ms: float | None = None
            options_ms: float | None = None
            if prepared.counts.eligible_rows:
                store_started = time.perf_counter()
                # Proven once per publication, inside the advisory-locked
                # transaction, for the batch's whole graph set -- not once per
                # flush. Charged to ``store_ms`` so the before/after accounts for
                # this one gate query beside the probes it removes.
                graphs_empty = await graphs_empty_at_start(
                    db, target.id, {graph.graph_id for graph in prepared.graphs}
                )
                await store_prepared(
                    prepared,
                    staging,
                    target.id,
                    claim,
                    db,
                    config,
                    effective_chunk_rows(
                        admission.policy, config.managed_batch.chunk_rows
                    ),
                    graphs_empty_at_start=graphs_empty,
                )
                store_ms = round((time.perf_counter() - store_started) * 1000.0, 3)
                options_started = time.perf_counter()
                await rebuild_options(admission, claim, db, config)
                options_ms = round((time.perf_counter() - options_started) * 1000.0, 3)
                revision = (revision or 0) + 1
                target.config = {
                    **target.config,
                    "package_data_state": DashboardPackageDataState(
                        status=PackageDataStatus.COMPATIBLE,
                        published_revision=revision,
                        reset_epoch=state.reset_epoch,
                        published_contract_fingerprint=binding.data_contract_fingerprint,
                    ).model_dump(mode="json"),
                }
            await renew_publication(claim, db, config)
            deadline = await db.scalar(
                select(IngestionBatch.lease_deadline).where(
                    IngestionBatch.id == claim.batch_id
                )
            )
            require_transition(
                await repo.complete_publication(
                    claim,
                    BatchPublicationResult(
                        counts=prepared.counts,
                        published_revision=revision,
                        incoming_dates=prepared.incoming_dates,
                    ),
                    db,
                )
            )
            now = await db.scalar(select(func.clock_timestamp()))
            require_transition(deadline is not None and now < deadline)
            await db.commit()
            # Emitted after the one atomic commit, so the event states a
            # publication that exists rather than one that was rolled back. A
            # `None` substep duration means "not run" (no eligible rows), never
            # zero work.
            logger.info(
                "managed_batch_stage",
                extra={
                    "stage": "publication_committed",
                    "batch_id": str(claim.batch_id),
                    "generation": claim.generation,
                    "attempt": batch.attempts,
                    "execution_token": str(claim.token),
                    "revision": revision,
                    "source_rows": prepared.counts.source_rows,
                    "eligible_rows": prepared.counts.eligible_rows,
                    "aggregate_rows": prepared.counts.aggregate_rows,
                    "overlap_ms": overlap_ms,
                    "store_ms": store_ms,
                    "options_ms": options_ms,
                },
            )
        except BaseException:
            await db.rollback()
            raise


def rebuild_admission(
    batch: IngestionBatch,
    context: FrozenBatchContext,
    members: list[IngestionBatchMember],
    policy: AcceptedExecutionPolicy,
) -> BatchAdmission:
    """Rebuild the accepted inventory from stored rows without a count ceiling.

    Rows arrive ordered by ``ordinal``. The persisted ``expected_members`` and
    the stored ordinals are validated before the closed admission model is
    constructed: a truncated row set, a duplicated ordinal or a gap is genuine
    inventory corruption, so it is raised as an owned processing failure that
    settles through the worker's ``FAILED`` path. The type-level count ceiling is
    gone, so an inventory accepted under a higher deployment count still prepares
    after that count is lowered. ``policy`` is the batch's admitted workload
    snapshot, already resolved through the legacy NULL path, and it is carried on
    the rebuild so preparation reads exactly the bounds the admission froze.

    Raises:
        AppException: ``PROCESSING_FAILED`` when the stored rows cannot describe
            the accepted inventory. A ``pydantic.ValidationError`` from the model
            is deliberately converted, so nothing untyped escapes the job.
    """
    corrupt = AppException(
        ErrorCode.PROCESSING_FAILED,
        detail="Stored managed batch inventory is corrupt",
    )
    if len(members) != batch.expected_members or [
        member.ordinal for member in members
    ] != list(range(len(members))):
        raise corrupt
    try:
        return BatchAdmission(
            id=batch.id,
            context=context,
            members=tuple(
                BatchMemberDeclaration(
                    id=member.id,
                    ordinal=member.ordinal,
                    filename=member.filename,
                    extension=(
                        FileExtensionEnum.CSV_GZ
                        if member.original_reference.endswith(".csv.gz")
                        else FileExtensionEnum.CSV
                    ),
                )
                for member in members
            ),
            policy=policy,
        )
    except ValidationError as exc:
        raise corrupt from exc


def _preflight_intermediate_capacity(
    config: Settings, required_bytes: int, reservation_bytes: int = 0
) -> None:
    """Refuse preparation the staging volume cannot hold above the reserve.

    Runs from the preparation thread while the caller already holds the per-batch
    namespace mutex, so the volume lock is the inner lock (strict batch ->
    volume order). The aggregate budget is evaluated in the same critical
    section against the shared counter and the ``R * C_attempt`` reservation the
    async caller already computed. A refusal maps to the same retryable capacity
    problem every staging writer raises; ``run_ingestion_batch`` then settles it
    as a ``BatchFailure`` with that code and never touches the previously
    published generation.
    """
    staging_root = config.upload.temp_dir
    reserve_bytes = config.upload.data_volume_reserve_bytes
    budget_bytes = int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)
    if budget_bytes > 0:
        staging_capacity.ensure_usable_counter(staging_root, config)
    try:
        with staging_capacity.volume_lock(staging_root):
            staging_capacity.require_capacity(
                staging_root,
                required_bytes,
                reserve_bytes,
                budget_bytes=budget_bytes,
                reservation_bytes=reservation_bytes if budget_bytes > 0 else 0,
                log_bytes=(
                    staging_capacity.reserved_log_bytes(config, staging_root)
                    if budget_bytes > 0
                    else 0
                ),
                reclaim=(
                    (
                        lambda target: staging_capacity.reclaim_eligible_bytes(
                            staging_root, config, target_bytes=target
                        )
                    )
                    if budget_bytes > 0
                    else None
                ),
            )
    except staging_capacity.VolumeLockTimeout as busy:
        logger.warning("Staging volume busy; refusing managed preparation")
        raise staging_capacity.storage_unavailable_error(
            "the staging volume is busy with other writers"
        ) from busy


async def _charge_attempt(config: Settings, amount: int) -> None:
    """Charge one preparation attempt's cap before the row leaves ``PREPARING``.

    A generation directory is not removed when an attempt is superseded, so the
    bytes of every attempt accumulate until terminal cleanup. Charging the
    configured cap once per attempt (on the success and the failure path) is
    conservative: it can never under-count, and a fault is recorded as a probe
    failure that the next complete walk corrects. The charge must land before
    settlement removes the row from ``PREPARING``.
    """
    if int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0) <= 0:
        return
    staging_root = config.upload.temp_dir
    try:
        async with staging_capacity.async_volume_lock(staging_root):
            await asyncio.to_thread(
                staging_capacity.charge_staged, staging_root, amount
            )
    except (staging_capacity.VolumeLockTimeout, OSError):
        staging_capacity.record_budget_probe_failure()
        logger.error(
            "Could not charge the preparation attempt against the aggregate "
            "budget; the next complete walk will correct the counter",
            exc_info=True,
        )


async def mark_finalizing_best_effort(
    claim: ExecutionClaim,
    maker: async_sessionmaker[AsyncSession],
) -> None:
    """Record the finalizing stage marker; observability never fails the batch.

    One fenced ``UPDATE`` in its own committed transaction, immediately before
    the publication transaction, so a status reader can see ``finalizing`` while
    the atomic publication runs. Any failure is a missing span (logged here), not
    a batch failure and never a change to the publication outcome.

    The helper is deliberately one statement: it does not call
    ``install_timeouts`` (whose two ``set_config`` calls would widen the measured
    overhead) because the marker is a single primary-key-fenced ``UPDATE`` under
    no contended row lock -- the last preparation write already committed, so the
    only wait it can face is behind another transaction that must itself have
    committed. That keeps the stage contract to exactly one new statement, as
    plan 94 D3 requires.
    """
    try:
        async with maker() as db:
            await IngestionBatchRepository().mark_finalizing(claim, db)
            await db.commit()
    except Exception:
        logger.warning(
            "Managed finalizing marker failed: batch_id=%s",
            claim.batch_id,
            exc_info=True,
        )


@dataclass(frozen=True)
class FailureClassification:
    """How a stopped managed batch execution must be settled."""

    deadline_expired: bool
    external_cancel: bool


def classify_failure(
    exc: BaseException,
    *,
    scope_expired: bool,
    deadline: float | None,
    now: float | None = None,
) -> FailureClassification:
    """Classify a stopped managed execution as the owned deadline or not.

    A ``CancelledError`` reaching the worker's handler is an external
    cancellation, even when the owned ``asyncio.timeout`` scope reports
    ``expired()``. ``Timeout.expired()`` is true in both ``EXPIRING`` and
    ``EXPIRED``, and an overlapping outer cancellation makes the scope decline
    conversion to ``TimeoutError`` (it converts only when its own cancellation
    is the sole outstanding one), so an expired flag cannot prove ownership.
    The owned deadline still classifies the ``TimeoutError`` its scope raises
    or a passed monotonic deadline for a non-cancellation failure. An external
    cancellation is never the deadline.
    """
    external_cancel = isinstance(exc, asyncio.CancelledError)
    current = time.monotonic() if now is None else now
    deadline_expired = not external_cancel and (
        (scope_expired and isinstance(exc, TimeoutError))
        or (deadline is not None and current >= deadline)
    )
    return FailureClassification(
        deadline_expired=deadline_expired,
        external_cancel=external_cancel,
    )


async def run_ingestion_batch(
    batch_id: UUID,
    generation: int,
    *,
    maker: async_sessionmaker[AsyncSession] | None = None,
    config: Settings | None = None,
) -> None:
    """Claim first, prepare off-loop without a SQL transaction, then publish atomically."""
    config = config or get_config()
    maker = maker or await get_async_sessionlocal()
    repo = IngestionBatchRepository()
    async with maker() as db:
        await install_timeouts(db, config)
        claim = await repo.claim_execution(
            batch_id, generation, config.managed_batch, db
        )
        await db.commit()
        if claim is None:
            return
        # In-process preparation clock: the stage event reports the attempt's own
        # preparation duration from here, never from a second database read.
        preparation_started = time.perf_counter()
        batch = await repo.get(batch_id, db)
        assert batch is not None
        context = FrozenBatchContext.model_validate(batch.context)
        members = await repo.members(batch_id, db)
        # This attempt's own count, read once with the claim's transaction; the
        # stage events carry it so a retry is distinguishable from a first run.
        attempt = batch.attempts
        # The database's own ``now`` is captured with the claim's transaction,
        # so the persisted lifetime can be converted to a monotonic budget
        # without ever comparing it to a Python wall clock.
        now_db = await db.scalar(select(func.clock_timestamp()))
        await db.commit()
        # ``R`` is read after this claim's commit, so the batch is already
        # counted. It is passed into the preparation preflight as the durable
        # reservation; a later claim counts itself when it evaluates its own
        # preflight, so two deciders cannot both believe there is room.
        preparing_rows = await preparing_batch_count(db)
    loop = asyncio.get_running_loop()
    cancelled, heartbeat_stop = threading.Event(), asyncio.Event()
    heartbeat = asyncio.create_task(
        execution_heartbeat(claim, maker, config, heartbeat_stop, cancelled)
    )
    staging = BatchStaging(config.upload.temp_dir, batch_id)
    deadline: float | None = None
    writer: asyncio.Task[PreparedBatch] | None = None
    scope: asyncio.Timeout | None = None
    # Set immediately before ``prepare_batch`` runs; a preflight refusal that
    # never reaches preparation is not an attempt and is not charged (F-07).
    attempt_started = [False]
    try:
        # The batch's admitted workload policy is loaded with the inventory. A
        # NULL column follows the one legacy resolution path and an unreadable
        # snapshot is refused, both inside this try so the outcome settles through
        # the owned failure path below instead of escaping the job.
        policy = admitted_execution_policy(batch, config)
        # The durable reservation for every batch that may still be preparing,
        # including this one. It is computed once here (the count already ran in
        # the claim transaction) and passed into the preparation preflight, which
        # evaluates the invariant inside the sync volume lock.
        reservation_bytes = staging_capacity.preparing_reservation(
            preparing_rows, config
        )
        # One effective deadline: the admitted execution budget placed on the
        # monotonic clock and clamped to the remaining persisted lifetime by the
        # shared helper. It bounds both the settlement discrimination and the
        # preparation scope below, so no second clock basis decides either.
        now_monotonic = time.monotonic()
        deadline = effective_deadline(
            batch.expires_at,
            now_db,
            now_monotonic,
            policy.execution_duration_seconds,
        )
        # Rebuilding the inventory can refuse a corrupt stored row set. It runs
        # inside this try so that refusal settles through the owned failure path
        # below instead of escaping the job as a raw pydantic.ValidationError.
        admission = rebuild_admission(batch, context, members, policy)

        # Preparation totals for the one completion event, accumulated from the
        # prepared members the callback already carries. Nothing here is read
        # back from the database.
        prepared_totals = {
            "source_rows": 0,
            "eligible_rows": 0,
            "aggregate_rows": 0,
            "expanded_bytes": 0,
            "intermediate_bytes": 0,
        }

        async def progress(member: PreparedMember | None) -> None:
            async with maker() as db:
                await install_timeouts(db, config)
                service = IngestionBatchService(
                    ManagedDashboardGuard(context.uploader_id), repo, config
                )
                await service.managed_target(context.dashboard_id, db, frozen=context)
                require_transition(
                    await repo.renew_execution(
                        claim, config.managed_batch.execution_lease_seconds, db
                    )
                )
                index = 0
                if member is not None:
                    # Preparation is strictly sequential in ordinal order, so the
                    # member being recorded here is the last one exactly when its
                    # position is the final admission slot. That is the instant
                    # preparation is complete; it rides the batch CAS this call
                    # already performs instead of adding a statement.
                    index = next(
                        i + 1
                        for i, m in enumerate(admission.members)
                        if m.id == member.member_id
                    )
                    require_transition(
                        await repo.record_prepared_member(
                            claim,
                            member.member_id,
                            member.preparation,
                            db,
                            final_member=index >= len(admission.members),
                        )
                    )
                    counts = member.preparation.counts
                    prepared_totals["source_rows"] += counts.source_rows
                    prepared_totals["eligible_rows"] += counts.eligible_rows
                    prepared_totals["aggregate_rows"] += counts.aggregate_rows
                    prepared_totals["expanded_bytes"] += (
                        member.preparation.expanded_bytes
                    )
                    prepared_totals["intermediate_bytes"] += (
                        member.preparation.intermediate_bytes
                    )
                if index < len(admission.members):
                    require_transition(
                        await repo.start_member(claim, admission.members[index].id, db)
                    )
                await db.commit()
                if member is not None and index >= len(admission.members):
                    # Emitted after this member's commit, so the event names a
                    # preparation that is durably recorded for this attempt.
                    duration_ms = round(
                        (time.perf_counter() - preparation_started) * 1000.0, 3
                    )
                    observe_stage_duration(
                        stage="preparation_completed", duration_ms=duration_ms
                    )
                    logger.info(
                        "managed_batch_stage",
                        extra={
                            "stage": "preparation_completed",
                            "batch_id": str(claim.batch_id),
                            "generation": claim.generation,
                            "attempt": attempt,
                            "execution_token": str(claim.token),
                            "prepared_members": index,
                            "duration_ms": duration_ms,
                            **prepared_totals,
                        },
                    )

        def bridge(operation: Coroutine[Any, Any, None]) -> None:
            future = asyncio.run_coroutine_threadsafe(operation, loop)
            try:
                future.result(
                    timeout=config.managed_batch.db_statement_timeout_seconds + 2
                )
            except FutureTimeout:
                future.cancel()
                cancelled.set()
                raise AppException(
                    ErrorCode.PROCESSING_FAILED,
                    detail="Managed preparation progress timed out",
                ) from None

        def check_cancelled() -> None:
            if cancelled.is_set() or (
                deadline is not None and time.monotonic() >= deadline
            ):
                raise AppException(
                    ErrorCode.PROCESSING_FAILED,
                    detail="Managed execution stopped or timed out",
                )

        def prepare_owned() -> PreparedBatch:
            while True:
                check_cancelled()
                with staging.namespace_lock() as acquired:
                    if acquired:
                        bridge(progress(None))
                        # The intermediate footprint is bounded per batch, but
                        # the volume is shared. Refuse before preparing when the
                        # derivable intermediate ceiling cannot fit above the
                        # reserve; the namespace mutex is already held, so the
                        # volume lock nests inside it (batch -> volume).
                        _preflight_intermediate_capacity(
                            config,
                            policy.max_intermediate_bytes,
                            reservation_bytes=reservation_bytes,
                        )
                        attempt_started[0] = True
                        try:
                            return prepare_batch(
                                admission,
                                claim,
                                staging,
                                config.managed_batch,
                                on_member_prepared=lambda member: bridge(
                                    progress(member)
                                ),
                                check_cancelled=check_cancelled,
                            )
                        except OSError as error:
                            # A backstop for exhaustion the preparation writer
                            # surfaced without mapping it itself: answer the same
                            # retryable capacity code instead of a generic fault.
                            if not staging_capacity.is_storage_exhausted(error):
                                raise
                            logger.warning(
                                "Staging volume exhausted during managed preparation",
                                exc_info=True,
                            )
                            raise staging_capacity.storage_unavailable_error(
                                "the staging volume is out of space"
                            ) from error
                cancelled.wait(0.05)

        # The one effective deadline above, deliberately not widened: the RQ
        # ceiling is its duration plus ``MANAGED_DELIVERY_GRACE_SECONDS``
        # (``core/task_queue``), so the broker fires strictly after this cancel.
        # That grace lets the block below roll publication back and commit a
        # terminal failure for the still-owned generation instead of being
        # SIGKILLed mid-commit. Preparation gets exactly the time left until that
        # same instant, so it cannot outlive the settlement discriminator.
        #
        # The scope object is kept so the failure handler can tell this worker's
        # own deadline apart from any other ``TimeoutError``: only a scope that
        # actually expired is a managed deadline.
        async with (scope := asyncio.timeout(max(0.0, deadline - time.monotonic()))):
            writer = asyncio.create_task(asyncio.to_thread(prepare_owned))
            try:
                prepared = await drain_thread(writer, cancelled)
            finally:
                # Charge this attempt's cap on both the success and the failure
                # path, before settlement can remove the row from ``PREPARING``.
                # Only when preparation actually started: a preflight refusal
                # wrote nothing and must not consume phantom headroom (F-07).
                if attempt_started[0]:
                    await _charge_attempt(config, policy.max_intermediate_bytes)
            # Observational marker in its own committed transaction, immediately
            # before the publication transaction (never inside it). It may fail
            # silently; the atomic publication is unchanged by it.
            await mark_finalizing_best_effort(claim, maker)
            # The stage event states that finalization began whether or not the
            # marker persisted, so a failed marker still leaves ordered evidence.
            logger.info(
                "managed_batch_stage",
                extra={
                    "stage": "finalizing_started",
                    "batch_id": str(claim.batch_id),
                    "generation": claim.generation,
                    "attempt": attempt,
                    "execution_token": str(claim.token),
                    "prepared_members": len(admission.members),
                },
            )
            await publish_prepared(
                admission,
                claim,
                prepared,
                staging,
                maker,
                config,
                heartbeat,
                heartbeat_stop,
            )
    except BaseException as exc:
        cancelled.set()
        if writer is not None and not writer.done():
            await drain_thread(writer, cancelled)
        logger.warning(
            "Managed batch execution stopped: batch_id=%s", batch_id, exc_info=True
        )
        # The expired-claim settlement is only for this worker's own managed
        # deadline. The owned scope proves it for a ``TimeoutError`` it raised;
        # ``expired()`` is true while the scope is ``EXPIRING`` or ``EXPIRED``,
        # but an external cancellation overlapping an expired scope keeps
        # ``CancelledError`` (the scope declines conversion when another
        # cancellation is outstanding), so a ``CancelledError`` here is always
        # external. A passed monotonic deadline also covers the cooperative
        # ``check_cancelled`` raise inside preparation, which is an
        # ``AppException`` and not a timeout. Every other failure -- a real
        # processing error, a stalled progress write, a heartbeat fault, or an
        # external cancellation -- keeps the live-lease failure and the
        # reconciler redelivery fallback.
        classification = classify_failure(
            exc,
            scope_expired=scope is not None and scope.expired(),
            deadline=deadline,
        )
        deadline_expired = classification.deadline_expired
        external_cancel = classification.external_cancel
        async with maker() as db:
            await install_timeouts(db, config)
            batch = await repo.get(batch_id, db)
            if (
                batch is not None
                and batch.generation == generation
                and batch.execution_token == claim.token
            ):
                # Positive allow-list: only reviewed typed details are
                # publishable. Every other exception keeps the generic safe text,
                # even when its code is FILE_TOO_LARGE.
                failure = BatchFailure(
                    code=exc.code
                    if isinstance(exc, AppException)
                    else ErrorCode.PROCESSING_FAILED,
                    detail=(
                        exc.detail
                        if isinstance(exc, ManagedExpandedLimitError)
                        else "Managed batch could not be processed"
                    ),
                )
                for member in await repo.members(batch_id, db):
                    if member.status == MemberState.PREPARING:
                        await repo.record_member_failure(claim, member.id, failure, db)
                if deadline_expired and not external_cancel:
                    # The publication transaction renewed the lease in-session
                    # and its rollback discarded those renewals, so the committed
                    # lease may already be expired here. Settle this exact claim.
                    settled = await repo.settle_deadline_failure(
                        observation(batch), failure, db
                    )
                    await db.commit()
                    if not settled:
                        logger.warning(
                            "Managed batch settlement lost ownership: batch_id=%s "
                            "generation=%s",
                            batch_id,
                            generation,
                        )
                else:
                    # Not the deadline: the live-lease CAS, which refuses an
                    # expired claim and leaves it to the reconciler to redeliver
                    # under a new generation.
                    await repo.fail(observation(batch), failure, db)
                    await db.commit()
        if isinstance(exc, asyncio.CancelledError):
            raise
    finally:
        cancelled.set()
        if not heartbeat.done():
            try:
                await stop_heartbeat(heartbeat, heartbeat_stop, config)
            except Exception:
                logger.warning(
                    "Managed heartbeat shutdown failed: batch_id=%s",
                    batch_id,
                    exc_info=True,
                )
        else:
            await asyncio.gather(heartbeat, return_exceptions=True)


async def store_prepared(
    prepared: PreparedBatch,
    staging: BatchStaging,
    dashboard_id: UUID,
    claim: ExecutionClaim,
    db: AsyncSession,
    config: Settings,
    chunk_rows: int,
    *,
    graphs_empty_at_start: AbstractSet[UUID] = frozenset(),
) -> None:
    """Persist the prepared graph chunks in bounded, single-graph writes.

    ``chunk_rows`` is the live reader chunk size already capped by the batch's
    admitted aggregate row budget, so publication reads at most the admitted
    budget per chunk whatever the deployment currently configures.

    ``graphs_empty_at_start`` is the publication's per-graph emptiness proof,
    computed once by ``publish_prepared`` inside the advisory-locked transaction
    and threaded unchanged to every flush: a graph in it skips the additive
    stored-row probe, which is a provable no-op for a graph that held zero rows at
    the transaction start. It is never recomputed here, so it is one evaluation
    per publication, not one per flush. The default empty set probes every graph.

    Consecutive chunks of one graph fill one buffer up to
    :data:`PUBLICATION_ROWS_PER_WRITE`. A chunk is fed into the buffer's
    *remaining capacity* and the flush fires at exactly the ceiling, so no write
    can overshoot: appending a whole chunk first let a 7999-row buffer plus a
    2000-row chunk flush 9999. A chunk larger than the ceiling -- reachable
    because ``chunk_rows`` is operator-configurable -- is written as consecutive
    ceiling-sized writes plus its remainder.

    The buffer is flushed at a graph change (before the new graph's first record
    enters it) and at the end of input. The generator is graph-contiguous, so the
    buffer never holds two graphs and no write spans them. Everything else is
    unchanged: the caller owns the single publication transaction (nothing here
    commits), the lease is renewed before each chunk read and before each flush,
    and any failure rolls back and drains an overdue native reader before
    re-raising.
    """
    iterator = iter_prepared_graph_chunks(prepared, staging, chunk_rows)
    ceiling = PUBLICATION_ROWS_PER_WRITE
    reader = None
    buffered_graph: UUID | None = None
    buffered: list[dict[str, Any]] = []

    async def flush(
        buffered_graph: UUID | None, buffered: list[dict[str, Any]]
    ) -> None:
        """Write one graph's buffered records, then release the buffer."""
        if not buffered or buffered_graph is None:
            return
        await renew_publication(claim, db, config)
        await StorageManager(db).save_aggregates(
            dashboard_id,
            buffered,
            clear_old=False,
            merge=AggregateMergePolicy.ADDITIVE,
            graphs_empty_at_start=graphs_empty_at_start,
        )

    async def admit(graph_id: UUID, records: list[dict[str, Any]]) -> None:
        """Feed one chunk into the remaining capacity, flushing exactly at the ceiling."""
        nonlocal buffered
        offset = 0
        while offset < len(records):
            room = ceiling - len(buffered)
            take = min(room, len(records) - offset)
            buffered.extend(records[offset : offset + take])
            offset += take
            if len(buffered) == ceiling:
                await flush(graph_id, buffered)
                buffered = []

    try:
        while True:
            await renew_publication(claim, db, config)
            reader = asyncio.create_task(asyncio.to_thread(next_chunk, iterator))
            async with asyncio.timeout(
                config.managed_batch.db_statement_timeout_seconds
            ):
                exists, chunk = await asyncio.shield(reader)
            if not exists:
                break
            assert chunk is not None
            if chunk.graph_id != buffered_graph:
                await flush(buffered_graph, buffered)
                buffered_graph, buffered = chunk.graph_id, []
            await admit(
                chunk.graph_id,
                [
                    {
                        "graph_id": chunk.graph_id,
                        "dims": record.dims,
                        "metrics": record.metrics,
                    }
                    for record in chunk.records
                ],
            )
            await renew_publication(claim, db, config)
        await flush(buffered_graph, buffered)
        buffered = []
    except BaseException:
        await db.rollback()
        if reader is not None:
            while not reader.done():
                try:
                    await asyncio.shield(reader)
                except asyncio.CancelledError:
                    continue
            reader.exception()
        raise
    finally:
        iterator.close()
