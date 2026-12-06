"""File processing logic for data upload.

Provides validation, upload processing, and task management functions
extracted from DataService to improve modularity and testability.
"""

from pathlib import Path
from typing import Any, cast
from uuid import UUID

import magic
import polars as pl
from sqlalchemy.exc import DBAPIError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.config import get_config
from mkobi.core.logging_config import get_logger
from mkobi.core.task_queue import (
    ENQUEUE_FAILURE_DETAIL,
    admit_intake,
    enqueue_job,
    inspect_legacy_delivery,
    legacy_job_id,
)
from mkobi.db.advisory_lock import is_lock_timeout_error
from mkobi.db.session import get_session
from mkobi.models.enums import (
    ErrorCode,
    MimeTypeEnum,
    ProcessingStatus,
    UploadMode,
)
from mkobi.utils import staging_capacity
from mkobi.utils.exceptions import AppException
from mkobi.utils.file_utils import get_user_temp_dir

logger = get_logger(__name__)

#: The fixed sentence a compensated acceptance refusal is recorded with. It
#: names the failure class only: the broker error's own text can carry the
#: endpoint, so no exception text is ever persisted on the row.
LEGACY_ACCEPTANCE_REFUSAL_MESSAGE = "Upload accepted, delivery refused"


class LegacyDeliveryRefused(Exception):
    """A submission the broker conclusively never accepted.

    Raised by :func:`enqueue_processing_job` when the inspection reports the
    derived job absent, which is definite because RQ publishes the job hash and
    the queue entry in one transaction. It carries the sanitized ``AppException``
    the submission seam raised, so the acceptance path can compensate and then
    re-raise exactly that error.

    Attributes:
        original: The sanitized submission failure.
    """

    def __init__(self, original: AppException) -> None:
        super().__init__(original.detail)
        self.original = original


class LegacyDeliveryAmbiguous(Exception):
    """A submission whose delivery the broker could not verify.

    The job may well exist -- a present job, an unreachable broker, a transport
    timeout, or a cancellation whose thread may still publish -- so the
    acceptance path keeps both the row and the artefact.

    Attributes:
        original: The sanitized submission failure.
    """

    def __init__(self, original: AppException) -> None:
        super().__init__(original.detail)
        self.original = original


class _AcceptanceRefused(Exception):
    """A definite acceptance refusal, with the row and artefact it leaves behind.

    Attributes:
        log_id: The committed processing-log id to compensate.
        artefact_path: The file to remove when compensation wins: the final path
            after a successful move, the staged path when the move was refused.
        original: The exception the acceptance path re-raises.
    """

    def __init__(
        self, log_id: UUID, artefact_path: Path, original: BaseException
    ) -> None:
        super().__init__(str(original))
        self.log_id = log_id
        self.artefact_path = artefact_path
        self.original = original


def detect_mime_type_from_content(file_path: Path) -> str:
    """Detect MIME type from actual file content using libmagic.

    libmagic is a hard startup dependency: ``main.check_dependencies`` refuses
    to start the backend when ``python-magic`` is not importable, so there is
    no heuristic fallback and no host-dependent branch. The verdict is the
    container's libmagic version, not the host's.

    Args:
        file_path: Path to the file to analyze.

    Returns:
        str: Detected MIME type string.
    """
    with open(file_path, "rb") as f:
        file_buffer = f.read(2048)
    detected_mime = magic.from_buffer(file_buffer, mime=True)
    return detected_mime or "application/octet-stream"


def _is_structurally_csv(file_path: Path, csv_separator: str = ",") -> bool:
    """Recognize bounded CSV structure using a trusted configured separator."""
    try:
        df = pl.read_csv(
            file_path, separator=csv_separator, n_rows=10, raise_if_empty=False
        )
    except pl.exceptions.PolarsError:
        return False
    return bool(df.shape[1] >= 2)


def validate_mime_type(file_path: Path, *, csv_separator: str = ",") -> MimeTypeEnum:
    """Detect content using libmagic; allow plain text only with valid CSV structure.

    Raises:
        AppException: With ``ErrorCode.INVALID_FILE_TYPE`` when the detected
            MIME type is not allowed (and plain text is not a structurally valid
            CSV). The verdict is decided here and carried by the exception, so a
            boundary never re-derives it from message text.
    """
    detected_mime = detect_mime_type_from_content(file_path)
    allowed_mime_types = MimeTypeEnum.allowed_values()
    if detected_mime not in allowed_mime_types:
        if detected_mime == "text/plain" and _is_structurally_csv(
            file_path, csv_separator
        ):
            logger.info("MIME fallback admitted text/plain as CSV: %s", file_path.name)
            return MimeTypeEnum.TEXT_CSV
        logger.error(
            "Invalid MIME-type detected: %s. Allowed: %s",
            detected_mime,
            allowed_mime_types,
        )
        raise AppException(
            code=ErrorCode.INVALID_FILE_TYPE,
            detail=f"Detected MIME type {detected_mime} not allowed",
        )
    return MimeTypeEnum(detected_mime)


def validate_file(
    file_path: Path,
    filename: str | None,
    content_type: str | None,
    max_file_size: int,
    *,
    csv_separator: str = ",",
) -> tuple[int, MimeTypeEnum]:
    """Validate uploaded file.

    Checks file content, MIME type, format, and size limits.
    MIME type is detected from file content (not client header) to prevent spoofing.

    Args:
        file_path: Path to the uploaded file.
        filename: Original filename from upload.
        content_type: MIME type from upload header (unused - detected from content instead).
        max_file_size: Maximum allowed file size in bytes.

    Returns:
        tuple[int, MimeTypeEnum]: The file size in bytes and the detected,
            admitted MIME type. The caller derives the stored extension from
            the MIME type, not from ``filename``.

    Raises:
        AppException: With a typed code per failure class, decided here rather
            than left for a boundary to guess from message text (DP-209):
            ``FILE_UPLOAD_ERROR`` when the file is absent, ``VALIDATION_ERROR``
            when the content is empty, ``INVALID_FILE_TYPE`` when the MIME
            verdict or the filename extension is not allowed, and
            ``FILE_TOO_LARGE`` when the content exceeds ``max_file_size``.
    """
    # 1. Check file exists and get size
    if not file_path.exists():
        raise AppException(code=ErrorCode.FILE_UPLOAD_ERROR, detail="File not found")

    file_size = file_path.stat().st_size

    # Check file content is not empty
    if file_size == 0:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR, detail="File content is empty"
        )

    # 2. Check MIME-type from file content (prevents spoofing)
    detected_mime = (
        validate_mime_type(file_path)
        if csv_separator == ","
        else validate_mime_type(file_path, csv_separator=csv_separator)
    )

    # 3. Check file format
    config = get_config()
    allowed_extensions = config.allowed_file_types
    if filename and not any(
        filename.lower().endswith(ext.lower()) for ext in allowed_extensions
    ):
        logger.error(
            "Invalid file format: %s. Allowed: %s",
            filename,
            allowed_extensions,
        )
        raise AppException(
            code=ErrorCode.INVALID_FILE_TYPE,
            detail=(
                f"Invalid file format: '{filename}'. "
                f"Allowed formats: {', '.join(allowed_extensions)}"
            ),
        )

    # 4. Check file size
    if file_size > max_file_size:
        logger.error(
            "File exceeds maximum size: %s (%d > %d)",
            filename,
            file_size,
            max_file_size,
        )
        raise AppException(
            code=ErrorCode.FILE_TOO_LARGE,
            detail=(
                f"File '{filename}' exceeds maximum size "
                f"({file_size} > {max_file_size} bytes)"
            ),
        )

    logger.info("File validated successfully: %s (%d bytes)", filename, file_size)
    return file_size, detected_mime


def _classify_move_failure(error: Exception) -> BaseException:
    """Return the error the acceptance path re-raises for a refused final move.

    Exhaustion of the staging volume is a capacity refusal, not an internal
    fault. The move did not happen, so the upload is refused exactly like any
    other refused move -- the same compensation applies -- but the caller must be
    told to retry once the volume frees space, which is the retryable
    ``UPLOAD_STORAGE_UNAVAILABLE`` the upload routes publish, instead of a
    generic ``INTERNAL_ERROR`` for a condition that clears itself.

    Args:
        error: The exception the final move raised.

    Returns:
        BaseException: The capacity refusal for an exhausted volume, otherwise
            the original error unchanged.
    """
    if staging_capacity.is_storage_exhausted(error):
        logger.warning(
            "Staging volume exhausted while finalizing a committed upload",
            exc_info=True,
        )
        return cast(
            BaseException,
            staging_capacity.storage_unavailable_error(
                "the staging volume is out of space while finalizing the upload"
            ),
        )
    return error


async def process_upload_with_session(
    file_path: Path,
    dashboard_id: UUID,
    log_repo: Any,
    filename: str | None,
    content_type: str | None,
    mode: UploadMode,
    max_file_size: int,
    db: AsyncSession,
    user_id: UUID,
    processing_config: dict[str, Any] | None = None,
) -> UUID:
    """Process uploaded file with an active session.

    Validates, renames to final location with log ID, creates processing log,
    and enqueues the background job.

    Args:
        file_path: Path to the uploaded file (already streamed to temp).
        dashboard_id: Target dashboard ID.
        log_repo: Processing log repository.
        filename: Original filename.
        content_type: MIME type of uploaded file.
        mode: Upload mode (OVERWRITE clears old data, APPEND keeps it).
        max_file_size: Maximum allowed file size in bytes.
        db: Database session.
        user_id: Uploading user ID; selects the per-user temp tree the file is
            moved into.
        processing_config: Optional processing configuration for transformations.

    Returns:
        UUID: The processing log ID (task ID).

    Raises:
        AppException: If file validation fails; the raised exception carries
            the typed code decided by :func:`validate_file` (for example
            ``INVALID_FILE_TYPE`` or ``FILE_TOO_LARGE``). A delivery refusal
            after the commit is reported with ``FILE_PROCESSING_ERROR``, and a
            final move refused because the staging volume is full is reported
            with the retryable ``UPLOAD_STORAGE_UNAVAILABLE``. Intake refused
            because the shared queue is at capacity (or could not be verified)
            is reported with the retryable ``UPLOAD_QUEUE_UNAVAILABLE`` and a
            finite ``Retry-After``; nothing durable exists at that point.
        OSError: If file cannot be moved to final location for any reason other
            than an exhausted staging volume.
    """
    # Validate file at temp path. The detector's verdict is returned so the
    # stored extension below is derived from the bytes, not the caller's name.
    file_size, detected_mime = validate_file(
        file_path, filename, content_type, max_file_size
    )

    # The final artefact lives in the uploader's per-user temp tree, which
    # get_user_temp_dir creates (mkdir parents=True, exist_ok=True).
    upload_dir = get_user_temp_dir(user_id)

    # NAMING INVARIANT: the stored artefact is named after its bytes. The
    # extension below comes from the detected MIME type, so a stored name can
    # never claim a compression the bytes do not have. The client-supplied
    # filename no longer determines the stored extension.
    file_ext = f".{detected_mime.extension.value}"

    # Admission pressure is decided BEFORE anything durable exists. The gate
    # sits after validation (so a malformed or oversized input keeps its 415/413
    # and an unauthorized caller its 403) and before the log row, the QUEUED
    # transition and the commit. A refusal therefore leaves no processing log,
    # no QUEUED row, no moved artefact and no submitted job -- the retry is a
    # first attempt against an unchanged dashboard. The permit is held across
    # the commit, the move and the delivery attempt and released in the context
    # manager's ``finally``.
    async with admit_intake():
        # Create processing log entry with STARTED status first
        log = await log_repo.create_log(
            db=db,
            dashboard_id=dashboard_id,
            status=ProcessingStatus.STARTED,
            message=f"Upload started with mode={mode}",
        )
        await db.flush()

        logger.info("File validated for processing: size=%d, mode=%s", file_size, mode)

        # Update status to QUEUED after validation
        await log_repo.update_status(
            log_id=log.id,
            status=ProcessingStatus.QUEUED,
            message=f"File accepted, awaiting processing. mode={mode}",
            db=db,
        )

        # Commit the accepting path BEFORE the move and the enqueue. The commit
        # is the transaction boundary: a failure here must leave no job in RQ
        # and no file at a final path, so both effects are ordered after it. A
        # file move or an enqueue that raced ahead of the commit is irreversible
        # and cannot be retracted by a rollback (RQ submission is out-of-process).
        #
        # The two residual directions after the commit are resolved explicitly:
        #   - a DEFINITE refusal -- the move is refused (including because the
        #     staging volume is full), or the broker conclusively never accepted
        #     the job -- is compensated on its own session by a conditional
        #     QUEUED -> FAILED transition, and the artefact left behind is
        #     removed only when that transition was won;
        #   - an UNVERIFIABLE delivery -- a present job, an unreachable broker, a
        #     transport timeout, or a cancellation that may still publish --
        #     keeps both the row and the artefact, so the worker or the
        #     reconciler can still settle it. Nothing here removes them.
        await db.commit()

        final_file_path = upload_dir / f"{log.id}{file_ext}"
        queue_job_id: str | None = None
        failure: BaseException | None = None
        try:
            queue_job_id = await _deliver_committed_upload(
                file_path=file_path,
                final_file_path=final_file_path,
                task_id=cast(UUID, log.id),
                dashboard_id=dashboard_id,
                mode=mode,
                processing_config=processing_config,
                log_repo=log_repo,
            )
        except _AcceptanceRefused as refused:
            await _compensate_refused_acceptance(refused, log_repo=log_repo)
            failure = refused.original
        except LegacyDeliveryAmbiguous as ambiguous:
            logger.error(
                "Delivery unverified; keeping the committed row and the artefact: "
                "task_id=%s, path=%s",
                log.id,
                final_file_path,
            )
            failure = ambiguous.original
        # Re-raised outside the handler on purpose: the exception object is the
        # one the submission seam raised, so its sanitized detail and its broker
        # cause both survive instead of being replaced by a chain around this
        # frame.
        if failure is not None:
            raise failure

        logger.info(
            "Task enqueued: queue_job_id=%s, task_id=%s, dashboard_id=%s, mode=%s, config=%s",
            queue_job_id,
            log.id,
            dashboard_id,
            mode,
            "present" if processing_config else "none",
        )

        return cast(UUID, log.id)


async def _deliver_committed_upload(
    *,
    file_path: Path,
    final_file_path: Path,
    task_id: UUID,
    dashboard_id: UUID,
    mode: UploadMode,
    processing_config: dict[str, Any] | None,
    log_repo: Any,
) -> str:
    """Move the committed artefact and submit its job under the row's lock.

    The two effects are serialized against any other producer of this task by an
    exclusive lock on the committed row, taken without waiting, so a delayed
    producer re-checks the still-``QUEUED`` condition before it can duplicate
    either effect. Both waits stay finite: the row lock never waits
    (``FOR UPDATE NOWAIT``) and the submission client carries the configured
    socket bounds.

    Args:
        file_path: The staged file the upload was streamed to.
        final_file_path: The admitted name, derived from the log id and bytes.
        task_id: The committed processing-log id, which is also the job's
            correlation key.
        dashboard_id: Target dashboard ID.
        mode: Upload mode.
        processing_config: Optional processing configuration for transformations.
        log_repo: The processing-log repository the acceptance path was given.

    Returns:
        str: The submitted job id.

    Raises:
        AppException: ``FILE_PROCESSING_ERROR`` when the row is no longer
            ``QUEUED`` or another transaction holds its lock; nothing was moved
            and nothing was submitted.
        _AcceptanceRefused: A definite refusal, carrying the artefact to remove
            and the exception to re-raise. That exception is the move's own error,
            except when the staging volume reported exhaustion: then it is the
            retryable ``UPLOAD_STORAGE_UNAVAILABLE`` capacity refusal.
        LegacyDeliveryAmbiguous: The submission could not be verified.
    """
    try:
        async with get_session() as lock_db:
            async with lock_db.begin():
                status = await log_repo.lock_row_status(log_id=task_id, db=lock_db)
                if status is not ProcessingStatus.QUEUED:
                    logger.warning(
                        "Committed upload is no longer QUEUED before delivery: "
                        "task_id=%s, status=%s",
                        task_id,
                        status,
                    )
                    raise AppException(
                        code=ErrorCode.FILE_PROCESSING_ERROR,
                        detail=ENQUEUE_FAILURE_DETAIL,
                    )
                try:
                    file_path.replace(final_file_path)
                except Exception as move_error:
                    raise _AcceptanceRefused(
                        log_id=task_id,
                        artefact_path=file_path,
                        original=_classify_move_failure(move_error),
                    ) from move_error
                logger.info(
                    "File moved to final location: path=%s, mode=%s",
                    final_file_path,
                    mode,
                )
                try:
                    return await enqueue_processing_job(
                        file_path=str(final_file_path),
                        dashboard_id=dashboard_id,
                        task_id=task_id,
                        mode=str(mode),
                        processing_config=processing_config,
                    )
                except LegacyDeliveryRefused as refused:
                    raise _AcceptanceRefused(
                        log_id=task_id,
                        artefact_path=final_file_path,
                        original=refused.original,
                    ) from refused
    except DBAPIError as lock_error:
        if not is_lock_timeout_error(lock_error):
            raise
        logger.warning(
            "Row lock busy; nothing moved and nothing submitted: task_id=%s",
            task_id,
            exc_info=True,
        )
        raise AppException(
            code=ErrorCode.FILE_PROCESSING_ERROR,
            detail=ENQUEUE_FAILURE_DETAIL,
        ) from lock_error


async def _compensate_refused_acceptance(
    refusal: _AcceptanceRefused, *, log_repo: Any
) -> None:
    """Settle a definite refusal and remove the artefact it left behind.

    Compensation is won only when the conditional transition matched exactly one
    ``QUEUED`` row, so a row that has meanwhile left ``QUEUED`` keeps whatever
    outcome its new owner gives it and the artefact is left alone. The request
    session committed before the move, so the transition runs on its own session.
    The unlink is best-effort: a filesystem error is logged and must never
    replace the sanitized ``AppException`` the acceptance path re-raises.

    Args:
        refusal: The definite refusal to settle.
        log_repo: The processing-log repository the acceptance path was given.
    """
    try:
        async with get_session() as db:
            async with db.begin():
                won = await log_repo.update_status_if_current(
                    log_id=refusal.log_id,
                    current=ProcessingStatus.QUEUED,
                    status=ProcessingStatus.FAILED,
                    message=LEGACY_ACCEPTANCE_REFUSAL_MESSAGE,
                    error_code=ErrorCode.FILE_PROCESSING_ERROR.value,
                    db=db,
                )
    except SQLAlchemyError:
        logger.exception(
            "Failed to compensate a refused upload: task_id=%s", refusal.log_id
        )
        return
    if not won:
        logger.warning(
            "Compensation lost the QUEUED transition; keeping the artefact: "
            "task_id=%s, path=%s",
            refusal.log_id,
            refusal.artefact_path,
        )
        return
    try:
        refusal.artefact_path.unlink(missing_ok=True)
    except OSError:
        logger.warning(
            "Failed to remove the refused artefact: path=%s",
            refusal.artefact_path,
            exc_info=True,
        )


async def get_and_validate_processing_log(
    task_id: UUID,
    dashboard_id: UUID,
    log_repo: Any,
    db: Any,
) -> Any:
    """Retrieve and validate a processing log entry.

    Args:
        task_id: Processing log ID.
        dashboard_id: Expected dashboard ID.
        log_repo: Processing log repository.
        db: Database session.

    Returns:
        The processing log entry.

    Raises:
        ValueError: If task not found or doesn't belong to dashboard.
    """
    log = await log_repo.get_by_id(task_id, db)
    if log is None:
        raise ValueError(f"Processing task {task_id} not found")

    if log.dashboard_id is not None and log.dashboard_id != dashboard_id:
        logger.warning(
            "Task ownership mismatch: task_id=%s, task_dashboard_id=%s, requested_dashboard_id=%s",
            task_id,
            log.dashboard_id,
            dashboard_id,
        )
        raise ValueError(f"Task {task_id} does not belong to dashboard {dashboard_id}")

    return log


async def enqueue_processing_job(
    file_path: str,
    dashboard_id: UUID,
    task_id: UUID,
    mode: str = "overwrite",
    processing_config: dict[str, Any] | None = None,
) -> str:
    """Enqueue a background processing job under the derived legacy identity.

    The deterministic id is derived here, at the one seam that owns it, so any
    later observation of this task names exactly this job. A submission failure
    is classified here too, by inspecting that id: only a conclusive ``absent``
    is a definite refusal.

    Args:
        file_path: Path to the CSV file to process.
        dashboard_id: Target dashboard ID.
        task_id: Processing log ID.
        mode: Upload mode (overwrite or append).
        processing_config: Processing configuration dictionary for transformations.

    Returns:
        str: The queue-assigned job ID returned by the submission mechanism.

    Raises:
        LegacyDeliveryRefused: The broker conclusively never accepted the job.
            No file may be removed by this function.
        LegacyDeliveryAmbiguous: The delivery could not be verified -- the job
            is present, the broker is unavailable, or the submission was
            cancelled -- so the job may still exist.
    """
    from mkobi.workers.data_worker import process_csv_background_sync

    job_id = legacy_job_id(str(task_id))
    try:
        return await enqueue_job(
            process_csv_background_sync,
            file_path_str=file_path,
            dashboard_id_str=str(dashboard_id),
            task_id=str(task_id),
            mode=str(mode),
            processing_config_dict=processing_config,
            job_id=job_id,
        )
    except AppException as submission_error:
        # A cancellation or any other escape is not caught here on purpose: an
        # outer timeout cancels the awaited thread call and that thread may
        # still publish the job, so such an escape is ambiguous by construction
        # and is never classified as a definite refusal.
        if await _legacy_delivery_is_absent(job_id, task_id, dashboard_id):
            raise LegacyDeliveryRefused(submission_error) from submission_error
        raise LegacyDeliveryAmbiguous(submission_error) from submission_error


async def _legacy_delivery_is_absent(
    job_id: str, task_id: UUID, dashboard_id: UUID
) -> bool:
    """Whether the inspection conclusively reports this job absent.

    Only ``absent`` is definite. A ``present`` job, an ``unavailable`` broker and
    every inspection failure (an identity mismatch included) are ambiguous: the
    job may exist, so removing its row or artefact would lose real work. No
    classification reads exception text: a builtin ``ConnectionError`` is an
    ``OSError`` rather than the broker's own error, so text and class are both
    unreliable evidence.
    """
    try:
        state = await inspect_legacy_delivery(
            job_id,
            task_id=str(task_id),
            dashboard_id=str(dashboard_id),
        )
    except Exception:
        logger.warning(
            "Legacy delivery inspection raised; treating the submission as "
            "ambiguous: job_id=%s",
            job_id,
            exc_info=True,
        )
        return False
    return state == "absent"
