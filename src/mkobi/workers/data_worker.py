"""RQ worker tasks for background data processing.

Contains functions that are executed by RQ workers in separate processes.
These functions handle CSV processing, status updates, and database operations.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, UTC
from enum import StrEnum
from pathlib import Path
from typing import Any, NamedTuple

from uuid import UUID

import polars as pl
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.data.loaders.loader import CSVLoader
from mkobi.data.loaders.validator import DataValidator
from mkobi.data.processing.transformations import (
    _add_computed_fields,
    apply_transformations,
    calculate_aggregations,
)
from mkobi.config import Settings, get_config
from mkobi.core.reconciler_lease import ReconcilerLease, ReconcilerStatus
from mkobi.core.task_queue import legacy_delivery_status, legacy_job_id
from mkobi.db.advisory_lock import acquire_dashboard_rebuild_lock, is_lock_timeout_error
from mkobi.db.models.graphs import Graph
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.session import get_session
from mkobi.models.data import LoaderConfig, ProcessingConfig
from mkobi.models.enums import (
    ErrorCode,
    LeaseAcquisitionResult,
    ProcessingStatus,
    ReconcilerLeaseState,
    ReconcilerOperation,
)

from mkobi.services.file_cleanup import CleanupResult, cleanup_stale_temp_files
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# Default timeout for stale processing logs (in minutes)
DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES = 5

# ``processing_logs.message`` is declared ``String(1000)``
# (``db/models/processing_logs.py``). A validation-warning summary appended to
# the completion sentence must fit that column, so the composed message is
# capped at this length.
PROCESSING_LOG_MESSAGE_MAX_LENGTH = 1000

# ``processing_logs.detail`` is declared ``String(1000)``
# (``db/models/processing_logs.py``). It carries the structured, client-facing
# detail for a failure (the skipped chart names); a composed detail is capped at
# this length so it always fits the column.
PROCESSING_LOG_DETAIL_MAX_LENGTH = 1000

# Separates the completion sentence a client renders from the validation-warning
# summary appended after it. Chosen so a reader -- or a test -- can always tell
# where the sentence ends and the warnings begin.
_WARNING_SUMMARY_SEPARATOR = " | Warnings: "

# Appended when a warning summary does not fit the remaining budget. Its
# presence tells a reader the summary is shortened, not merely short.
_TRUNCATION_MARKER = "...[truncated]"

# The statuses a worker may claim on entry. ``QUEUED`` is what the acceptance
# path commits; ``UPLOADED`` is the pre-queue state that direct-call callers and
# pre-deployment rows still carry. Accepting both keeps a direct caller that
# seeds its own row working, while a row another actor has already settled or
# claimed is never processed a second time (DP-201).
CLAIMABLE_PROCESSING_STATUSES: tuple[ProcessingStatus, ...] = (
    ProcessingStatus.QUEUED,
    ProcessingStatus.UPLOADED,
)

# Grace between an upload's acceptance and the settlement sweep's first look at
# its ``QUEUED`` row. A submission's transport can be slow, so a row younger
# than this may still be about to publish its job; settling it earlier would
# fail work that is merely in flight. This is the delivery lifecycle's own
# bound and deliberately not ``MANAGED_DELIVERY_GRACE_SECONDS``, which measures
# the managed publication deadline instead.
LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS = 300

# Bound on the candidates one settlement tick inspects. The scan is ordered by
# the existing ``(status, started_at)`` index so the oldest candidates are
# always the ones examined, and the bound keeps a large backlog from turning one
# tick into an unbounded broker round-trip loop.
LEGACY_DELIVERY_SETTLEMENT_SCAN_LIMIT = 100

# Fixed, client-facing sentences for a settled legacy delivery. The row fails
# because its job can never run, not because of anything in the file, so the
# message names the class and the detail tells the operator what to do. Neither
# is composed from raw exception text.
LEGACY_DELIVERY_SETTLEMENT_MESSAGE = (
    "Processing failed: the queued upload was never delivered to a worker"
)
LEGACY_DELIVERY_SETTLEMENT_DETAIL = (
    "The upload was accepted but its background job is missing or already "
    "finished unsuccessfully, so this run can never complete. Upload the file "
    "again to retry."
)


class ClaimOutcome(StrEnum):
    """Outcome of the worker's entry transition into ``PROCESSING``.

    ``CLAIMED`` is the only outcome that permits processing: the row carried a
    claimable status and this run moved it to ``PROCESSING``. ``LOST`` means the
    row exists but another actor already settled or claimed it, and ``MISSING``
    means there is no row at all. Both non-claiming outcomes leave the row
    exactly as it was -- a missing row is never created or resurrected -- and the
    run returns before it mutates aggregates, rebuilds options or removes the
    accepted file.
    """

    CLAIMED = "claimed"
    LOST = "lost"
    MISSING = "missing"


def _map_processing_error_to_code(error: BaseException) -> str:
    """Map a processing exception to an ``ErrorCode`` string.

    Accepts ``BaseException`` because the worker's failure handlers catch
    ``BaseException`` (to reclaim the input file on cancellation) and still
    classify the caught value. The body reads only ``code``/``isinstance``, both
    defined on ``BaseException``.

    Classification is type-first, never text-first (DP-209): every known failure
    site now raises a typed ``AppException``, so the code that site decided is
    the code reported here. A rebuild that contended for the dashboard's
    exclusion and timed out is reported as in-progress rather than failed. Any
    other code-less exception -- a driver error, a Polars fault, a bare
    ``ValueError`` -- degrades to the single generic ``PROCESSING_FAILED``
    fallback; a missing input file is the one typed ``isinstance`` special case.
    No substring table over exception text remains.

    Args:
        error: The exception that occurred during processing.

    Returns:
        str: Error code string for error classification.
    """
    # Type-first: an exception carrying a usable ErrorCode is classified by it.
    code = getattr(error, "code", None)
    if isinstance(code, ErrorCode):
        return str(code.value)
    if isinstance(code, str):
        try:
            return str(ErrorCode(code).value)
        except ValueError:
            pass

    # Must come first among code-less exceptions: classification must not depend
    # on the driver's message text, and "another rebuild holds this dashboard"
    # is in-progress, not failed.
    if is_lock_timeout_error(error):
        return str(ErrorCode.PROCESSING_IN_PROGRESS.value)

    # A missing input file is a typed structural case, not text matching.
    if isinstance(error, FileNotFoundError):
        return str(ErrorCode.FILE_UPLOAD_ERROR.value)

    # One generic contextual fallback for every other code-less exception.
    return str(ErrorCode.PROCESSING_FAILED.value)


# Fixed, class-level sentences for the durable ``processing_logs.message`` on a
# failure. The raw exception text is never written here: it can carry a file
# path, a host, or a query, which would become permanent, queryable data. The
# machine-readable class goes in ``ProcessingLog.error_code``; the full text
# stays in the operator log (``logger.exception`` at each failure site).
_FAILURE_MESSAGE_BY_CODE: dict[ErrorCode, str] = {
    ErrorCode.PERMISSION_DENIED: "Processing failed: dashboard does not accept legacy uploads",
    ErrorCode.PROCESSING_FAILED: "Processing failed",
    ErrorCode.PROCESSING_EMPTY_SELECTION: "Processing failed: no aggregates produced for one or more charts",
    ErrorCode.PROCESSING_IN_PROGRESS: "Processing failed: another run holds the dashboard",
    ErrorCode.VALIDATION_ERROR: "Processing failed: validation error",
    ErrorCode.FILE_UPLOAD_ERROR: "Processing failed: upload file not found",
    ErrorCode.FILE_PROCESSING_ERROR: "Processing failed: could not read the upload",
    ErrorCode.FILE_TOO_LARGE: "Processing failed: file too large",
    ErrorCode.INVALID_FILE_TYPE: "Processing failed: the upload is not a supported file type",
    ErrorCode.NOT_FOUND: "Processing failed: processing log not found",
}
_DEFAULT_FAILURE_MESSAGE = "Processing failed"


def _durable_failure_message(error: BaseException) -> str:
    """Return the fixed durable message for a processing failure.

    The message names the failure class and never reproduces the exception's
    text. The machine-readable class is written separately to
    ``ProcessingLog.error_code`` via :func:`_map_processing_error_to_code`.

    Args:
        error: The exception that occurred during processing.

    Returns:
        str: A fixed sentence for ``processing_logs.message``.
    """
    code = _map_processing_error_to_code(error)
    try:
        return _FAILURE_MESSAGE_BY_CODE[ErrorCode(code)]
    except ValueError:
        return _DEFAULT_FAILURE_MESSAGE
    except KeyError:
        # A code with no class-specific sentence (e.g. INTERNAL_ERROR for a
        # server-side policy refusal) keeps the generic sentence. Raising here
        # would replace the run's real failure with a compensation-path crash.
        return _DEFAULT_FAILURE_MESSAGE


def _compose_completion_message(
    completion_sentence: str,
    warnings_summary: str,
    *,
    max_length: int = PROCESSING_LOG_MESSAGE_MAX_LENGTH,
) -> str:
    """Append a validation-warning summary to a completion sentence, capped.

    ``ValidationResult.warnings`` previously had no consumer: the worker read
    only ``is_valid`` and ``errors`` and then wrote its completion sentence, so
    a data-quality warning (duplicates, nulls, a type mismatch) reached nobody.
    This composes the message that lands in ``processing_logs.message``.

    Truncation rule (D-05-F(b)), stated so a later reader can rely on it:

    * The completion sentence is written first and is **never truncated** while
      it fits ``max_length`` on its own -- it is the text a client renders.
    * The warning summary is the only part shortened. When it overflows the
      remaining budget it is cut to that budget and ``"...[truncated]"`` is
      appended, so a shortened summary is distinguishable from a short one.
    * If the completion sentence alone already fills ``max_length``, the summary
      is dropped whole rather than displacing or mangling the sentence.

    Args:
        completion_sentence: The human-readable completion sentence.
        warnings_summary: Warning text, normally
            :meth:`DataValidator.get_validation_summary`. Whitespace is
            normalised to a single line so the stored message stays one line.
        max_length: The column's maximum length (default: the DB column).

    Returns:
        str: A message of at most ``max_length`` characters.
    """
    # No warnings: the completion sentence stands alone, byte-identical to the
    # pre-PB-9 behaviour.
    if not warnings_summary:
        return completion_sentence

    prefix = f"{completion_sentence}{_WARNING_SUMMARY_SEPARATOR}"
    if len(prefix) > max_length:
        # The sentence alone consumes the budget: keep the sentence (truncated
        # only as a last resort) and drop the warnings rather than mangle it.
        return completion_sentence[:max_length]

    # Collapse the multi-line summary to one line; the two are separated by the
    # explicit marker above, so a reader can still tell them apart.
    summary = " ".join(warnings_summary.split())
    budget = max_length - len(prefix)
    if len(summary) <= budget:
        return prefix + summary

    if budget <= len(_TRUNCATION_MARKER):
        return prefix + _TRUNCATION_MARKER[:budget]
    keep = budget - len(_TRUNCATION_MARKER)
    return prefix + summary[:keep] + _TRUNCATION_MARKER


def _validate_processing_config(config: ProcessingConfig) -> None:
    """Validate ProcessingConfig fields before processing.

    Checks for invalid values in config fields that would cause errors
    during processing. Raises AppException with VALIDATION_ERROR code
    if any invalid values are found.

    Args:
        config: ProcessingConfig to validate.

    Raises:
        AppException: If any config field contains invalid values.
    """
    # Validate aggregations
    if config.aggregations:
        for agg in config.aggregations:
            column = getattr(agg, "column", None)
            if not column:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid aggregation: column name is missing or empty",
                )
            function = getattr(agg, "function", None)
            if not function:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid aggregation: function is missing or empty",
                )

    # Validate groupby for empty strings
    if config.groupby:
        if any(not col for col in config.groupby):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config has empty groupby column name",
            )

    # Validate sort_by for empty strings
    if config.sort_by:
        if any(not col for col in config.sort_by):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config has empty sort_by column name",
            )

    # Validate yoy_config required fields
    if config.yoy_config:
        year_col = getattr(config.yoy_config, "year_column", None)
        value_col = getattr(config.yoy_config, "value_column", None)
        if not year_col:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config yoy_config missing required field: year_column",
            )
        if not value_col:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config yoy_config missing required field: value_column",
            )

    # Validate share_config required fields
    if config.share_config:
        value_col = getattr(config.share_config, "value_column", None)
        if not value_col:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config share_config missing required field: value_column",
            )

    # Validate custom_metrics required fields
    if config.custom_metrics:
        for metric in config.custom_metrics:
            name = getattr(metric, "name", None)
            expr = getattr(metric, "expr", None)
            if not name:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid custom_metric: name is missing or empty",
                )
            if not expr:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail=f"Processing config has invalid custom_metric '{name}': expression is missing or empty",
                )

    # Validate metrics
    if config.metrics:
        for metric_dict in config.metrics:
            if not all(str(k) and str(v) for k, v in metric_dict.items()):
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid metric: both name and type are required",
                )


def _apply_post_aggregation_limit(
    df: pl.DataFrame,
    sort_by: list[str] | None,
    descending: bool,
    limit: int | None,
) -> pl.DataFrame:
    """Apply the configured ordering and row limit to the aggregated frame.

    The truncation point for ``limit`` is here -- **after** aggregation -- and
    the frame it truncates is the frame this function is handed, i.e. the one
    returned by ``calculate_aggregations`` (or by ``apply_transformations`` when
    the configuration runs no aggregation, which is the same frame). It is
    intentionally not applied inside ``apply_transformations``: a limit there
    truncated the raw input rows before any ``sum``/``mean`` was computed, so a
    configured ``limit: 3`` aggregated three rows instead of aggregating all
    rows and keeping three groups (DP-008), and the stored value depended on the
    CSV row order.

    ``sort_by`` orders the frame the limit is taken from, so the sort and the
    limit describe one operation -- "top N by this metric". Ordering by an
    aggregate column (e.g. ``revenue_sum``) is the common case, and such a
    column exists only after aggregation, which is why the sort belongs here and
    not in ``apply_transformations``.

    The truncation is **global across the frame**: ``limit`` is a frame-level
    settings field, not a per-graph one. The frame is truncated once and the
    per-graph ``AggregationService`` then aggregates the surviving rows. Making
    it per-graph would require the limit to be applied inside the per-graph
    loop, which is a different layer and a different setting shape.

    Args:
        df: The frame to order and truncate (aggregated, when aggregation ran).
        sort_by: Columns to order by. When None the frame's existing order is
            kept; a bare ``limit`` over an unordered grouped frame keeps N groups
            but does not define which -- the aggregate of every row is still
            correct, which is what DP-008 is about.
        descending: Whether to order descending.
        limit: Maximum number of rows to keep. When None the frame is unchanged.

    Returns:
        pl.DataFrame: The ordered, truncated frame.
    """
    if sort_by:
        logger.debug(
            "Post-aggregation sort by: %s (desc=%s)", sort_by, descending
        )
        df = df.sort(sort_by, descending=descending)
    if limit:
        logger.debug("Post-aggregation row limit: %s", limit)
        df = df.head(limit)
    return df


async def _update_processing_log_status(
    task_id: str,
    status: ProcessingStatus,
    message: str,
    started_at: datetime | None = None,
    finished_at: datetime | None = None,
    session: AsyncSession | None = None,
    error_code: str | None = None,
    detail: str | None = None,
    expected_status: tuple[ProcessingStatus, ...] | None = None,
) -> ClaimOutcome:
    """Update processing log status, optionally as a conditional claim.

    Args:
        task_id: Task ID (UUID string).
        status: New status.
        message: Status message.
        started_at: Processing start time. Overwrites the stored value whenever
            provided; a previous value is not preserved.
        finished_at: Processing finish time.
        session: Optional database session for testing. If None, creates a new session.
            When provided, caller manages transaction (SAVEPOINT pattern).
        error_code: Error code for RFC 7807 error reporting (optional).
        detail: Structured, client-facing detail for a failure (optional). It is
            composed from chart names and a fixed sentence only, never from raw
            exception text, and is capped at
            :data:`PROCESSING_LOG_DETAIL_MAX_LENGTH`.
        expected_status: When supplied, the write applies only while the row
            still carries one of these statuses, so it is a claim rather than an
            overwrite. A row that moved on is then reported, never overwritten.
            When omitted the write is unconditional and its historical
            raise-on-zero-row contract is kept.

    Returns:
        ClaimOutcome: ``CLAIMED`` whenever the update applied. An unconditional
            call therefore only ever returns ``CLAIMED`` or raises. A guarded
            call additionally reports ``LOST`` (the row exists under another
            status) and ``MISSING`` (the id names no row), leaving the row
            untouched in both cases.

    Raises:
        AppException: ``NOT_FOUND`` when an unconditional update matches no row.
            A guarded update never raises for a moved or absent row.
    """
    try:
        values: dict[str, Any] = {
            "status": status,
            "message": message,
        }

        if started_at is not None:
            values["started_at"] = started_at
        if error_code is not None:
            values["error_code"] = error_code
        if detail is not None:
            values["detail"] = detail[:PROCESSING_LOG_DETAIL_MAX_LENGTH]
        if status in (ProcessingStatus.COMPLETED, ProcessingStatus.FAILED):
            values["finished_at"] = finished_at or datetime.now(UTC)

        log_id = UUID(task_id)
        stmt = update(ProcessingLog).where(ProcessingLog.id == log_id).values(**values)
        if expected_status is not None:
            stmt = stmt.where(ProcessingLog.status.in_(expected_status))

        async def _apply(db: AsyncSession) -> ClaimOutcome:
            """Execute the write on one session and resolve a zero-row result."""
            result = await db.execute(stmt)
            # rowcount is None for a driver that does not report it; treat only
            # an explicit 0 as zero rows.
            updated_rows = result.rowcount if result.rowcount is not None else 1
            if updated_rows != 0:
                return ClaimOutcome.CLAIMED
            if expected_status is None:
                # A zero-row UPDATE means the task id names no row. Returning
                # would leave the run's outcome unattributable: the caller
                # proceeds to replace the dashboard's aggregates while the status
                # row it believes it wrote does not exist. Raise an already-mapped
                # code instead (the own-session FAILED compensation reports it).
                logger.error(
                    "Processing log status update matched no row: task_id=%s, status=%s",
                    task_id,
                    status,
                )
                raise AppException(
                    code=ErrorCode.NOT_FOUND,
                    detail=f"Processing log {task_id} not found while updating status to {status}",
                )
            # The guard, not the id, made the UPDATE match nothing. The row's
            # existence is what separates "someone else owns it now" from "there
            # is nothing here"; the same session answers it so the verdict is read
            # inside the same transaction as the attempted write.
            existing = await db.execute(
                select(ProcessingLog.id).where(ProcessingLog.id == log_id)
            )
            if existing.first() is None:
                logger.error(
                    "Processing log claim found no row: task_id=%s, status=%s",
                    task_id,
                    status,
                )
                return ClaimOutcome.MISSING
            logger.warning(
                "Processing log claim lost: task_id=%s, status=%s, expected=%s",
                task_id,
                status,
                tuple(str(expected) for expected in expected_status),
            )
            return ClaimOutcome.LOST

        if session is not None:
            # Test mode - caller manages transaction (SAVEPOINT pattern in async_db_session).
            # Do NOT commit here - the caller's transaction boundary handles persistence.
            outcome = await _apply(session)
        else:
            # Production mode - create new session with transaction
            async with get_session() as db:
                async with db.begin():
                    outcome = await _apply(db)
        if outcome is ClaimOutcome.CLAIMED:
            logger.info(
                "Processing log updated: task_id=%s, status=%s", task_id, status
            )
        return outcome
    except SQLAlchemyError as e:
        logger.error("Failed to update processing log status: %s", e)
        # No rollback in test mode - caller (SAVEPOINT) manages transaction
        raise
    except Exception as e:
        logger.exception("Unexpected error updating processing log status: %s", e)
        raise


async def cleanup_stale_processing_logs(
    timeout_minutes: int = DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES,
    session: AsyncSession | None = None,
) -> int:
    """Mark stale PROCESSING entries as FAILED.

    This function should be called periodically to detect processing jobs
    that were left in PROCESSING state due to worker crashes or timeouts.

    Args:
        timeout_minutes: Maximum age in minutes for entries to be considered stale.
            Entries older than this will be marked as FAILED.
        session: Optional database session. If None, creates a new session.

    Returns:
        int: Number of entries that were marked as FAILED.
    """
    cutoff = datetime.now(UTC) - timedelta(minutes=timeout_minutes)

    if session is not None:  # Test mode - use provided session (SAVEPOINT pattern)
        stmt = (
            update(ProcessingLog)
            .where(
                ProcessingLog.status == ProcessingStatus.PROCESSING,
                ProcessingLog.started_at < cutoff,
            )
            .values(
                status=ProcessingStatus.FAILED,
                message="Worker timeout - marked as failed by cleanup job",
                finished_at=datetime.now(UTC),
            )
        )
        result = await session.execute(stmt)
        count = result.rowcount if result.rowcount is not None else 0
    else:  # Production mode - create new session
        async with get_session() as db:
            async with db.begin():
                stmt = (
                    update(ProcessingLog)
                    .where(
                        ProcessingLog.status == ProcessingStatus.PROCESSING,
                        ProcessingLog.started_at < cutoff,
                    )
                    .values(
                        status=ProcessingStatus.FAILED,
                        message="Worker timeout - marked as failed by cleanup job",
                        finished_at=datetime.now(UTC),
                    )
                )
                result = await db.execute(stmt)
                count = result.rowcount if result.rowcount is not None else 0

    if count > 0:
        logger.info(
            "Marked %d stale PROCESSING entries as FAILED (timeout=%dm)",
            count,
            timeout_minutes,
        )
    else:
        # A loop that has died is indistinguishable from a loop with nothing to
        # do while this is silent. Log every tick at debug so a healthy idle
        # sweep still leaves a trace.
        logger.debug(
            "No stale PROCESSING entries to mark (timeout=%dm)",
            timeout_minutes,
        )
    return int(count)


async def mark_orphaned_uploaded_logs_failed(
    *,
    timeout_minutes: int | None = None,
    session: AsyncSession | None = None,
) -> int:
    """Mark UPLOADED (legacy pre-queue-state) logs older than the stale horizon as FAILED.

    After the admission path switched to QUEUED, no live path writes UPLOADED.
    The pre-pickup state is QUEUED, which this function deliberately never
    sweeps: age alone cannot distinguish a still-queued accepted upload from an
    orphan, and ageing a queued row to FAILED is the defect TOPO-103 fixes. The
    function's purpose is to drain pre-deployment UPLOADED rows and to keep the
    two disjoint-by-status sweeps sharing one horizon.

    The two sweeps are disjoint by status (UPLOADED vs PROCESSING), so they
    never contend for the same row; sharing the horizon keeps their notion of
    "too old" from diverging.

    Args:
        timeout_minutes: Age in minutes past which an UPLOADED entry is
            orphaned. When None, the configured
            ``Settings.stale_processing_timeout_minutes`` is used - the same
            value the periodic sweep is given.
        session: Optional database session for testing. If None, creates a new session
            with transaction. When provided, caller manages transaction (SAVEPOINT pattern).

    Returns:
        int: Number of entries that were marked as FAILED.
    """
    horizon = (
        timeout_minutes
        if timeout_minutes is not None
        else get_config().stale_processing_timeout_minutes
    )
    cutoff = datetime.now(UTC) - timedelta(minutes=horizon)

    if session is not None:
        # Test mode - use provided session (SAVEPOINT pattern)
        stmt = (
            update(ProcessingLog)
            .where(
                ProcessingLog.status == ProcessingStatus.UPLOADED,
                ProcessingLog.started_at < cutoff,
            )
            .values(
                status=ProcessingStatus.FAILED,
                message="Worker restart: orphaned UPLOADED entry detected",
                finished_at=datetime.now(UTC),
            )
        )
        result = await session.execute(stmt)
        count = result.rowcount if result.rowcount is not None else 0
    else:
        # Production mode - create new session with transaction
        async with get_session() as db:
            async with db.begin():
                stmt = (
                    update(ProcessingLog)
                    .where(
                        ProcessingLog.status == ProcessingStatus.UPLOADED,
                        ProcessingLog.started_at < cutoff,
                    )
                    .values(
                        status=ProcessingStatus.FAILED,
                        message="Worker restart: orphaned UPLOADED entry detected",
                        finished_at=datetime.now(UTC),
                    )
                )
                result = await db.execute(stmt)
                count = result.rowcount if result.rowcount is not None else 0

    if count > 0:
        logger.info(
            "Marked %d orphaned UPLOADED entries as FAILED (horizon=%dm)",
            count,
            horizon,
        )
    return int(count)


class _LegacyDeliveryCandidate(NamedTuple):
    """One ``QUEUED`` row the settlement sweep must inspect.

    Only the two identifiers are carried: the sweep settles a row, it never
    touches the accepted artefact (its path is per-user, and only the producer
    knows it), so the file is left to the age sweep.
    """

    log_id: UUID
    dashboard_id: UUID | None


async def _queued_legacy_delivery_candidates(
    *,
    cohort_started_at: datetime,
    cutoff: datetime,
    session: AsyncSession | None,
) -> list[_LegacyDeliveryCandidate]:
    """Read the grace-gated ``QUEUED`` candidates of the configured cohort.

    The predicate is exactly the one the existing ``(status, started_at)`` index
    serves: ``status == QUEUED`` with ``started_at >= cohort`` and
    ``started_at < cutoff``. Ordering by ``started_at`` (then id, so ties are
    deterministic) means the oldest stranded rows are inspected first, and the
    scan is bounded so one tick cannot grow without limit.

    Args:
        cohort_started_at: The configured cutover instant; older rows belong to
            producers that may still use random job ids and are never inspected.
        cutoff: ``now - grace``; rows younger than this may still be about to
            publish their job.
        session: Optional database session for testing. When None a short-lived
            session is opened, so the scan holds no connection while the broker
            is inspected.

    Returns:
        list: The bounded candidates, oldest first.
    """
    stmt = (
        select(ProcessingLog.id, ProcessingLog.dashboard_id)
        .where(
            ProcessingLog.status == ProcessingStatus.QUEUED,
            ProcessingLog.started_at >= cohort_started_at,
            ProcessingLog.started_at < cutoff,
        )
        .order_by(ProcessingLog.started_at, ProcessingLog.id)
        .limit(LEGACY_DELIVERY_SETTLEMENT_SCAN_LIMIT)
    )

    async def _read(db: AsyncSession) -> list[_LegacyDeliveryCandidate]:
        result = await db.execute(stmt)
        return [
            _LegacyDeliveryCandidate(log_id=row[0], dashboard_id=row[1])
            for row in result.all()
        ]

    if session is not None:
        return await _read(session)
    async with get_session() as db:
        return await _read(db)


async def _settle_queued_legacy_row(
    log_id: UUID, *, session: AsyncSession | None
) -> bool:
    """Transition one still-``QUEUED`` row to ``FAILED``, conditionally.

    The write is the same conditional ``QUEUED -> FAILED`` transition the
    acceptance path's compensation uses: it applies only while the row still
    carries ``QUEUED``, so a worker that claimed the row first wins and this
    settle loses. It never consults ``ProcessingStatus.valid_transitions()`` --
    the closed map carries no ``QUEUED -> FAILED`` edge by design, and this is a
    compare-and-set, not a state-machine step.

    Args:
        log_id: The processing-log id.
        session: Optional database session for testing. When None the transition
            opens its own session and transaction, so the FAILED row is not lost
            with a caller's rollback.

    Returns:
        bool: True when this call won the transition.
    """
    outcome = await _update_processing_log_status(
        task_id=str(log_id),
        status=ProcessingStatus.FAILED,
        message=LEGACY_DELIVERY_SETTLEMENT_MESSAGE,
        session=session,
        error_code=ErrorCode.FILE_PROCESSING_ERROR.value,
        detail=LEGACY_DELIVERY_SETTLEMENT_DETAIL,
        expected_status=(ProcessingStatus.QUEUED,),
    )
    return outcome is ClaimOutcome.CLAIMED


async def settle_abandoned_legacy_deliveries(
    *,
    status: ReconcilerStatus | None = None,
    session: AsyncSession | None = None,
    now: datetime | None = None,
) -> int:
    """Settle new-cohort ``QUEUED`` rows whose submitted job can never run.

    A legacy upload keeps its row and its artefact when submission is
    unverifiable (the broker may have accepted it), so something must eventually
    decide the outcome. This sweep is that decision, bounded by a cohort: a row
    is only a candidate once it was created at or after
    ``upload.legacy_delivery_cohort_started_at``, which is after the deterministic
    identity shipped. Pre-cohort rows carry random RQ ids, so "no job under the
    derived id" would prove nothing about them and settling them would fail live
    work.

    ``None`` disables the sweep entirely and it returns before reading the
    database or opening a broker client, so a deployment that has not cut over
    pays nothing for it.

    Candidates are inspected through :func:`legacy_delivery_status`:

    * ``absent`` (the broker conclusively never saved the job) or ``terminal``
      (the job finished unsuccessfully) settles the row to ``FAILED`` exactly
      once -- the transition is conditional on ``QUEUED``, so a worker claim or a
      second sweep that raced this one wins instead and nothing is counted;
    * ``pending`` or ``running`` leaves the row untouched: the job exists and may
      still run;
    * ``unavailable`` (broker unreachable, or an id carrying another identity)
      leaves the row untouched: an unverifiable delivery is never absence.

    The artefact is deliberately left alone -- the sweep cannot derive the
    per-user path -- and the existing age sweep reclaims it.

    Args:
        status: Optional shared status snapshot; the settlement counters are
            accumulated on it when supplied.
        session: Optional database session for testing. When None the scan and
            each settlement open their own short-lived sessions.
        now: Optional reference instant for the grace window (testing).

    Returns:
        int: The number of rows this call settled.
    """
    cohort_started_at = get_config().upload.legacy_delivery_cohort_started_at
    if cohort_started_at is None:
        logger.debug(
            "Legacy delivery settlement is disabled: "
            "UPLOAD__LEGACY_DELIVERY_COHORT_STARTED_AT is unset"
        )
        return 0

    moment = now if now is not None else datetime.now(UTC)
    cutoff = moment - timedelta(seconds=LEGACY_DELIVERY_SETTLEMENT_GRACE_SECONDS)
    candidates = await _queued_legacy_delivery_candidates(
        cohort_started_at=cohort_started_at, cutoff=cutoff, session=session
    )

    settled = terminal = busy = unsafe = 0
    for candidate in candidates:
        if candidate.dashboard_id is None:
            # The submitted job carries the dashboard id as a correlation key, so
            # a row without one cannot be identified. Inspecting it under a
            # fabricated key would be an unverifiable verdict, not a safe one.
            unsafe += 1
            logger.warning(
                "Legacy delivery candidate has no dashboard id: task_id=%s",
                candidate.log_id,
            )
            continue
        progress = await legacy_delivery_status(
            legacy_job_id(str(candidate.log_id)),
            task_id=str(candidate.log_id),
            dashboard_id=str(candidate.dashboard_id),
        )
        if progress in ("absent", "terminal"):
            if await _settle_queued_legacy_row(candidate.log_id, session=session):
                settled += 1
                if progress == "terminal":
                    terminal += 1
        elif progress in ("pending", "running"):
            busy += 1
        else:
            unsafe += 1
            logger.warning(
                "Legacy delivery left unsettled: task_id=%s, broker=%s",
                candidate.log_id,
                progress,
            )

    if status is not None:
        status.record_legacy_settlement(
            settled=settled, terminal=terminal, busy=busy, unsafe=unsafe
        )

    if settled > 0:
        logger.info(
            "Settled %d abandoned legacy deliveries (terminal jobs: %d)",
            settled,
            terminal,
        )
    else:
        logger.debug(
            "No legacy deliveries to settle (candidates=%d, busy=%d, unsafe=%d)",
            len(candidates),
            busy,
            unsafe,
        )
    return settled


def require_finite_rebuild_lock_wait(config: Settings) -> None:
    """Refuse an unbounded lock wait on the aggregate-rebuild path.

    The aggregate rebuild takes the dashboard's rebuild exclusion with no
    per-call timeout, so its wait is bounded by exactly one value: the
    transaction-wide ``lock_timeout`` derived from ``DATABASE__LOCK_TIMEOUT_MS``
    (``db/advisory_lock.py``). That setting accepts ``0`` because ``0`` is
    PostgreSQL's own "wait forever" sentinel and other consumers may choose it
    deliberately. On this path, however, an unbounded wait means a wedged lock
    holder pins the job and one pooled connection indefinitely, so the policy is
    refused here - at the single call site that relies on the setting - instead
    of rejecting ``0`` globally.

    The managed publication path is not affected: it passes its own finite
    ``managed_batch.db_lock_timeout_seconds`` bound per call.

    Args:
        config: The settings the run resolved.

    Raises:
        AppException: If ``DATABASE__LOCK_TIMEOUT_MS`` is ``0`` (unbounded).
    """
    if not config.database.has_finite_lock_wait:
        raise AppException(
            ErrorCode.INTERNAL_ERROR,
            detail=(
                "DATABASE__LOCK_TIMEOUT_MS must be a positive finite bound: the "
                "aggregate rebuild passes no per-call lock timeout, so 0 "
                "(unbounded) would let a wedged lock holder pin the job"
            ),
        )


def _claim_refused_result(outcome: ClaimOutcome) -> dict[str, Any]:
    """Return the run's result when it did not win the row's entry transition.

    A lost claim and a missing row both mean this run owns nothing: another
    actor settled or claimed the row, or the row it names does not exist. The
    result reports that plainly instead of a success the caller did not earn,
    and its shape matches the success result so a caller reading ``rows_processed``
    or ``data`` never has to special-case it.

    Args:
        outcome: The non-claiming outcome reported by the claim itself.

    Returns:
        dict: A zero-row result carrying the claim outcome.
    """
    return {
        "success": False,
        "claimed": False,
        "claim_outcome": outcome.value,
        "rows_processed": 0,
        "data": {"rows": 0, "columns": [], "preview": []},
        "message": (
            "Processing skipped: the processing log was already settled or "
            "does not exist"
        ),
    }


async def _process_csv_file_async(
    file_path_str: str,
    task_id: str,
    dashboard_id_str: str,
    processing_config_dict: dict[str, Any] | None = None,
    mode: str = "overwrite",
    db_session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Async CSV processing implementation.

    The production path uses two ordered commits: a short own-session
    transaction that publishes the PROCESSING transition, then a main
    transaction that holds the dashboard's rebuild exclusion, writes the
    aggregates and commits the terminal COMPLETED transition together. The test
    path leaves every write inside the caller's SAVEPOINT.

    **The accepted artefact is scratch space (ruling D-06-A = (b)).** Once the
    job reaches a *terminal* state -- COMPLETED or FAILED -- the input file is
    removed, and that removal is a *designed* property of the system, not an
    accident. It is not retained past a terminal state and cannot be reprocessed
    from disk; the operator's only recourse is to ask the uploader for the file
    again. This is stated here because this function owns the rule, and it is
    asserted by ``tests/test_file_cleanup.py``.

    The rule has three deliberate edges, each of which removes the file:

    * **Success** -- the file is unlinked only *after* the main transaction has
      committed, never before. A rollback must not be able to destroy the only
      copy of the data the aggregates were derived from, so the unlink is
      ordered strictly after the commit.
    * **Failure / rollback** -- the run produced no durable aggregates, so the
      handler (which catches ``BaseException`` for cleanup only and re-raises)
      removes the file. That handler keeps its own unlink on purpose: because the
      success-path unlink now sits after a commit that can fail, removing it
      would leak the file on every commit failure.
    * **Commit failure** -- the commit itself raising is the case the retained
      failure-path unlink exists to reclaim; the success-path unlink is never
      reached when the commit fails.

    **The interrupted-run boundary.** A *hard process kill* mid-job (SIGKILL,
    OOM, container stop) reaches none of these edges: RQ never runs the handler,
    so the file survives until the stale-age sweep (``cleanup_stale_temp_files``)
    reclaims it. That is the one terminal-ish state in which the file outlives
    its task, and it is bounded by the sweep's age threshold rather than by this
    function. Stated explicitly so the terminal-state invariant's scope is
    honest rather than overstated.

    **The accepting path's own removal.** A third physical removal site lives
    outside this function, in
    ``services/file_processing.py::enqueue_processing_job``: when the enqueue
    itself fails, the already-moved file is unlinked and the exception re-raised.
    That path never reaches a PROCESSING row, so it is the same rule seen from
    the admitting side -- a run that never started leaves nothing behind.

    Args:
        file_path_str: Path to CSV file as string.
        task_id: Task ID (UUID string).
        dashboard_id_str: Dashboard ID as string.
        processing_config_dict: Processing configuration dictionary.
        mode: Upload mode (overwrite or append).
        db_session: Optional database session for testing. If None, creates a new session.

    Returns:
        dict: Processing result with status and data.
    """
    file_path = Path(file_path_str)
    dashboard_id = UUID(dashboard_id_str)

    # Helper to run processing with a managed session
    async def _run_with_transaction(
        session: AsyncSession,
    ) -> dict[str, Any]:
        """Execute all processing and DB operations within the main transaction."""
        # Extract CSV parsing config from processing_config
        csv_parse_config: dict[str, Any] = {}
        column_types: dict[str, str] = {}
        settings: dict[str, Any] | None = None

        if processing_config_dict:
            settings = processing_config_dict.get("settings", processing_config_dict)
            if settings.get("separator"):
                csv_parse_config["separator"] = settings["separator"]
            if settings.get("encoding"):
                csv_parse_config["encoding"] = settings["encoding"]
            if settings.get("column_types"):
                column_types = settings["column_types"]

        # Load and process CSV (run in thread since Polars is sync).
        # The byte ceiling is taken from configuration, not a literal: the
        # loader's LoaderConfig defaults max_file_size to a hard-coded 100 MiB
        # that the environment cannot move, while Settings.max_file_size derives
        # that same number from UploadSettings.max_file_size_mb. Passing it here
        # makes the configured value the one door to the ceiling.
        loader = CSVLoader(
            config=LoaderConfig(max_file_size=get_config().max_file_size)
        )
        df = await asyncio.to_thread(
            loader.load_csv, file_path, csv_parse_config if csv_parse_config else None
        )
        logger.info("File loaded: %d rows, %d columns", df.shape[0], df.shape[1])

        # Apply decimal separator transformation for float columns with comma decimal
        if settings and settings.get("decimal_separator") == ",":
            for col_name, col_type in column_types.items():
                if col_type == "float" and col_name in df.columns:
                    # Only apply if column is still a string (not already parsed as float)
                    if df[col_name].dtype == pl.Utf8:
                        df = df.with_columns(
                            pl.col(col_name).str.replace(",", ".").cast(pl.Float64).alias(col_name)
                        )
                        logger.debug("Applied decimal separator transformation to column: %s", col_name)

        # Apply column type casting from processing config. A declared cast is a
        # contract with the operator: when it cannot be honoured the run fails
        # with the offending column and declared type named in the detail rather
        # than silently leaving the column uncast and storing mis-typed rows
        # (DP-208). The detail names the field only and never carries file
        # contents; the raw exception text stays in the operator log.
        if column_types:
            date_format = settings.get("date_format") if settings else None
            for col_name, col_type in column_types.items():
                if col_name not in df.columns:
                    logger.error(
                        "column_types key '%s' (declared type '%s') matches no loaded column",
                        col_name,
                        col_type,
                    )
                    raise AppException(
                        code=ErrorCode.VALIDATION_ERROR,
                        detail=(
                            f"Declared column type names column '{col_name}' "
                            f"(declared type '{col_type}') which is not present in the data"
                        ),
                    )
                if col_type == "date" and not date_format:
                    logger.error(
                        "column '%s' declared as date but no date_format configured",
                        col_name,
                    )
                    raise AppException(
                        code=ErrorCode.VALIDATION_ERROR,
                        detail=(
                            f"Column '{col_name}' is declared as date but no "
                            "date_format is configured; a date format is required"
                        ),
                    )
                try:
                    if col_type == "date":
                        # Parse date string with explicit format
                        df = df.with_columns(
                            pl.col(col_name).str.strptime(pl.Date, date_format).alias(col_name)
                        )
                        logger.debug("Cast column '%s' to Date with format '%s'", col_name, date_format)
                    elif col_type == "float":
                        # Cast declared floats so the validator's float check can
                        # become true. The decimal-separator block above casts to
                        # the same target (``pl.Float64``).
                        df = df.with_columns(pl.col(col_name).cast(pl.Float64))
                    elif col_type == "int":
                        df = df.with_columns(pl.col(col_name).cast(pl.Int64))
                    elif col_type == "str":
                        df = df.with_columns(pl.col(col_name).cast(pl.Utf8))
                    elif col_type == "bool":
                        df = df.with_columns(pl.col(col_name).cast(pl.Boolean))
                except Exception as e:
                    logger.error(
                        "Failed to cast column '%s' to declared type %s: %s",
                        col_name,
                        col_type,
                        e,
                    )
                    raise AppException(
                        code=ErrorCode.VALIDATION_ERROR,
                        detail=(
                            f"Failed to cast column '{col_name}' to declared "
                            f"type '{col_type}'"
                        ),
                    ) from e

        # Apply column renames from processing config
        if settings and settings.get("renames"):
            rename_map = settings["renames"]
            logger.debug("Applying column renames: %s", rename_map)
            df = df.rename(rename_map)

        # Validate loaded data using DataValidator, AFTER the frame is cast and
        # renamed. Validating the pre-rename, pre-cast frame made the validator
        # inspect a namespace the frame no longer had: a configured
        # ``required_columns`` naming a post-rename name failed, and a
        # ``column_types`` check inspected Utf8 columns that are Int64 by
        # aggregation time. One namespace, one order.
        loader_config = LoaderConfig(
            # ``or []`` (not ``.get(k, [])``): the producer builds
            # ``dict(config_response.settings)``, which emits EVERY declared
            # field, so an unset ``required_columns`` arrives as a PRESENT key
            # carrying ``None``. ``.get``'s default only applies to an ABSENT
            # key, so it would return the present ``None`` and ``LoaderConfig``
            # (``list[str]``, non-nullable) would reject the whole run (DP-101).
            # Truthiness coerces present ``None``, absent key and ``[]`` alike.
            required_columns=(settings.get("required_columns") or []) if settings else [],
            column_types=column_types,
        )
        validator = DataValidator(config=loader_config)
        validation_result = validator.validate(df)
        if not validation_result.is_valid:
            error_msg = f"Data validation failed: {'; '.join(validation_result.errors)}"
            logger.error(error_msg)
            await _update_processing_log_status(
                task_id=task_id,
                status=ProcessingStatus.FAILED,
                message=error_msg,
                finished_at=datetime.now(UTC),
                session=session,
                error_code=ErrorCode.VALIDATION_ERROR.value,
            )
            # Typed at the source so the failure keeps one domain code through
            # the boundary classifier (DP-209); the detail stays the validator's
            # safe, identifier-only summary.
            raise AppException(code=ErrorCode.VALIDATION_ERROR, detail=error_msg)

        # Apply computed fields from processing config
        if settings and settings.get("computed_fields"):
            computed_fields = settings["computed_fields"]
            logger.debug("Applying computed fields: %s", computed_fields)
            df = await asyncio.to_thread(
                _add_computed_fields, df, computed_fields
            )

        # Apply processing config if provided
        if processing_config_dict:
            # The producer builds ``dict(config_response.settings)``, which emits
            # EVERY declared field, so an unset nullable field arrives as a
            # PRESENT key carrying ``None`` (the DP-101 ``dict(model)`` shape).
            # ``ProcessingConfig`` declares ``descending`` as a non-nullable
            # ``bool``, so a present ``None`` reaches it and is rejected. Drop
            # the ``None``-valued keys and let each field's own declared default
            # apply -- the same read-side coercion the LoaderConfig and metric_agg
            # reads take, applied once at this boundary instead of per key.
            config = ProcessingConfig(
                **{
                    key: value
                    for key, value in processing_config_dict.items()
                    if value is not None
                }
            )
            _validate_processing_config(config)

            # Apply transformations in thread. ``sort_by`` is NOT passed here:
            # ordering and the row limit are post-aggregation concerns (DP-008),
            # applied by _apply_post_aggregation_limit below. A configured sort
            # key is commonly an aggregate column (e.g. ``revenue_sum``) that
            # does not exist until calculate_aggregations has run, so sorting
            # here would raise rather than order the limit's candidates.
            df = await asyncio.to_thread(
                apply_transformations,
                df=df,
                filters=config.filters,
                groupby=config.groupby if not config.aggregations else None,
            )

            # Apply aggregations in thread
            if (
                config.aggregations
                or config.yoy_config
                or config.share_config
                or config.custom_metrics
            ):
                # calculate_aggregations unpacks yoy_config/share_config with
                # ``**`` and passes custom_metrics to _add_computed_fields, which
                # reads each field as a mapping. Hand it the model_dump of the
                # Pydantic models, not the models themselves: a ``**`` on a model
                # raises ``TypeError`` and ``.get`` on a model raises
                # ``AttributeError``. exclude_none keeps unset fields out of the
                # configuration the receiving functions read. mypy cannot see
                # this: the asyncio.to_thread boundary erases the argument types.
                df = await asyncio.to_thread(
                    calculate_aggregations,
                    df=df,
                    groupby=config.groupby,
                    aggregations=config.aggregations,
                    yoy_config=(
                        config.yoy_config.model_dump(exclude_none=True)
                        if config.yoy_config
                        else None
                    ),
                    share_config=(
                        config.share_config.model_dump(exclude_none=True)
                        if config.share_config
                        else None
                    ),
                    custom_metrics=(
                        [
                            metric.model_dump(exclude_none=True)
                            for metric in config.custom_metrics
                        ]
                        if config.custom_metrics
                        else None
                    ),
                )

            # Truncate after aggregation, not before (DP-008).
            df = await asyncio.to_thread(
                _apply_post_aggregation_limit,
                df,
                config.sort_by,
                config.descending,
                config.limit,
            )

        # Save aggregated data to database
        result_data = {
            "rows": df.shape[0],
            "columns": df.columns,
            "preview": df.head(10).to_dicts(),
        }

        # Store aggregates in database with mode (within same transaction). The
        # stored count it returns is the single authoritative "rows processed"
        # figure for this run (DP-106): it is the number of aggregate rows
        # actually stored, which is the figure the completion message reports and
        # the value this flow returns as rows_processed. result_data["rows"]
        # (above) stays the post-transform frame height and is a separate
        # concern -- it is not the authoritative stored count.
        stored_rows = await _store_aggregates(
            df=df,
            dashboard_id=dashboard_id,
            task_id=task_id,
            db_session=session,
            mode=mode,
            processing_config_dict=processing_config_dict,
        )

        # Update status to completed (within same transaction). The completion
        # sentence a client renders is preserved; any validation warnings are
        # appended after an explicit separator under the column's length cap.
        completion_message = (
            f"Processing completed successfully: {stored_rows} rows processed"
        )
        if validation_result.warnings:
            completion_message = _compose_completion_message(
                completion_message,
                validator.get_validation_summary(validation_result),
            )
        await _update_processing_log_status(
            task_id=task_id,
            status=ProcessingStatus.COMPLETED,
            message=completion_message,
            finished_at=datetime.now(UTC),
            session=session,
        )

        # The input file is NOT unlinked here. It is unlinked by the caller after
        # this function returns, i.e. after the surrounding transaction block has
        # exited -- after the commit in production (DP-016: a process killed
        # before the commit must leave the row and the file with a shared fate)
        # and after the caller's SAVEPOINT work in tests.

        return {
            "success": True,
            # The stored count is the authoritative "rows processed" figure; it
            # is NOT result_data["rows"] (the post-transform frame height, a
            # separate concern carried under "data" below).
            "rows_processed": stored_rows,
            "data": result_data,
            "message": "Processing completed",
        }

    # Execute with appropriate session management
    if db_session is not None:
        # Test mode - use provided session (caller manages transaction)
        try:
            # Claim first: the entry transition is conditional, so a run that
            # starts after another actor settled or claimed the row returns here
            # -- before the loader reads the file and before any unlink site.
            # Same transition as production, but non-committing: the write stays
            # inside the caller's SAVEPOINT. A durable commit here would release
            # the SAVEPOINT (Session.commit() commits to the root), so the
            # fixture's teardown rollback could not undo it. The caller owns the
            # transaction boundary.
            claim = await _update_processing_log_status(
                task_id=task_id,
                status=ProcessingStatus.PROCESSING,
                message="Processing started",
                started_at=datetime.now(UTC),
                session=db_session,
                expected_status=CLAIMABLE_PROCESSING_STATUSES,
            )
            if claim is not ClaimOutcome.CLAIMED:
                logger.warning(
                    "Processing run did not claim its row: task_id=%s, outcome=%s",
                    task_id,
                    claim,
                )
                return _claim_refused_result(claim)
            result = await _run_with_transaction(db_session)
            # Deletion site 1 of 4 (success, test path). Terminal state reached:
            # remove the scratch artefact. Runs after the caller's transaction
            # work, so a rollback cannot reach it; the ``except BaseException``
            # handler below
            # reclaims the file on any failure instead (D-06-A = (b)).
            if file_path.exists():
                await asyncio.to_thread(file_path.unlink)
                logger.info("Temp file deleted: %s", file_path)
            return result
        except BaseException as e:
            # BaseException, not Exception: asyncio.CancelledError inherits
            # BaseException, so an ``except Exception`` handler cannot reclaim
            # the file when the job is cancelled (DP-016, first half). This
            # handler awaits (the compensation write and the threaded unlink), so
            # it treats cancellation exactly as a failure: it is not a bare
            # ``finally``, and the original exception is re-raised below.
            error_msg = str(e)
            error_code = _map_processing_error_to_code(e)
            logger.exception("Processing failed: task_id=%s, error=%s, code=%s", task_id, error_msg, error_code)

            # Deletion site 2 of 4 (failure/rollback, test path). The run did not
            # produce durable aggregates, so the scratch artefact is removed.
            # Retained deliberately: the success-path unlink sits after the
            # transaction commit, so a commit failure -- which never reaches the
            # success path -- is reclaimed only here (D-05-B, D-06-A = (b)).
            if file_path.exists():
                try:
                    await asyncio.to_thread(file_path.unlink)
                except BaseException:
                    logger.warning(
                        "Failed to clean up temp file: %s",
                        file_path,
                        exc_info=True,
                    )

            # Update status to failed within the same transaction. The durable
            # message is a fixed sentence: the exception text (which can carry a
            # path, host or query) stays in the log line above and never reaches
            # the queryable row. The class goes to ``error_code``; the structured
            # detail an ``AppException`` carries (composed from chart names only)
            # goes to the durable ``detail`` field via ``getattr`` -- never
            # ``str(e)``.
            await _update_processing_log_status(
                task_id=task_id,
                status=ProcessingStatus.FAILED,
                message=_durable_failure_message(e),
                finished_at=datetime.now(UTC),
                session=db_session,
                error_code=error_code,
                detail=getattr(e, "detail", None),
            )
            raise
    else:
        # Production mode - exactly two ordered commits.
        #
        # The failure-compensation handler wraps the whole block so it also covers
        # failures raised before either transaction runs (get_session() or
        # session.begin()), not just failures from _run_with_transaction.
        #
        # The success-path unlink lives in the ``else`` branch, which runs only
        # after the ``async with session.begin()`` block has exited -- i.e. only
        # after the main transaction has committed. A commit failure makes
        # session.begin()'s __aexit__ re-raise, so the ``else`` branch is skipped
        # and the ``except`` branch's retained unlink reclaims the file. That
        # retention is load-bearing: without it, a commit failure would leak the
        # file, since the success-path unlink is now after the commit (D-05-B).
        try:
            # Policy before work: the rebuild below takes no per-call lock
            # timeout, so ``DATABASE__LOCK_TIMEOUT_MS`` is its only bound. An
            # unbounded wait is refused before the PROCESSING transition, the
            # session or the lock, so a misconfigured deployment fails the job
            # immediately (the compensation below still records the FAILED row).
            require_finite_rebuild_lock_wait(get_config())
            # Claim the row before anything is mutated. The write is conditional
            # on the row still carrying a claimable status, so a row that
            # acceptance compensated, that reconciliation settled, or that a
            # duplicate delivery already claimed is reported and left alone --
            # and the run returns before the loader, the aggregates and every
            # unlink site. A missing row is reported as missing, never
            # resurrected: the run owns no work if its row does not exist.
            claim = await _update_processing_log_status(
                task_id=task_id,
                status=ProcessingStatus.PROCESSING,
                message="Processing started",
                started_at=datetime.now(UTC),
                expected_status=CLAIMABLE_PROCESSING_STATUSES,
            )
            if claim is not ClaimOutcome.CLAIMED:
                logger.warning(
                    "Processing run did not claim its row: task_id=%s, outcome=%s",
                    task_id,
                    claim,
                )
                return _claim_refused_result(claim)
            # The claim above already committed PROCESSING on its own short-lived
            # session, so any independent connection observes the job in flight.
            # Committing before the lock below is the only correct order: the lock
            # is transaction-scoped, so a commit after taking it would release the
            # exclusion at that commit, and a PROCESSING write inside the main
            # transaction would stay invisible to every other connection.
            # get_session() closes on exit, so the claim's connection returns to
            # the pool before the main session opens.
            async with get_session() as session:
                async with session.begin():
                    # The exclusion must be taken inside this block. SQLAlchemy
                    # autobegins, so these two statements cannot move above
                    # session.begin() without raising InvalidRequestError. The
                    # lock_timeout is transaction-scoped precisely so it does not
                    # outlive the block, and the compensation handler below runs
                    # after this block has rolled back - so the lock is already
                    # gone by the time the FAILED row is written on a fresh session.
                    # The wait's only bound is ``DATABASE__LOCK_TIMEOUT_MS``, whose
                    # finiteness ``require_finite_rebuild_lock_wait`` enforced above.
                    await acquire_dashboard_rebuild_lock(
                        session, dashboard_id, task_id=task_id
                    )
                    # Second transaction: the work plus the terminal transition.
                    # COMPLETED commits with the aggregate write, so a dashboard
                    # never reports completed with aggregates that did not commit.
                    result = await _run_with_transaction(session)
            # Deletion site 3 of 4 (success, production path). Reached only after
            # the main transaction committed: terminal COMPLETED. Because the
            # success path no longer unlinks inside the transaction body, the file
            # is still present here; unlink it now, so a process killed before the
            # commit leaves the row and the file with a shared fate (DP-016 first
            # and second halves). Ordered strictly after the commit -- a rollback
            # must not destroy the only copy of the data the aggregates came from.
            #
            # The unlink is guarded. It sits inside the ``try:`` whose handler is
            # ``except BaseException as e:`` below, so an unguarded OSError here
            # (EROFS, EIO from the read-only-rooted volume) would be caught by
            # that handler and overwrite the already-committed COMPLETED row with
            # FAILED -- telling the client its upload failed when the aggregates
            # were replaced and committed. A failed removal is a removal failure,
            # not a processing failure: it is a WARNING log line and the run
            # still returns its successful result. This mirrors the failure-path
            # unlink's shape in the same function. Catching OSError specifically
            # (not BaseException) covers exactly the volume/filesystem failure
            # class without hiding a programming error; the file is left on disk
            # so the stale-age sweep (``cleanup_stale_temp_files``) reclaims it by
            # age.
            if file_path.exists():
                try:
                    await asyncio.to_thread(file_path.unlink)
                except OSError:
                    logger.warning(
                        "Failed to clean up temp file: %s",
                        file_path,
                        exc_info=True,
                    )
                else:
                    logger.info("Temp file deleted: %s", file_path)
            return result
        except BaseException as e:
            # BaseException, not Exception: asyncio.CancelledError inherits
            # BaseException, so an ``except Exception`` handler cannot reclaim the
            # file when the job is cancelled (DP-016, first half). This handler
            # awaits (the compensation write and the threaded unlink), so it
            # treats cancellation exactly as a failure: it is not a bare
            # ``finally``, and the original exception is re-raised below.
            error_msg = str(e)
            error_code = _map_processing_error_to_code(e)
            logger.exception("Processing failed: task_id=%s, error=%s, code=%s", task_id, error_msg, error_code)

            # Deletion site 4 of 4 (failure/rollback, production path). The run
            # produced no durable aggregates, so the scratch artefact is removed.
            # Retained deliberately: the success-path unlink is now after the
            # commit, so a commit failure reaches only this branch; removing this
            # unlink would leak a file on every commit failure (D-05-B,
            # D-06-A = (b)).
            if file_path.exists():
                try:
                    await asyncio.to_thread(file_path.unlink)
                except BaseException:
                    logger.warning(
                        "Failed to clean up temp file: %s",
                        file_path,
                        exc_info=True,
                    )

            # Report the failure on its own session, after the failed transaction has
            # exited and rolled back. Passing no session makes the helper open a fresh
            # session, so the FAILED row survives the rollback it is reporting. The
            # original exception keeps propagating below.
            try:
                await _update_processing_log_status(
                    task_id=task_id,
                    status=ProcessingStatus.FAILED,
                    message=_durable_failure_message(e),
                    finished_at=datetime.now(UTC),
                    error_code=error_code,
                    detail=getattr(e, "detail", None),
                )
            except BaseException as status_err:
                logger.exception(
                    "Failed to update processing log status to FAILED: task_id=%s, error=%s",
                    task_id,
                    status_err,
                )

            raise


# Upper bound on graph names embedded in a skipped-selection detail. The
# terminal message is written to processing_logs.message (String(1000)) with a
# "Processing failed: " prefix, so the detail is bounded rather than unbounded.
_MAX_SKIPPED_GRAPH_NAMES = 20


def _empty_dashboard_detail() -> str:
    """Fixed detail for an upload to a dashboard with no charts.

    A dashboard with no graphs cannot produce aggregates for anything. Under
    OVERWRITE the rebuild would clear the dashboard's rows and replace them with
    nothing, so the run fails through the same guard as a skipped selection,
    with a clear message rather than a silent COMPLETED.

    Returns:
        A fixed, non-empty sentence naming the graph-less shape.
    """
    return (
        "Dashboard has no charts configured; there is nothing to "
        "aggregate. Add at least one chart and upload again."
    )


def _empty_selection_detail(skipped_graph_names: list[str]) -> str:
    """Build the failure detail for an upload that matched no data for graphs.

    A graph is "skipped" when ``AggregationService.aggregate_for_dashboard``
    returns no records for it -- no graph dimension or metric column matched the
    uploaded frame. Under OVERWRITE the dashboard's rows are cleared before the
    rebuild, so a skipped graph's previous aggregates would be deleted and never
    replaced. The detail names the skipped graphs and is written to the durable
    ``processing_logs.detail`` column and surfaced on
    ``ProcessingStatusResponse.detail``, so a client reading the failed run knows
    which charts lost their input.

    Args:
        skipped_graph_names: Names of the graphs that produced no records.

    Returns:
        A bounded, human-readable detail naming the skipped graphs.
    """
    shown = skipped_graph_names[:_MAX_SKIPPED_GRAPH_NAMES]
    names = ", ".join(shown)
    remaining = len(skipped_graph_names) - len(shown)
    if remaining > 0:
        names = f"{names}, and {remaining} more"
    return (
        f"Upload selection produced no aggregates for graph(s): {names}. "
        "Existing data was kept; no aggregates were rebuilt."
    )


# Upper bound on chart names embedded in an APPEND measure-contract refusal.
# ``graphs.name`` is ``String(255)`` and the durable column
# ``processing_logs.detail`` is ``String(1000)``, so the list is bounded here and
# the composed detail is capped again below.
_MAX_MEASURE_CONTRACT_CHART_NAMES = 10


def _measure_contract_detail(affected_chart_names: list[str]) -> str:
    """Build the refusal detail for an APPEND with an incompatible measure set.

    The stored rows of the named charts carry measure keys that the configured
    metrics and aggregation function would no longer produce, so appending would
    leave those charts serving two measure-name vocabularies at once. Only an
    explicit full OVERWRITE from complete inputs replaces those keys, which is
    what this detail tells the operator to do.

    The detail is deterministic (chart names sorted) and bounded: at most
    ``_MAX_MEASURE_CONTRACT_CHART_NAMES`` chart names are listed, and the whole
    sentence is truncated to ``processing_logs.detail`` so it always fits the
    durable column. It carries identifiers only -- never a measure value, row
    payload, or file content.

    Args:
        affected_chart_names: Names of the charts whose stored measure keys do
            not match the configuration.

    Returns:
        A bounded, human-readable detail naming the affected charts and the
        repair.
    """
    ordered = sorted(affected_chart_names)
    shown = ordered[:_MAX_MEASURE_CONTRACT_CHART_NAMES]
    names = ", ".join(f"'{name}'" for name in shown)
    remaining = len(ordered) - len(shown)
    if remaining > 0:
        names = f"{names}, and {remaining} more"
    detail = (
        f"Append refused: the stored measures of chart(s) {names} do not match "
        "the configured metrics and aggregation function. Upload the complete "
        "data set with an explicit full OVERWRITE to rebuild these charts."
    )
    if len(detail) > PROCESSING_LOG_DETAIL_MAX_LENGTH:
        return (
            detail[: PROCESSING_LOG_DETAIL_MAX_LENGTH - len(_TRUNCATION_MARKER)]
            + _TRUNCATION_MARKER
        )
    return detail


async def _store_aggregates(
    df: pl.DataFrame,
    dashboard_id: UUID,
    task_id: str,
    db_session: AsyncSession,
    mode: str = "overwrite",
    processing_config_dict: dict[str, Any] | None = None,
) -> int:
    """Store aggregated data to database.

    ``db_session`` is required by construction. The caller
    (``_run_with_transaction``) always holds the main transaction, which holds
    the dashboard's rebuild exclusion (:func:`acquire_dashboard_rebuild_lock`).
    An optional session would let a caller open its own, bypassing that
    exclusion and splitting the aggregate write from the terminal ``COMPLETED``
    update into two transactions; making the parameter required removes that
    hazard rather than documenting it.

    The filter vocabulary (``dashboard_filter_values``) is cleared unconditionally
    and then rebuilt from one bounded DISTINCT read in BOTH write modes, so a
    dashboard with no declared or bound filters drops its stale options and
    identical stored data publishes identical option membership (DP-206/DP-207).
    Aggregates, the vocabulary and the caller's terminal ``COMPLETED`` share the
    caller's transaction, so any failure rolls all three back together.

    The effective filter definitions are resolved **once**, inside this call and
    therefore inside the caller's transaction, from the ``config`` the rebuild
    guard already loaded plus one dashboard-scoped
    ``get_bound_filter_definitions`` read. The resulting ordered, deduplicated
    canonical field list drives the aggregation group-by and the option keys, so
    the stored dimension, the option key and the read predicate name one string.
    This function opens no transaction and commits nothing.

    APPEND additionally enforces a measure-key contract (DP-212): because an
    APPEND only upserts the rows for the incoming dimension keys, a chart whose
    metric set or aggregation function changed would keep serving its old
    measure names on every untouched row. Every stored row of every affected
    chart is therefore compared with the expected key set before anything is
    written, and a mismatch refuses the run with ``VALIDATION_ERROR``. OVERWRITE
    replaces the rows outright, so it is not checked.

    Args:
        df: Processed DataFrame.
        dashboard_id: Dashboard ID.
        task_id: Task ID for logging.
        db_session: Caller-managed database session. The caller owns the
            transaction boundary (SAVEPOINT pattern in tests).
        mode: Upload mode - "overwrite" clears old data, "append" keeps it.
        processing_config_dict: Processing configuration for extracting metric_agg.

    Returns:
        int: Number of aggregate rows stored by this call, the value returned by
        ``StorageManager.save_aggregates`` (one row per ``(graph_id, dims)``
        group). This is the single authoritative "rows processed" figure for the
        run (DP-106) -- the caller threads it into the completion message and the
        returned ``rows_processed``. It is deliberately NOT the post-transform
        frame height (``df.shape[0]``), which remains the separate
        ``result_data["rows"]`` figure.

    Raises:
        AppException: If the aggregation produced no records for one or more
            dashboard graphs (an empty selection), the dashboard has no graphs at
            all (a graph-less dashboard), or a declared graph dimension/metric is
            absent from the transformed frame. All shapes fail with
            ``ErrorCode.PROCESSING_EMPTY_SELECTION``. An APPEND whose stored
            measure keys differ from the configured ones fails with
            ``ErrorCode.VALIDATION_ERROR`` instead. Every shape fails before
            either clear, so the previous aggregate rows and filter values are
            preserved rather than silently mixed with an empty rebuild.
    """
    from mkobi.data.storage.manager import StorageManager
    from mkobi.models.enums import UploadMode
    from mkobi.models.graph import GraphRead
    from mkobi.services.aggregation_service import (
        AggregationService,
        _resolve_metric_agg,
    )
    from mkobi.db.repositories.dashboard_filter_repo import DashboardFilterRepository
    from mkobi.db.repositories.dashboard_filter_values_repo import DashboardFilterValuesRepository
    from mkobi.services.effective_filters import resolve_effective_filters
    from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard


    guard = ManagedDashboardGuard()
    dashboard = await guard.legacy_upload(dashboard_id, db_session)

    # Helper to convert ORM Graph to GraphRead
    def _to_graph_read(g: Graph) -> GraphRead:
        return GraphRead(
            id=g.id,
            name=g.name,
            type=g.type,
            dashboard_id=g.dashboard_id,
            config=g.config or {},
            dimensions=g.dimensions or [],
            metrics=g.metrics or [],
            created_at=g.created_at,
        )

    # Query graphs for the dashboard. db_session is the caller's session, which
    # holds the rebuild exclusion; StorageManager does not commit/rollback here.
    result = await db_session.execute(
        select(Graph).where(Graph.dashboard_id == dashboard_id)
    )
    graph_reads = [_to_graph_read(g) for g in result.scalars().all()]

    # Graph-less dashboard guard (DP-105). A dashboard with no graphs produces no
    # aggregates for anything, so the run must fail through the SAME guard as an
    # empty selection rather than return normally and report COMPLETED with
    # nothing stored (``aggregated_data`` is graph-scoped and cascades). This sits
    # before BOTH clears, exactly like the empty-selection arm below and for the
    # same reason. The detail is a fixed sentence: there are no graph names to
    # join for this shape.
    if not graph_reads:
        logger.error(
            "No graphs found for dashboard: dashboard_id=%s, task_id=%s",
            dashboard_id,
            task_id,
        )
        raise AppException(
            code=ErrorCode.PROCESSING_EMPTY_SELECTION,
            detail=_empty_dashboard_detail(),
        )

    # Resolve the effective filter definitions ONCE, inside the caller's
    # transaction: the declarations come from the ``config`` the rebuild guard
    # already loaded (never a second dashboards.config read) and the bindings
    # from one dashboard-scoped ``get_bound_filter_definitions`` query. The
    # resulting ordered, deduplicated field list is what the aggregation groups
    # by and what the option writer keys on, so the stored dimension, the option
    # key and the read predicate name one canonical string. The resolver is pure
    # and this function opens no transaction and commits nothing.
    config_data = dashboard.config if dashboard is not None else None
    declared_filters = (
        config_data.get("filters") if isinstance(config_data, dict) else None
    )
    bound_filters = await DashboardFilterRepository().get_bound_filter_definitions(
        dashboard_id, db_session
    )
    effective_fields = [
        definition.field
        for definition in resolve_effective_filters(
            declared_filters, bound_filters
        ).definitions
    ]

    # The producer (DataService._execute_upload) builds
    # dict(config_response.settings), so metric_agg sits at the top level of
    # processing_config_dict -- the same shape _run_with_transaction reads its
    # settings from. Reading ["settings"]["metric_agg"] would always miss and
    # silently force "sum" (DP-002).
    #
    # ``or "sum"`` (not ``.get(k, "sum")``): dict(model) emits EVERY declared
    # field, so an unset metric_agg arrives as a PRESENT key carrying ``None``;
    # ``.get``'s default applies only to an ABSENT key, so a present ``None``
    # would reach the service resolver and raise (DP-101). Truthiness also
    # normalizes an empty-string value.
    #
    # The stored value is handed to the service unchanged. The service's
    # module-level ``_resolve_metric_agg`` is the single normalization point: it
    # strips, case-folds and resolves the name against
    # ``AggregationFunctionEnum``, and raises ``AppException`` with
    # ``VALIDATION_ERROR`` for an unrecognised value. The worker therefore
    # neither inspects the type nor constructs the enum here, so the measure keys
    # derived below and the measure columns ``aggregate_for_dashboard`` writes
    # are spelled from one resolved enum (DP-212, QLT-009).
    metric_agg = (processing_config_dict or {}).get("metric_agg") or "sum"

    # Use AggregationService for per-chart GROUP BY aggregation
    agg_service = AggregationService()
    records = await agg_service.aggregate_for_dashboard(
        df, graph_reads, effective_fields, metric_agg=metric_agg
    )

    # Convert records to StorageManager format
    aggregates = [
        {"graph_id": r["graph_id"], "dims": r["dims"], "metrics": r["metrics"]}
        for r in records
    ]

    # Empty-selection guard. A graph is "skipped" when the aggregation produced
    # no records for it, which means no graph dimension or metric column matched
    # the uploaded frame. This guard must sit before BOTH clears: the
    # ``clear_old=True`` delete inside StorageManager.save_aggregates and the
    # ``clear_dashboard_values`` below. The filter-value list is wiped
    # independently of the aggregate rows, so guarding only one of them still
    # loses data (DP-004).
    #
    # The filter-value clear is what makes an otherwise-harmless overwrite
    # destructive: the previous aggregate rows are kept by save_aggregates'
    # early return while clear_dashboard_values wipes the filter list, and the
    # run then writes COMPLETED. Failing here keeps the previous rows AND the
    # previous filter values, and reports the skipped graphs to the client via
    # the durable ``processing_logs.detail`` and the response ``detail`` field
    # (D-05-N(a): fail the run, naming the graphs that were skipped).
    produced_graph_ids = {record["graph_id"] for record in records}
    skipped_graph_names = [
        graph.name for graph in graph_reads if graph.id not in produced_graph_ids
    ]
    if skipped_graph_names:
        detail = _empty_selection_detail(skipped_graph_names)
        logger.error(
            "No aggregates produced for graphs=%s, dashboard_id=%s, task_id=%s",
            skipped_graph_names,
            dashboard_id,
            task_id,
        )
        raise AppException(
            code=ErrorCode.PROCESSING_EMPTY_SELECTION,
            detail=detail,
        )

    manager = StorageManager(db_session)
    clear_old = mode == UploadMode.OVERWRITE

    # --- APPEND measure-key contract (DP-212) --------------------------------
    # An APPEND upserts only the rows for the incoming dimension keys and leaves
    # every other stored row of the chart untouched, so a metric addition, a
    # metric removal, or an aggregation-function change would leave one chart
    # serving two incompatible measure-name vocabularies. The check therefore
    # runs in APPEND only, sits AFTER the empty-selection guard and BEFORE both
    # writes, and covers every stored row of every affected chart -- not just the
    # rows the incoming dimensions would touch. OVERWRITE replaces the rows
    # outright and is never checked.
    if not clear_old:
        # Expected keys per affected chart. The writer emits one
        # ``f"{metric}_{agg_name}"`` column per declared metric and drops
        # ``_``-prefixed helper aliases from the stored record, so this mirrors
        # exactly what a successful append would store. Computed metrics
        # (yoy/share/custom) are declared graph metrics and are covered by the
        # same formula.
        #
        # The suffix comes from the aggregation service's own resolver, not a
        # second ``AggregationFunctionEnum(...)``: the stored value is handed to
        # ``aggregate_for_dashboard`` unchanged, so deriving the expected names
        # through anything but that one resolver could compare the stored rows
        # against a vocabulary the writer never emits (DP-212, QLT-009).
        agg_name = _resolve_metric_agg(metric_agg).value
        expected_by_graph: dict[UUID, set[str]] = {
            graph.id: {
                key
                for key in (f"{metric}_{agg_name}" for metric in graph.metrics)
                if not key.startswith("_")
            }
            for graph in graph_reads
        }
        mismatched_graph_ids = await manager.find_measure_key_mismatches(
            dashboard_id, expected_by_graph
        )
        if mismatched_graph_ids:
            names_by_id = {graph.id: graph.name for graph in graph_reads}
            affected_names = sorted(
                names_by_id[graph_id] for graph_id in mismatched_graph_ids
            )
            logger.error(
                "APPEND refused: stored measures do not match the configuration, "
                "graphs=%s, dashboard_id=%s, task_id=%s",
                affected_names,
                dashboard_id,
                task_id,
            )
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail=_measure_contract_detail(affected_names),
            )

    processed = await manager.save_aggregates(
        dashboard_id=dashboard_id,
        aggregates=aggregates,
        clear_old=clear_old,
    )

    logger.info(
        "Aggregates stored: dashboard_id=%s, records=%d, mode=%s, processed=%d",
        dashboard_id,
        len(records),
        mode,
        processed,
    )

    # --- Filter vocabulary rebuild (DP-206 / DP-207) -------------------------
    # The vocabulary is cleared UNCONDITIONALLY, before the "has filters" guard.
    # A dashboard whose filters were all removed and then re-uploaded would
    # otherwise keep the option values of the previous configuration forever, and
    # reusing a filter name later would expose those stale values. Clearing here
    # sits in the caller's transaction (the aggregate write above and the
    # terminal COMPLETED below), so a failure still rolls all three back together.
    filter_names = effective_fields
    filter_values_repo = DashboardFilterValuesRepository()
    await filter_values_repo.clear_dashboard_values(dashboard_id, db_session)

    if filter_names:
        # Both write modes rebuild from the SAME bounded, deterministic DISTINCT
        # read over the dashboard's accumulated rows: the rows this run has
        # already written in the caller's transaction (OVERWRITE replaced them,
        # APPEND upserted into them). There is deliberately no second source --
        # the previous OVERWRITE branch read the in-memory, unbounded ``records``
        # list -- so identical stored data publishes identical option membership
        # in either mode (DP-207). The read only needs each filter field's
        # distinct values, so it stays bounded by ``max_filter_dim_values``
        # instead of reading every aggregate row (DP-109). The list is already
        # the canonical, deduplicated field list, so it is read and keyed
        # verbatim -- no name-to-field mapping is applied here.
        distinct_values = await manager.get_distinct_dim_values(
            dashboard_id,
            filter_names,
            limit=get_config().data.max_filter_dim_values,
        )
        distinct_records = [
            {"dims": {key: value}}
            for key, values in distinct_values.items()
            for value in values
        ]

        filter_values = await agg_service.extract_filter_values(
            distinct_records, filter_names
        )
        for fname, fvalues in filter_values.items():
            if fvalues:
                # Persist filter labels as text; the filter value column is
                # String-backed, so str() here keeps that contract honest.
                str_values = [str(value) for value in fvalues]
                await filter_values_repo.save_filter_values(
                    dashboard_id, fname, str_values, db_session
                )
                logger.info(
                    "Filter values saved: dashboard_id=%s, filter_name=%s, count=%d",
                    dashboard_id,
                    fname,
                    len(fvalues),
                )

    # The value save_aggregates returned is the authoritative "rows processed"
    # figure for this run (DP-106): the number of aggregate rows stored, not the
    # post-transform frame height. Return it so the caller can thread it into
    # the completion message and the returned rows_processed.
    return processed


async def process_csv_background(
    file_path_str: str,
    task_id: str,
    dashboard_id_str: str,
    processing_config_dict: dict[str, Any] | None = None,
    mode: str = "overwrite",
    db_session: AsyncSession | None = None,
) -> dict[str, Any]:
    """Background task entry point for CSV processing.

    This function is the async implementation of the CSV processing job. The
    RQ worker invokes it through the synchronous ``process_csv_background_sync``
    wrapper.

    Args:
        file_path_str: Path to CSV file as string.
        task_id: Task ID (UUID string).
        dashboard_id_str: Dashboard ID as string.
        processing_config_dict: Processing configuration dictionary.
        mode: Upload mode (overwrite or append).
        db_session: Optional database session for testing. If None, creates a new session.

    Returns:
        dict: Processing result.
    """
    logger.info(
        "Starting background processing: task_id=%s, dashboard_id=%s, mode=%s",
        task_id,
        dashboard_id_str,
        mode,
    )

    # Use the internal implementation with optional session
    result = await _process_csv_file_async(
        file_path_str=file_path_str,
        task_id=task_id,
        dashboard_id_str=dashboard_id_str,
        processing_config_dict=processing_config_dict,
        mode=mode,
        db_session=db_session,
    )
    return result


def process_csv_background_sync(
    file_path_str: str,
    task_id: str,
    dashboard_id_str: str,
    processing_config_dict: dict[str, Any] | None = None,
    mode: str = "overwrite",
) -> dict[str, Any]:
    """RQ worker entry point (sync wrapper).

    This function is called by RQ worker in a separate process.
    Runs the async implementation using asyncio.run().

    The module-global async engine is disposed in a finally block so a failed
    job still releases its connection pool. rq's default Worker forks a work
    horse per job, and a pool created in the parent would otherwise survive
    across os.fork and be shared unsafely between parent and child.

    Args:
        file_path_str: Path to CSV file as string.
        task_id: Task ID (UUID string).
        dashboard_id_str: Dashboard ID as string.
        processing_config_dict: Processing configuration dictionary.
        mode: Upload mode (overwrite or append).

    Returns:
        dict: Processing result.
    """
    from mkobi.db.session import dispose_engine

    async def _run_and_dispose() -> dict[str, Any]:
        """Run the job on one loop, then dispose the engine on that same loop."""
        try:
            return await process_csv_background(
                file_path_str=file_path_str,
                task_id=task_id,
                dashboard_id_str=dashboard_id_str,
                processing_config_dict=processing_config_dict,
                mode=mode,
            )
        finally:
            # dispose_engine is async, so drive it from this sync wrapper. Running
            # it in the same loop that ran the job (not in a second asyncio.run
            # after the first loop closed) keeps the pooled connection bound to
            # the loop that created it, so the release is clean on success and on
            # failure alike.
            await dispose_engine()

    return asyncio.run(_run_and_dispose())


# Time source for the reconciler loop and its renewal job. Production awaits the
# event-loop timer; tests inject a clock-backed sleep so a tick that outlives the
# lease TTL can be exercised without any real waiting.
SleepFn = Callable[[float], Awaitable[None]]


async def _sleep(seconds: float) -> None:
    """Production time source for the reconciler loop and its renewal job."""
    await asyncio.sleep(seconds)


# The renewal job wakes this many times per lease TTL, so ownership is confirmed
# long before expiry even while the tick is inside a long but interruptible unit
# of work.
_RENEWAL_SLICES_PER_TTL = 3


class _OwnershipLost(Exception):
    """Internal tick signal: the lease is provably owned by another replica.

    Raised at a dispatch boundary once the unit that already started has
    settled, so the tick unwinds instead of starting the next unit. It never
    escapes the loop, and it is not a correctness gate: the per-item state
    predicates still decide whether any individual row is safe to touch.
    """


def _renewal_interval_seconds(lease: ReconcilerLease) -> float:
    """Seconds between renewal attempts: a third of the TTL, at least one."""
    return max(1.0, lease.ttl_seconds / _RENEWAL_SLICES_PER_TTL)


def _ownership_lost(lease: ReconcilerLease | None) -> bool:
    """Whether this replica has *provably* lost the lease.

    Only ``NOT_HOLDER`` counts as a known loss. ``UNPROTECTED`` is the
    documented fail-open state - Redis is unreachable but this replica may still
    be the only sweeper - so work continues; ``HOLDER`` and the pre-election
    ``UNKNOWN`` permit it too.
    """
    return lease is not None and lease.position is ReconcilerLeaseState.NOT_HOLDER


def _require_ownership(lease: ReconcilerLease | None) -> None:
    """Stop the tick before its next unit when ownership is provably gone."""
    if _ownership_lost(lease):
        raise _OwnershipLost


def _dispatch_allowed(lease: ReconcilerLease | None) -> bool:
    """Position check handed to the managed reconciler before each candidate."""
    return not _ownership_lost(lease)


async def _renew_lease_while_holder(
    lease: ReconcilerLease,
    status: ReconcilerStatus | None,
    sleep: SleepFn,
    interval_seconds: float,
) -> None:
    """Keep the held lease alive for as long as the reconciler loop runs.

    Exactly one of these runs per running reconciler. It renews while the tick
    is *working*, not only while it sleeps, so a unit of valid work that
    outlives the TTL does not lose ownership. Every iteration waits first: a
    failing Redis therefore cannot turn this into a zero-delay spin, and an
    unexpected error is caught here rather than escaping into a dead task.

    The outcome is published on the shared status snapshot, keeping the two
    distinguishable states distinct: ``NOT_HOLDER`` means another replica owns
    the key (a known loss, so the loop stops dispatching) while ``UNPROTECTED``
    means Redis could not be reached (the documented fail-open state).

    Args:
        lease: The lease this loop owns.
        status: Optional shared status snapshot, advanced on every outcome.
        sleep: Time source.
        interval_seconds: Wait before each renewal attempt.
    """
    while True:
        await sleep(interval_seconds)
        try:
            if not lease.is_holder:
                # Nothing to keep alive: the loop has not won the lease yet, or
                # it has already been released.
                continue
            state = await lease.renew_or_reelect()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.warning(
                "Reconciler lease renewal raised; retrying after the next interval",
                exc_info=True,
            )
            continue
        if state == ReconcilerLeaseState.NOT_HOLDER:
            if status is not None:
                status.lease_state = ReconcilerLeaseState.NOT_HOLDER
            logger.warning(
                "Reconciler lease is owned by another replica; "
                "stopping dispatch at the next boundary"
            )
        elif state == ReconcilerLeaseState.UNPROTECTED:
            if status is not None:
                status.lease_state = ReconcilerLeaseState.UNPROTECTED
            logger.critical(
                "Reconciler lease renewal could not reach Redis; "
                "continuing to sweep unprotected"
            )
        elif status is not None:
            status.lease_state = ReconcilerLeaseState.HOLDER


def _record_operation_outcome(
    status: ReconcilerStatus | None,
    operation: ReconcilerOperation,
    *,
    ok: bool,
    observed_at: datetime,
    count: int = 0,
    failed_count: int = 0,
    error: BaseException | None = None,
) -> None:
    """Publish one operation's bounded outcome to the shared snapshot.

    Only the operation name, an ok flag, the bounded counts, the tick timestamp
    and - on failure - the exception's class name are retained. The exception
    text is never stored: it can carry paths, hosts or queries, and this
    snapshot is destined for the health surface.

    Args:
        status: Shared snapshot, or ``None`` when the loop runs without one.
        operation: Which operation this outcome belongs to.
        ok: Whether the operation completed without raising.
        observed_at: Timestamp of the tick this outcome belongs to.
        count: Bounded count the operation reports.
        failed_count: Bounded failure count the operation reports.
        error: The caught exception, when the operation failed.
    """
    if status is None:
        return
    status.record_operation(
        operation,
        ok=ok,
        count=count,
        failed_count=failed_count,
        observed_at=observed_at,
        error_category=type(error).__name__ if error is not None else None,
    )


async def _publish_reconciler_heartbeat(
    lease: ReconcilerLease | None,
    status: ReconcilerStatus | None,
    *,
    holding: bool,
) -> None:
    """Publish the holder-bound aggregate heartbeat for this tick.

    Only the current lease holder writes; a non-holder, or a loop running
    without a snapshot, publishes nothing. The write is owner-checked inside the
    lease, so an expired or previous holder cannot refresh it. A Redis failure is
    contained here: observability must never break the sweep.

    Args:
        lease: The lease guarding the loop, or ``None``.
        status: The shared snapshot to publish, or ``None``.
        holding: Whether this replica currently owns the lease.
    """
    if lease is None or status is None or not holding:
        return
    try:
        await lease.publish_heartbeat(status)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        logger.warning("Could not publish reconciler heartbeat: %s", e)


async def _sweep_stale_temp_files_off_loop() -> CleanupResult:
    """Run the synchronous stale-file sweep on a worker thread, exactly once.

    ``cleanup_stale_temp_files`` walks both upload topologies on the local
    filesystem. Running it inline on the event loop let a slow directory stall
    the heartbeat and every other coroutine for the whole sweep. It is handed to
    ``asyncio.to_thread`` and awaited once, so the tick still observes this
    sweep's result before it reports success.

    Cancellation does not abandon the sweep: a worker thread cannot be
    interrupted, so this waits for the thread to finish before the cancellation
    is re-raised. The caller releases the reconciler lease only after this task
    has completed, which keeps the lease effective until the offloaded work
    exits. Lease renewal semantics remain with plan 03 TXN-205.

    Returns:
        CleanupResult: The sweep's own deleted/already_gone/failed counts.
    """
    sweep = asyncio.create_task(asyncio.to_thread(cleanup_stale_temp_files))
    try:
        return await asyncio.shield(sweep)
    except asyncio.CancelledError:
        # The shield keeps the thread's task alive after the outer cancellation.
        # Wait for it here so shutdown cannot release the lease mid-sweep; a
        # failure of the abandoned sweep is logged rather than replacing the
        # cancellation the caller is shutting down with.
        try:
            await sweep
        except Exception:
            logger.exception("Stale temp file sweep failed during shutdown")
        raise


async def start_stale_processing_cleanup_task(
    interval_seconds: int = 300,  # Run every 5 minutes by default
    timeout_minutes: int = DEFAULT_STALE_PROCESSING_TIMEOUT_MINUTES,
    lease: ReconcilerLease | None = None,
    status: ReconcilerStatus | None = None,
    sleep: SleepFn = _sleep,
) -> None:
    """Start background task for cleaning up stale processing logs.

    This function runs indefinitely on each tick, marking stale PROCESSING
    entries as FAILED, reclaiming orphaned UPLOADED entries whose job never
    materialised, settling abandoned legacy deliveries of the configured cohort,
    removing stale temporary upload files and reconciling managed batches. All
    five operations run here, on the same tick, under one horizon and one
    cancellation path; the database sweeps are disjoint by status (PROCESSING,
    UPLOADED, QUEUED), so they never contend for the same row. The temp-file
    sweep is blocking filesystem work, so it is offloaded to a worker thread and
    awaited once, rather than blocking the event loop for the duration of the
    sweep.

    The orphan reclamation used to run only once per process, from
    ``app.py::lifespan`` at boot. Moving it onto this loop is what makes a
    stranded ``uploaded`` row recover on a tick rather than wait for a restart.
    Likewise, the temp-file sweep used to run only from
    ``DatabaseStarter.startup``; a removal that failed there was never retried
    until a human restarted a process. It now shares this loop, so a failed
    removal is retried on the next tick.

    Each operation - and the lease stage itself - has its own failure boundary.
    A failure in one operation is logged, recorded on the snapshot, and does not
    skip the operations that follow it, so the independently recoverable sweeps
    are never coupled by one exception. Only ``asyncio.CancelledError`` is
    allowed to abort the tick: an operational ``Exception`` is contained here.

    When a ``lease`` is supplied the loop is guarded so that, among several
    replicas, only the single lease holder sweeps. The guard fails **open**: an
    unreachable Redis still sweeps (Redis is a load-and-observability
    optimisation, never a correctness gate), while a reachable Redis holding
    another replica's lease is the only case that skips - it is proof a live
    sweeper exists. All five operations inherit this guard, so under a lease
    exactly one replica reclaims orphans, settles abandoned deliveries, removes
    stale files and reconciles managed batches; when Redis is unreachable every
    replica does, which is the fail-open direction.

    The ``status`` snapshot separates the attempt from full success. Every tick
    that runs the operations advances ``last_tick_at`` and records a bounded
    per-operation outcome; only a tick in which all five operations succeed
    advances ``last_success_at`` and the published totals. Counts produced by
    operations that succeeded during a partial tick are held and published by
    the next fully-successful tick, so a sibling's failure never hides work that
    was actually disposed of.

    While a lease is supplied, exactly one renewal job runs beside the loop for
    its whole lifetime. It keeps the held lease alive across the tick's work and
    its idle time - not only at the loop top or during the idle sleep - and it is
    cancelled and joined before this function returns, which is ahead of
    ``lifespan``'s token-checked release. The ownership position it resolves is
    consulted before each of the four legacy sweeps and before every bounded
    managed candidate; a *provable* loss stops dispatch at the next boundary
    after the started unit settles. The lease stays load control: the per-item
    state predicates and idempotent cleanup remain the correctness gates.

    Args:
        interval_seconds: Interval between cleanup runs in seconds.
        timeout_minutes: Timeout threshold for considering entries stale.
        lease: Optional lease guarding the loop. When None the loop always sweeps.
        status: Optional shared status snapshot, advanced on every completed tick.
        sleep: Time source for the interval and for the renewal job. Tests inject
            a clock-backed sleep so ownership can be exercised without real waits.
    """
    logger.info(
        "Starting stale processing cleanup task (interval=%ds, timeout=%dm)",
        interval_seconds,
        timeout_minutes,
    )
    from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler
    managed_reconciler = IngestionBatchReconciler()

    def start_renewal_job() -> asyncio.Task[None]:
        """Start the one renewal job that keeps this loop's lease alive."""
        assert lease is not None
        return asyncio.create_task(
            _renew_lease_while_holder(
                lease, status, sleep, _renewal_interval_seconds(lease)
            )
        )

    renewal_task: asyncio.Task[None] | None = (
        start_renewal_job() if lease is not None else None
    )
    # Whether this replica currently owns the lease. A holder's lease is kept
    # alive by the renewal job; a replica that is not the holder retries
    # acquisition each tick. The renewal job is the only renewer, so the tick
    # never races it for the token.
    holding = lease.is_holder if lease is not None else False
    # Counts produced since the last fully-successful tick. A partial tick holds
    # its succeeded operations' counts here instead of publishing them; the next
    # fully-successful tick publishes the accumulated total, so the established
    # swept/failed totals are retained rather than reset by a sibling failure.
    pending_swept = 0
    pending_failed = 0
    try:
        while True:
            try:
                if lease is not None:
                    # The lease stage is its own failure boundary. Its helpers
                    # already absorb Redis errors; an unexpected failure here must
                    # still not skip the five operations, so it is contained and the
                    # tick proceeds unprotected (fail open).
                    try:
                        if status is not None:
                            # A clean stage clears any marker from an earlier tick;
                            # only an actual raise re-sets it below.
                            status.clear_lease_error()
                        if holding:
                            # The renewal job is the only renewer, so two renewals
                            # can never race the token. Publish the position it last
                            # resolved; a provable loss stops this tick before any
                            # work starts and returns this replica to the election.
                            if status is not None:
                                status.lease_state = lease.position
                            if _ownership_lost(lease):
                                holding = False
                                logger.warning(
                                    "Reconciler lease is owned by another replica; "
                                    "returning to election and delaying this tick"
                                )
                                await sleep(interval_seconds)
                                continue
                        else:
                            outcome = await lease.acquire()
                            if outcome == LeaseAcquisitionResult.NOT_ACQUIRED:
                                # Redis was reached and another replica holds the
                                # lease. Normal state, not an error - do not sweep.
                                if status is not None:
                                    status.lease_state = ReconcilerLeaseState.NOT_HOLDER
                                logger.info(
                                    "Stale processing reconciler lease held by another replica; skipping sweep"
                                )
                                await sleep(interval_seconds)
                                continue
                            if outcome == LeaseAcquisitionResult.UNREACHABLE:
                                # Fail open: without Redis we cannot prove a holder
                                # exists, and skipping would silently disable the only
                                # sweeper of PROCESSING rows. Sweep unprotected and
                                # report loudly.
                                if status is not None:
                                    status.lease_state = (
                                        ReconcilerLeaseState.UNPROTECTED
                                    )
                                logger.critical(
                                    "Reconciler lease unreachable; sweeping without protection"
                                )
                            else:
                                holding = True
                                if status is not None:
                                    status.lease_state = ReconcilerLeaseState.HOLDER
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        if status is not None:
                            status.lease_state = ReconcilerLeaseState.UNPROTECTED
                            # Distinguish "the lease code raised" from the deliberate
                            # Redis-unreachable fail-open (which returns normally).
                            status.record_lease_error(e)
                        logger.exception(
                            "Reconciler lease stage failed; sweeping unprotected: %s", e
                        )

                # One timestamp for the whole tick so every operation's outcome and
                # the success marker share one observation time.
                tick_at = datetime.now(UTC)
                tick_complete = True

                # Ownership is consulted before every bounded unit, so a replica
                # whose lease was provably taken by another stops at the next
                # boundary. A unit already started is allowed to settle first.
                # 1. Stale PROCESSING rows -> FAILED.
                _require_ownership(lease)
                try:
                    count = await cleanup_stale_processing_logs(
                        timeout_minutes=timeout_minutes
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    tick_complete = False
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS,
                        ok=False,
                        observed_at=tick_at,
                        error=e,
                    )
                    logger.exception(
                        "Stale PROCESSING sweep failed; continuing with the remaining sweeps: %s",
                        e,
                    )
                else:
                    pending_swept += count
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.CLEANUP_STALE_PROCESSING_LOGS,
                        ok=True,
                        observed_at=tick_at,
                        count=count,
                    )

                # 2. Orphaned UPLOADED rows on the same tick and under the same guard.
                # It shares the sweep's horizon so "too old" cannot diverge between
                # the two disjoint-by-status sweeps.
                _require_ownership(lease)
                try:
                    orphaned = await mark_orphaned_uploaded_logs_failed(
                        timeout_minutes=timeout_minutes
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    tick_complete = False
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.MARK_ORPHANED_UPLOADED_LOGS_FAILED,
                        ok=False,
                        observed_at=tick_at,
                        error=e,
                    )
                    logger.exception(
                        "Orphaned UPLOADED sweep failed; continuing with the remaining sweeps: %s",
                        e,
                    )
                else:
                    pending_swept += orphaned
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.MARK_ORPHANED_UPLOADED_LOGS_FAILED,
                        ok=True,
                        observed_at=tick_at,
                        count=orphaned,
                    )

                # 3. Settle abandoned legacy deliveries of the configured cohort on
                # the same tick and under the same guard. A row kept on an
                # unverifiable submission can only be settled once the cohort says
                # its identity is deterministic and the grace says its submission
                # can no longer publish; the sweep checks the cohort before it
                # opens any broker client, so a deployment that has not cut over
                # pays nothing. It settles rows only -- the accepted artefact path
                # is per-user and stays with the age sweep below -- and it keeps
                # its own counters, never ``last_swept_count``.
                _require_ownership(lease)
                try:
                    settled = await settle_abandoned_legacy_deliveries(status=status)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    tick_complete = False
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.SETTLE_ABANDONED_LEGACY_DELIVERIES,
                        ok=False,
                        observed_at=tick_at,
                        error=e,
                    )
                    logger.exception(
                        "Legacy-delivery settlement failed; continuing with the remaining sweeps: %s",
                        e,
                    )
                else:
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.SETTLE_ABANDONED_LEGACY_DELIVERIES,
                        ok=True,
                        observed_at=tick_at,
                        count=settled,
                    )

                # 4. Stale temp upload files on the same tick and under the same
                # guard. The result carries three counts: ``deleted`` is the sweep's
                # count contract (only files this replica won; concurrent sweepers'
                # ``deleted`` values sum to the files removed exactly once),
                # ``already_gone`` is a benign lost race, and ``failed`` is a real
                # removal error carried in its own field, never summed into the sweep.
                _require_ownership(lease)
                try:
                    files = await _sweep_stale_temp_files_off_loop()
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    tick_complete = False
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.CLEANUP_STALE_TEMP_FILES,
                        ok=False,
                        observed_at=tick_at,
                        error=e,
                    )
                    logger.exception(
                        "Stale temp-file sweep failed; continuing with the remaining sweeps: %s",
                        e,
                    )
                else:
                    pending_swept += files.deleted
                    pending_failed += files.failed
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.CLEANUP_STALE_TEMP_FILES,
                        ok=True,
                        observed_at=tick_at,
                        count=files.deleted,
                        failed_count=files.failed,
                    )

                # 5. Managed-batch reconciliation, last so a failure in any precursor
                # no longer skips it. It consults the same ownership position before
                # each bounded candidate, so it stops dispatching between units
                # rather than aborting the one in flight.
                _require_ownership(lease)
                try:
                    recovered, cleaned = await managed_reconciler.tick(
                        should_continue=lambda: _dispatch_allowed(lease),
                        status=status,
                    )
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    tick_complete = False
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.RECONCILE_MANAGED_BATCHES,
                        ok=False,
                        observed_at=tick_at,
                        error=e,
                    )
                    logger.exception(
                        "Managed batch reconciliation failed; continuing: %s", e
                    )
                else:
                    _record_operation_outcome(
                        status,
                        ReconcilerOperation.RECONCILE_MANAGED_BATCHES,
                        ok=True,
                        observed_at=tick_at,
                        count=recovered + cleaned,
                    )

                if tick_complete:
                    if status is not None:
                        status.record_success(
                            pending_swept, pending_failed, observed_at=tick_at
                        )
                    pending_swept = 0
                    pending_failed = 0

                # Publish the aggregate heartbeat under the held lease. It carries
                # the same attempt/full-success separation as the local snapshot, so
                # a partial tick advances the attempt time without looking like full
                # success. Only the current holder writes; a non-holder publishes
                # nothing.
                await _publish_reconciler_heartbeat(lease, status, holding=holding)
            except _OwnershipLost:
                # The renewal job provably lost the lease to another replica.
                # Stop dispatching for this tick and return to the election on the
                # next one; a unit that already started has settled.
                holding = False
                logger.warning(
                    "Reconciler lease was lost to another replica; "
                    "stopped dispatching for this tick"
                )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.exception("Error during stale processing cleanup: %s", e)
            # The dedicated renewal job keeps the held lease alive across the
            # whole interval, so the loop only waits out its own period here.
            await sleep(interval_seconds)

    finally:
        # Join the renewal job before this function returns: ``lifespan`` awaits
        # this task and only then releases the lease with its owner token, so no
        # renewal can race the release. The shared Redis client is untouched -
        # this job only borrows it.
        if renewal_task is not None:
            renewal_task.cancel()
            try:
                await renewal_task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.warning(
                    "Reconciler lease renewal job raised during shutdown", exc_info=True
                )
