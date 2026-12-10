"""Ordered, correlated managed upload stage events on the existing JSON sink.

Task 352 / plan 94 D8. One ``managed_batch_stage`` record is emitted per seam:
the accepted member write (API service), ``queued``/``claimed``/``member_prepared``
/``confirmation_required``/``confirmed``/``settled`` (repository transitions) and
``preparation_completed``/``finalizing_started``/``publication_committed`` (worker
seams that own the in-process duration). Every record is correlated by
``batch_id``, ``generation`` and ``attempt``, and execution-scoped records also
carry ``execution_token``; there is no request id anywhere in the API tier, so
none is invented here.

The assertions read the production ``JSONFormatter`` output, not the raw
``LogRecord``, so what is pinned is the deployed document. Volume is pinned to
plan 94's bound: at most ``2 + member_count`` structural records per attempt
(``queued``, ``claimed`` and one per prepared member) plus at most four bounded
boundary/terminal records, and nothing at all from the status path or a heartbeat
lease renewal.
"""

import json
import logging
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

from sqlalchemy import func, update

from mkobi.core.logging_config import JSONFormatter
from mkobi.db.models.ingestion_batch import IngestionBatch
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.enums import ErrorCode, IngestionBatchStatus as State
from mkobi.services.ingestion_batch_service import observation
from mkobi.utils.exceptions import AppException
from mkobi.workers import ingestion_batch_worker as worker
from tests.dashboard_packages import (
    test_batch_publication as publication,
    test_batch_stage_timing as timing,
)
from tests.dashboard_packages.test_theiss_preprocessing import source_row

managed_case = publication.managed_case
# ``managed_case`` depends on this fixture by name, so the name must exist in this
# module's namespace as well (the same aliasing the stage-timing module uses).
package_env = publication.package_env

STAGE_MESSAGE = "managed_batch_stage"

#: The loggers that emit stage records. ``mkobi.*`` loggers run with
#: ``propagate=False`` under the deployed configuration, so a collector is
#: attached to the emitting logger (the project's established capture pattern).
STAGE_LOGGERS = (
    "mkobi.db.repositories.ingestion_batch_repo",
    "mkobi.services.ingestion_batch_service",
    "mkobi.workers.ingestion_batch_worker",
)

#: Plan 94 addendum: ``2 + member_count`` structural records per attempt, plus a
#: bounded amount of boundary and terminal evidence.
ATTEMPT_STRUCTURE = frozenset({"queued", "claimed", "member_prepared"})
BOUNDARY_ALLOWANCE = 4

#: The formatter's own fields; an ``extra`` key must never replace one of them.
#: ``taskName`` is a ``LogRecord`` attribute on Python 3.12+ that the formatter's
#: exclusion list does not name, so it also reaches every rendered document.
FORMATTER_KEYS = frozenset({
    "timestamp",
    "level",
    "service",
    "logger",
    "message",
    "module",
    "function",
    "taskName",
})

#: Every key a stage record may carry. A field outside this set is a regression
#: (a filename, a path or an unbounded payload sneaking into the record).
BOUNDED_KEYS = frozenset({
    "stage",
    "batch_id",
    "generation",
    "attempt",
    "execution_token",
    "member_id",
    "ordinal",
    "compressed_bytes",
    "duration_ms",
    "source_rows",
    "eligible_rows",
    "aggregate_rows",
    "expanded_bytes",
    "intermediate_bytes",
    "prepared_members",
    "queued_wait_ms",
    "revision",
    "overlap_ms",
    "store_ms",
    "options_ms",
    "overlap_level",
    "incoming",
    "matching",
    "identical",
    "status",
    "error_code",
})


@contextmanager
def captured_stage_events() -> Iterator[list[dict[str, Any]]]:
    """Collect stage records formatted exactly as the deployed sink renders them."""
    formatter = JSONFormatter()
    events: list[dict[str, Any]] = []

    class _Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.getMessage() != STAGE_MESSAGE:
                return
            events.append(json.loads(formatter.format(record)))

    attached: list[tuple[logging.Logger, logging.Handler, int, bool]] = []
    for name in STAGE_LOGGERS:
        logger = logging.getLogger(name)
        handler = _Collector(level=logging.INFO)
        attached.append((logger, handler, logger.level, logger.disabled))
        logger.setLevel(logging.INFO)
        # The application's logging setup can leave an existing logger disabled,
        # and a disabled logger drops records before any handler runs.
        logger.disabled = False
        logger.addHandler(handler)
    try:
        yield events
    finally:
        for logger, handler, level, disabled in attached:
            logger.removeHandler(handler)
            logger.setLevel(level)
            logger.disabled = disabled


def stages(events: list[dict[str, Any]]) -> list[str]:
    """The ordered ``stage`` vocabulary of one captured trace."""
    return [event["stage"] for event in events]


def assert_bounded(events: list[dict[str, Any]]) -> None:
    """Every record is a stage record carrying only the bounded field set."""
    for event in events:
        assert event["message"] == STAGE_MESSAGE
        assert set(event) <= FORMATTER_KEYS | BOUNDED_KEYS, sorted(set(event))
        assert event["stage"] in ATTEMPT_STRUCTURE | {
            "member_uploaded",
            "preparation_completed",
            "finalizing_started",
            "publication_committed",
            "confirmation_required",
            "confirmed",
            "settled",
        }
        # The severity field the sink wrote is untouched by any extra key.
        assert event["level"] == "INFO"
        assert event["service"] == "mkobi"


def assert_volume(events: list[dict[str, Any]], members: int) -> None:
    """The plan 94 bound: 2 + member count structural records, plus allowance.

    The accepted-member record belongs to the admission lane, not to an attempt,
    so it is bounded separately at one per member and excluded from the attempt
    total.
    """
    counted = Counter(stages(events))
    structural = sum(
        count for stage, count in counted.items() if stage in ATTEMPT_STRUCTURE
    )
    assert structural <= 2 + members, counted
    assert counted["claimed"] == 1, counted
    assert counted["member_prepared"] == members, counted
    assert counted["member_uploaded"] <= members, counted
    attempted = len(events) - counted["member_uploaded"]
    assert attempted <= 2 + members + BOUNDARY_ALLOWANCE, counted


async def test_ordered_success_trace_is_correlated_and_bounded(managed_case):
    """One admission and one attempt read in order under one batch correlation."""
    with captured_stage_events() as events:
        batch = await publication.admit(managed_case, [[source_row()], [source_row()]])
        uploaded = list(events)
        events.clear()
        completed = await publication.run(managed_case, batch)
        attempt = list(events)
        events.clear()
        for _ in range(3):
            await publication.status_of(managed_case, batch.id)
        polled = list(events)

    assert completed.status == State.COMPLETED
    assert_bounded(uploaded)
    assert_bounded(attempt)

    # Admission: one record per accepted member write, then the queue start.
    # The upload path has no execution yet, so no token and attempt zero.
    assert stages(uploaded) == ["member_uploaded", "member_uploaded", "queued"]
    assert [event["ordinal"] for event in uploaded[:2]] == [0, 1]
    assert all(event["batch_id"] == str(batch.id) for event in uploaded)
    assert all(event["generation"] == batch.generation for event in uploaded)
    assert all(event["attempt"] == 0 for event in uploaded)
    assert all(isinstance(event["compressed_bytes"], int) for event in uploaded[:2])
    assert all(event["duration_ms"] >= 0 for event in uploaded[:2])
    assert all("execution_token" not in event for event in uploaded)

    # The attempt: each seam exactly once, in lifecycle order.
    assert stages(attempt) == [
        "claimed",
        "member_prepared",
        "member_prepared",
        "preparation_completed",
        "finalizing_started",
        "publication_committed",
    ]
    assert [
        event["ordinal"] for event in attempt if event["stage"] == "member_prepared"
    ] == [
        0,
        1,
    ]
    # One correlation for the whole attempt, and the token every execution-scoped
    # record carries is the same execution.
    assert {event["batch_id"] for event in attempt} == {str(batch.id)}
    assert {event["generation"] for event in attempt} == {batch.generation}
    assert {event["attempt"] for event in attempt} == {1}
    assert len({event["execution_token"] for event in attempt}) == 1
    # Measured, never reconstructed: the queue wait and every substep duration
    # are reported as non-negative milliseconds.
    assert attempt[0]["queued_wait_ms"] >= 0
    assert all(
        event["duration_ms"] >= 0
        for event in attempt
        if event["stage"] in {"member_prepared", "preparation_completed"}
    )
    committed = attempt[-1]
    assert committed["revision"] == 1
    assert committed["overlap_ms"] >= 0
    assert committed["store_ms"] >= 0
    assert committed["options_ms"] >= 0
    assert committed["aggregate_rows"] > 0
    assert_volume(attempt, len(batch.members))

    # The status path logs nothing: polling is bounded by the client contract and
    # must never produce per-poll records.
    assert polled == [], stages(polled)


async def test_failure_and_retry_keep_order_ownership_and_reason(
    managed_case, monkeypatch
):
    """A failed attempt settles with its reason; the redelivered attempt follows."""
    maker, _service, _activated, config = managed_case
    with captured_stage_events() as events:
        failing = await publication.admit(managed_case, [[source_row()]])
        events.clear()

        async def refuse_publication(*_args: Any, **_kwargs: Any) -> None:
            raise AppException(
                ErrorCode.PROCESSING_FAILED, detail="injected publication failure"
            )

        with monkeypatch.context() as scoped:
            scoped.setattr(worker, "store_prepared", refuse_publication)
            failed = await publication.run(managed_case, failing)
        failed_attempt = list(events)
        events.clear()

        assert failed.status == State.FAILED
        assert_bounded(failed_attempt)
        assert stages(failed_attempt) == [
            "claimed",
            "member_prepared",
            "preparation_completed",
            "finalizing_started",
            "settled",
        ]
        settled = failed_attempt[-1]
        assert settled["status"] == State.FAILED.value
        assert settled["error_code"] == ErrorCode.PROCESSING_FAILED.value
        assert settled["duration_ms"] >= 0
        assert settled["execution_token"] == failed_attempt[0]["execution_token"]
        assert_volume(failed_attempt, len(failing.members))

        # A retry is a redelivery under a new generation: the reconciler's revoke
        # records the fresh queue start, then the next attempt owns the batch.
        retry = await publication.admit(managed_case, [[source_row()]])
        events.clear()
        repo = IngestionBatchRepository()
        async with maker() as db:
            first = await repo.claim_execution(
                retry.id, retry.generation, config.managed_batch, db
            )
            await db.commit()
        assert first is not None
        # A heartbeat renewal is a lease write, not a stage: it must log nothing.
        async with maker() as db:
            for _ in range(3):
                assert await repo.renew_execution(
                    first, config.managed_batch.execution_lease_seconds, db
                )
            await db.commit()
        assert stages(events) == ["claimed"], "a heartbeat renewal logged an event"
        events.clear()

        async with maker() as db:
            await db.execute(
                update(IngestionBatch)
                .where(IngestionBatch.id == retry.id)
                .values(lease_deadline=func.clock_timestamp() - timedelta(seconds=1))
            )
            await db.commit()
        async with maker() as db:
            stale = await repo.get(retry.id, db)
            assert stale is not None
            assert await repo.revoke_and_redeliver(
                observation(stale), config.managed_batch, db
            )
            await db.commit()
        assert stages(events) == ["queued"]
        assert events[0]["generation"] == retry.generation + 1
        assert events[0]["attempt"] == 1
        redelivered = events[0]
        events.clear()

        fresh = await publication.status_of(managed_case, retry.id)
        completed = await publication.run(managed_case, fresh)
        retried_attempt = list(events)

    assert completed.status == State.COMPLETED
    assert_bounded(retried_attempt)
    assert stages(retried_attempt) == [
        "claimed",
        "member_prepared",
        "preparation_completed",
        "finalizing_started",
        "publication_committed",
    ]
    # The second attempt is a distinct execution of a distinct generation, with
    # its own token: a redelivered attempt never inherits the revoked claim.
    assert {event["generation"] for event in retried_attempt} == {
        redelivered["generation"]
    }
    assert {event["attempt"] for event in retried_attempt} == {2}
    second_token = {event["execution_token"] for event in retried_attempt}
    assert len(second_token) == 1
    assert second_token != {str(first.token)}
    assert_volume(retried_attempt, len(fresh.members))


async def test_logging_adds_no_statement_and_no_status_read(managed_case, package_env):
    """The same run with the events emitted costs identically to without them.

    Task 350's statement counter (`test_batch_stage_timing.count_statements`) is
    reused: the paired runs are the same three-member workload, one with the stage
    loggers enabled so every seam emits its record and one where they stay at the
    deployment's disabled state. Statement count and status reads must not move.
    """
    logged_case = await timing._provision_case(
        package_env, managed_case, "Stage events logged"
    )
    quiet_case = await timing._provision_case(
        package_env, managed_case, "Stage events quiet"
    )
    try:
        with captured_stage_events() as events:
            logged = await timing._measure_run(logged_case)
        assert stages(events), "the measured run emitted no stage record"

        quiet = await timing._measure_run(quiet_case)
        assert logged.statements == quiet.statements, (
            f"logging added {logged.statements - quiet.statements} statements"
        )
        assert logged.status_reads == quiet.status_reads == 0
        assert (logged.batch_row_delta, logged.member_row_delta) == (0, 0)
        # The measured run covers the admission lane and the whole attempt.
        assert Counter(stages(events))["member_uploaded"] == 3
        assert_volume(events, 3)
    finally:
        for case in (logged_case, quiet_case):
            await timing._cleanup_case(case)
