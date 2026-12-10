"""Managed upload stage ordering, per-attempt reset and the §8 overhead budget.

Plan 94 D9/§8 lives here, apart from ``test_batch_runtime_verification.py`` (which
measures verification-SQL counts, not stage overhead). The binding gates are the
deterministic ones: statements per execution ``B - A <= 2``, committed rows ``+0``,
extra status reads ``0`` and status payload ``<= +2 KB`` for an 11-member batch.
The wall-clock arm is a reported safety net, exactly as 349 §8 states -- a
sub-second fixture cannot resolve a small relative delta, so when its A/A control
is too noisy the timing arm is labelled inconclusive and the deterministic gates
decide.

Arm A here is the base revision's statement sequence: the *only* statement the
stage contract adds is the pre-publication ``finalizing`` marker, and every other
new instant rides a compare-and-set that already ran. So the paired comparison
runs the identical workload once with the marker enabled (arm B) and once with
``mark_finalizing_best_effort`` replaced by a no-op (arm A) -- structurally the
base revision -- measuring the added statement without mutating the shared tree.
"""

import gzip
import json
import statistics
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update

from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import FileExtensionEnum, IngestionBatchStatus as State
from mkobi.models.ingestion_batch import (
    MAX_BATCH_STAGE_SPANS,
    BatchCreateRequest,
    BatchInput,
    BatchMemberStatus,
    BatchStage,
    BatchStageSpan,
    BatchStatus,
)
from mkobi.services.ingestion_batch_service import observation
from mkobi.workers import ingestion_batch_worker as worker
from tests.dashboard_packages import test_batch_publication as publication
from tests.dashboard_packages.test_batch_preparation import input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row

package_env = publication.package_env
managed_case = publication.managed_case

# §8 gates (fixed before measuring).
STATEMENT_DELTA_LIMIT = 2
PAYLOAD_GROWTH_LIMIT_BYTES = 2048
STATUS_READ_SAMPLES = 30
# A/A control: if two identical passes differ by more than this median, the
# wall-clock arm cannot resolve the budget and is reported inconclusive.
AA_TIMING_NOISE_LIMIT_MS = 50.0


@contextmanager
def count_statements(maker: Any) -> Iterator[list[str]]:
    """Record every statement executed on the test engine's connections."""
    engine = maker.kw["bind"].sync_engine
    statements: list[str] = []

    def record(
        _connection: Any,
        _cursor: Any,
        statement: str,
        _parameters: Any,
        _context: Any,
        _executemany: bool,
    ) -> None:
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


async def _count_table_rows(maker: Any) -> tuple[int, int]:
    async with maker() as db:
        batches = await db.scalar(select(func.count()).select_from(IngestionBatch))
        members = await db.scalar(select(func.count()).select_from(IngestionBatchMember))
    return int(batches or 0), int(members or 0)


async def _provision_case(package_env, base_case, name: str):
    """A fresh activated Theiss dashboard on the shared test database."""
    maker, _actor, package_service = package_env
    _, service, _activated, config = base_case
    async with maker() as db:
        activated = await package_service.apply(
            "theiss", DashboardPackageApplyRequest(name=name), db
        )
        await db.commit()
    return maker, service, activated, config


async def _cleanup_case(case) -> None:
    maker, _service, activated, _config = case
    async with maker() as db:
        await db.execute(
            IngestionBatch.__table__.delete().where(
                IngestionBatch.context["dashboard_id"].astext
                == str(activated.dashboard_id)
            )
        )
        await db.commit()


@dataclass(frozen=True)
class RunMeasurement:
    """What one full worker execution cost: statements, rows and status reads."""

    statements: int
    batch_row_delta: int
    member_row_delta: int
    status_reads: int


async def _measure_run(case) -> RunMeasurement:
    """Admit one clean three-member batch, run the worker, measure it."""
    maker, _service, _activated, config = case
    batch = await publication.admit(case, [[source_row()] for _ in range(3)])
    before_batches, before_members = await _count_table_rows(maker)
    reads = {"n": 0}
    real_status = publication.IngestionBatchService.status

    async def counting_status(self, *args, **kwargs):
        reads["n"] += 1
        return await real_status(self, *args, **kwargs)

    publication.IngestionBatchService.status = counting_status
    try:
        with count_statements(maker) as statements:
            await worker.run_ingestion_batch(
                batch.id, batch.generation, maker=maker, config=config
            )
    finally:
        publication.IngestionBatchService.status = real_status
    after_batches, after_members = await _count_table_rows(maker)
    return RunMeasurement(
        statements=len(statements),
        batch_row_delta=after_batches - before_batches,
        member_row_delta=after_members - before_members,
        status_reads=reads["n"],
    )


async def _upload_and_finalize(case, batch) -> BatchStatus:
    """Upload every member of an admitted batch and finalize it to ``queued``."""
    maker, service, activated, _config = case
    async with maker() as db:
        for member, record in zip(batch.members, (source_row(),), strict=False):
            payload = gzip.compress(input_bytes([record]))

            async def chunks(data=payload):
                for offset in range(0, len(data), 8192):
                    yield data[offset : offset + 8192]

            await service.upload_member(
                activated.dashboard_id,
                batch.id,
                member.id,
                chunks(),
                "application/gzip",
                db,
            )
        return await service.finalize(activated.dashboard_id, batch.id, db)


async def test_stage_order_admitting_queued_preparing_finalizing_completed(
    managed_case, monkeypatch
):
    """One real execution drives admitting -> queued -> preparing -> finalizing -> completed."""
    maker, service, activated, _config = managed_case
    async with maker() as db:
        created = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(filename="stage0.csv.gz", extension=FileExtensionEnum.CSV_GZ),
                )
            ),
            db,
        )
    assert created.stage is BatchStage.ADMITTING
    assert created.created_at is not None and created.attempts == 0
    assert [span.stage for span in created.stages] == [BatchStage.ADMITTING]
    assert created.stages[-1].ended_at is None

    finalized = await _upload_and_finalize(managed_case, created)
    assert finalized.status == State.QUEUED
    assert finalized.stage is BatchStage.QUEUED and finalized.stage_started_at is not None
    assert [span.stage for span in finalized.stages] == [
        BatchStage.ADMITTING,
        BatchStage.QUEUED,
    ]
    assert finalized.stages[-1].ended_at is None

    captured: dict[str, BatchStatus] = {}
    original_record = IngestionBatchRepository.record_prepared_member
    original_detect = worker.detect_append_overlap

    async def record_prepared(
        self, claim, member_id, preparation, db, *, final_member=False
    ):
        if "preparing" not in captured:
            captured["preparing"] = await publication.status_of(managed_case, created.id)
        return await original_record(
            self, claim, member_id, preparation, db, final_member=final_member
        )

    async def detect(*args, **kwargs):
        captured["finalizing"] = await publication.status_of(managed_case, created.id)
        return await original_detect(*args, **kwargs)

    monkeypatch.setattr(
        IngestionBatchRepository, "record_prepared_member", record_prepared
    )
    monkeypatch.setattr(worker, "detect_append_overlap", detect)
    completed = await publication.run(managed_case, created)

    preparing = captured["preparing"]
    assert preparing.status == State.PREPARING and preparing.stage is BatchStage.PREPARING
    assert any(m.preparing_started_at is not None for m in preparing.members)

    finalizing = captured["finalizing"]
    assert finalizing.status == State.PREPARING
    assert finalizing.stage is BatchStage.FINALIZING
    assert finalizing.stage_started_at is not None

    assert completed.status == State.COMPLETED and completed.attempts == 1
    assert completed.stage is None and completed.stage_started_at is None
    assert completed.finished_at is not None
    assert [span.stage for span in completed.stages] == [
        BatchStage.ADMITTING,
        BatchStage.QUEUED,
        BatchStage.PREPARING,
        BatchStage.FINALIZING,
    ]
    # A terminal batch has no open span: the last one ends at ``finished_at``.
    assert all(span.ended_at is not None for span in completed.stages)
    assert completed.stages[-1].ended_at == completed.finished_at
    assert all(m.prepared_at is not None for m in completed.members)


async def test_per_attempt_reset_after_revoke_and_redeliver(managed_case):
    """A redelivered attempt resets prep/finalizing instants and keeps the pause."""
    maker, _service, _activated, config = managed_case
    batch = await publication.admit(managed_case, [[source_row()], [source_row()]])
    repo = IngestionBatchRepository()

    async with maker() as db:
        claim = await repo.claim_execution(batch.id, 1, config.managed_batch, db)
        assert claim is not None
        await db.commit()

    marker = datetime.now(UTC) - timedelta(seconds=30)
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == batch.id)
            .values(
                preparation_completed_at=marker,
                finalizing_started_at=marker,
                confirmation_started_at=marker,
                # Expire the lease so the reconciler-style revoke matches.
                lease_deadline=func.clock_timestamp() - timedelta(seconds=1),
            )
        )
        await db.commit()

    async with maker() as db:
        row = await repo.get(batch.id, db)
        assert row is not None
        revoked = await repo.revoke_and_redeliver(
            observation(row), config.managed_batch, db
        )
        assert revoked is True
        await db.commit()

    async with maker() as db:
        row = await repo.get(batch.id, db)
        assert row is not None
        assert row.status == State.QUEUED and row.generation == 2
        assert row.preparation_completed_at is None
        assert row.finalizing_started_at is None
        # The pause survives so its duration stays measurable across the retry.
        assert row.confirmation_started_at == marker
        # The queue instant is reset to this attempt's own start.
        assert row.queued_at is not None and row.queued_at > marker


def test_legacy_payload_without_stage_keys_validates():
    """An older payload with none of the new keys still validates unchanged."""
    now = datetime.now(UTC)
    legacy = BatchStatus(
        id=uuid4(),
        dashboard_id=uuid4(),
        generation=1,
        status="preparing",
        members=(
            {
                "id": uuid4(),
                "ordinal": 0,
                "filename": "a.csv",
                "extension": "csv",
                "status": "uploaded",
            },
        ),
        uploaded_members=1,
        prepared_members=0,
        progress=49,
        cleanup_status="pending",
        server_time=now,
    )
    assert legacy.stage is None and legacy.stage_started_at is None
    assert legacy.stages == ()
    assert legacy.created_at is None and legacy.finished_at is None
    assert legacy.attempts is None
    assert legacy.members[0].preparing_started_at is None
    assert legacy.members[0].prepared_at is None
    for name in (
        "stage",
        "stage_started_at",
        "stages",
        "created_at",
        "finished_at",
        "attempts",
    ):
        assert BatchStatus.model_fields[name].is_required() is False


def test_stage_and_member_invariants_are_tolerant_and_total():
    """The validator enforces the stage invariants without rejecting legacy rows."""
    from pydantic import ValidationError

    now = datetime.now(UTC)
    base = {
        "id": uuid4(),
        "dashboard_id": uuid4(),
        "generation": 1,
        "status": "preparing",
        "members": (),
        "uploaded_members": 0,
        "prepared_members": 0,
        "progress": 0,
        "cleanup_status": "pending",
        "server_time": now,
    }

    with pytest.raises(ValidationError):
        BatchStatus(**base, stage=BatchStage.PREPARING)
    with pytest.raises(ValidationError):
        BatchStatus(**base, stage_started_at=now)
    with pytest.raises(ValidationError):
        BatchStatus(
            **{**base, "status": "completed"},
            stage=BatchStage.PREPARING,
            stage_started_at=now,
        )
    open_span = BatchStageSpan(stage=BatchStage.PREPARING, started_at=now)
    with pytest.raises(ValidationError):
        BatchStatus(
            **base,
            stage=BatchStage.PREPARING,
            stage_started_at=now,
            stages=(open_span, open_span),
        )
    with pytest.raises(ValidationError):
        BatchStatus(
            **base,
            stage=BatchStage.PREPARING,
            stage_started_at=now,
            stages=(
                BatchStageSpan(stage=BatchStage.PREPARING, started_at=now),
                BatchStageSpan(
                    stage=BatchStage.QUEUED, started_at=now - timedelta(seconds=1)
                ),
            ),
        )
    assert MAX_BATCH_STAGE_SPANS == 8
    with pytest.raises(ValidationError):
        BatchMemberStatus(
            id=uuid4(),
            ordinal=0,
            filename="a.csv",
            extension="csv",
            status="uploaded",
            prepared_at=now,
        )


async def test_stage_overhead_adds_at_most_two_statements(managed_case, package_env):
    """Deterministic §8 gates: marker ≤ 2 statements, +0 rows, 0 extra status reads."""
    enabled_case = await _provision_case(package_env, managed_case, "Stage B enabled")
    disabled_case = await _provision_case(package_env, managed_case, "Stage A disabled")
    control_case = await _provision_case(package_env, managed_case, "Stage A control")
    original_marker = worker.mark_finalizing_best_effort
    try:
        arm_b = await _measure_run(enabled_case)

        async def no_marker(*_args, **_kwargs) -> None:
            return None

        worker.mark_finalizing_best_effort = no_marker
        arm_a = await _measure_run(disabled_case)
        control = await _measure_run(control_case)
        worker.mark_finalizing_best_effort = original_marker

        # A/A control: two identical disabled passes must agree exactly.
        assert arm_a.statements == control.statements
        delta = arm_b.statements - arm_a.statements
        assert 0 <= delta <= STATEMENT_DELTA_LIMIT, (
            f"stage marker added {delta} statements (budget {STATEMENT_DELTA_LIMIT}); "
            f"B={arm_b.statements} A={arm_a.statements}"
        )
        # The stage machinery commits no new batch or member row, and the run
        # path performs no status read (no per-row and no per-poll work).
        assert (arm_b.batch_row_delta, arm_b.member_row_delta) == (0, 0)
        assert arm_b.status_reads == 0
    finally:
        worker.mark_finalizing_best_effort = original_marker
        for case in (enabled_case, disabled_case, control_case):
            await _cleanup_case(case)


async def test_status_payload_growth_is_bounded_for_eleven_members():
    """The new fields add at most 2 KB to an 11-member status document."""
    now = datetime.now(UTC)
    stages = tuple(
        BatchStageSpan(
            stage=stage,
            started_at=now - timedelta(seconds=60 - 10 * index),
            ended_at=None if index == 4 else now - timedelta(seconds=50 - 10 * index),
        )
        for index, stage in enumerate(
            (
                BatchStage.ADMITTING,
                BatchStage.QUEUED,
                BatchStage.PREPARING,
                BatchStage.AWAITING_CONFIRMATION,
                BatchStage.FINALIZING,
            )
        )
    )
    members = tuple(
        BatchMemberStatus(
            id=uuid4(),
            ordinal=index,
            filename=f"member-{index}.csv",
            extension="csv",
            status="prepared",
            preparing_started_at=now - timedelta(seconds=20),
            prepared_at=now - timedelta(seconds=10),
        )
        for index in range(11)
    )
    status = BatchStatus(
        id=uuid4(),
        dashboard_id=uuid4(),
        generation=1,
        status="preparing",
        members=members,
        uploaded_members=11,
        prepared_members=11,
        progress=99,
        cleanup_status="pending",
        server_time=now,
        created_at=now - timedelta(minutes=5),
        stage=BatchStage.FINALIZING,
        stage_started_at=now - timedelta(seconds=10),
        stages=stages,
        attempts=2,
    )
    new_bytes = len(status.model_dump_json())
    legacy = status.model_dump(mode="json")
    for key in ("created_at", "stage", "stage_started_at", "stages", "attempts"):
        legacy.pop(key)
    for member in legacy["members"]:
        member.pop("preparing_started_at")
        member.pop("prepared_at")
    growth = new_bytes - len(json.dumps(legacy))
    assert growth <= PAYLOAD_GROWTH_LIMIT_BYTES, (
        f"payload grew by {growth} bytes (budget {PAYLOAD_GROWTH_LIMIT_BYTES})"
    )


async def test_status_read_latency_is_a_reported_safety_net(managed_case):
    """≥ 30 status reads; report p95 and A/A noise, gate only a sane ceiling.

    Per 349 §8 the deterministic statement/rows/reads/payload gates decide the
    budget; wall-clock is a safety net. If the A/A control is noisier than its
    bound the timing arm is labelled inconclusive.
    """
    maker, _service, _activated, config = managed_case
    batch = await publication.admit(managed_case, [[source_row()] for _ in range(3)])
    await worker.run_ingestion_batch(
        batch.id, batch.generation, maker=maker, config=config
    )

    async def p95_pass() -> float:
        samples: list[float] = []
        for _ in range(STATUS_READ_SAMPLES):
            start = time.perf_counter()
            await publication.status_of(managed_case, batch.id)
            samples.append((time.perf_counter() - start) * 1000.0)
        return statistics.quantiles(samples, n=20)[-1]

    first = await p95_pass()
    second = await p95_pass()
    paired_delta = abs(first - second)
    assert first < 500.0, f"status p95 {first:.2f} ms exceeds the sanity ceiling"
    if paired_delta > AA_TIMING_NOISE_LIMIT_MS:
        pytest.skip(
            "timing arm inconclusive: A/A p95 delta "
            f"{paired_delta:.2f} ms > {AA_TIMING_NOISE_LIMIT_MS} ms; "
            f"p95={first:.2f}/{second:.2f} ms (deterministic gates decide)"
        )
    assert paired_delta <= AA_TIMING_NOISE_LIMIT_MS
