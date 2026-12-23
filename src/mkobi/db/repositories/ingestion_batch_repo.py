"""Commit-free, database-fenced managed batch lifecycle operations."""

import logging
from datetime import date, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from mkobi.config import ManagedBatchSettings
from mkobi.core.operational_metrics import observe_stage_duration
from mkobi.db.models.ingestion_batch import (
    IngestionBatch as Batch,
    IngestionBatchMember as Member,
)
from mkobi.interfaces.repository_interfaces import IIngestionBatchRepository
from mkobi.models.enums import (
    IngestionBatchStatus as State,
    IngestionCleanupStatus as Cleanup,
    IngestionMemberStatus as MemberState,
)
from mkobi.models.ingestion_batch import (
    BatchAdmission,
    BatchFailure,
    BatchPreparation,
    BatchPublicationResult,
    CleanupClaim,
    ExecutionClaim,
    RecoveryObservation,
    batch_job_id,
    member_counts_of,
    overlap_report_digest,
)

logger = logging.getLogger(__name__)

TERMINAL = (State.COMPLETED, State.FAILED, State.CANCELLED, State.EXPIRED)
EXECUTING = (State.PREPARING, State.PUBLISHING)

#: The one structured message name every managed-batch stage event uses. The
#: operators' lookup recipe in ``docs/06-backend/logging.md`` greps this literal,
#: so the vocabulary is one message name with a bounded ``stage`` field rather
#: than one message per stage.
STAGE_EVENT_NAME = "managed_batch_stage"


def _elapsed_ms(started: datetime | None, ended: datetime | None) -> float | None:
    """Milliseconds between two instants this module already holds, or ``None``.

    Both values come from the same returned row -- a compare-and-set writes one
    of them and reads the other beside it -- so a logged duration is never
    reconstructed from a second database read.
    """
    if started is None or ended is None:
        return None
    return round((ended - started).total_seconds() * 1000.0, 3)


def _attempt_started(batch: Batch) -> datetime | None:
    """The earliest attempt instant the row still carries, for ``duration_ms``.

    ``preparation_started_at`` is set by the claim and survives settlement, so a
    settled attempt measures from its own start; a queue-only or admission-only
    settlement falls back to the instants that exist instead of inventing zero.
    """
    started: datetime | None = (
        batch.preparation_started_at or batch.queued_at or batch.created_at
    )
    return started


def _overlap_totals(report: dict[str, Any] | None) -> dict[str, Any]:
    """The scalar overlap totals of one report; never the per-graph breakdown."""
    totals = (report or {}).get("aggregate_rows") or {}
    return {
        "incoming": totals.get("incoming"),
        "matching": totals.get("matching"),
        "identical": totals.get("identical"),
    }


def _stage_event(
    event: str,
    batch: Batch,
    *,
    token: UUID | None = None,
    generation: int | None = None,
    **fields: Any,
) -> None:
    """Emit one bounded, correlated stage event for a matched transition.

    Called only after the fenced compare-and-set matched, so every event names a
    transition this process actually won; the caller still owns commit and
    rollback, and the event marks the transition rather than the commit. No field
    carries a filename, a path or a credential: identity is the batch, its
    generation, the attempt count and -- on execution-scoped events -- the
    execution token. ``None`` values are dropped so the record stays bounded, and
    every value is JSON-native because the structured sink serialises ``extra``.
    """
    extra: dict[str, Any] = {
        "stage": event,
        "batch_id": str(batch.id),
        "generation": batch.generation if generation is None else generation,
        "attempt": batch.attempts,
    }
    if token is not None:
        extra["execution_token"] = str(token)
    extra.update({name: value for name, value in fields.items() if value is not None})
    logger.info(STAGE_EVENT_NAME, extra=extra)
    duration_ms = fields.get("duration_ms")
    if isinstance(duration_ms, (int, float)) and not isinstance(duration_ms, bool):
        # Bounded stage-duration observation on the same event seam; events
        # without a duration (queued, claimed, finalizing_started, ...) observe
        # nothing, so no zero duration is invented.
        observe_stage_duration(stage=event, duration_ms=float(duration_ms))


class IngestionBatchRepository(IIngestionBatchRepository):
    """Every operation leaves commit/rollback to its caller."""

    async def get(self, batch_id: UUID, db: AsyncSession) -> Batch | None:
        return cast(
            Batch | None,
            await db.scalar(
                select(Batch)
                .where(Batch.id == batch_id)
                .execution_options(populate_existing=True)
            ),
        )

    async def members(self, batch_id: UUID, db: AsyncSession) -> list[Member]:
        return list(
            await db.scalars(
                select(Member)
                .where(Member.batch_id == batch_id)
                .order_by(Member.ordinal)
                .execution_options(populate_existing=True)
            )
        )

    async def count_preparing(self, db: AsyncSession) -> int:
        """Count committed ``PREPARING`` batches (``ix_ingestion_recovery``).

        This is the durable ``R`` term of the aggregate-budget invariant: every
        row that may still be writing preparation bytes, including the one that
        just claimed. One index-only count per admission decision is the accepted
        cost of keeping the reservation inside the same critical section as the
        counter.
        """
        total = await db.scalar(
            select(func.count())
            .select_from(Batch)
            .where(Batch.status == State.PREPARING)
        )
        return int(total or 0)

    async def create_admission(
        self,
        admission: BatchAdmission,
        settings: ManagedBatchSettings,
        db: AsyncSession,
    ) -> Batch:
        now = await db.scalar(select(func.clock_timestamp()))
        batch = Batch(
            id=admission.id,
            dashboard_id=admission.context.dashboard_id,
            uploader_id=admission.context.uploader_id,
            context=admission.context.model_dump(mode="json"),
            # The admitted workload snapshot is written inside this admission
            # transaction, beside the delivery deadlines, so no reader can ever
            # observe a batch whose budgets and deadlines come from different
            # transactions. The payload is the closed value model, never settings.
            accepted_execution_policy=admission.policy.model_dump(mode="json"),
            expected_members=len(admission.members),
            status=State.ADMITTING,
            created_at=now,
            updated_at=now,
            admission_deadline=now
            + timedelta(seconds=settings.admission_timeout_seconds),
            expires_at=now + timedelta(seconds=settings.lifetime_seconds),
            generation=1,
            job_id=batch_job_id(admission.id, 1),
            attempts=0,
            incoming_dates=[],
            cleanup_status=Cleanup.PENDING,
        )
        db.add(batch)
        await db.flush()
        db.add_all([
            Member(
                id=m.id,
                batch_id=batch.id,
                ordinal=m.ordinal,
                filename=m.filename,
                original_reference=m.original_reference,
                status=MemberState.DECLARED,
                prepared_references=[],
                retired_references=[],
            )
            for m in admission.members
        ])
        await db.flush()
        return batch

    @staticmethod
    def _live() -> ColumnElement[bool]:
        return and_(
            Batch.expires_at > func.clock_timestamp(),
            Batch.dashboard_id.is_not(None),
            Batch.uploader_id.is_not(None),
        )

    @staticmethod
    def _claim(claim: ExecutionClaim) -> ColumnElement[bool]:
        return and_(
            Batch.id == claim.batch_id,
            Batch.generation == claim.generation,
            Batch.execution_token == claim.token,
            Batch.status.in_(EXECUTING),
            Batch.lease_deadline > func.clock_timestamp(),
            IngestionBatchRepository._live(),
        )

    @staticmethod
    def _ready(status: MemberState) -> ColumnElement[bool]:
        return and_(
            select(func.count())
            .select_from(Member)
            .where(Member.batch_id == Batch.id)
            .scalar_subquery()
            == Batch.expected_members,
            ~exists(
                select(Member.id).where(
                    Member.batch_id == Batch.id, Member.status != status
                )
            ),
        )

    async def _change(
        self, db: AsyncSession, predicate: ColumnElement[bool], **values: Any
    ) -> Batch | None:
        statement = (
            update(Batch)
            .where(predicate)
            .values(updated_at=func.clock_timestamp(), **values)
            .returning(Batch)
        )
        return cast(
            Batch | None,
            await db.scalar(
                statement.execution_options(
                    synchronize_session=False, populate_existing=True
                )
            ),
        )

    async def admission_is_live(
        self, batch_id: UUID, member_id: UUID, db: AsyncSession
    ) -> bool:
        """Revalidate admission after acquiring actual filesystem ownership."""
        return bool(
            await db.scalar(
                select(
                    exists(
                        select(Batch.id).where(
                            Batch.id == batch_id,
                            Batch.status == State.ADMITTING,
                            Batch.admission_deadline > func.clock_timestamp(),
                            self._live(),
                            exists(
                                select(Member.id).where(
                                    Member.batch_id == batch_id,
                                    Member.id == member_id,
                                    Member.status == MemberState.DECLARED,
                                )
                            ),
                        )
                    )
                )
            )
        )

    async def record_uploaded_member(
        self, batch_id: UUID, member_id: UUID, compressed_bytes: int, db: AsyncSession
    ) -> bool:
        if compressed_bytes < 0:
            raise ValueError("Compressed size must be nonnegative")
        predicate = and_(
            Batch.id == batch_id,
            Batch.status == State.ADMITTING,
            Batch.admission_deadline > func.clock_timestamp(),
            self._live(),
        )
        if await self._change(db, predicate) is None:
            return False
        identity = await db.scalar(
            update(Member)
            .where(
                Member.batch_id == batch_id,
                Member.id == member_id,
                Member.status == MemberState.DECLARED,
                exists(select(Batch.id).where(predicate)),
            )
            .values(status=MemberState.UPLOADED, compressed_bytes=compressed_bytes)
            .returning(Member.id)
        )
        return identity is not None

    async def accept_admission(self, batch_id: UUID, db: AsyncSession) -> bool:
        batch = await self._change(
            db,
            and_(
                Batch.id == batch_id,
                Batch.status == State.ADMITTING,
                Batch.admission_deadline > func.clock_timestamp(),
                self._live(),
                self._ready(MemberState.UPLOADED),
            ),
            status=State.QUEUED,
            queued_at=func.clock_timestamp(),
        )
        if batch is None:
            return False
        _stage_event("queued", batch)
        return True

    async def claim_execution(
        self,
        batch_id: UUID,
        generation: int,
        settings: ManagedBatchSettings,
        db: AsyncSession,
    ) -> ExecutionClaim | None:
        token = uuid4()
        batch = await self._change(
            db,
            and_(
                Batch.id == batch_id,
                Batch.status == State.QUEUED,
                Batch.generation == generation,
                Batch.job_id == batch_job_id(batch_id, generation),
                Batch.execution_token.is_(None),
                Batch.attempts < settings.max_attempts,
                self._live(),
            ),
            status=State.PREPARING,
            attempts=Batch.attempts + 1,
            execution_token=token,
            preparation_started_at=func.clock_timestamp(),
            preparation_completed_at=None,
            finalizing_started_at=None,
            lease_deadline=func.least(
                Batch.expires_at,
                func.clock_timestamp()
                + timedelta(seconds=settings.execution_lease_seconds),
            ),
        )
        if batch is None:
            return None
        _stage_event(
            "claimed",
            batch,
            token=token,
            queued_wait_ms=_elapsed_ms(batch.queued_at, batch.preparation_started_at),
        )
        return ExecutionClaim(batch_id=batch_id, generation=generation, token=token)

    async def renew_execution(
        self, claim: ExecutionClaim, lease_seconds: int, db: AsyncSession
    ) -> bool:
        self._positive(lease_seconds)
        return (
            await self._change(
                db,
                self._claim(claim),
                lease_deadline=func.least(
                    Batch.expires_at,
                    func.clock_timestamp() + timedelta(seconds=lease_seconds),
                ),
            )
            is not None
        )

    async def start_member(
        self, claim: ExecutionClaim, member_id: UUID, db: AsyncSession
    ) -> bool:
        if (
            await self._change(
                db, and_(self._claim(claim), Batch.status == State.PREPARING)
            )
            is None
        ):
            return False
        return (
            await db.scalar(
                update(Member)
                .where(
                    Member.batch_id == claim.batch_id,
                    Member.id == member_id,
                    Member.status == MemberState.UPLOADED,
                    exists(select(Batch.id).where(self._claim(claim))),
                )
                .values(
                    status=MemberState.PREPARING,
                    preparation_generation=claim.generation,
                    preparing_started_at=func.clock_timestamp(),
                )
                .returning(Member.id)
            )
            is not None
        )

    async def record_prepared_member(
        self,
        claim: ExecutionClaim,
        member_id: UUID,
        preparation: BatchPreparation,
        db: AsyncSession,
        *,
        final_member: bool = False,
    ) -> bool:
        prefix = f"generations/{claim.generation}/{claim.token}/"
        if any(
            not ref.startswith(prefix)
            or not ref[len(prefix) :]
            or any(c in ref[len(prefix) :] for c in ("/", "\\", ":"))
            or ref[len(prefix) :] in (".", "..")
            for ref in preparation.references
        ):
            raise ValueError("Prepared artifacts must belong to the current execution")
        # The batch CAS already runs on every member; when this is the last of the
        # attempt it also records the preparation-completed instant, so the stage
        # timing rides an existing statement rather than adding one.
        batch_values: dict[str, Any] = {}
        if final_member:
            batch_values["preparation_completed_at"] = func.clock_timestamp()
        batch = await self._change(
            db,
            and_(self._claim(claim), Batch.status == State.PREPARING),
            **batch_values,
        )
        if batch is None:
            return False
        # The member write returns its own instants beside the row it updates, so
        # the per-file duration and the preparation evidence are read from this
        # one statement instead of a later read.
        row = (
            await db.execute(
                update(Member)
                .where(
                    Member.batch_id == claim.batch_id,
                    Member.id == member_id,
                    Member.status == MemberState.PREPARING,
                    Member.preparation_generation == claim.generation,
                    exists(select(Batch.id).where(self._claim(claim))),
                )
                .values(
                    status=MemberState.PREPARED,
                    prepared_references=list(preparation.references),
                    expanded_bytes=preparation.expanded_bytes,
                    intermediate_bytes=preparation.intermediate_bytes,
                    counts=preparation.persisted_counts().model_dump(mode="json"),
                    prepared_at=func.clock_timestamp(),
                )
                .returning(
                    Member.ordinal,
                    Member.preparing_started_at,
                    Member.prepared_at,
                    Member.expanded_bytes,
                    Member.intermediate_bytes,
                    Member.counts,
                )
            )
        ).one_or_none()
        if row is None:
            return False
        counts = member_counts_of(row.counts)
        _stage_event(
            "member_prepared",
            batch,
            token=claim.token,
            ordinal=row.ordinal,
            source_rows=counts.source_rows if counts is not None else None,
            eligible_rows=counts.eligible_rows if counts is not None else None,
            aggregate_rows=counts.aggregate_rows if counts is not None else None,
            expanded_bytes=row.expanded_bytes,
            intermediate_bytes=row.intermediate_bytes,
            duration_ms=_elapsed_ms(row.preparing_started_at, row.prepared_at),
        )
        return True

    async def record_member_failure(
        self,
        claim: ExecutionClaim,
        member_id: UUID,
        failure: BatchFailure,
        db: AsyncSession,
    ) -> bool:
        if (
            await self._change(
                db, and_(self._claim(claim), Batch.status == State.PREPARING)
            )
            is None
        ):
            return False
        return (
            await db.scalar(
                update(Member)
                .where(
                    Member.batch_id == claim.batch_id,
                    Member.id == member_id,
                    Member.status.in_((MemberState.UPLOADED, MemberState.PREPARING)),
                    exists(select(Batch.id).where(self._claim(claim))),
                )
                .values(
                    status=MemberState.FAILED, error=failure.model_dump(mode="json")
                )
                .returning(Member.id)
            )
            is not None
        )

    async def await_confirmation(
        self,
        claim: ExecutionClaim,
        incoming_dates: tuple[date, ...],
        revision: int,
        db: AsyncSession,
        *,
        overlap_report: dict[str, Any] | None = None,
    ) -> bool:
        if revision < 0:
            raise ValueError("Warning revision must be nonnegative")
        batch = await self._change(
            db,
            and_(self._claim(claim), self._ready(MemberState.PREPARED)),
            status=State.AWAITING_CONFIRMATION,
            incoming_dates=[d.isoformat() for d in incoming_dates],
            warning_revision=revision,
            overlap_report=overlap_report,
            confirmation_started_at=func.clock_timestamp(),
            execution_token=None,
            lease_deadline=None,
        )
        if batch is None:
            return False
        # Only the classification and its scalar totals are published: the
        # per-graph breakdown and the incoming dates stay in the stored report.
        # The classification is ``overlap_level`` because ``level`` is the
        # formatter's own severity field and an ``extra`` key must not replace it.
        _stage_event(
            "confirmation_required",
            batch,
            token=claim.token,
            revision=revision,
            overlap_level=(overlap_report or {}).get("level"),
            **_overlap_totals(overlap_report),
        )
        return True

    async def store_overlap_report(
        self,
        claim: ExecutionClaim,
        report: dict[str, Any],
        db: AsyncSession,
    ) -> bool:
        """Persist the overlap classification without changing the batch status.

        Used on the proceed path, where the report is informational only; the
        pause path carries the same document through :meth:`await_confirmation`.
        """
        return (
            await self._change(
                db,
                and_(self._claim(claim), self._ready(MemberState.PREPARED)),
                overlap_report=report,
            )
            is not None
        )

    async def _invalidate_outputs(self, batch_id: UUID, db: AsyncSession) -> None:
        await db.execute(
            update(Member)
            .where(
                Member.batch_id == batch_id,
                Member.status.in_((
                    MemberState.PREPARING,
                    MemberState.PREPARED,
                    MemberState.FAILED,
                )),
            )
            .values(
                status=MemberState.UPLOADED,
                preparation_generation=None,
                retired_references=Member.retired_references
                + Member.prepared_references,
                prepared_references=[],
                expanded_bytes=None,
                intermediate_bytes=None,
                counts=None,
                error=None,
                preparing_started_at=None,
                prepared_at=None,
            )
        )

    async def confirm_load(
        self,
        batch_id: UUID,
        generation: int,
        warning_revision: int,
        report_digest: str | None,
        db: AsyncSession,
    ) -> bool:
        """Confirm a paused batch against the exact overlap report the user saw.

        Applies to any confirmation-requiring warning, date or key. The caller
        holds the dashboard lock, so the persisted report cannot change between
        the digest comparison and the compare-and-set. A missing or stale digest
        confirms nothing and returns ``False``; the service then answers with
        the current report so the user re-confirms against it.
        """
        if report_digest is None:
            return False
        current = (
            await db.execute(
                select(
                    Batch.overlap_report,
                    Batch.status,
                    Batch.generation,
                    Batch.warning_revision,
                ).where(Batch.id == batch_id)
            )
        ).one_or_none()
        if current is None:
            return False
        report, status, current_generation, current_warning = current
        if (
            status != State.AWAITING_CONFIRMATION
            or current_generation != generation
            or current_warning != warning_revision
            or report is None
            or overlap_report_digest(report) != report_digest
        ):
            return False
        batch = await self._change(
            db,
            and_(
                Batch.id == batch_id,
                Batch.status == State.AWAITING_CONFIRMATION,
                Batch.generation == generation,
                Batch.warning_revision == warning_revision,
                self._live(),
            ),
            status=State.QUEUED,
            confirmed_revision=warning_revision,
            confirmed_report_digest=report_digest,
            generation=generation + 1,
            job_id=batch_job_id(batch_id, generation + 1),
            # A new attempt starts a fresh stage chain: the queue is reset and the
            # previous attempt's preparation and finalization instants are
            # cleared, including ``preparation_started_at`` so no superseded
            # ``preparing`` span leaks into the new chain.
            # ``confirmation_started_at`` survives so the pause stays measurable.
            queued_at=func.clock_timestamp(),
            preparation_started_at=None,
            preparation_completed_at=None,
            finalizing_started_at=None,
            execution_token=None,
            lease_deadline=None,
        )
        if batch is None:
            return False
        # The confirmation closes the paused attempt and opens a fresh queued
        # unit. Two bounded events state both halves, so a confirmed retry reads
        # in order: the pause that ended and the queue wait that started.
        _stage_event(
            "confirmed",
            batch,
            generation=generation,
            revision=warning_revision,
            overlap_level=(report or {}).get("level"),
            **_overlap_totals(report),
        )
        _stage_event("queued", batch)
        await self._invalidate_outputs(batch_id, db)
        return True

    async def enter_publication(self, claim: ExecutionClaim, db: AsyncSession) -> bool:
        return (
            await self._change(
                db,
                and_(
                    self._claim(claim),
                    Batch.status == State.PREPARING,
                    self._ready(MemberState.PREPARED),
                ),
                status=State.PUBLISHING,
            )
            is not None
        )

    async def mark_finalizing(self, claim: ExecutionClaim, db: AsyncSession) -> bool:
        """Best-effort finalization marker: members prepared, atomic publish next.

        This is the one new statement the stage contract adds. It runs in its own
        fenced transaction *before* the publication transaction, so an independent
        status reader can observe ``finalizing`` during the otherwise invisible
        overlap/store/options/revision work. It stays under the same claim fence
        as every other execution write (id, generation, token, live lease, live
        dashboard) and never moves ``enter_publication`` or touches the CAS
        predicates that gate publication. A caller treats ``False`` or a raised
        error as a missing span, never as a zero, and never fails the batch.
        """
        return (
            await self._change(
                db,
                and_(
                    self._claim(claim),
                    Batch.status == State.PREPARING,
                    self._ready(MemberState.PREPARED),
                    Batch.finalizing_started_at.is_(None),
                ),
                finalizing_started_at=func.clock_timestamp(),
            )
            is not None
        )

    async def complete_publication(
        self, claim: ExecutionClaim, result: BatchPublicationResult, db: AsyncSession
    ) -> bool:
        batch = await self._change(
            db,
            and_(
                self._claim(claim),
                Batch.status == State.PUBLISHING,
                self._ready(MemberState.PREPARED),
            ),
            status=State.COMPLETED,
            result=result.model_dump(mode="json"),
            finished_at=func.clock_timestamp(),
            execution_token=None,
            lease_deadline=None,
        )
        if batch is None:
            return False
        await db.execute(
            update(Member)
            .where(Member.batch_id == claim.batch_id)
            .values(status=MemberState.COMPLETED)
        )
        return True

    async def fail(
        self, observation: RecoveryObservation, failure: BatchFailure, db: AsyncSession
    ) -> bool:
        return await self._terminal(observation, State.FAILED, db, failure)

    async def cancel(self, observation: RecoveryObservation, db: AsyncSession) -> bool:
        return await self._terminal(observation, State.CANCELLED, db)

    async def expire(self, observation: RecoveryObservation, db: AsyncSession) -> bool:
        return await self._terminal(observation, State.EXPIRED, db)

    async def _terminal(
        self,
        observation: RecoveryObservation,
        status: State,
        db: AsyncSession,
        failure: BatchFailure | None = None,
    ) -> bool:
        predicate = and_(
            Batch.id == observation.batch_id,
            Batch.generation == observation.generation,
            Batch.status == observation.status,
            Batch.execution_token == observation.token,
            Batch.lease_deadline == observation.lease_deadline,
            Batch.status.not_in(TERMINAL),
        )
        if status == State.CANCELLED:
            predicate = and_(
                predicate,
                Batch.status != State.PUBLISHING,
                Batch.expires_at > func.clock_timestamp(),
            )
        elif status == State.EXPIRED:
            predicate = and_(
                predicate,
                or_(
                    Batch.expires_at <= func.clock_timestamp(),
                    and_(
                        Batch.status == State.ADMITTING,
                        Batch.admission_deadline <= func.clock_timestamp(),
                    ),
                ),
            )
        elif observation.token is not None:
            predicate = and_(
                predicate,
                Batch.lease_deadline > func.clock_timestamp(),
                Batch.expires_at > func.clock_timestamp(),
            )
        batch = await self._change(
            db,
            predicate,
            status=status,
            error=failure.model_dump(mode="json") if failure else None,
            finished_at=func.clock_timestamp(),
            execution_token=None,
            lease_deadline=None,
        )
        # Clearing the execution token fences all outputs while retaining their
        # locators and member diagnostics for cleanup and historical progress.
        if batch is None:
            return False
        _stage_event(
            "settled",
            batch,
            token=observation.token,
            status=batch.status.value,
            error_code=failure.code.value if failure is not None else None,
            duration_ms=_elapsed_ms(_attempt_started(batch), batch.finished_at),
        )
        return True

    async def settle_deadline_failure(
        self, observation: RecoveryObservation, failure: BatchFailure, db: AsyncSession
    ) -> bool:
        """Record a deadline failure for the exact observed claim, expired or not.

        The publication transaction renews the lease in-session, so a rollback
        discards those renewals and the committed lease can already be in the
        past when the worker tries to write the failure. ``_terminal`` requires
        a live lease, so that settlement would match zero rows and the batch
        would stay ``preparing`` with no error until recovery happened to notice.

        This is a deliberately narrow sibling instead of a change to ``_claim``
        or ``_terminal``: it relaxes *only* the lease-liveness predicate, and only
        for the single row that is still the exact observed claim -- same id,
        generation, non-terminal status, owner token and the exact observed
        (possibly expired) ``lease_deadline`` -- while the batch lifetime has not
        expired. It writes the terminal status and error and nothing else: no
        renewal, no publication output, and no revival of the claim. If recovery
        already advanced the generation or a terminal writer won, the CAS matches
        nothing and returns ``False`` so the winner is left intact.
        """
        predicate = and_(
            Batch.id == observation.batch_id,
            Batch.generation == observation.generation,
            Batch.status == observation.status,
            Batch.execution_token == observation.token,
            Batch.lease_deadline == observation.lease_deadline,
            Batch.status.not_in(TERMINAL),
            Batch.status.in_(EXECUTING),
            Batch.expires_at > func.clock_timestamp(),
        )
        batch = await self._change(
            db,
            predicate,
            status=State.FAILED,
            error=failure.model_dump(mode="json"),
            finished_at=func.clock_timestamp(),
            execution_token=None,
            lease_deadline=None,
        )
        if batch is None:
            return False
        _stage_event(
            "settled",
            batch,
            token=observation.token,
            status=batch.status.value,
            error_code=failure.code.value,
            duration_ms=_elapsed_ms(_attempt_started(batch), batch.finished_at),
        )
        return True

    async def revoke_and_redeliver(
        self,
        observation: RecoveryObservation,
        settings: ManagedBatchSettings,
        db: AsyncSession,
    ) -> bool:
        predicate = and_(
            Batch.id == observation.batch_id,
            Batch.generation == observation.generation,
            Batch.status == observation.status,
            Batch.execution_token == observation.token,
            Batch.lease_deadline == observation.lease_deadline,
            Batch.status.in_((State.QUEUED, *EXECUTING)),
        )
        if observation.token is not None:
            predicate = and_(predicate, Batch.lease_deadline <= func.clock_timestamp())
        else:
            predicate = and_(predicate, Batch.status == State.QUEUED)
        # The UPDATE takes the row lock and re-evaluates the observed claim after waits.
        batch = await self._change(db, predicate)
        if batch is None:
            return False
        now = await db.scalar(select(func.clock_timestamp()))
        if batch.expires_at <= now or batch.attempts >= settings.max_attempts:
            status = State.EXPIRED if batch.expires_at <= now else State.FAILED
            settled = await self._change(
                db,
                predicate,
                status=status,
                execution_token=None,
                lease_deadline=None,
                finished_at=func.clock_timestamp(),
            )
            if settled is not None:
                _stage_event(
                    "settled",
                    settled,
                    token=observation.token,
                    status=settled.status.value,
                    duration_ms=_elapsed_ms(
                        _attempt_started(settled), settled.finished_at
                    ),
                )
        else:
            generation = observation.generation + 1
            redelivered = await self._change(
                db,
                predicate,
                status=State.QUEUED,
                generation=generation,
                job_id=batch_job_id(batch.id, generation),
                # A redelivered attempt starts a fresh stage chain: reset the
                # queue instant and clear the superseded attempt's preparation and
                # finalization instants, including ``preparation_started_at`` so a
                # stale ``preparing`` span cannot enter the new chain. Confirmation
                # history is preserved.
                queued_at=func.clock_timestamp(),
                preparation_started_at=None,
                preparation_completed_at=None,
                finalizing_started_at=None,
                execution_token=None,
                lease_deadline=None,
            )
            if redelivered is not None:
                _stage_event("queued", redelivered)
        await self._invalidate_outputs(batch.id, db)
        return True

    async def recovery_candidates(
        self,
        db: AsyncSession,
        limit: int = 100,
        *,
        after: tuple[datetime, UUID] | None = None,
        upper: datetime | None = None,
    ) -> list[Batch]:
        self._positive(limit)
        predicate = Batch.status.not_in(TERMINAL)
        if upper is not None:
            predicate = and_(predicate, Batch.updated_at <= upper)
        if after is not None:
            predicate = and_(
                predicate,
                or_(
                    Batch.updated_at > after[0],
                    and_(Batch.updated_at == after[0], Batch.id > after[1]),
                ),
            )
        return list(
            await db.scalars(
                select(Batch)
                .where(predicate)
                .order_by(Batch.updated_at, Batch.id)
                .limit(limit)
            )
        )

    async def cleanup_candidates(
        self,
        db: AsyncSession,
        limit: int = 100,
        *,
        after: tuple[datetime, UUID] | None = None,
        upper: datetime | None = None,
    ) -> list[Batch]:
        self._positive(limit)
        predicate = and_(
            Batch.status.in_(TERMINAL), Batch.cleanup_status != Cleanup.COMPLETED
        )
        if upper is not None:
            predicate = and_(predicate, Batch.updated_at <= upper)
        if after is not None:
            predicate = and_(
                predicate,
                or_(
                    Batch.updated_at > after[0],
                    and_(Batch.updated_at == after[0], Batch.id > after[1]),
                ),
            )
        return list(
            await db.scalars(
                select(Batch)
                .where(predicate)
                .order_by(Batch.updated_at, Batch.id)
                .limit(limit)
            )
        )

    async def claim_cleanup(
        self,
        batch_id: UUID,
        lease_seconds: int,
        db: AsyncSession,
        *,
        observed_token: UUID | None = None,
        observed_deadline: datetime | None = None,
    ) -> CleanupClaim | None:
        self._positive(lease_seconds)
        available = Batch.cleanup_status.in_((Cleanup.PENDING, Cleanup.FAILED))
        if observed_token is not None and observed_deadline is not None:
            available = or_(
                available,
                and_(
                    Batch.cleanup_status == Cleanup.RUNNING,
                    Batch.cleanup_token == observed_token,
                    Batch.cleanup_deadline == observed_deadline,
                    Batch.cleanup_deadline <= func.clock_timestamp(),
                ),
            )
        token = uuid4()
        batch = await self._change(
            db,
            and_(
                Batch.id == batch_id,
                Batch.status.in_(TERMINAL),
                Batch.execution_token.is_(None),
                available,
            ),
            cleanup_status=Cleanup.RUNNING,
            cleanup_token=token,
            cleanup_deadline=func.clock_timestamp() + timedelta(seconds=lease_seconds),
            cleanup_error=None,
        )
        return (
            CleanupClaim(batch_id=batch_id, token=token) if batch is not None else None
        )

    async def renew_cleanup(
        self, claim: CleanupClaim, lease_seconds: int, db: AsyncSession
    ) -> bool:
        """An expired or replaced cleanup token cannot be revived."""
        self._positive(lease_seconds)
        return (
            await self._change(
                db,
                and_(
                    Batch.id == claim.batch_id,
                    Batch.status.in_(TERMINAL),
                    Batch.cleanup_status == Cleanup.RUNNING,
                    Batch.cleanup_token == claim.token,
                    Batch.cleanup_deadline > func.clock_timestamp(),
                ),
                cleanup_deadline=func.clock_timestamp()
                + timedelta(seconds=lease_seconds),
            )
            is not None
        )

    async def finish_cleanup(
        self, claim: CleanupClaim, db: AsyncSession, failure: BatchFailure | None = None
    ) -> bool:
        return (
            await self._change(
                db,
                and_(
                    Batch.id == claim.batch_id,
                    Batch.status.in_(TERMINAL),
                    Batch.cleanup_status == Cleanup.RUNNING,
                    Batch.cleanup_token == claim.token,
                    Batch.cleanup_deadline > func.clock_timestamp(),
                ),
                cleanup_status=Cleanup.FAILED if failure else Cleanup.COMPLETED,
                cleanup_token=None,
                cleanup_deadline=None,
                cleanup_error=failure.model_dump(mode="json") if failure else None,
            )
            is not None
        )

    @staticmethod
    def _positive(value: int) -> None:
        if value <= 0:
            raise ValueError("Operation limit must be positive")
