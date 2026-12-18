"""Fail-closed preflight for the dashboard template-release cutover.

The migration evaluates these read-only checks before any DDL or DML. Only an
empty database, or exactly one retained dashboard whose exact UUID is attested
out of band by the operator, may be cut over; every other instance or pending
Generic job refuses before any mutation and leaves the schema and rows intact.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Connection

DeliveryProgress = Literal["pending", "running", "terminal", "absent", "unavailable"]

TERMINAL_PROCESSING_STATUSES: frozenset[str] = frozenset({
    "completed",
    "failed",
})
TERMINAL_BATCH_STATUSES: frozenset[str] = frozenset({
    "completed",
    "failed",
    "cancelled",
    "expired",
})
CLEAR_DELIVERY_STATES: frozenset[str] = frozenset({"absent", "terminal"})


class TemplateCutoverRefused(RuntimeError):
    """Base refusal for every pre-mutation cutover fence."""


class UnexpectedDashboardInventory(TemplateCutoverRefused):
    """More than one dashboard row exists; no automatic replacement is allowed."""


class DisposableAttestationRequired(TemplateCutoverRefused):
    """A single retained dashboard exists without a matching operator attestation."""


class PendingGenericWork(TemplateCutoverRefused):
    """Pending or unverifiable Generic/batch work blocks the cutover."""


class IncompatibleReleaseProjection(TemplateCutoverRefused):
    """An installed release row conflicts with the registered projection."""


class IncompatibleDowngradeRefused(TemplateCutoverRefused):
    """Retained dashboards make the reversing revision lossy."""


@dataclass(frozen=True)
class Attestation:
    """Operator-supplied dashboard identity from the Alembic ``-x`` argument."""

    identifier: UUID | None = None
    supplied_value: str | None = None
    malformed_reason: str | None = None


@dataclass(frozen=True)
class DashboardInventoryRow:
    """Scalar inventory entry read before any mutation."""

    id: UUID
    name: str
    config: Any = None


@dataclass(frozen=True)
class ProcessingLogCandidate:
    """One legacy processing-log row inspected by the global job fence."""

    id: UUID
    dashboard_id: UUID | None
    status: str


@dataclass(frozen=True)
class IngestionBatchCandidate:
    """One managed-batch row inspected by the global job fence."""

    id: UUID
    dashboard_id: UUID | None
    status: str
    cleanup_status: str
    generation: int
    job_id: str


@dataclass(frozen=True)
class DeliveryProbes:
    """Synchronous delivery-classification seams for the queue fence."""

    legacy: Callable[[ProcessingLogCandidate], str]
    batch: Callable[[IngestionBatchCandidate], str]


def parse_attestation(entries: Sequence[str]) -> Attestation:
    """Parse ``attested_dashboard_id`` from Alembic ``-x`` entries.

    Unknown ``-x`` keys are ignored; a duplicate, empty or malformed value is
    recorded so a single retained dashboard refuses with the supplied value.
    """
    relevant = [
        item for item in entries if item.split("=", 1)[0] == "attested_dashboard_id"
    ]
    if not relevant:
        return Attestation()
    if len(relevant) > 1:
        return Attestation(
            supplied_value=", ".join(relevant),
            malformed_reason="duplicate attestation arguments",
        )
    raw = relevant[0]
    if "=" not in raw:
        return Attestation(
            supplied_value=raw,
            malformed_reason="attestation argument has no UUID value",
        )
    value = raw.split("=", 1)[1].strip()
    if not value:
        return Attestation(
            supplied_value="",
            malformed_reason="attestation value is empty",
        )
    try:
        identifier = UUID(value)
    except ValueError:
        return Attestation(
            supplied_value=value,
            malformed_reason="attestation value is not a valid UUID",
        )
    return Attestation(identifier=identifier, supplied_value=value)


def evaluate_preflight(
    inventory: Sequence[DashboardInventoryRow],
    attested_dashboard_id: UUID | None,
    *,
    supplied_value: str | None = None,
    malformed_reason: str | None = None,
) -> DashboardInventoryRow | None:
    """Apply the fail-closed dashboard inventory and attestation rules.

    Mode, name and seed shape never prove identity. A single row proceeds only
    when the supplied exact UUID equals its id; the returned row is the only
    row the cutover may delete.
    """
    if not inventory:
        return None
    if len(inventory) > 1:
        listed = ", ".join(f"id={row.id} name={row.name!r}" for row in inventory)
        raise UnexpectedDashboardInventory(
            "Refusing template cutover before any mutation: dashboard inventory "
            f"holds {len(inventory)} dashboards, only an empty database or one "
            f"attested disposable dashboard is allowed ({listed})"
        )
    row = inventory[0]
    if attested_dashboard_id is None:
        if malformed_reason is not None or supplied_value is not None:
            detail = (
                f"the attestation {supplied_value!r} is malformed: "
                f"{malformed_reason or 'not a valid UUID'}"
            )
        else:
            detail = (
                "no operator attestation was supplied "
                "(`-x attested_dashboard_id=<exact-uuid>`)"
            )
        raise DisposableAttestationRequired(
            "Unresolved identity finding: dashboard inventory holds exactly one "
            f"dashboard (id={row.id}, name={row.name!r}) and {detail}; refusing "
            "before any mutation. Name, seed shape and previous mode never prove "
            "identity."
        )
    if attested_dashboard_id != row.id:
        supplied = (
            supplied_value if supplied_value is not None else str(attested_dashboard_id)
        )
        raise DisposableAttestationRequired(
            "Unresolved identity finding: dashboard inventory holds one dashboard "
            f"(id={row.id}, name={row.name!r}) but the supplied attestation "
            f"{supplied!r} does not match that exact UUID; refusing before any "
            "mutation. Name, seed shape and previous mode never prove identity."
        )
    return row


def evaluate_job_fence(
    processing_logs: Sequence[ProcessingLogCandidate],
    ingestion_batches: Sequence[IngestionBatchCandidate],
) -> None:
    """Refuse any non-terminal Generic upload or managed batch row."""
    reasons: list[str] = []
    pending_logs = [
        log for log in processing_logs if log.status not in TERMINAL_PROCESSING_STATUSES
    ]
    if pending_logs:
        described = ", ".join(
            f"id={log.id} status={log.status!r} dashboard_id={log.dashboard_id}"
            for log in pending_logs
        )
        reasons.append(
            f"processing_logs holds {len(pending_logs)} non-terminal row(s): "
            f"{described}"
        )
    pending_batches = [
        batch
        for batch in ingestion_batches
        if batch.status not in TERMINAL_BATCH_STATUSES
    ]
    if pending_batches:
        described = ", ".join(
            f"id={batch.id} status={batch.status!r} dashboard_id={batch.dashboard_id}"
            for batch in pending_batches
        )
        reasons.append(
            f"ingestion_batches holds {len(pending_batches)} non-terminal "
            f"row(s): {described}"
        )
    unfinished_cleanup = [
        batch for batch in ingestion_batches if batch.cleanup_status != "completed"
    ]
    if unfinished_cleanup:
        described = ", ".join(
            f"id={batch.id} cleanup_status={batch.cleanup_status!r} "
            f"dashboard_id={batch.dashboard_id}"
            for batch in unfinished_cleanup
        )
        reasons.append(
            "ingestion_batches holds "
            f"{len(unfinished_cleanup)} row(s) whose cleanup is not completed: "
            f"{described}"
        )
    if reasons:
        raise PendingGenericWork(
            "Refusing template cutover before any mutation: pending work exists ("
            + "; ".join(reasons)
            + ")"
        )


def default_delivery_probes() -> DeliveryProbes:
    """Build the sealed queue helpers lazily, importing the broker only online."""
    from mkobi.core import task_queue

    def legacy(log: ProcessingLogCandidate) -> str:
        dashboard_id = str(log.dashboard_id) if log.dashboard_id is not None else ""
        return str(
            task_queue.legacy_delivery_status_sync(
                task_queue.legacy_job_id(str(log.id)),
                task_id=str(log.id),
                dashboard_id=dashboard_id,
            )
        )

    def batch(candidate: IngestionBatchCandidate) -> str:
        return str(
            task_queue.batch_delivery_status_sync(
                candidate.id, candidate.generation, candidate.job_id
            )
        )

    return DeliveryProbes(legacy=legacy, batch=batch)


def evaluate_delivery_fence(
    processing_logs: Sequence[ProcessingLogCandidate],
    ingestion_batches: Sequence[IngestionBatchCandidate],
    probes: DeliveryProbes,
) -> None:
    """Refuse pending, running, present or unverifiable queue deliveries."""
    if not processing_logs and not ingestion_batches:
        return
    reasons: list[str] = []
    for log in processing_logs:
        state = probes.legacy(log)
        if state not in CLEAR_DELIVERY_STATES:
            reasons.append(
                f"processing_log id={log.id} status={log.status!r} "
                f"dashboard_id={log.dashboard_id} delivery={state!r}"
            )
    for batch in ingestion_batches:
        state = probes.batch(batch)
        if state not in CLEAR_DELIVERY_STATES:
            reasons.append(
                f"ingestion_batch id={batch.id} status={batch.status!r} "
                f"dashboard_id={batch.dashboard_id} delivery={state!r}"
            )
    if reasons:
        raise PendingGenericWork(
            "Refusing template cutover before any mutation: queue delivery is "
            "pending or unverifiable (" + "; ".join(reasons) + ")"
        )


def _read_processing_logs(bind: Connection) -> tuple[ProcessingLogCandidate, ...]:
    rows = bind.execute(
        text("SELECT id, dashboard_id, status::text FROM processing_logs ORDER BY id")
    ).all()
    return tuple(
        ProcessingLogCandidate(id=row[0], dashboard_id=row[1], status=str(row[2]))
        for row in rows
    )


def _read_ingestion_batches(
    bind: Connection,
) -> tuple[IngestionBatchCandidate, ...]:
    rows = bind.execute(
        text(
            "SELECT id, dashboard_id, status::text, cleanup_status::text, "
            "generation, job_id FROM ingestion_batches ORDER BY id"
        )
    ).all()
    return tuple(
        IngestionBatchCandidate(
            id=row[0],
            dashboard_id=row[1],
            status=str(row[2]),
            cleanup_status=str(row[3]),
            generation=int(row[4]),
            job_id=str(row[5]),
        )
        for row in rows
    )


def run_cutover_preflight(
    bind: Connection,
    attested_dashboard_id: UUID | None,
    *,
    supplied_value: str | None = None,
    malformed_reason: str | None = None,
    delivery_probes: DeliveryProbes | None = None,
) -> UUID | None:
    """Evaluate every pre-mutation fence and return the dashboard id to delete.

    Takes ``ACCESS EXCLUSIVE`` on ``dashboards`` first so the inventory and the
    later delete are stable. All queries are scalar/metadata reads; no DDL or
    DML is issued here. The broker is contacted only when job-bearing rows
    exist, because zero rows carry no identity to correlate.
    """
    bind.execute(text("LOCK TABLE dashboards IN ACCESS EXCLUSIVE MODE"))
    inventory = tuple(
        DashboardInventoryRow(id=row[0], name=str(row[1]), config=row[2])
        for row in bind.execute(
            text("SELECT id, name, config FROM dashboards ORDER BY id")
        ).all()
    )
    decision = evaluate_preflight(
        inventory,
        attested_dashboard_id,
        supplied_value=supplied_value,
        malformed_reason=malformed_reason,
    )
    processing_logs = _read_processing_logs(bind)
    ingestion_batches = _read_ingestion_batches(bind)
    evaluate_job_fence(processing_logs, ingestion_batches)
    if processing_logs or ingestion_batches:
        evaluate_delivery_fence(
            processing_logs,
            ingestion_batches,
            delivery_probes or default_delivery_probes(),
        )
    return decision.id if decision is not None else None
