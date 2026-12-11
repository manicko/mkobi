"""Temporary file cleanup utilities.

Provides functions for cleaning up stale temporary files from the upload
directory.
"""

import fnmatch
import os
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from mkobi.config import get_config
from mkobi.core.logging_config import get_logger

logger = get_logger(__name__)

# Hysteresis for a pressure sweep: once usage is over the budget, reclaim only
# until ``usage <= budget * (1 - EVICTION_LOW_WATERMARK_FRACTION)``. Ten percent
# stops consecutive ticks from thrashing at the boundary. At the 50 GiB default a
# single pressure tick may therefore free up to 5 GiB of already-eligible legacy
# files, so the retained-legacy relation is "511 at steady state, minus the
# watermark", never a promise of 511 resident files under sustained pressure.
EVICTION_LOW_WATERMARK_FRACTION: float = 0.10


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
        reclaimed_bytes: Bytes this sweep actually unlinked, summed only over
            the files whose ``unlink`` succeeded. The caller decrements the
            shared artefact counter by exactly this total, so a deletion can
            never leave a permanently high counter.

    The total across concurrent sweepers is a contract:
    ``sum(deleted) == number of files physically removed`` and
    ``sum(deleted + already_gone) == number of eligible candidates seen``.
    """

    deleted: int = 0
    already_gone: int = 0
    failed: int = 0
    reclaimed_bytes: int = 0


def _validated_residence(name: str) -> bool:
    """Whether a directory under ``users/`` is a UUID residence this sweep owns."""
    try:
        return str(UUID(name)) == name
    except ValueError:
        return False


def cleanup_stale_temp_files(
    max_age_hours: int | None = None,
    *,
    budget_bytes: int = 0,
    staged: int | None = None,
    root: str | Path | None = None,
    entry_budget: int = 200,
    seconds_budget: float = 5.0,
    pressure: bool = False,
    target_bytes: int = 0,
) -> CleanupResult:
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
        budget_bytes: The aggregate artefact budget. With a positive value and a
            ``staged`` figure at or above it, the sweep switches to oldest-first
            order across both bases and stops at the low watermark. ``0`` keeps
            the age sweep's original unordered behaviour.
        staged: The shared counter's value at the start of a pressure sweep.
            ``None`` (with a positive budget) is treated as already at the
            budget.
        root: Optional explicit staging root. The admission-path reclamation
            passes the root it is guarding; the periodic tick omits it and the
            configured root is used. The sweep never creates it.
        entry_budget: Maximum directory entries enumerated by the pressure scan
            (and, separately, maximum unlinking attempts). The periodic tick and
            the admission-path reclamation pass ``cleanup_entries_per_pass``.
        seconds_budget: Wall-clock bound for the pressure pass; it stops cleanly
            when either bound is reached.
        pressure: Force the oldest-first bounded pressure branch even when
            ``staged < budget_bytes``. The admission path always sets it, because
            a reservation- or log-caused shortfall is the normal refusal and must
            never fall through to the unbounded age sweep.
        target_bytes: For a pressure pass, the shortfall to free. The pass stops
            once the target is met or ``budget * (1 - 0.10)`` is reached.

    Returns:
        CleanupResult: Counts of files deleted, already gone (lost a race),
            failed (a real removal error) and the bytes actually unlinked.
    """
    from time import monotonic, time

    from mkobi.utils.file_utils import USERS_SEGMENT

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

    staging_root = Path(root) if root is not None else Path(config.upload.temp_dir)
    legacy_dir = Path(config.upload_temp_dir) if root is None else staging_root
    users_root = staging_root / USERS_SEGMENT

    # Enumerate the two owned bases exactly as the age sweep always has: the flat
    # compatibility base and every UUID-named residence under ``users``. The
    # ``*.csv*`` glob is a single level, so the flat base never descends into the
    # owned ``users`` segment.
    # Base discovery is bounded too: the admission-path pressure pass runs under
    # the volume lock, so it must never enumerate an unbounded ``users`` tree.
    bases: list[Path] = []
    if legacy_dir.exists():
        bases.append(legacy_dir)
    else:
        logger.info("Upload temp directory does not exist: %s", legacy_dir)
    discovery_deadline = monotonic() + max(0.0, seconds_budget)
    discovered = 0
    if users_root.exists():
        for candidate in users_root.iterdir():
            discovered += 1
            if discovered > entry_budget or monotonic() >= discovery_deadline:
                break
            if not candidate.is_dir() or not _validated_residence(candidate.name):
                # A directory not named by a UUID is not a residence this sweep
                # owns; leave it alone rather than guess at its contents.
                logger.debug(
                    "Skipping non-residence directory under users: %s", candidate
                )
                continue
            bases.append(candidate)
    else:
        logger.info("Per-user upload base directory does not exist: %s", users_root)

    use_pressure = budget_bytes > 0 and (
        pressure or staged is None or staged >= budget_bytes
    )
    if use_pressure:
        result = _budget_ordered_sweep(
            bases,
            cutoff_seconds,
            current_time,
            budget_bytes=budget_bytes,
            staged=budget_bytes if staged is None else staged,
            entry_budget=entry_budget,
            seconds_budget=seconds_budget,
            target_bytes=target_bytes,
        )
    else:
        deleted_count = 0
        already_gone_count = 0
        failed_count = 0
        reclaimed_bytes = 0
        for base in bases:
            partial = _sweep_directory(base, cutoff_seconds, current_time)
            deleted_count += partial.deleted
            already_gone_count += partial.already_gone
            failed_count += partial.failed
            reclaimed_bytes += partial.reclaimed_bytes
        result = CleanupResult(
            deleted=deleted_count,
            already_gone=already_gone_count,
            failed=failed_count,
            reclaimed_bytes=reclaimed_bytes,
        )

    if result.deleted > 0:
        logger.info("Cleaned up %d stale temp files", result.deleted)
    if result.failed > 0:
        logger.error("Stale temp file sweep finished with %d failure(s)", result.failed)
    return result


def _budget_ordered_sweep(
    bases: list[Path],
    cutoff_seconds: float,
    current_time: float,
    *,
    budget_bytes: int,
    staged: int,
    entry_budget: int,
    seconds_budget: float,
    target_bytes: int = 0,
) -> CleanupResult:
    """Reclaim already-eligible legacy files oldest-first until the watermark.

    Only files past the age threshold are candidates; the threshold is never
    shortened. The pass stops when the target shortfall is met, at
    ``budget * (1 - EVICTION_LOW_WATERMARK_FRACTION)`` so consecutive ticks do
    not thrash, and at the entry or wall-clock bound (R11): the enumeration stops
    after ``entry_budget`` entries, and the unlink loop stops after
    ``entry_budget`` attempts or ``seconds_budget``. An unfinished pass is simply
    incomplete; the next tick or refusal resumes from the oldest remaining
    candidate. ``batches/`` is never a base, so no managed namespace, lock file
    or counter is reachable from here.
    """
    low_watermark = int(budget_bytes * (1.0 - EVICTION_LOW_WATERMARK_FRACTION))
    # ``remaining`` falls as files are freed. A reservation/log shortfall asks
    # for ``target_bytes`` even when ``staged < B`` (the normal case); the low
    # watermark is an additional floor only once usage is at/above the budget.
    if target_bytes > 0:
        stop_level = max(0, staged - target_bytes)
        if staged >= budget_bytes:
            stop_level = max(stop_level, low_watermark)
    else:
        stop_level = low_watermark
    deadline = time.monotonic() + max(0.0, seconds_budget)
    candidates: list[tuple[float, int, Path]] = []
    already_gone = 0
    scanned = 0
    for base in bases:
        if scanned >= entry_budget or time.monotonic() >= deadline:
            break
        try:
            with os.scandir(base) as entries:
                iterator = iter(entries)
                while scanned < entry_budget and time.monotonic() < deadline:
                    try:
                        entry = next(iterator)
                    except StopIteration:
                        break
                    scanned += 1
                    if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                        continue
                    if not fnmatch.fnmatch(entry.name, "*.csv*"):
                        continue
                    try:
                        info = entry.stat(follow_symlinks=False)
                    except FileNotFoundError:
                        already_gone += 1
                        continue
                    if current_time - info.st_mtime > cutoff_seconds:
                        candidates.append((
                            info.st_mtime,
                            info.st_size,
                            Path(entry.path),
                        ))
        except FileNotFoundError:
            continue
        except OSError:
            logger.error("Error scanning stale temp base %s", base, exc_info=True)

    candidates.sort(key=lambda candidate: candidate[0])
    deleted = 0
    failed = 0
    reclaimed = 0
    remaining = staged
    attempts = 0
    for _mtime, size, file_path in candidates:
        if remaining <= stop_level:
            break
        if attempts >= entry_budget or time.monotonic() >= deadline:
            break
        attempts += 1
        try:
            file_path.unlink()
        except FileNotFoundError:
            already_gone += 1
            continue
        except OSError as error:
            failed += 1
            logger.error(
                "Error removing stale temp file %s: %s", file_path, error, exc_info=True
            )
            continue
        deleted += 1
        reclaimed += size
        remaining -= size

    return CleanupResult(
        deleted=deleted,
        already_gone=already_gone,
        failed=failed,
        reclaimed_bytes=reclaimed,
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
    reclaimed_bytes = 0

    for file_path in directory.glob("*.csv*"):
        if not file_path.is_file():
            # Only regular files are reclaimed. A same-named directory is not a
            # stale artefact, and removing it would be an implicit recursive
            # delete the sweep must never perform.
            logger.debug("Skipping non-file sweep candidate: %s", file_path)
            continue
        try:
            info = file_path.stat()
            file_age_seconds = current_time - info.st_mtime
            if file_age_seconds > cutoff_seconds:
                file_path.unlink()
                logger.info(
                    "Deleted stale temp file: %s (age: %.1f hours)",
                    file_path,
                    file_age_seconds / 3600,
                )
                deleted += 1
                reclaimed_bytes += info.st_size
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

    return CleanupResult(
        deleted=deleted,
        already_gone=already_gone,
        failed=failed,
        reclaimed_bytes=reclaimed_bytes,
    )
