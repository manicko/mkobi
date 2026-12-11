"""Upload and processing routes.

This module provides endpoints for:
- Uploading CSV files
- Checking processing status

All operations require authentication and appropriate permissions.
"""

import asyncio
from pathlib import Path
from typing import NoReturn, Protocol
from uuid import UUID, uuid4

import aiofiles
from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    EditorUser,
    get_data_service,
    get_db_dependency,
)
from mkobi.api.multipart_spool_slots import MultipartSpoolSlotRoute
from mkobi.api.schemas.responses import (
    auth_protected_responses,
    error_400,
    error_401,
    error_403,
    error_413,
    error_415,
    error_422,
    error_429,
    error_500,
    error_503_storage_unavailable,
)
from mkobi.config import get_config
from mkobi.core import redis_client
from mkobi.core.logging_config import get_logger
from mkobi.core.permissions import DashboardPermissionError
from mkobi.core.security import AsyncRateLimiter
from mkobi.models.data import (
    ProcessingResult,
    ProcessingStatusResponse,
    UploadResponse,
)
from mkobi.models.enums import ErrorCode, FileExtensionEnum, UploadMode
from mkobi.services.data_service import DataService
from mkobi.utils import staging_capacity
from mkobi.utils.exceptions import AppException
from mkobi.utils.file_utils import get_user_temp_dir

router = APIRouter(prefix="/upload", tags=["upload"])

logger = get_logger(__name__)

# Chunk size for reading the client's multipart stream (8KB)
CHUNK_SIZE = 8192

# Size of one capacity-admitted write block. The volume lock is held only for
# the capacity decision, this block's write and the flush that hands the bytes
# to the kernel -- never across a client-controlled read, because a stalled
# client would otherwise wedge every writer on the volume. One lock interval can
# therefore overshoot a passing check by at most this many bytes, while an 8 KiB
# read would need 128 acquisitions per MiB. 1 MiB keeps the lock traffic at one
# acquisition per MiB and the worst-case overshoot far below any sane reserve.
CAPACITY_BLOCK_SIZE = 1024 * 1024


class _AsyncWritable(Protocol):
    """The two async operations one admitted block needs from the staging file."""

    async def write(self, data: bytes) -> object: ...

    async def flush(self) -> None: ...


def _handle_value_error(error: Exception) -> NoReturn:
    """Raise the generic 422 for a code-less upload admission failure.

    A typed ``AppException`` never reaches this helper: the route's ``except
    AppException`` arm re-raises it with its own code, detail and headers, so the
    verdict the source decided is the one the client sees. This helper therefore
    classifies only code-less exceptions -- a driver or library fault the
    admission boundary cannot type -- into the one generic ``VALIDATION_ERROR``
    fallback. No substring table remains (DP-209), and the exception's text is
    never copied into the response: it can carry a path or other internal state
    and is already in the log line below via ``exc_info``.

    Args:
        error: The code-less exception raised during upload admission.

    Raises:
        AppException: Always, carrying ``VALIDATION_ERROR``.
    """
    logger.warning("Validation error during upload", exc_info=True)
    raise AppException(
        code=ErrorCode.VALIDATION_ERROR,
        detail="Validation error",
    ) from error


def _staging_extension(filename: str) -> str:
    """Return the staging-file suffix for an in-flight upload.

    The suffix is the admission-consistent extension the file will be stored
    under when admitted (``.csv`` or ``.csv.gz``), derived from the caller's own
    suffix ONLY as a membership predicate against the allowed extensions. A name
    that is not one of the allowed suffixes falls back to ``.csv``. Both values
    match the sweep's ``*.csv*`` glob, so a rejected upload's in-flight file is
    reclaimable.

    The caller's basename never becomes a path component: the returned value is
    one of exactly two literals from ``FileExtensionEnum``. Because no
    caller-controlled string reaches the path, no byte-length cap is needed --
    do not add one.
    """
    lowered = filename.lower()
    for ext in FileExtensionEnum.allowed_values():
        candidate = f".{ext.lower()}"
        if lowered.endswith(candidate):
            return candidate
    return f".{FileExtensionEnum.CSV.value}"


def _preflight_required_bytes(file: UploadFile, max_file_size: int) -> int:
    """Return the byte count the pre-upload capacity preflight must reserve.

    A declared part length is the honest figure. When the part arrives without
    one (a chunked transfer), the existing per-file ceiling stands in for it: the
    ceiling is the most this upload may legally write, so reserving it is what
    stops an unknown-length stream from consuming the reserve.
    """
    declared = file.size
    if isinstance(declared, int):
        return declared
    return max_file_size


def _configured_budget_bytes(config) -> int:
    """Return the aggregate budget, tolerating a minimal test double."""
    if config is None:
        return 0
    return int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)


async def _budget_arguments(
    staging_root: Path, config, count_rows, *, allow_reclaim: bool
):
    """Return the budget keyword arguments for one admission decision.

    ``allow_reclaim`` must be false for the early, unlocked preflight: a
    reclamation pass that deletes files and decrements the counter is only
    sanctioned inside the volume lock, which the authoritative block writer
    holds.
    """
    budget_bytes = _configured_budget_bytes(config)
    if budget_bytes <= 0 or config is None:
        return {
            "budget_bytes": 0,
            "reservation_bytes": 0,
            "log_bytes": 0,
            "reclaim": None,
        }
    rows = await count_rows() if count_rows is not None else 0
    return {
        "budget_bytes": budget_bytes,
        "reservation_bytes": staging_capacity.preparing_reservation(rows, config),
        "log_bytes": staging_capacity.reserved_log_bytes(config, str(staging_root)),
        "reclaim": (
            (
                lambda target: staging_capacity.reclaim_eligible_bytes(
                    str(staging_root), config, target_bytes=target
                )
            )
            if allow_reclaim
            else None
        ),
    }


async def _preflight_staging_capacity(
    staging_root: Path,
    required_bytes: int,
    reserve_bytes: int,
    *,
    config=None,
    count_rows=None,
) -> None:
    """Refuse an upload the staging volume cannot hold before a partial exists.

    Runs before the staging partial is opened, so a refusal leaves nothing to
    clean up. The check is deliberately not lock-protected: it is an early,
    best-effort answer, while every write below is re-admitted under the volume
    lock, which is what actually protects the reserve and the budget. It may
    refuse early but never admits.

    Args:
        staging_root: The configured staging root the upload will land on.
        required_bytes: Bytes the upload needs above the reserve.
        reserve_bytes: Free bytes that must remain after the upload.
        config: Optional settings; without them the aggregate budget is disabled.
        count_rows: Optional async ``PREPARING`` counter for the reservation.

    Raises:
        AppException: ``UPLOAD_STORAGE_UNAVAILABLE`` with ``Retry-After`` when
            the volume or the aggregate budget cannot hold ``required_bytes``.
    """
    if _configured_budget_bytes(config) > 0:
        await asyncio.to_thread(
            staging_capacity.ensure_usable_counter, str(staging_root), config
        )
    await staging_capacity.async_require_capacity(
        staging_root,
        required_bytes,
        reserve_bytes,
        **(
            await _budget_arguments(
                staging_root, config, count_rows, allow_reclaim=False
            )
        ),
    )


async def _write_admitted_block(
    handle: _AsyncWritable,
    staging_root: Path,
    block: bytes,
    reserve_bytes: int,
    *,
    config=None,
    count_rows=None,
) -> None:
    """Admit, charge, write and flush one bounded block under the volume lock.

    The lock covers only the capacity decision, the per-block charge, the write
    of this block and the flush that pushes userspace buffers to the kernel, so
    no other volume writer can interleave an admission between this check and
    this write. The charge happens **before** the write, so a kill between them
    leaves only an over-count that the next complete walk corrects. It is never
    held across ``UploadFile.read``: a slow client would otherwise block every
    writer on the volume. The flush is what lets the next check observe the bytes
    this block consumed.

    Args:
        handle: The open staging-file handle to write to.
        staging_root: The configured staging root that carries the volume lock.
        block: The bounded byte block admitted by this interval.
        reserve_bytes: Free bytes that must remain after the block.
        config: Optional settings; without them the aggregate budget is disabled.
        count_rows: Optional async ``PREPARING`` counter for the reservation.

    Raises:
        AppException: ``UPLOAD_STORAGE_UNAVAILABLE`` with ``Retry-After`` when
            the volume or the budget cannot hold the block, the volume lock stays
            busy past the bound, or the write reports a full filesystem.
    """
    budget_bytes = _configured_budget_bytes(config)
    if budget_bytes > 0:
        await asyncio.to_thread(
            staging_capacity.ensure_usable_counter, str(staging_root), config
        )
    try:
        async with staging_capacity.async_volume_lock(staging_root):
            await staging_capacity.async_require_capacity(
                staging_root,
                len(block),
                reserve_bytes,
                **(
                    await _budget_arguments(
                        staging_root, config, count_rows, allow_reclaim=True
                    )
                ),
            )
            if budget_bytes > 0:
                staging_capacity.charge_staged(str(staging_root), len(block))
            await handle.write(block)
            await handle.flush()
    except staging_capacity.VolumeLockTimeout as busy:
        logger.warning("Staging volume busy; refusing the upload block")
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


async def upload_file_endpoint(
    dashboard_id: UUID,
    current_user: EditorUser,
    file: UploadFile = File(...),
    mode: UploadMode = UploadMode.OVERWRITE,
    db: AsyncSession = Depends(get_db_dependency),
    data_service: DataService = Depends(get_data_service),
) -> UploadResponse:
    """Upload file for dashboard.

    Storage admission is staged: the declared size is preflighted before the
    staging partial is created, and every bounded block is re-admitted against
    the configured free-space reserve under the cross-process volume lock. A
    volume that cannot hold the upload therefore answers the retryable
    ``UPLOAD_STORAGE_UNAVAILABLE`` problem and leaves no partial behind, while
    the existing byte, rate and format limits are unchanged -- the reserve is
    additive to them.

    The route also holds one multipart parser slot from before the body is read
    until this function returns (``MultipartSpoolSlotRoute``), so a burst of
    admissions cannot spool more parts than ``upload.spool_parser_slots`` allows.
    """
    logger.info(
        "File upload started",
        extra={
            "file_name": file.filename,
            "dashboard_id": str(dashboard_id),
            "user_id": str(current_user.id),
        },
    )

    try:
        config = get_config()

        # Enforce file size limit before reading into memory
        if file.size is not None and file.size > config.max_file_size:
            logger.warning(
                "File size exceeds limit",
                extra={
                    "file_name": file.filename,
                    "size_bytes": file.size,
                    "max_bytes": config.max_file_size,
                },
            )
            raise AppException(
                code=ErrorCode.FILE_TOO_LARGE,
                detail=f"File size exceeds maximum limit of {config.upload.max_file_size_mb}MB",
            )

        # Apply rate limiting for upload endpoint
        rate_limiter = AsyncRateLimiter(
            redis_client.get_async_redis_client(),
            fail_closed=config.rate_limiter_fail_closed,
        )
        allowed, retry_after = await rate_limiter.check_rate_limit(
            f"upload:{current_user.id}",
            max_attempts=100,
            ttl=3600,
        )
        if not allowed:
            logger.warning(
                "Upload rate limit exceeded",
                extra={"user_id": str(current_user.id)},
            )
            raise AppException(
                code=ErrorCode.RATE_LIMIT_EXCEEDED,
                detail="Rate limit exceeded for uploads",
                headers={"Retry-After": str(retry_after)} if retry_after else None,
            )

        # Read and stream file content to temporary location
        filename = file.filename or "unknown"
        sanitized_filename = Path(filename).name

        # Create temporary file path with unique name. The name is built from the
        # upload's own identity (a fresh uuid4) and an admission-consistent
        # suffix drawn from ``FileExtensionEnum``; the caller's basename is used
        # only as a suffix predicate and never becomes a path component. There is
        # therefore no caller-controlled path component and no byte-length cap is
        # required. The per-user tree keeps each user's in-flight uploads
        # isolated; get_user_temp_dir creates the directory
        # (mkdir(parents=True, exist_ok=True)), so no explicit mkdir.
        upload_dir = get_user_temp_dir(current_user.id)
        temp_file_path = upload_dir / (
            f"upload_{uuid4()}{_staging_extension(filename)}"
        )

        # The configured staging root is the shared volume every legacy upload
        # writes to (the per-user tree above lives on it). Both the reserve and
        # the cross-process lock are keyed by this root, so two users' uploads
        # contend on one budget instead of each getting a private one.
        staging_root = Path(config.upload_temp_dir)
        reserve_bytes = config.upload.data_volume_reserve_bytes

        try:
            # Refuse a declared size the volume cannot hold before the partial
            # exists, so a refusal has nothing to clean up.
            from mkobi.services.ingestion_batch_service import preparing_batch_count

            await _preflight_staging_capacity(
                staging_root,
                _preflight_required_bytes(file, config.max_file_size),
                reserve_bytes,
                config=config,
                count_rows=lambda: preparing_batch_count(db),
            )

            # Stream in bounded blocks: the client read stays at CHUNK_SIZE, and
            # one capacity admission covers each CAPACITY_BLOCK_SIZE piece of it.
            total_bytes = 0
            block = bytearray()
            async with aiofiles.open(temp_file_path, "wb") as f:
                while chunk := await file.read(CHUNK_SIZE):
                    total_bytes += len(chunk)
                    # Enforce size limit during streaming even when file.size is None
                    # This prevents disk exhaustion attacks when Content-Length is missing
                    if total_bytes > config.max_file_size:
                        await file.close()
                        temp_file_path.unlink(missing_ok=True)
                        logger.warning(
                            "Upload rejected: cumulative size exceeds limit",
                            extra={
                                "file_name": sanitized_filename,
                                "size_bytes": total_bytes,
                                "max_bytes": config.max_file_size,
                            },
                        )
                        raise AppException(
                            code=ErrorCode.FILE_TOO_LARGE,
                            detail=f"File size exceeds maximum limit of {config.upload.max_file_size_mb}MB",
                        )
                    block.extend(chunk)
                    if len(block) >= CAPACITY_BLOCK_SIZE:
                        await _write_admitted_block(
                            f,
                            staging_root,
                            bytes(block),
                            reserve_bytes,
                            config=config,
                            count_rows=lambda: preparing_batch_count(db),
                        )
                        block.clear()
                if block:
                    await _write_admitted_block(
                        f,
                        staging_root,
                        bytes(block),
                        reserve_bytes,
                        config=config,
                        count_rows=lambda: preparing_batch_count(db),
                    )
                    block.clear()

            await file.close()

            logger.info(
                "File streamed to disk",
                extra={"file_name": sanitized_filename, "size_bytes": total_bytes},
            )

            # Call service (validation is in service layer)
            result = await data_service.process_upload(
                file_path=str(temp_file_path),
                dashboard_id=dashboard_id,
                user_id=current_user.id,
                filename=filename,
                content_type=file.content_type,
                mode=mode,
                db=db,
            )

            logger.info(
                "File uploaded successfully",
                extra={
                    "task_id": str(result.task_id),
                    "file_name": file.filename,
                    "mode": mode,
                },
            )

            return result
        finally:
            # Clean up temp file if processing failed (file was not moved to final location)
            # temp_file_path no longer exists if process_upload succeeded (file was moved)
            if temp_file_path.exists():
                logger.info(
                    "Cleaning up temp file after failed upload",
                    extra={"path": str(temp_file_path)},
                )
                try:
                    temp_file_path.unlink(missing_ok=True)
                except OSError:
                    # A failed tidy-up is a log line, never an HTTP status: an
                    # exception raised in `finally` would replace the classified
                    # exception already in flight.
                    logger.warning(
                        "Failed to clean up temp file: %s",
                        temp_file_path,
                        exc_info=True,
                    )

    except AppException as e:
        # Re-raise AppException to let global handler format it with error_code
        raise e
    except ValueError as e:
        _handle_value_error(e)
    except DashboardPermissionError as e:
        logger.warning("Permission denied for upload: %s", e)
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Permission denied",
        ) from e
    except Exception as e:
        logger.error("Error during file upload", exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error during file upload",
        ) from e


# Registered through ``add_api_route`` instead of the decorator: only that form
# accepts ``route_class_override``, and the parser-slot guard has to wrap the
# generated handler to run before FastAPI reads the multipart body. Every
# argument is the one the decorator carried, so the published operation is
# unchanged.
router.add_api_route(
    "/{dashboard_id}",
    upload_file_endpoint,
    methods=["POST"],
    response_model=UploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload file",
    description="Uploads a CSV file for processing. Available to editors and admins only.",
    responses={
        400: error_400,
        401: error_401,
        403: error_403,
        413: error_413,
        415: error_415,
        422: error_422,
        429: error_429,
        500: error_500,
        503: error_503_storage_unavailable,
    },
    route_class_override=MultipartSpoolSlotRoute,
)


@router.get(
    "/status/{task_id}",
    response_model=ProcessingStatusResponse,
    status_code=status.HTTP_200_OK,
    summary="Get processing status",
    description="Returns current processing status of file.",
    responses=auth_protected_responses,
)
async def get_status_endpoint(
    task_id: UUID,
    current_user: EditorUser,
    db: AsyncSession = Depends(get_db_dependency),
    data_service: DataService = Depends(get_data_service),
) -> ProcessingStatusResponse:
    """Get current processing status of file."""
    logger.info(
        "Status check requested",
        extra={
            "task_id": str(task_id),
            "user_id": str(current_user.id),
        },
    )

    try:
        result = await data_service.get_processing_status(
            task_id=task_id,
            user_id=current_user.id,
            db=db,
        )

        logger.info(
            "Status retrieved",
            extra={"task_id": str(task_id), "status": result.status},
        )

        return result

    except ValueError as e:
        logger.warning("Task not found", exc_info=True)
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            detail="Task not found",
        ) from e
    except DashboardPermissionError as e:
        logger.warning("Permission denied for status check", exc_info=True)
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Access denied",
        ) from e
    except Exception as e:
        logger.error("Error getting status", exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting status",
        ) from e


@router.get(
    "/result/{task_id}",
    response_model=ProcessingResult,
    status_code=status.HTTP_200_OK,
    summary="Get processing result",
    description="Returns processing result of file.",
    responses=auth_protected_responses,
)
async def get_result_endpoint(
    task_id: UUID,
    current_user: EditorUser,
    db: AsyncSession = Depends(get_db_dependency),
    data_service: DataService = Depends(get_data_service),
) -> ProcessingResult:
    """Get processing result of file."""
    logger.info(
        "Result requested",
        extra={
            "task_id": str(task_id),
            "user_id": str(current_user.id),
        },
    )

    try:
        result = await data_service.get_processing_result(
            task_id=task_id,
            user_id=current_user.id,
            db=db,
        )

        logger.info(
            "Result retrieved",
            extra={"task_id": str(task_id), "rows_processed": result.rows_processed},
        )

        return result

    except ValueError as e:
        logger.warning("Error getting result", exc_info=True)
        raise AppException(
            code=ErrorCode.NOT_FOUND,
            detail="Result not found",
        ) from e
    except DashboardPermissionError as e:
        logger.warning("Permission denied for result", exc_info=True)
        raise AppException(
            code=ErrorCode.PERMISSION_DENIED,
            detail="Access denied",
        ) from e
    except Exception as e:
        logger.error("Error getting result", exc_info=True)
        raise AppException(
            code=ErrorCode.INTERNAL_ERROR,
            detail="Error getting result",
        ) from e
