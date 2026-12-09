"""Temporary file cleanup utilities.

Provides functions for cleaning up stale temporary files from the upload
directory.
"""

from dataclasses import dataclass
from pathlib import Path

from mkobi.config import get_config
from mkobi.core.logging_config import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class CleanupResult:
    """Outcome of one stale-file sweep, with the three counts kept distinct.

    A bare ``int`` could not express *why* a candidate left the directory, so a
    benign race with another reclaimer (``FileNotFoundError``) and a genuine
    removal failure (any other ``OSError``, e.g. ``EACCES``) were both collapsed
    into one count and one ERROR log line. This type keeps them separate:

    Attributes:
        deleted: Candidates this process actually removed. ``deleted`` counts
            only files this sweep won; when several sweepers race over the same
            directory the sum of their ``deleted`` values is the number of files
            removed exactly once -- no file is ever counted by two sweepers.
        already_gone: Candidates that had disappeared before this sweep reached
            them, i.e. ``FileNotFoundError`` at ``stat``/``unlink``. This is the
            ordinary outcome of two reclaimers racing, never a failure.
        failed: Candidates whose removal raised an ``OSError`` other than
            ``FileNotFoundError``. A non-zero value is a real removal failure
            and is logged at ERROR with a traceback.

    The total across concurrent sweepers is a contract:
    ``sum(deleted) == number of files physically removed`` and
    ``sum(deleted + already_gone) == number of eligible candidates seen``.
    """

    deleted: int = 0
    already_gone: int = 0
    failed: int = 0


def cleanup_stale_temp_files(max_age_hours: int | None = None) -> CleanupResult:
    """Delete stale temporary files older than the specified threshold.

    This runs on the lease-guarded periodic reconciler loop (see
    ``workers/data_worker.start_stale_processing_cleanup_task``); it is no longer
    boot-only, so a removal that fails is retried on a later tick. It is
    idempotent and safe to run concurrently on several replicas: when two
    sweepers race over one file, exactly one removes it and the other records it
    in ``already_gone`` -- a lost race is not an error.

    The sweep covers the residence the writers actually use plus the flat
    compatibility base left over from the pre-per-user layout:

    1. the flat ``config.upload_temp_dir`` itself, swept strictly
       non-recursively (a single ``*.csv*`` glob) so it never descends into the
       owned ``users`` segment that lives inside it;
    2. every per-user directory under
       ``<UploadSettings.temp_dir>/users/<uuid>``, resolved through the
       non-creating :func:`mkobi.utils.file_utils.resolve_user_temp_dir` so the
       sweep never creates the segment and refuses a name that is not a UUID.

    The two bases share one configured root, so a file stranded under
    ``<UploadSettings.temp_dir>/users/<uuid>`` is reclaimed. A missing base
    directory (no uploads yet) yields no candidates for that base and is not an
    error. The sweep creates no directory and removes no ``users`` segment; it
    only unlinks stale regular files.

    Args:
        max_age_hours: Maximum age of files in hours before deletion.
            If None, uses the configured threshold (default 24 hours).
            If 0, deletes all files regardless of age (immediate cleanup).
            Negative values are invalid and return an all-zero result.

    Returns:
        CleanupResult: Counts of files deleted, already gone (lost a race), and
            failed (a real removal error).
    """
    from time import time

    from mkobi.utils.file_utils import USERS_SEGMENT, resolve_user_temp_dir

    config = get_config()
    threshold_hours = (
        max_age_hours
        if max_age_hours is not None
        else config.stale_file_threshold_hours
    )

    if threshold_hours < 0:
        logger.warning("Invalid threshold %d hours, skipping cleanup", threshold_hours)
        return CleanupResult()

    # Calculate cutoff time (seconds since epoch)
    # threshold_hours=0 means delete all files immediately (used for test cleanup)
    cutoff_seconds = 0 if threshold_hours == 0 else threshold_hours * 3600
    current_time = time()

    deleted_count = 0
    already_gone_count = 0
    failed_count = 0

    def _accumulate(result: CleanupResult) -> None:
        nonlocal deleted_count, already_gone_count, failed_count
        deleted_count += result.deleted
        already_gone_count += result.already_gone
        failed_count += result.failed

    # Flat compatibility sweep. The configured staging root may not exist on a
    # fresh deployment, and the ``*.csv*`` glob is a single level: it cannot
    # descend into the owned ``users`` segment that lives inside this root.
    legacy_dir = Path(config.upload_temp_dir)
    if legacy_dir.exists():
        _accumulate(_sweep_directory(legacy_dir, cutoff_seconds, current_time))
    else:
        logger.info("Upload temp directory does not exist: %s", legacy_dir)

    # Per-user residence sweep. The writers create ``users/<uuid>`` under the
    # configured staging root; the sweep enumerates that segment through the
    # non-creating resolver so it never creates the segment itself. Each user
    # directory is swept independently with the same rule, and the user
    # directories themselves are never removed -- only their stale files are.
    users_root = Path(config.upload.temp_dir) / USERS_SEGMENT
    if users_root.exists():
        for candidate in users_root.iterdir():
            if not candidate.is_dir():
                continue
            try:
                user_dir = resolve_user_temp_dir(candidate.name)
            except ValueError:
                # A directory not named by a UUID is not a residence this sweep
                # owns; leave it alone rather than guess at its contents.
                logger.debug(
                    "Skipping non-residence directory under users: %s", candidate
                )
                continue
            _accumulate(_sweep_directory(user_dir, cutoff_seconds, current_time))
    else:
        logger.info("Per-user upload base directory does not exist: %s", users_root)

    if deleted_count > 0:
        logger.info("Cleaned up %d stale temp files", deleted_count)
    if failed_count > 0:
        logger.error("Stale temp file sweep finished with %d failure(s)", failed_count)

    return CleanupResult(
        deleted=deleted_count,
        already_gone=already_gone_count,
        failed=failed_count,
    )


def _sweep_directory(
    directory: Path,
    cutoff_seconds: float,
    current_time: float,
) -> CleanupResult:
    """Delete stale ``*.csv*`` regular files directly inside one directory.

    Applies the same age-based deletion rule everywhere: a candidate is removed
    when its age exceeds ``cutoff_seconds``. The glob is a single level, so the
    flat compatibility base never descends into the owned ``users`` segment
    inside it, and a non-regular entry (for example a directory whose name ends
    in ``.csv``) is skipped rather than treated as a removable file. The
    classification of a vanished candidate (``FileNotFoundError``, a lost race)
    and of a real removal failure (any other ``OSError``) mirrors the sweep's
    contract and is kept in one place so the per-directory loop is not
    duplicated across the flat and per-user trees.
    """
    deleted = 0
    already_gone = 0
    failed = 0

    for file_path in directory.glob("*.csv*"):
        if not file_path.is_file():
            # Only regular files are reclaimed. A same-named directory is not a
            # stale artefact, and removing it would be an implicit recursive
            # delete the sweep must never perform.
            logger.debug("Skipping non-file sweep candidate: %s", file_path)
            continue
        try:
            file_age_seconds = current_time - file_path.stat().st_mtime
            if file_age_seconds > cutoff_seconds:
                file_path.unlink()
                logger.info(
                    "Deleted stale temp file: %s (age: %.1f hours)",
                    file_path,
                    file_age_seconds / 3600,
                )
                deleted += 1
        except FileNotFoundError:
            # The file vanished between the glob and here: another reclaimer won
            # the race. This is the ordinary concurrent-sweep outcome, not an
            # error, so it is recorded separately and logged at DEBUG.
            already_gone += 1
            logger.debug(
                "Stale temp file already removed by another sweeper: %s", file_path
            )
        except OSError as e:
            # Any other OS-level failure (e.g. EACCES) is a real removal error.
            # It is deliberately NOT folded into ``already_gone``: silencing a
            # genuine failure as "someone else got it" is the opposite of the
            # point of this classification.
            failed += 1
            logger.error(
                "Error removing stale temp file %s: %s", file_path, e, exc_info=True
            )

    return CleanupResult(deleted=deleted, already_gone=already_gone, failed=failed)
