"""Access-checked lifecycle; this service owns short commits and durable admission."""

import asyncio
import logging
import math
import threading
import time
from collections.abc import AsyncIterable, Awaitable, Callable
from datetime import date, datetime
from typing import BinaryIO, cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.config import Settings, get_config
from mkobi.core import redis_client
from mkobi.core.operational_metrics import observe_stage_duration
from mkobi.core.security import AsyncRateLimiter
from mkobi.core.task_queue import (
    admit_intake,
    effective_deadline,
    ensure_batch_delivery,
)
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter, dashboard_filters
from mkobi.db.models.graphs import Graph
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.repositories.aggregated_data_repo import AggregatedDataRepository
from mkobi.db.repositories.dashboard_filter_values_repo import (
    DashboardFilterValuesRepository,
)
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.interfaces.repository_interfaces import IIngestionBatchRepository
from mkobi.interfaces.service_interfaces import IIngestionBatchService
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageDataState,
)
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus as State,
    IngestionMemberStatus as MemberState,
    PackageDataStatus,
)
from mkobi.models.ingestion_batch import (
    MANAGED_BATCH_EXTENSIONS,
    MAX_BATCH_STAGE_SPANS,
    OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS,
    TERMINAL_BATCH_STATES,
    AcceptedExecutionPolicy,
    AcceptedExecutionPolicyError,
    BatchAdmission,
    BatchCapabilities,
    BatchClearResult,
    BatchCreateRequest,
    BatchFailure,
    BatchLoadRequest,
    BatchMemberDeclaration,
    BatchMemberStatus,
    BatchPublicationResult,
    BatchStage,
    BatchStageSpan,
    BatchStatus,
    FrozenBatchContext,
    RecoveryObservation,
    blank_diagnostics_of,
    build_overlap_report,
    effective_execution_policy_snapshot,
    execution_policy_of,
    managed_upload_attempt_allowance,
    member_counts_of,
)
from mkobi.services.dashboard_package_service import (
    _filter_projection,
    _graph_projection,
    _processing_projection,
)
from mkobi.services.file_processing import validate_file
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    owned_name,
    package_binding,
    package_data_state,
)
from mkobi.utils import staging_capacity
from mkobi.utils.batch_staging import BatchStaging
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)


def observation(batch: IngestionBatch) -> RecoveryObservation:
    """Capture every mutable execution fence before leaving a short transaction."""
    return RecoveryObservation(
        batch_id=batch.id,
        generation=batch.generation,
        status=batch.status,
        token=batch.execution_token,
        lease_deadline=batch.lease_deadline,
    )


def require_transition(won: bool) -> None:
    if not won:
        raise AppException(
            ErrorCode.INVALID_TRANSITION,
            detail="Batch state changed or its deadline elapsed",
        )


def admitted_execution_policy(
    batch: IngestionBatch, config: Settings
) -> AcceptedExecutionPolicy:
    """The effective workload policy of one batch, resolved for this deployment.

    A stored version 2 snapshot is already effective, so a later deployment change
    cannot alter an accepted batch. A stored version 1 snapshot and a legacy NULL
    column keep the explicit legacy minimum through the one shared resolver. An
    unreadable snapshot is server-side corruption: it is refused as an owned
    failure rather than coerced into live settings.
    """
    try:
        return execution_policy_of(
            batch.accepted_execution_policy,
            config.managed_batch,
            config.max_file_size,
        )
    except AcceptedExecutionPolicyError as exc:
        raise AppException(
            ErrorCode.PROCESSING_FAILED,
            detail="Stored managed batch workload policy is corrupt",
        ) from exc


def _delivery_timeout_seconds(deadline: float, now_monotonic: float) -> int:
    """Whole-second RQ timeout for an admitted managed execution.

    ``effective_deadline`` returns ``now_monotonic + budget``. Converting that
    instant back with a bare ``ceil`` sits on the wrong side of the float round
    trip: the subtraction is accurate only to within one unit in the last place,
    so when the admitted budget is a whole number and the sum rounds up ``ceil``
    adds a second (an admitted ``2400`` s was delivered as ``2401`` s). Rounding
    the residual to the persisted microsecond precision first recovers the
    intended budget, so an admitted whole second stays exact while a fractional
    remaining lifetime still rounds up. The result is therefore never shorter
    than the admitted duration or the remaining persisted lifetime, and never a
    whole second longer; the floor of one second is unchanged.
    """
    return max(1, math.ceil(round(deadline - now_monotonic, 6)))


async def install_timeouts(db: AsyncSession, config: Settings) -> None:
    """Bound every managed transaction, including waits before dashboard coordination."""
    for name, value in (
        ("statement_timeout", config.managed_batch.db_statement_timeout_seconds),
        ("lock_timeout", config.managed_batch.db_lock_timeout_seconds),
    ):
        await db.execute(
            text("SELECT set_config(:name, :value, true)"),
            {"name": name, "value": f"{value * 1000}ms"},
        )


# Size of one capacity-admitted member write block. The volume lock is held only
# for the capacity decision, this block's write and the flush that hands the
# bytes to the kernel -- never across a client read. The managed route reads in
# 8 KiB chunks, so one admitted block amortises the cross-process lock over many
# reads while keeping the worst-case overshoot far below a sane reserve.
_MEMBER_CAPACITY_BLOCK_SIZE = 1024 * 1024

# Last successful ``PREPARING`` row count. When the count query faults the
# reservation falls back to the greater of this value and zero: a stale-high
# ``R`` can only refuse early, never admit. It is never used as an admitting
# cache for the counter, which remains the shared file under the volume lock.
_LAST_PREPARING_ROWS = 0
_LAST_PREPARING_GUARD = threading.Lock()


def _configured_budget_bytes(config: Settings | None) -> int:
    """Return the aggregate budget for a caller that may not carry settings."""
    if config is None:
        return 0
    return int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)


async def preparing_batch_count(db: AsyncSession) -> int:
    """Return ``R``: the committed ``PREPARING`` rows, stale-high on fault.

    One index-only count served by ``ix_ingestion_recovery``. A database fault
    records a probe failure and returns the last successful count (at least
    zero), so the additive guard degrades to a conservative reservation instead
    of silently admitting with ``R = 0``.
    """
    global _LAST_PREPARING_ROWS
    try:
        rows = await IngestionBatchRepository().count_preparing(db)
    except Exception:
        staging_capacity.record_budget_probe_failure()
        with _LAST_PREPARING_GUARD:
            rows = max(_LAST_PREPARING_ROWS, 0)
        logger.error(
            "Could not count PREPARING batches; reserving the stale-high value "
            "of %d rows",
            rows,
            exc_info=True,
        )
        return rows
    with _LAST_PREPARING_GUARD:
        # A running maximum, never a plain assignment: the fault fallback must
        # be stale-high so it can only refuse early. Writing the latest count
        # would let a later successful drop (e.g. 3 -> 1) lower the reservation
        # and admit past in-flight preparation. The cost is availability: a
        # one-time spike reserves `spike * C_attempt` for every later fault until
        # the process restarts; a fault with no prior successful count returns 0
        # and fails open by at most `N_preparing * C_attempt` (bounded and
        # published in the runbook).
        _LAST_PREPARING_ROWS = max(_LAST_PREPARING_ROWS, rows)
    return rows


def _member_upload_required_bytes(declared_size: int | None, budget_bytes: int) -> int:
    """Return the byte count the managed member preflight must reserve.

    A declared size is the honest figure; it is clamped to ``budget_bytes`` so a
    member the byte limits would refuse anyway never reserves more than it could
    legally write. Without a declared size the derivable budget is the ceiling.
    """
    if declared_size is not None and declared_size >= 0:
        return min(declared_size, budget_bytes)
    return budget_bytes


async def _preflight_member_capacity(
    staging_root: str,
    required_bytes: int,
    reserve_bytes: int,
    *,
    config: Settings | None = None,
    count_rows: Callable[[], Awaitable[int]] | None = None,
) -> None:
    """Refuse a managed member the volume cannot hold before its partial exists.

    The caller already holds the per-batch namespace mutex, so the volume lock
    nests inside it (strict batch -> volume order). The aggregate budget is
    evaluated in the same critical section: ``R`` is awaited inside the lock and
    the decision reads the shared counter. A refusal therefore leaves nothing to
    clean up.
    """
    budget_bytes = _configured_budget_bytes(config)
    if budget_bytes > 0 and config is not None:
        await asyncio.to_thread(
            staging_capacity.ensure_usable_counter, staging_root, config
        )
    try:
        async with staging_capacity.async_volume_lock(staging_root):
            rows = await count_rows() if (budget_bytes > 0 and count_rows) else 0
            await staging_capacity.async_require_capacity(
                staging_root,
                required_bytes,
                reserve_bytes,
                budget_bytes=budget_bytes,
                reservation_bytes=(
                    staging_capacity.preparing_reservation(rows, config)
                    if budget_bytes > 0 and config is not None
                    else 0
                ),
                log_bytes=(
                    staging_capacity.reserved_log_bytes(config, staging_root)
                    if budget_bytes > 0 and config is not None
                    else 0
                ),
                # Early preflight is refuse-only: a reclamation pass belongs to
                # the locked, authoritative block writer.
                reclaim=None,
            )
    except staging_capacity.VolumeLockTimeout as busy:
        logger.warning("Staging volume busy; refusing the managed member upload")
        raise staging_capacity.storage_unavailable_error(
            "the staging volume is busy with other writers"
        ) from busy


async def _write_admitted_member_block(
    output: BinaryIO,
    staging_root: str,
    block: bytes,
    reserve_bytes: int,
    *,
    config: Settings | None = None,
    count_rows: Callable[[], Awaitable[int]] | None = None,
) -> None:
    """Admit, charge, write and flush one bounded member block under the lock.

    The per-batch namespace mutex is already held, so this acquisition is the
    inner batch -> volume step. The lock never spans a client read: only the
    capacity decision, the per-block charge, this block's write and the flush
    that pushes it to the kernel. The charge happens **before** the write, so a
    kill between them leaves only an over-count; the next complete walk corrects
    it. The flush is what lets the next admission observe these bytes.
    """
    budget_bytes = _configured_budget_bytes(config)
    if budget_bytes > 0 and config is not None:
        await asyncio.to_thread(
            staging_capacity.ensure_usable_counter, staging_root, config
        )
    try:
        async with staging_capacity.async_volume_lock(staging_root):
            rows = await count_rows() if (budget_bytes > 0 and count_rows) else 0
            await staging_capacity.async_require_capacity(
                staging_root,
                len(block),
                reserve_bytes,
                budget_bytes=budget_bytes,
                reservation_bytes=(
                    staging_capacity.preparing_reservation(rows, config)
                    if budget_bytes > 0 and config is not None
                    else 0
                ),
                log_bytes=(
                    staging_capacity.reserved_log_bytes(config, staging_root)
                    if budget_bytes > 0 and config is not None
                    else 0
                ),
                reclaim=(
                    (
                        lambda target: staging_capacity.reclaim_eligible_bytes(
                            staging_root, config, target_bytes=target
                        )
                    )
                    if budget_bytes > 0 and config is not None
                    else None
                ),
            )
            if budget_bytes > 0:
                staging_capacity.charge_staged(staging_root, len(block))
            output.write(block)
            output.flush()
    except staging_capacity.VolumeLockTimeout as busy:
        logger.warning("Staging volume busy; refusing the managed member block")
        raise staging_capacity.storage_unavailable_error(
            "the staging volume is busy with other writers"
        ) from busy
    except OSError as error:
        if not staging_capacity.is_storage_exhausted(error):
            raise
        logger.warning("Staging volume exhausted mid-write", exc_info=True)
        raise staging_capacity.storage_unavailable_error(
            "the staging volume is out of space"
        ) from error


def _lease_is_live(batch: IngestionBatch, now: datetime) -> bool:
    """A stage is publishable only while the lease that owns it is live."""
    return batch.lease_deadline is not None and batch.lease_deadline > now


def _current_stage(
    batch: IngestionBatch, now: datetime
) -> tuple[BatchStage | None, datetime | None]:
    """Resolve the observational stage and its start, or ``(None, None)``.

    ``status`` stays authoritative; the stage names what the server is doing and
    fills the one gap the state machine cannot commit -- members prepared while
    the atomic finalization runs, still reported as ``preparing``. A terminal
    batch, a dead lease or a row without the needed instant yields no stage and
    the projection falls back to ``status``.
    """
    if batch.status in TERMINAL_BATCH_STATES:
        return None, None
    if batch.status == State.ADMITTING:
        return BatchStage.ADMITTING, batch.created_at
    if batch.status == State.QUEUED:
        return (BatchStage.QUEUED, batch.queued_at) if batch.queued_at else (None, None)
    if batch.status == State.PREPARING:
        if not _lease_is_live(batch, now):
            return None, None
        if batch.finalizing_started_at is not None:
            return BatchStage.FINALIZING, batch.finalizing_started_at
        if batch.preparation_started_at is not None:
            return BatchStage.PREPARING, batch.preparation_started_at
        return None, None
    if batch.status == State.PUBLISHING:
        if not _lease_is_live(batch, now) or batch.finalizing_started_at is None:
            return None, None
        return BatchStage.FINALIZING, batch.finalizing_started_at
    if batch.status == State.AWAITING_CONFIRMATION:
        if batch.confirmation_started_at is None:
            return None, None
        return BatchStage.AWAITING_CONFIRMATION, batch.confirmation_started_at
    return None, None


def _stage_spans(batch: IngestionBatch) -> tuple[BatchStageSpan, ...]:
    """Build the current attempt's ordered span chain from the persisted instants.

    Every stage whose start instant is known becomes one span, ordered by its
    start; each span ends where the next one begins, and the last ends at
    ``finished_at`` for a terminal batch or stays open for the current stage. The
    chain is bounded by :data:`MAX_BATCH_STAGE_SPANS` and carries at most one open
    span, so the payload stays small on the hottest status path.
    """
    candidates: list[tuple[BatchStage, datetime]] = [
        (BatchStage.ADMITTING, batch.created_at)
    ]
    if batch.queued_at is not None:
        candidates.append((BatchStage.QUEUED, batch.queued_at))
    if batch.preparation_started_at is not None:
        candidates.append((BatchStage.PREPARING, batch.preparation_started_at))
    if batch.confirmation_started_at is not None:
        candidates.append((
            BatchStage.AWAITING_CONFIRMATION,
            batch.confirmation_started_at,
        ))
    if batch.finalizing_started_at is not None:
        candidates.append((BatchStage.FINALIZING, batch.finalizing_started_at))
    # Stable sort keeps the canonical stage order on equal instants.
    ordered = sorted(candidates, key=lambda item: item[1])
    spans: list[BatchStageSpan] = []
    for position, (stage, started_at) in enumerate(ordered):
        ended_at = (
            ordered[position + 1][1]
            if position + 1 < len(ordered)
            else batch.finished_at
        )
        spans.append(
            BatchStageSpan(stage=stage, started_at=started_at, ended_at=ended_at)
        )
    # Keep the newest spans: the open current stage is the one a reader needs,
    # and dropping it would leave a chain whose tail disagrees with ``stage``.
    return tuple(spans[-MAX_BATCH_STAGE_SPANS:])


class IngestionBatchService(IIngestionBatchService):
    """Routes must not commit again; no SQL transaction spans streaming or Redis."""

    def __init__(
        self,
        guard: ManagedDashboardGuard,
        repository: IIngestionBatchRepository | None = None,
        config: Settings | None = None,
    ) -> None:
        self.guard = guard
        self.repo = repository or IngestionBatchRepository()
        self.config = config or get_config()

    def effective_execution_policy(self) -> AcceptedExecutionPolicy:
        """The workload policy this deployment would freeze for a new admission.

        Create snapshots exactly this value and the capabilities read publishes
        the same bounds, so one derivation resolves both and a client never
        validates a draft against a second, drifting copy. The member bound is the
        *effective* bound: the managed budget under the legacy upload cap live now.
        """
        return effective_execution_policy_snapshot(
            self.config.managed_batch, self.config.max_file_size
        )

    async def managed_target(
        self,
        dashboard_id: UUID,
        db: AsyncSession,
        *,
        lock: bool = False,
        frozen: FrozenBatchContext | None = None,
    ) -> Dashboard:
        await install_timeouts(db, self.config)
        if lock:
            target = await self.guard.lock_dashboard(
                dashboard_id,
                db,
                authorize=False,
                timeout_ms=self.config.managed_batch.db_lock_timeout_seconds * 1000,
                load_relationships=False,
            )
        else:
            target = await db.scalar(
                select(Dashboard)
                .where(Dashboard.id == dashboard_id)
                .options(raiseload("*"))
                .execution_options(populate_existing=True)
            )
        await self.guard.authorize(
            db, dashboard_id, DashboardPermission.EDIT, required=True
        )
        if target is None:
            raise AppException(
                ErrorCode.DASHBOARD_NOT_FOUND, detail="Dashboard not found"
            )
        binding = package_binding(target.config)
        state = package_data_state(target.config)
        if binding is None:
            raise AppException(
                ErrorCode.VALIDATION_ERROR, detail="A managed dashboard is required"
            )
        if state.status == PackageDataStatus.REUPLOAD_REQUIRED or (
            state.published_contract_fingerprint is not None
            and state.published_contract_fingerprint
            != binding.data_contract_fingerprint
        ):
            raise AppException(
                ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE,
                detail="Clear incompatible dashboard data before uploading",
            )
        if frozen and (
            binding != frozen.binding or state.reset_epoch != frozen.reset_epoch
        ):
            raise AppException(
                ErrorCode.INVALID_TRANSITION,
                detail="Accepted dashboard definition or data epoch changed",
            )
        await self._verify_runtime(target, binding, db)
        return target

    async def _verify_runtime(
        self, target: Dashboard, binding: DashboardPackageBinding, db: AsyncSession
    ) -> None:
        """Inspect only definition rows; never traverse retained data relationships."""
        expected_graphs = _graph_projection(binding.snapshot)
        expected_filters = _filter_projection(binding.snapshot, target.id)
        require_transition(set(binding.runtime_ids.graphs) == set(expected_graphs))
        require_transition(set(binding.runtime_ids.filters) == set(expected_filters))
        require_transition(set(binding.runtime_ids.layouts) == {"layout"})
        graph_rows = {
            row.id: row
            for row in (
                await db.execute(
                    select(
                        Graph.id,
                        Graph.dashboard_id,
                        Graph.name,
                        Graph.type,
                        Graph.dimensions,
                        Graph.metrics,
                        Graph.config,
                    ).where(Graph.id.in_(binding.runtime_ids.graphs.values()))
                )
            ).all()
        }
        for key, fields in expected_graphs.items():
            row = graph_rows.get(binding.runtime_ids.graphs[key])
            require_transition(
                row is not None
                and row.dashboard_id == target.id
                and all(getattr(row, name) == value for name, value in fields.items())
            )
        filter_rows = {
            row.id: row
            for row in (
                await db.execute(
                    select(
                        Filter.id,
                        Filter.name,
                        Filter.type,
                        Filter.config,
                    ).where(Filter.id.in_(binding.runtime_ids.filters.values()))
                )
            ).all()
        }
        for key, fields in expected_filters.items():
            row = filter_rows.get(binding.runtime_ids.filters[key])
            require_transition(
                row is not None
                and all(getattr(row, name) == value for name, value in fields.items())
            )
        associations: dict[UUID, set[UUID]] = {}
        for filter_id, dashboard_id in (
            await db.execute(
                select(
                    dashboard_filters.c.filter_id,
                    dashboard_filters.c.dashboard_id,
                ).where(
                    dashboard_filters.c.filter_id.in_(
                        binding.runtime_ids.filters.values()
                    )
                )
            )
        ).all():
            associations.setdefault(filter_id, set()).add(dashboard_id)
        for key in expected_filters:
            identity = binding.runtime_ids.filters[key]
            require_transition(associations.get(identity, set()) == {target.id})
        layout_id = binding.runtime_ids.layouts["layout"]
        layout = (
            await db.execute(
                select(Layout.name, Layout.definition).where(Layout.id == layout_id)
            )
        ).one_or_none()
        require_transition(
            target.layout_id == layout_id
            and layout is not None
            and layout.name == owned_name(target.id, "layout")
            and layout.definition == binding.snapshot.layout.model_dump(mode="json")
        )
        processing = await db.scalar(
            select(ProcessingConfig.settings).where(
                ProcessingConfig.dashboard_id == target.id
            )
        )
        require_transition(processing == _processing_projection(binding.snapshot))

    async def _batch(
        self,
        dashboard_id: UUID,
        batch_id: UUID,
        db: AsyncSession,
        permission: DashboardPermission = DashboardPermission.EDIT,
    ) -> IngestionBatch:
        await install_timeouts(db, self.config)
        await self.guard.authorize(db, dashboard_id, permission, required=True)
        batch = await self.repo.get(batch_id, db)
        if batch is None or batch.dashboard_id != dashboard_id:
            raise AppException(ErrorCode.NOT_FOUND, detail="Ingestion batch not found")
        return batch

    async def status(
        self, dashboard_id: UUID, batch_id: UUID, db: AsyncSession
    ) -> BatchStatus:
        batch = await self._batch(dashboard_id, batch_id, db, DashboardPermission.VIEW)
        policy = admitted_execution_policy(batch, self.config)
        members = await self.repo.members(batch_id, db)
        # One database-clock read in this same transaction fixes the observation
        # instant for the persisted deadline. It is the only clock basis used:
        # neither ``server_time`` nor the deadline comes from ``datetime.now``.
        now = await db.scalar(select(func.clock_timestamp()))
        uploaded = sum(m.status != MemberState.DECLARED for m in members)
        prepared = sum(
            m.status in (MemberState.PREPARED, MemberState.COMPLETED) for m in members
        )
        # The stage projection is additive and observational: a terminal batch,
        # a dead lease or a legacy row publishes no stage and falls back to
        # ``status``. A closed span chain is kept for a terminal batch (its last
        # span ends at ``finished_at``); an unknown or stalled stage publishes an
        # empty chain rather than an open span with no measured end.
        stage, stage_started_at = _current_stage(batch, now)
        stages = (
            _stage_spans(batch)
            if stage is not None
            or (batch.status in TERMINAL_BATCH_STATES and batch.finished_at is not None)
            else ()
        )
        payload = BatchStatus(
            id=batch.id,
            dashboard_id=dashboard_id,
            generation=batch.generation,
            status=batch.status,
            uploaded_members=uploaded,
            prepared_members=prepared,
            progress=100
            if batch.status == State.COMPLETED
            else min(99, (uploaded + prepared) * 99 // (2 * len(members))),
            members=tuple(
                BatchMemberStatus(
                    id=m.id,
                    ordinal=m.ordinal,
                    filename=m.filename,
                    extension=FileExtensionEnum.CSV_GZ
                    if m.original_reference.endswith(".csv.gz")
                    else FileExtensionEnum.CSV,
                    status=m.status,
                    counts=member_counts_of(m.counts),
                    error=BatchFailure.model_validate(m.error) if m.error else None,
                    blank_numeric_cells=blank_diagnostics_of(m.counts),
                    preparing_started_at=m.preparing_started_at,
                    prepared_at=m.prepared_at,
                    compressed_bytes=m.compressed_bytes,
                )
                for m in members
            ),
            incoming_dates=tuple(date.fromisoformat(d) for d in batch.incoming_dates),
            warning_revision=batch.warning_revision,
            overlap=build_overlap_report(batch.overlap_report),
            cleanup_status=batch.cleanup_status,
            cleanup_error=BatchFailure.model_validate(batch.cleanup_error)
            if batch.cleanup_error
            else None,
            error=BatchFailure.model_validate(batch.error) if batch.error else None,
            result=BatchPublicationResult.model_validate(batch.result)
            if batch.result
            else None,
            # The persisted deadline and the database instant that observed it
            # are projected together, so a client derives one coherent remaining
            # window and never rebases it onto its own clock.
            admission_deadline=batch.admission_deadline,
            server_time=now,
            # The admitted execution duration plus the named settlement
            # allowance, so an observer keeps watching through queue wait and a
            # timeout settlement. A recommendation only: no timer starts here.
            observation_window_seconds=(
                policy.execution_duration_seconds
                + OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS
            ),
            created_at=batch.created_at,
            finished_at=batch.finished_at,
            stage=stage,
            stage_started_at=stage_started_at,
            stages=stages,
            attempts=batch.attempts,
        )
        await db.commit()
        return payload

    async def capabilities(
        self, dashboard_id: UUID, db: AsyncSession
    ) -> BatchCapabilities:
        """Publish the effective upload policy of one managed dashboard.

        Read through the non-locking managed-target path: authorization, the
        managed binding and the runtime definition are revalidated exactly as an
        admission would, but no advisory lock is taken and nothing is written.
        The bounds come from the same effective-policy derivation create freezes,
        whose member bound already folds in the live upload cap, so the advertised
        policy cannot drift from what an admission accepts.
        """
        await self.managed_target(dashboard_id, db, lock=False)
        policy = self.effective_execution_policy()
        return BatchCapabilities(
            max_members=self.config.managed_batch.max_members,
            max_member_compressed_bytes=policy.max_member_compressed_bytes,
            max_total_compressed_bytes=policy.max_total_compressed_bytes,
            accepted_extensions=MANAGED_BATCH_EXTENSIONS,
            admission_timeout_seconds=(
                self.config.managed_batch.admission_timeout_seconds
            ),
        )

    async def create(
        self, dashboard_id: UUID, request: BatchCreateRequest, db: AsyncSession
    ) -> BatchStatus:
        try:
            # Authorization, existence and the managed binding are resolved
            # without the advisory lock first. An unauthorized caller is
            # therefore refused before the configured limit is consulted, so a
            # 403 can never turn into a 422 that discloses that limit.
            target = await self.managed_target(dashboard_id, db, lock=False)
            if len(request.members) > self.config.managed_batch.max_members:
                raise AppException(
                    ErrorCode.VALIDATION_ERROR,
                    detail="Managed batch member limit exceeded",
                )
            binding = package_binding(target.config)
            assert binding is not None and self.guard.actor_user_id is not None
            # Freeze the identity and epoch observed without the lock. Only an
            # admitted request proceeds to allocate IDs and take the lock.
            frozen = FrozenBatchContext(
                dashboard_id=dashboard_id,
                uploader_id=self.guard.actor_user_id,
                binding=binding,
                reset_epoch=package_data_state(target.config).reset_epoch,
            )
            admission = BatchAdmission(
                id=uuid4(),
                context=frozen,
                members=tuple(
                    BatchMemberDeclaration(
                        id=uuid4(),
                        ordinal=i,
                        filename=m.filename,
                        extension=m.extension,
                    )
                    for i, m in enumerate(request.members)
                ),
                # The workload bounds this deployment admits are frozen with the
                # inventory, so an accepted batch keeps them for its lifetime.
                policy=self.effective_execution_policy(),
            )
            # The locked reload revalidates the identity, epoch and data state
            # that the non-locking authorization observed before any row is
            # written.
            await self.managed_target(dashboard_id, db, lock=True, frozen=frozen)
            await self.repo.create_admission(admission, self.config.managed_batch, db)
            await db.commit()
        except BaseException:
            await db.rollback()
            raise
        return await self.status(dashboard_id, admission.id, db)

    async def upload_member(
        self,
        dashboard_id: UUID,
        batch_id: UUID,
        member_id: UUID,
        chunks: AsyncIterable[bytes],
        content_type: str | None,
        db: AsyncSession,
        declared_size: int | None = None,
    ) -> BatchStatus:
        """Stream one managed member into its owned partial under the reserve.

        ``declared_size`` is the multipart part's declared size when the route
        could observe one. The preflight reserves ``min(declared size, remaining
        batch budget)`` above the configured free-space reserve before the
        partial exists; every bounded block is re-admitted under the volume lock
        with the per-batch namespace mutex already held (strict batch -> volume
        order). The partial is removed on every failure path, so a refusal never
        leaves a retained artefact and the DB rollback/commit contract is
        unchanged.
        """
        batch = await self._batch(dashboard_id, batch_id, db)
        # Authorization above is resolved first, so an unauthorized caller is
        # refused before the capacity check can disclose the volume's headroom.
        # Starlette has already spooled the multipart body to TMPDIR by the time
        # the route runs, so the reserve below guards admission into the batch
        # staging area, not the multipart spool: a spool that fills its
        # filesystem surfaces as ENOSPC mid-request until the ASGI request bound
        # (plan 07) lands. A zero reserve always passes (test harness).
        policy = admitted_execution_policy(batch, self.config)
        # The resolver already applied the version rule: a version 2 snapshot is
        # authoritative, a version 1 or NULL row took the live legacy minimum
        # there. The upload path must not re-read a cap.
        member_compressed_limit = policy.max_member_compressed_bytes
        members = await self.repo.members(batch_id, db)
        member = next((m for m in members if m.id == member_id), None)
        if member is None:
            raise AppException(ErrorCode.NOT_FOUND, detail="Ingestion member not found")
        require_transition(await self.repo.admission_is_live(batch_id, member_id, db))
        deadline = min(batch.admission_deadline, batch.expires_at)
        reference, filename = member.original_reference, member.filename
        separator = FrozenBatchContext.model_validate(
            batch.context
        ).binding.snapshot.processing.delimiter
        await db.commit()
        limiter = AsyncRateLimiter(
            redis_client.get_async_redis_client(),
            fail_closed=self.config.rate_limiter_fail_closed,
        )
        allowed, retry = await limiter.check_rate_limit(
            f"managed-upload:{self.guard.actor_user_id}",
            max_attempts=managed_upload_attempt_allowance(
                self.config.managed_batch.max_members, batch.expected_members
            ),
            ttl=3600,
        )
        if not allowed:
            raise AppException(
                ErrorCode.RATE_LIMIT_EXCEEDED,
                detail="Rate limit exceeded for uploads",
                headers={"Retry-After": str(retry)} if retry else None,
            )
        staging = BatchStaging(self.config.upload.temp_dir, batch_id)
        # The staging root is the shared volume every managed member writes to,
        # so the reserve and the cross-process lock are keyed by it.
        staging_root = self.config.upload.temp_dir
        reserve_bytes = self.config.upload.data_volume_reserve_bytes
        while True:
            with staging.namespace_lock() as acquired:
                if acquired:
                    partial: str | None = None
                    # Bounded, in-process member write clock: the accepted-member
                    # stage event reports this attempt's own stream/validate/commit
                    # duration, never one derived from two database reads.
                    write_started = time.perf_counter()
                    try:
                        await self._batch(dashboard_id, batch_id, db)
                        require_transition(
                            await self.repo.admission_is_live(batch_id, member_id, db)
                        )
                        current = await self.repo.members(batch_id, db)
                        total = sum(m.compressed_bytes or 0 for m in current)
                        await db.commit()
                        # The only derivable budget is the per-member bound and
                        # what remains of the batch total; a declared size is
                        # clamped to it so a refusal for the byte limits never
                        # reserves more than the member could legally write.
                        budget = min(
                            member_compressed_limit,
                            policy.max_total_compressed_bytes - total,
                        )
                        required = _member_upload_required_bytes(
                            declared_size, max(0, budget)
                        )
                        # The per-batch mutex is held, so this is the inner
                        # batch -> volume acquisition. A refusal here leaves no
                        # partial behind.
                        await _preflight_member_capacity(
                            staging_root,
                            required,
                            reserve_bytes,
                            config=self.config,
                            count_rows=lambda: preparing_batch_count(db),
                        )
                        partial = reference + ".partial"
                        path = staging.create_parent(partial)
                        size = 0
                        block = bytearray()
                        with path.open("xb") as output:
                            async with asyncio.timeout(
                                max(0.001, deadline.timestamp() - time.time())
                            ):
                                async for chunk in chunks:
                                    if len(chunk) > 8192:
                                        raise AppException(
                                            ErrorCode.VALIDATION_ERROR,
                                            detail="Upload chunks must be bounded",
                                        )
                                    size += len(chunk)
                                    if (
                                        size > member_compressed_limit
                                        or total + size
                                        > policy.max_total_compressed_bytes
                                    ):
                                        raise AppException(
                                            ErrorCode.FILE_TOO_LARGE,
                                            detail="Managed batch compressed input limit exceeded",
                                        )
                                    block.extend(chunk)
                                    if len(block) >= _MEMBER_CAPACITY_BLOCK_SIZE:
                                        await _write_admitted_member_block(
                                            output,
                                            staging_root,
                                            bytes(block),
                                            reserve_bytes,
                                            config=self.config,
                                            count_rows=lambda: preparing_batch_count(
                                                db
                                            ),
                                        )
                                        block.clear()
                                if block:
                                    await _write_admitted_member_block(
                                        output,
                                        staging_root,
                                        bytes(block),
                                        reserve_bytes,
                                        config=self.config,
                                        count_rows=lambda: preparing_batch_count(db),
                                    )
                                    block.clear()
                        # ``validate_file`` now raises typed ``AppException``
                        # codes instead of the bare ``ValueError`` this arm used
                        # to translate. The managed refusal class stays
                        # deliberate: every non-file-type validation fault (empty
                        # content, size, missing input) is still reported as the
                        # batch's single admission class, ``VALIDATION_ERROR``
                        # with the fixed "Invalid batch input" detail, so a
                        # managed member never leaks a different class than the
                        # batch contract documents. The content-type verdict is
                        # NOT remapped: it keeps ``INVALID_FILE_TYPE`` (415) for a
                        # spoofed or mismatched upload. A filename-extension fault
                        # also surfaces as ``INVALID_FILE_TYPE``, but a declared
                        # member name is already constrained to an allowed
                        # extension at admission, so that arm is unreachable on
                        # this path (pinned by the managed-admission
                        # refusal-class test).
                        try:
                            _, detected = validate_file(
                                path,
                                filename,
                                content_type,
                                member_compressed_limit,
                                csv_separator=separator,
                            )
                        except AppException as exc:
                            if exc.code is ErrorCode.INVALID_FILE_TYPE:
                                raise
                            raise AppException(
                                ErrorCode.VALIDATION_ERROR, detail="Invalid batch input"
                            ) from exc
                        expected = (
                            FileExtensionEnum.CSV_GZ
                            if reference.endswith(".csv.gz")
                            else FileExtensionEnum.CSV
                        )
                        if detected.extension != expected:
                            raise AppException(
                                ErrorCode.INVALID_FILE_TYPE,
                                detail="Declared input kind does not match file content",
                            )
                        staging.publish_partial(partial, reference)
                        await self._batch(dashboard_id, batch_id, db)
                        require_transition(
                            await self.repo.record_uploaded_member(
                                batch_id, member_id, size, db
                            )
                        )
                        await db.commit()
                        # One accepted-member event per successful write. It
                        # carries only the identity the batch already holds, the
                        # ordinal, the compressed size and the write duration --
                        # never a filename, a path or any byte of content.
                        duration_ms = round(
                            (time.perf_counter() - write_started) * 1000.0, 3
                        )
                        observe_stage_duration(
                            stage="member_uploaded", duration_ms=duration_ms
                        )
                        logger.info(
                            "managed_batch_stage",
                            extra={
                                "stage": "member_uploaded",
                                "batch_id": str(batch_id),
                                "generation": batch.generation,
                                "attempt": batch.attempts,
                                "member_id": str(member_id),
                                "ordinal": member.ordinal,
                                "compressed_bytes": size,
                                "duration_ms": duration_ms,
                            },
                        )
                    except BaseException:
                        # Every failure path removes the in-flight partial, not
                        # only the success path's rename. A cleanup fault never
                        # masks the original failure or the DB rollback.
                        if partial is not None:
                            try:
                                staging.remove(partial)
                            except (OSError, AppException):
                                logger.warning(
                                    "Failed to remove managed member partial",
                                    exc_info=True,
                                )
                        await db.rollback()
                        raise
                    break
            if time.time() >= deadline.timestamp():
                raise AppException(
                    ErrorCode.INVALID_TRANSITION,
                    detail="Batch admission deadline elapsed",
                )
            await asyncio.sleep(0.05)
        return await self.status(dashboard_id, batch_id, db)

    async def _deliver(
        self, dashboard_id: UUID, batch_id: UUID, db: AsyncSession
    ) -> BatchStatus:
        payload = await self.status(dashboard_id, batch_id, db)
        uncertain = False
        try:
            from mkobi.models.ingestion_batch import batch_job_id

            # Delivery derives its broker timeout from the admitted execution
            # duration, clamped to the remaining persisted lifetime by the one
            # shared deadline helper. Live ``job_timeout_seconds`` can change
            # after admission without altering this batch.
            batch = await self.repo.get(batch_id, db)
            if batch is None:
                raise AppException(
                    ErrorCode.NOT_FOUND, detail="Ingestion batch not found"
                )
            policy = admitted_execution_policy(batch, self.config)
            now = await db.scalar(select(func.clock_timestamp()))
            now_mono = time.monotonic()
            deadline = effective_deadline(
                batch.expires_at, now, now_mono, policy.execution_duration_seconds
            )
            # The helper returns ``now_mono + budget``; the deterministic
            # conversion recovers the admitted whole second despite the float
            # round trip, so 2400 s is delivered as 2400 s and never 2401 s, while
            # a fractional remaining lifetime still rounds up.
            timeout_seconds = _delivery_timeout_seconds(deadline, now_mono)
            await db.commit()
            await ensure_batch_delivery(
                batch_id,
                payload.generation,
                batch_job_id(batch_id, payload.generation),
                timeout_seconds,
            )
        except AppException:
            logger.warning(
                "Managed batch delivery remains uncertain: batch_id=%s",
                batch_id,
                exc_info=True,
            )
            uncertain = True
        return cast(
            BatchStatus, payload.model_copy(update={"delivery_uncertain": uncertain})
        )

    async def finalize(
        self, dashboard_id: UUID, batch_id: UUID, db: AsyncSession
    ) -> BatchStatus:
        try:
            await self.managed_target(dashboard_id, db, lock=True)
            batch = await self._batch(dashboard_id, batch_id, db)
            frozen = FrozenBatchContext.model_validate(batch.context)
            await self.managed_target(dashboard_id, db, frozen=frozen)
            # The admission gate sits after ``managed_target`` (so
            # authorization, existence, the 409 package state and the deadline
            # keep precedence) and before the CAS that is the durable
            # acceptance. A refusal therefore leaves the batch ADMITTING with
            # every member UPLOADED, ``generation == 1`` and its job id and
            # staged bytes untouched; the retried finalize is a first attempt
            # against the same identity. The permit is held across the delivery
            # and released in the context manager's ``finally``.
            async with admit_intake():
                require_transition(await self.repo.accept_admission(batch_id, db))
                await db.commit()
                return await self._deliver(dashboard_id, batch_id, db)
        except BaseException:
            await db.rollback()
            raise

    async def load(
        self,
        dashboard_id: UUID,
        batch_id: UUID,
        request: BatchLoadRequest,
        db: AsyncSession,
    ) -> BatchStatus:
        try:
            await self.managed_target(dashboard_id, db, lock=True)
            batch = await self._batch(dashboard_id, batch_id, db)
            await self.managed_target(
                dashboard_id,
                db,
                frozen=FrozenBatchContext.model_validate(batch.context),
            )
            # ``confirm_load`` is a re-delivery seat: it mints a new queued unit
            # (generation + 1, a new job id, invalidated outputs). Refusing
            # before it preserves the exact (generation, warning_revision) tuple
            # the client retries with and keeps prepared references intact.
            async with admit_intake():
                confirmed = await self.repo.confirm_load(
                    batch_id,
                    request.generation,
                    request.warning_revision,
                    request.report_digest,
                    db,
                )
                if not confirmed:
                    # A missing or stale digest for a date or key warning is a
                    # re-read, not a dead end: the current report is returned so
                    # the user re-confirms against it.
                    report = build_overlap_report(batch.overlap_report)
                    raise AppException(
                        ErrorCode.INVALID_TRANSITION,
                        detail="Batch state changed or its deadline elapsed",
                        details={"current_report": report.model_dump(mode="json")}
                        if report is not None
                        else None,
                    )
                await db.commit()
                return await self._deliver(dashboard_id, batch_id, db)
        except BaseException:
            await db.rollback()
            raise

    async def cancel(
        self, dashboard_id: UUID, batch_id: UUID, db: AsyncSession
    ) -> BatchStatus:
        try:
            batch = await self._batch(dashboard_id, batch_id, db)
            require_transition(await self.repo.cancel(observation(batch), db))
            await db.commit()
        except BaseException:
            await db.rollback()
            raise
        return await self.status(dashboard_id, batch_id, db)

    async def clear(self, dashboard_id: UUID, db: AsyncSession) -> BatchClearResult:
        """Reset data: delete every aggregate row and bump the epoch, exactly.

        This is the replacement path, not an additive one: it deletes all of the
        dashboard's aggregate rows and filter vocabulary, sets the data status
        ``EMPTY`` and bumps ``reset_epoch``/``published_revision``. It writes no
        aggregate rows itself, so a later import starts from an empty dashboard
        and produces exactly what a fresh load would; a pre-reset batch is
        refused by its frozen epoch. The reset takes the same per-dashboard
        advisory lock as a publication, so a reset and an in-flight publication
        serialise. (RESET + LOAD means Reset data then a fresh import, never the
        load-confirmation action.)
        """
        try:
            await install_timeouts(db, self.config)
            target = await self.guard.lock_dashboard(
                dashboard_id,
                db,
                authorize=False,
                timeout_ms=self.config.managed_batch.db_lock_timeout_seconds * 1000,
                load_relationships=False,
            )
            await self.guard.authorize(
                db, dashboard_id, DashboardPermission.EDIT, required=True
            )
            if target is None:
                raise AppException(
                    ErrorCode.DASHBOARD_NOT_FOUND, detail="Dashboard not found"
                )
            if package_binding(target.config) is None:
                raise AppException(
                    ErrorCode.VALIDATION_ERROR, detail="A managed dashboard is required"
                )
            previous = package_data_state(target.config)
            state = DashboardPackageDataState(
                status=PackageDataStatus.EMPTY,
                published_revision=(previous.published_revision or 0) + 1,
                reset_epoch=previous.reset_epoch + 1,
            )
            await AggregatedDataRepository().delete_by_dashboard_id(dashboard_id, db)
            await DashboardFilterValuesRepository().clear_dashboard_values(
                dashboard_id, db
            )
            target.config = {
                **target.config,
                "package_data_state": state.model_dump(mode="json"),
            }
            await db.commit()
            return BatchClearResult(dashboard_id=dashboard_id, data_state=state)
        except BaseException:
            await db.rollback()
            raise
