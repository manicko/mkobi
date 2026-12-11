"""Cross-process capacity guard over the staging volume.

Uploads, managed members, and worker intermediates all write into one staging
volume (``UploadSettings.temp_dir``). Per-artefact and rate limits bound one
request but say nothing about the shared filesystem, so a burst of individually
legal uploads can still fill the disk. This module is the one primitive that
decides whether the volume can accept a declared number of bytes *above* a
reserve, under a lock that excludes other processes as well as other threads.

Lock primitive
--------------
``volume_lock`` holds a native advisory lock on a permanent lock file that sits
directly inside the configured staging root. The file is created once and then
never unlinked, so every process locks the same inode. Two properties matter and
are deliberately kept separate:

* a **fresh descriptor per acquisition** carries the native lock, so releasing
  one holder never frees a descriptor another holder is using; and
* a **module-level, per-canonical-path** :class:`threading.Lock` -- acquired
  inside the worker thread that also takes the native lock -- keeps exclusion
  *within* one process. A native lock on a fresh descriptor is not guaranteed to
  conflict with another descriptor in the same process on every platform, so the
  in-process mutex makes intra-process exclusion explicit rather than incidental.

The lock file name (``.staging_volume.lock``) never matches the ``*.csv*`` glob
the stale-file sweep uses, so neither cleanup path can delete it.

Lock order
----------
The only safe nesting is **batch lock -> volume lock**. A managed member already
holds its per-batch namespace mutex when it needs to reserve capacity, so the
volume lock is always the inner lock. No path may take the volume lock first and
then a batch mutex. A caller must not hold the volume lock across a client read
(a slow client would wedge every volume writer); the intended wiring is around
the capacity decision and the bounded chunk write only, flushing before release.

Async callers
-------------
``fcntl.flock`` and ``msvcrt.locking`` are blocking syscalls. ``async_volume_lock``
and ``async_require_capacity`` run the blocking acquisition and the disk probe in
a worker thread so the event loop is never stalled.

Observability
-------------
The last probe's byte accounting and a cumulative refusal count are kept in one
fixed-size, lock-protected record (:func:`capacity_observation`). The request
path overwrites it on every admission decision, so an operator can read the
current pressure from ``/health/detailed`` without a metrics exporter. The record
is deliberately a last-value snapshot, never an event history: a long-lived
process accumulates nothing from the request path. It is per process, like every
other counter that endpoint publishes.

Import cycle
------------
This module must not import :mod:`mkobi.config` at module scope: ``mkobi.config``
imports ``mkobi.models`` -> ``mkobi.utils`` -> here, so a top-level import would
run against a partially initialised module. The configured reserve is read
through a lazy import inside :func:`configured_reserve_bytes`.
"""

from __future__ import annotations

import asyncio
import errno
import fnmatch
import importlib
import logging
import math
import os
import shutil
import sys
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import UUID

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# Name of the permanent volume lock file. It must never match the ``*.csv*``
# glob used by the stale-file sweep, so a cleanup pass cannot unlink it.
VOLUME_LOCK_FILE_NAME = ".staging_volume.lock"

# The shared, lock-protected byte counter that holds the artefact bytes already
# written into the staging root. It is bookkeeping, not an artefact: it never
# matches the ``*.csv*`` sweep glob and the accounting walk skips it explicitly.
STAGED_COUNTER_FILE_NAME = ".staged_bytes"

# The accounting walk is the correcting authority, not a per-request operation.
# Its entry budget is derived from the configured limits (see
# ``walk_entry_budget``) because a B07 batch can hold ~10^5 parquet parts and the
# old 200-entry cleanup bound would never complete on the supported tree. These
# two constants are the parts of that derivation the configuration cannot
# express: a floor for an empty budget (so a fresh deployment still measures) and
# the wall-clock ceiling that stops one walk from stalling its caller. Both are
# internal, documented bounds, not operator controls.
WALK_ENTRY_FLOOR: int = 10_000
WALK_SECONDS_BUDGET: int = 60

# The smallest part the walk assumes a preparation can emit. ``max_intermediate``
# is divided by this to count one attempt's parts: 16 KiB is well below the
# chunk a parquet part carries, so the derived entry budget over-counts rather
# than under-counts.
WALK_MIN_PART_BYTES: int = 16 * 1024

# Default bounded wait for a contended volume lock. A caller that still cannot
# acquire the lock within this window treats the volume as busy rather than
# blocking indefinitely.
DEFAULT_LOCK_TIMEOUT_SECONDS: float = 10.0

# Delay between native lock attempts while waiting for a busy lock.
DEFAULT_LOCK_POLL_SECONDS: float = 0.05

# Finite client-facing retry interval published in the ``Retry-After`` header of
# a capacity refusal. A capacity refusal is temporary, so the client is told to
# retry after a bounded interval instead of giving up.
RETRY_AFTER_SECONDS: int = 30

# Errno values that mean "the lock is held elsewhere" rather than "the lock is
# unusable": POSIX ``EWOULDBLOCK``/``EAGAIN`` (11 on Linux), ``EACCES`` (13, also
# what ``msvcrt.locking`` raises), and the historical BSD ``EDEADLK``/``ENOLCK``
# surrogates used by the existing batch-lock precedent.
_LOCK_CONTENTION_ERRNOS = frozenset({11, 13, 35, 36})


class VolumeLockTimeout(RuntimeError):
    """The volume lock could not be acquired within the bounded wait.

    Callers map this to the same retryable capacity failure as a full volume: the
    staging volume is currently busy, so the upload cannot be admitted now.
    """


class _LockContended(Exception):
    """Internal signal that the native lock is held by another holder."""


@dataclass(frozen=True)
class CapacitySnapshot:
    """The three byte counts that decide one capacity admission.

    Attributes:
        available_bytes: Free bytes currently observed on the target volume.
        required_bytes: Bytes the pending write needs.
        reserve_bytes: Lower free-space reserve that must remain after the write.
    """

    available_bytes: int
    required_bytes: int
    reserve_bytes: int

    @property
    def headroom_bytes(self) -> int:
        """Free bytes left for this write once the reserve is set aside."""
        return self.available_bytes - self.reserve_bytes

    @property
    def has_capacity(self) -> bool:
        """Whether the write fits above the reserve."""
        return self.headroom_bytes >= self.required_bytes

    @property
    def deficit_bytes(self) -> int:
        """Bytes missing for the write to fit, zero when it already fits."""
        return max(0, self.required_bytes - self.headroom_bytes)


def available_bytes(path: str | Path) -> int:
    """Return the free bytes on the volume that holds ``path``.

    Uses :func:`shutil.disk_usage`, which is portable (it maps to ``statvfs`` on
    POSIX and ``GetDiskFreeSpaceEx`` on Windows). The staging root is created
    after its setting is read, so a path that does not exist yet is measured
    through its nearest existing ancestor: the volume it will live on already
    exists. If no ancestor exists either, the underlying ``FileNotFoundError``
    propagates.

    Args:
        path: A path on the volume to measure.

    Returns:
        int: Free bytes on that volume.
    """
    target = Path(path)
    if not target.exists():
        target = _nearest_existing_ancestor(target)
    return shutil.disk_usage(target).free


def _nearest_existing_ancestor(path: Path) -> Path:
    """Walk up to the first existing ancestor, or return ``path`` at the root."""
    candidate = path
    while not candidate.exists():
        parent = candidate.parent
        if parent == candidate:
            return path
        candidate = parent
    return candidate


def lock_file_path(root: str | Path) -> Path:
    """Return the permanent volume lock file path inside ``root``."""
    return Path(root) / VOLUME_LOCK_FILE_NAME


@dataclass(frozen=True)
class CapacityObservation:
    """The latest admission observation and the cumulative refusal count.

    A fixed-size record: the byte accounting of the most recent probe plus a
    monotone refusal counter. The request path replaces the whole record on every
    admission decision, so the process keeps no per-event history.

    Attributes:
        observed_free_bytes: Free bytes seen by the most recent probe, or ``None``
            before the first observation in this process.
        last_required_bytes: Bytes the most recent probe reserved, or ``None``.
        effective_reserve_bytes: The reserve the most recent probe applied, or
            ``None``.
        refusal_count: Capacity refusals this process has raised since it
            started. Cumulative; a successful admission never resets it.
        staged_bytes: The shared counter's artefact-byte value at the most
            recent budget decision, or ``None`` before the first measurement.
        budget_bytes: The configured aggregate budget the last decision used;
            ``0`` means the budget is disabled.
        budget_reserved_bytes: The reservation the last decision held for
            in-flight preparation and the file-log family (``R * C_attempt + L``).
        budget_refusal_count: Budget refusals this process has raised. Kept
            apart from ``refusal_count`` so the free-space and aggregate guards
            are observable separately.
        budget_probe_failures: Counter, row-count or measurement failures this
            process has observed. A probe failure degrades the additive guard to
            the free-space reserve rather than refusing forever.
    """

    observed_free_bytes: int | None = None
    last_required_bytes: int | None = None
    effective_reserve_bytes: int | None = None
    refusal_count: int = 0
    staged_bytes: int | None = None
    budget_bytes: int = 0
    budget_reserved_bytes: int = 0
    budget_refusal_count: int = 0
    budget_probe_failures: int = 0


# The process-wide observation record. Replaced as a whole under the guard, so a
# reader sees one complete observation and never a half-updated mixture of two.
# The two wholesale constructors this record used to have were replaced by one
# ``_replace_observation`` so every field, including both refusal counters,
# survives every update.
_OBSERVATION_GUARD = threading.Lock()
_observation = CapacityObservation()


def capacity_observation() -> CapacityObservation:
    """Return the process-wide capacity snapshot for the health surface.

    Returns:
        CapacityObservation: The latest observed byte accounting and the
            cumulative refusal counts.
    """
    with _OBSERVATION_GUARD:
        return _observation


def _replace_observation(**changes: Any) -> None:
    """Replace named fields of the shared observation under the guard."""
    global _observation
    with _OBSERVATION_GUARD:
        _observation = replace(_observation, **changes)


def _bump(field_name: str, amount: int = 1) -> None:
    """Increment one monotone counter under the guard, preserving every field."""
    global _observation
    with _OBSERVATION_GUARD:
        _observation = replace(
            _observation,
            **{field_name: getattr(_observation, field_name) + amount},
        )


def _record_capacity_observation(snapshot: CapacitySnapshot) -> None:
    """Publish one probe's byte accounting, leaving the counters untouched."""
    _replace_observation(
        observed_free_bytes=snapshot.available_bytes,
        last_required_bytes=snapshot.required_bytes,
        effective_reserve_bytes=snapshot.reserve_bytes,
    )


def _record_capacity_refusal() -> None:
    """Count one free-space refusal; every other field is preserved."""
    _bump("refusal_count")


def _record_budget_refusal() -> None:
    """Count one aggregate-budget refusal; the free-space counter is untouched."""
    _bump("budget_refusal_count")


def record_budget_probe_failure() -> None:
    """Count one failed counter, row-count or measurement probe."""
    _bump("budget_probe_failures")


def record_measurement(artefact_bytes: int, budget_bytes: int) -> None:
    """Publish a measurement without moving counters or the last reservation.

    A baseline/tick rewrite is a measurement, not an admission decision. It
    updates the measured artefact bytes and the configured budget but preserves
    ``budget_reserved_bytes`` from the last decision, so health does not collapse
    the in-flight reservation to ``L`` after every tick (F-10/A4).
    """
    _replace_observation(
        staged_bytes=max(0, artefact_bytes),
        budget_bytes=max(0, budget_bytes),
    )


def record_decision(
    artefact_bytes: int, budget_bytes: int, budget_reserved_bytes: int
) -> None:
    """Publish one budget decision's measured, configured and reserved bytes."""
    _replace_observation(
        staged_bytes=max(0, artefact_bytes),
        budget_bytes=max(0, budget_bytes),
        budget_reserved_bytes=max(0, budget_reserved_bytes),
    )


def storage_unavailable_error(
    reason: str,
    *,
    retry_after_seconds: int = RETRY_AFTER_SECONDS,
    budget: bool = False,
) -> AppException:
    """Build the retryable capacity refusal every staging writer raises.

    One constructor keeps the code, the HTTP status and the finite
    ``Retry-After`` interval identical wherever the staging volume refuses a
    write. A caller that discovers exhaustion from the filesystem (``ENOSPC``)
    instead of from a probe answers with exactly the code the routes publish, so
    a temporary storage condition is never reported as a generic fault.

    The refusal is counted here because this is the one place every capacity
    refusal is built: it covers the preflight probe, a filesystem-reported
    exhaustion and a busy volume lock alike, and therefore keeps the published
    counter honest without instrumenting each call site. The aggregate-budget
    refusal passes ``budget=True`` so it advances ``budget_refusal_count`` only;
    a budget refusal must never look like a free-space refusal.

    Args:
        reason: A path-free, content-free sentence fragment naming why the write
            cannot be admitted (a byte-count accounting or a filesystem verdict).
        retry_after_seconds: Finite interval published in ``Retry-After``.
        budget: Whether this refusal was raised by the aggregate budget.

    Returns:
        AppException: ``UPLOAD_STORAGE_UNAVAILABLE`` (HTTP 503) carrying a
            ``Retry-After`` header.
    """
    if budget:
        _record_budget_refusal()
    else:
        _record_capacity_refusal()
    return AppException(
        code=ErrorCode.UPLOAD_STORAGE_UNAVAILABLE,
        detail=(
            "Upload storage cannot currently accept the upload: "
            f"{reason}. Retry after {retry_after_seconds} seconds."
        ),
        headers={"Retry-After": str(retry_after_seconds)},
    )


def is_storage_exhausted(error: BaseException) -> bool:
    """Report whether ``error`` is the filesystem reporting a full volume.

    ``ENOSPC`` is the portable spelling: POSIX raises it directly and Windows
    maps ``ERROR_DISK_FULL``/``ERROR_HANDLE_DISK_FULL`` onto it, so one check
    covers both lanes without inspecting a localized message.
    """
    return isinstance(error, OSError) and error.errno == errno.ENOSPC


def require_capacity(
    path: str | Path,
    required_bytes: int,
    reserve_bytes: int = 0,
    *,
    retry_after_seconds: int = RETRY_AFTER_SECONDS,
    budget_bytes: int = 0,
    staged_bytes: int | None = None,
    reservation_bytes: int = 0,
    log_bytes: int = 0,
    reclaim: Callable[[int], int] | None = None,
) -> CapacitySnapshot:
    """Refuse the write when the volume or the aggregate budget cannot hold it.

    Two independent guards are evaluated here:

    * the free-space reserve (unchanged): ``available - reserve >= required``;
    * the aggregate budget (when ``budget_bytes > 0``):
      ``staged + reservation + log + required <= budget``, where ``staged`` is
      the shared artefact-byte counter, ``reservation`` is ``R * C_attempt`` for
      the committed ``PREPARING`` rows and ``log`` is ``L``, the reserved
      file-log family. The counter and reservation never bound the primary
      guard: a stale value may only refuse early, never admit.

    The caller is expected to already hold :func:`volume_lock` around this check,
    the charge and the following bounded write so the decision is not stale by
    the time the bytes are written. This function itself performs no locking: it
    observes the volume and the counter and raises. ``reclaim`` is an optional
    one-shot, already-bounded eligible sweep; when a shortfall is found it runs,
    decrements the counter by the bytes it actually unlinked, and the decision is
    re-evaluated once before refusing.

    Args:
        path: A path on the target staging volume.
        required_bytes: Bytes the pending write needs; must be non-negative.
        reserve_bytes: Free bytes that must remain after the write; non-negative.
        retry_after_seconds: Finite interval published in ``Retry-After``.
        budget_bytes: The configured aggregate budget; ``0`` disables it.
        staged_bytes: The shared counter's value. ``None`` reads it from
            ``path`` when the budget is enabled.
        reservation_bytes: Bytes held for in-flight preparation (``R * C_attempt``).
        log_bytes: Bytes reserved for the file-log family (``L``).
        reclaim: Optional bounded eligible-reclamation callback. It receives the
            shortfall in bytes and returns the bytes it actually unlinked; the
            caller (holding the volume lock) applies the decrement.

    Returns:
        CapacitySnapshot: The observed free/required/reserve accounting; only
            returned when both guards admit the write.

    Raises:
        ValueError: If a byte count is not a non-negative integer.
        AppException: With ``UPLOAD_STORAGE_UNAVAILABLE`` (HTTP 503 and a
            ``Retry-After`` header) when either guard refuses the write. A budget
            refusal advances ``budget_refusal_count`` only.
    """
    _validate_byte_count("required_bytes", required_bytes)
    _validate_byte_count("reserve_bytes", reserve_bytes)
    _validate_byte_count("budget_bytes", budget_bytes)
    _validate_byte_count("reservation_bytes", reservation_bytes)
    _validate_byte_count("log_bytes", log_bytes)
    snapshot = CapacitySnapshot(
        available_bytes=available_bytes(path),
        required_bytes=required_bytes,
        reserve_bytes=reserve_bytes,
    )
    # Publish the accounting of every decision, admitted or refused, so the health
    # surface always shows the numbers the last admission actually saw.
    _record_capacity_observation(snapshot)
    if not snapshot.has_capacity:
        logger.warning(
            "Staging volume below reserve: available=%d required=%d reserve=%d "
            "deficit=%d",
            snapshot.available_bytes,
            snapshot.required_bytes,
            snapshot.reserve_bytes,
            snapshot.deficit_bytes,
        )
        raise storage_unavailable_error(
            f"available {snapshot.available_bytes} bytes, required "
            f"{snapshot.required_bytes} bytes above a "
            f"{snapshot.reserve_bytes} byte reserve",
            retry_after_seconds=retry_after_seconds,
        )
    if budget_bytes > 0:
        staged = (
            read_staged_bytes(path) if staged_bytes is None else max(0, staged_bytes)
        )
        record_decision(staged, budget_bytes, reservation_bytes + log_bytes)
        if not _fits_budget(
            staged, reservation_bytes, log_bytes, required_bytes, budget_bytes
        ):
            if reclaim is not None:
                shortfall = max(
                    0,
                    staged
                    + reservation_bytes
                    + log_bytes
                    + required_bytes
                    - budget_bytes,
                )
                reclaimed = reclaim(shortfall)
                if reclaimed > 0:
                    decrement_staged(path, reclaimed)
                    staged = read_staged_bytes(path)
                    record_decision(staged, budget_bytes, reservation_bytes + log_bytes)
            if not _fits_budget(
                staged, reservation_bytes, log_bytes, required_bytes, budget_bytes
            ):
                logger.warning(
                    "Staging budget exhausted: staged=%d reservation=%d log=%d "
                    "required=%d budget=%d",
                    staged,
                    reservation_bytes,
                    log_bytes,
                    required_bytes,
                    budget_bytes,
                )
                raise storage_unavailable_error(
                    f"{staged} staged bytes plus {reservation_bytes} reserved for "
                    f"in-flight preparation plus {log_bytes} reserved for the file "
                    f"log plus {required_bytes} required exceeds the "
                    f"{budget_bytes} byte aggregate budget",
                    retry_after_seconds=retry_after_seconds,
                    budget=True,
                )
    return snapshot


def _fits_budget(
    staged: int,
    reservation: int,
    log: int,
    required: int,
    budget: int,
) -> bool:
    """Whether ``staged + reservation + log + required`` fits ``budget``."""
    return staged + reservation + log + required <= budget


def _validate_byte_count(name: str, value: int) -> None:
    """Refuse a negative or non-integer byte count before it reaches the math."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")


# --- Shared artefact-byte counter -------------------------------------------
#
# The counter is a single tiny file in the staging root, read and rewritten only
# while the caller holds :func:`volume_lock`. It holds artefact bytes only:
# ``batches/**`` and the legacy ``*.csv*`` residence. The file-log family is
# reserved as ``L`` and never measured into it, so a rotation cannot move a
# decision. It is bookkeeping, never an artefact: the walk below skips it and no
# sweep may classify it as removable (its name does not match ``*.csv*``).


@dataclass(frozen=True)
class StagedUsage:
    """Measured bytes of the accounting walk.

    Attributes:
        artefact_bytes: Bytes under ``batches/**`` plus legacy ``*.csv*`` files.
        log_bytes: Bytes of the file-log family, measured only when the resolved
            log path is inside the root.
        total_bytes: ``artefact_bytes + log_bytes``; reporting only, never the
            counter value.
    """

    artefact_bytes: int
    log_bytes: int
    total_bytes: int


def staged_counter_path(root: str | Path) -> Path:
    """Return the shared counter path inside ``root``."""
    return Path(root) / STAGED_COUNTER_FILE_NAME


def read_staged_bytes(root: str | Path) -> int:
    """Read the shared artefact-byte counter, treating a bad value as ``0``.

    A missing, torn or unparsable counter is never a failure: the caller may
    re-measure with :func:`ensure_staged_baseline`. A symlink is refused rather
    than followed.
    """
    counter = staged_counter_path(root)
    try:
        if counter.is_symlink():
            return 0
        descriptor = os.open(counter, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            raw = os.read(descriptor, 64)
        finally:
            os.close(descriptor)
    except OSError:
        return 0
    try:
        value = int(raw.decode("ascii", "ignore").strip())
    except ValueError:
        return 0
    return value if value >= 0 else 0


def counter_is_usable(root: str | Path) -> bool:
    """Whether the shared counter exists, is a regular non-symlink and parses.

    A missing, torn, symlinked or unparsable counter is not usable: the caller
    must run one bounded walk (``ensure_staged_baseline``) before deciding, so a
    lost counter cannot silently read as ``0`` and admit past the reservation.
    """
    counter = staged_counter_path(root)
    try:
        if counter.is_symlink() or not counter.is_file():
            return False
        descriptor = os.open(counter, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        try:
            raw = os.read(descriptor, 64)
        finally:
            os.close(descriptor)
    except OSError:
        return False
    try:
        value = int(raw.decode("ascii", "ignore").strip())
    except ValueError:
        return False
    return value >= 0


def _write_staged_bytes(root: str | Path, value: int) -> None:
    """Atomically replace the counter with ``value`` (caller holds the lock)."""
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    target = staged_counter_path(root_path)
    # One fixed temp name: every writer holds the volume lock, so there is no
    # concurrent temp, and a crash between create and replace leaves at most one
    # bounded file that the next write truncates and reuses (AV-4).
    temp = root_path / f"{STAGED_COUNTER_FILE_NAME}.tmp"
    payload = str(max(0, value)).encode("ascii")
    descriptor = os.open(
        temp,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    try:
        os.write(descriptor, payload)
    finally:
        os.close(descriptor)
    os.replace(temp, target)


def charge_staged(root: str | Path, amount: int) -> int:
    """Add ``amount`` artefact bytes to the counter and return the new value."""
    _validate_byte_count("amount", amount)
    new_value = read_staged_bytes(root) + amount
    _write_staged_bytes(root, new_value)
    return new_value


def decrement_staged(root: str | Path, amount: int) -> int:
    """Remove ``amount`` artefact bytes, clamped at zero; return the new value."""
    _validate_byte_count("amount", amount)
    new_value = max(0, read_staged_bytes(root) - amount)
    _write_staged_bytes(root, new_value)
    return new_value


def rewrite_staged_bytes(root: str | Path, value: int) -> int:
    """Replace the counter with an absolute measured value; return it."""
    _validate_byte_count("value", value)
    _write_staged_bytes(root, value)
    return value


def _measured_log_bytes(root: str | Path, log_file: str | None) -> int:
    """Measure the file-log family only when it resolves inside ``root``.

    The family is the active file plus the numbered rotated siblings a
    ``RotatingFileHandler`` keeps beside it. It is reporting only; the counter
    never includes it.
    """
    if not log_file:
        return 0
    try:
        log_path = Path(log_file).resolve()
        root_path = Path(root).resolve()
    except OSError:
        return 0
    if not log_path.is_relative_to(root_path):
        return 0
    parent, name = log_path.parent, log_path.name
    total = 0
    try:
        with os.scandir(parent) as entries:
            for entry in entries:
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    continue
                suffix = (
                    entry.name[len(name) + 1 :]
                    if entry.name.startswith(name + ".")
                    else None
                )
                if entry.name != name and not (suffix and suffix.isdigit()):
                    continue
                try:
                    total += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    continue
    except FileNotFoundError:
        return 0
    except OSError:
        return 0
    return total


def _is_uuid_name(name: str) -> bool:
    """Whether ``name`` is a canonical UUID residence directory name."""
    try:
        return str(UUID(name)) == name
    except ValueError:
        return False


def _measure_artefact_bytes(
    root: str | Path, entry_budget: int, seconds_budget: float
) -> int | None:
    """Walk the enforced roots, or return ``None`` when the budget is exceeded.

    The walk is complete-or-nothing: an entry/second budget overrun, an
    ``OSError`` or a vanished directory abandons it so the caller can leave the
    counter unchanged. It never follows a symlink and never enters
    ``batch_locks/`` (which is not under ``batches/``).
    """
    root_path = Path(root)
    deadline = time.monotonic() + max(0.0, seconds_budget)
    visited = 0
    total = 0

    def over_budget() -> bool:
        return visited > entry_budget or time.monotonic() >= deadline

    # ``batches/`` is counted recursively. The batch namespace shape is owned by
    # ``BatchStaging`` (originals + generations) and its only sanctioned deleter
    # is ``cleanup_pass``; counting every regular file below ``batches/`` is a
    # deliberate conservative over-count, so a future owned file can never be
    # outside the measured total. It is not an under-count and it never enters
    # ``batch_locks/`` (a sibling of ``batches/``).
    stack = [root_path / "batches"]
    while stack:
        directory = stack.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    visited += 1
                    if over_budget():
                        return None
                    if entry.is_symlink():
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except FileNotFoundError:
            continue
        except OSError:
            return None

    def count_csv_directory(directory: Path) -> bool:
        nonlocal visited, total
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    visited += 1
                    if over_budget():
                        return False
                    if entry.is_symlink():
                        continue
                    try:
                        if entry.is_file(follow_symlinks=False) and fnmatch.fnmatch(
                            entry.name, "*.csv*"
                        ):
                            total += entry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
            return True
        except FileNotFoundError:
            return True
        except OSError:
            return False

    if not count_csv_directory(root_path):
        return None
    # ``users/`` is the per-user residence the sweep owns. Only a directory
    # named by a canonical UUID is a residence; a foreign directory is not
    # counted, matching ``file_cleanup._validated_residence``.
    user_directories: list[Path] = []
    try:
        with os.scandir(root_path / "users") as entries:
            for entry in entries:
                visited += 1
                if over_budget():
                    return None
                if entry.is_symlink():
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False) and _is_uuid_name(
                        entry.name
                    ):
                        user_directories.append(Path(entry.path))
                except OSError:
                    continue
    except FileNotFoundError:
        user_directories = []
    except OSError:
        return None
    for directory in user_directories:
        if not count_csv_directory(directory):
            return None
    return total


def staged_usage(
    root: str | Path,
    *,
    log_file: str | None = None,
    entry_budget: int = WALK_ENTRY_FLOOR,
    seconds_budget: float = WALK_SECONDS_BUDGET,
) -> StagedUsage | None:
    """Measure the enforced roots, or ``None`` when the walk cannot complete."""
    artefact_bytes = _measure_artefact_bytes(root, entry_budget, seconds_budget)
    if artefact_bytes is None:
        return None
    log_bytes = _measured_log_bytes(root, log_file)
    return StagedUsage(artefact_bytes, log_bytes, artefact_bytes + log_bytes)


def walk_entry_budget(config: Any) -> int:
    """Derive the accounting walk's entry budget from the configured limits.

    The budget covers the documented B07 planning tree (several admissible
    batches of ~10^5 parts each plus members and 511 legacy files) with margin,
    so a limit change re-derives it instead of leaving the walk undersized.
    """
    budget = int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)
    log = reserved_log_bytes(config, config.upload.temp_dir)
    usable = max(0, budget - log)
    ceiling = max(1, int(config.per_batch_ceiling_bytes))
    admissible = max(1, usable // ceiling)
    parts = math.ceil(
        int(config.managed_batch.max_intermediate_bytes) / WALK_MIN_PART_BYTES
    )
    per_batch = (
        int(config.managed_batch.max_members)
        + int(config.managed_batch.max_attempts) * parts
    )
    legacy = (
        math.ceil(usable / (int(config.upload.max_file_size_mb) * 1024 * 1024))
        if usable
        else 0
    )
    return WALK_ENTRY_FLOOR + admissible * per_batch + legacy


def preparing_reservation(rows: int, config: Any) -> int:
    """Reserve ``rows * C_attempt`` bytes for committed ``PREPARING`` batches."""
    attempt_cap = int(config.managed_batch.max_attempts) * int(
        config.managed_batch.max_intermediate_bytes
    )
    return max(0, int(rows)) * attempt_cap


def reserved_log_bytes(config: Any, root: str | Path) -> int:
    """Return ``L``: the file-log family only when it resolves inside ``root``."""
    log_file = getattr(getattr(config, "logging", None), "log_file", None)
    if not log_file:
        return 0
    try:
        log_path = Path(log_file).resolve()
        root_path = Path(root).resolve()
    except OSError:
        return 0
    if not log_path.is_relative_to(root_path):
        return 0
    return int(config.logging.file_retention_bytes)


def publish_walk(root: str | Path, usage: StagedUsage, observed_before: int) -> int:
    """Publish a completed walk under a short lock and return the new counter.

    When no charge interleaved since ``observed_before`` the measured truth is
    written exactly (downward allowed, so deletions and over-charges converge).
    Otherwise the published value is ``max(walked, current)`` so a concurrent
    charge can never be lowered away.
    """
    with volume_lock(root):
        current = read_staged_bytes(root)
        value = (
            usage.artefact_bytes
            if current == observed_before
            else max(usage.artefact_bytes, current)
        )
        rewrite_staged_bytes(root, value)
        return value


def ensure_staged_baseline(
    root: str | Path,
    config: Any,
    *,
    entry_budget: int | None = None,
    seconds_budget: float = WALK_SECONDS_BUDGET,
) -> int | None:
    """Rewrite the counter from the filesystem, or leave it unchanged.

    A disabled budget reads nothing. A walk that cannot complete records a probe
    failure, logs, and returns ``None`` without changing the counter, so the
    additive guard degrades to the free-space reserve rather than refusing
    forever.
    """
    budget = int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)
    if budget <= 0:
        return read_staged_bytes(root)
    if entry_budget is None:
        entry_budget = walk_entry_budget(config)
    # Read the baseline under the volume lock. A charge-before-write writer holds
    # this lock across charge -> write -> flush, so the read is either before the
    # whole critical section or after it. A charge that starts later changes the
    # counter before publish and forces the raise-only branch, so the walk cannot
    # erase an in-flight block that was not yet on disk when it measured.
    with volume_lock(root):
        observed_before = read_staged_bytes(root)
    usage = staged_usage(
        root,
        log_file=getattr(getattr(config, "logging", None), "log_file", None),
        entry_budget=entry_budget,
        seconds_budget=seconds_budget,
    )
    if usage is None:
        record_budget_probe_failure()
        logger.error(
            "Staged-byte accounting walk did not complete within its entry or "
            "second budget; leaving the counter unchanged and continuing on the "
            "free-space reserve"
        )
        return None
    published = publish_walk(root, usage, observed_before)
    # A measurement, not a decision: keep the last decision's reservation.
    record_measurement(published, budget)
    return published


def ensure_usable_counter(root: str | Path, config: Any) -> None:
    """Run one bounded baseline walk when the shared counter is not usable.

    The caller must invoke this **outside** the volume lock. A usable counter is
    left alone; a missing, torn or unparsable one is re-measured so the locked
    decision that follows reads the measured value instead of a silent ``0``. A
    lock timeout or I/O fault is a probe failure and leaves the additive guard
    degraded to the reserve.
    """
    budget = int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)
    if budget <= 0:
        return
    try:
        # Serialize the usability read with the charge critical section too.
        with volume_lock(root):
            usable = counter_is_usable(root)
        if usable:
            return
        ensure_staged_baseline(
            root,
            config,
            entry_budget=walk_entry_budget(config),
            seconds_budget=WALK_SECONDS_BUDGET,
        )
    except (VolumeLockTimeout, OSError):
        # A busy lock is not a raw failure here: the caller proceeds to its own
        # locked decision, which maps the same busy lock to the retryable 503.
        record_budget_probe_failure()
        logger.error(
            "Staged-byte counter probe could not acquire the volume lock; the "
            "caller proceeds to its locked decision and the additive guard "
            "degrades to the free-space reserve",
            exc_info=True,
        )


def reclaim_eligible_bytes(
    root: str | Path, config: Any, *, target_bytes: int = 0
) -> int:
    """Run one bounded eligible pressure sweep and report the bytes it unlinked.

    The caller already holds the volume lock on the admission path, so the sweep
    itself is lock-free and the caller applies the decrement. ``target_bytes`` is
    the shortfall that caused the refusal: the pass always uses the oldest-first
    pressure branch (even when ``staged < B``, the normal reservation-caused
    case) and stops at the target or ``B * (1 - 0.10)``, whichever is reached
    first. It is bounded by ``cleanup_entries_per_pass`` and
    ``cleanup_pass_seconds``, never enters ``batches/``, and never shortens the
    age threshold.
    """
    from mkobi.services.file_cleanup import cleanup_stale_temp_files

    budget = int(getattr(config.upload, "data_volume_budget_bytes", 0) or 0)
    if budget <= 0:
        return 0
    threshold = getattr(config, "stale_file_threshold_hours", None)
    result = cleanup_stale_temp_files(
        threshold,
        budget_bytes=budget,
        staged=read_staged_bytes(root),
        root=root,
        entry_budget=int(
            getattr(
                getattr(config, "managed_batch", None),
                "cleanup_entries_per_pass",
                200,
            )
        ),
        seconds_budget=float(
            getattr(
                getattr(config, "managed_batch", None),
                "cleanup_pass_seconds",
                5,
            )
        ),
        pressure=True,
        target_bytes=max(0, target_bytes),
    )
    return result.reclaimed_bytes


def configured_reserve_bytes() -> int:
    """Return the configured lower free-space reserve in bytes.

    Imports :mod:`mkobi.config` lazily: a module-level import would run while
    ``mkobi.config`` itself is still importing this package, which raises on a
    partially initialised module. The reserve is
    ``upload.data_volume_reserve_bytes`` - the one operator-facing capacity
    setting, shared with the deployment budget - where ``0`` disables
    enforcement and a positive value is the operations reserve.

    Returns:
        int: The configured reserve in bytes.
    """
    from mkobi.config import get_config  # local import breaks the utils->config cycle

    reserve: int = get_config().upload.data_volume_reserve_bytes
    return reserve


# Intra-process exclusion is keyed by the canonical staging root. The mutex is
# deliberately module-level and long-lived: a fresh descriptor per acquisition
# carries the native cross-process lock, and this mapping closes the same-process
# hole a fresh descriptor could otherwise leave.
_PROCESS_VOLUME_LOCKS: dict[str, threading.Lock] = {}
_PROCESS_VOLUME_LOCKS_GUARD = threading.Lock()


def _process_volume_lock(canonical_root: str) -> threading.Lock:
    """Return the module-level mutex for one canonical staging root."""
    with _PROCESS_VOLUME_LOCKS_GUARD:
        lock = _PROCESS_VOLUME_LOCKS.get(canonical_root)
        if lock is None:
            lock = threading.Lock()
            _PROCESS_VOLUME_LOCKS[canonical_root] = lock
        return lock


def _open_locked_descriptor(lock_path: Path) -> int:
    """Open a fresh descriptor and take the non-blocking native lock on it."""
    descriptor = os.open(
        lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600
    )
    try:
        if os.fstat(descriptor).st_size == 0:
            os.write(descriptor, b"\0")
        os.lseek(descriptor, 0, os.SEEK_SET)
        _try_native_lock(descriptor)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _try_native_lock(descriptor: int) -> None:
    """Take the non-blocking exclusive native lock or raise ``_LockContended``."""
    try:
        if sys.platform == "win32":
            msvcrt = importlib.import_module("msvcrt")
            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            fcntl = importlib.import_module("fcntl")
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError) as exc:
        raise _LockContended from exc
    except OSError as exc:
        if exc.errno in _LOCK_CONTENTION_ERRNOS:
            raise _LockContended from exc
        raise


def _release_native_lock(descriptor: int) -> None:
    """Release the native lock and close the descriptor."""
    try:
        os.lseek(descriptor, 0, os.SEEK_SET)
        if sys.platform == "win32":
            msvcrt = importlib.import_module("msvcrt")
            msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
        else:
            fcntl = importlib.import_module("fcntl")
            fcntl.flock(descriptor, fcntl.LOCK_UN)
    finally:
        os.close(descriptor)


def _acquire_volume_lock(
    root: str | Path,
    timeout_seconds: float,
    poll_seconds: float,
) -> tuple[int, Path, threading.Lock]:
    """Take the in-process mutex and the native lock, retrying within the bound.

    Both are acquired from this one blocking function so an async caller can run
    the whole acquisition in a worker thread. The in-process mutex is returned so
    release uses the exact object that was acquired, even if the working
    directory changes before the caller releases it.

    Args:
        root: The configured staging root.
        timeout_seconds: Upper bound on the total wait.
        poll_seconds: Delay between native lock attempts.

    Returns:
        tuple[int, Path, threading.Lock]: The locked descriptor, the lock file
            path, and the acquired in-process mutex.

    Raises:
        VolumeLockTimeout: If either lock is not acquired within the bound.
    """
    root_path = Path(root)
    root_path.mkdir(parents=True, exist_ok=True)
    canonical_root = str(root_path.resolve())
    lock_path = root_path / VOLUME_LOCK_FILE_NAME
    process_lock = _process_volume_lock(canonical_root)
    deadline = time.monotonic() + max(0.0, timeout_seconds)

    if not process_lock.acquire(timeout=max(0.0, deadline - time.monotonic())):
        raise VolumeLockTimeout(
            f"staging volume lock for {canonical_root} is held in-process"
        )
    try:
        while True:
            try:
                descriptor = _open_locked_descriptor(lock_path)
                return descriptor, lock_path, process_lock
            except _LockContended:
                if time.monotonic() >= deadline:
                    raise VolumeLockTimeout(
                        f"staging volume lock for {canonical_root} is held by "
                        "another process"
                    ) from None
                time.sleep(poll_seconds)
    except BaseException:
        process_lock.release()
        raise


def _release_volume_lock(descriptor: int, process_lock: threading.Lock) -> None:
    """Release the native lock then the in-process mutex that was acquired."""
    try:
        _release_native_lock(descriptor)
    finally:
        process_lock.release()


@contextmanager
def volume_lock(
    root: str | Path,
    *,
    timeout_seconds: float = DEFAULT_LOCK_TIMEOUT_SECONDS,
    poll_seconds: float = DEFAULT_LOCK_POLL_SECONDS,
) -> Iterator[Path]:
    """Hold the cross-process volume lock for ``root`` for at most ``timeout_seconds``.

    Yields the lock file path.

    Raises:
        VolumeLockTimeout: If the lock is not acquired within the bound.
    """
    descriptor, lock_path, process_lock = _acquire_volume_lock(
        root, timeout_seconds, poll_seconds
    )
    try:
        yield lock_path
    finally:
        _release_volume_lock(descriptor, process_lock)


@asynccontextmanager
async def async_volume_lock(
    root: str | Path,
    *,
    timeout_seconds: float = DEFAULT_LOCK_TIMEOUT_SECONDS,
    poll_seconds: float = DEFAULT_LOCK_POLL_SECONDS,
) -> AsyncIterator[Path]:
    """Async counterpart of :func:`volume_lock`; blocking work runs in a thread."""
    descriptor, lock_path, process_lock = await asyncio.to_thread(
        _acquire_volume_lock, root, timeout_seconds, poll_seconds
    )
    try:
        yield lock_path
    finally:
        await asyncio.to_thread(_release_volume_lock, descriptor, process_lock)


async def async_require_capacity(
    path: str | Path,
    required_bytes: int,
    reserve_bytes: int = 0,
    *,
    retry_after_seconds: int = RETRY_AFTER_SECONDS,
    budget_bytes: int = 0,
    staged_bytes: int | None = None,
    reservation_bytes: int = 0,
    log_bytes: int = 0,
    reclaim: Callable[[int], int] | None = None,
) -> CapacitySnapshot:
    """Async counterpart of :func:`require_capacity`; the probe is offloaded."""
    return await asyncio.to_thread(
        require_capacity,
        path,
        required_bytes,
        reserve_bytes,
        retry_after_seconds=retry_after_seconds,
        budget_bytes=budget_bytes,
        staged_bytes=staged_bytes,
        reservation_bytes=reservation_bytes,
        log_bytes=log_bytes,
        reclaim=reclaim,
    )


__all__ = [
    "CapacityObservation",
    "CapacitySnapshot",
    "DEFAULT_LOCK_POLL_SECONDS",
    "DEFAULT_LOCK_TIMEOUT_SECONDS",
    "RETRY_AFTER_SECONDS",
    "STAGED_COUNTER_FILE_NAME",
    "StagedUsage",
    "VOLUME_LOCK_FILE_NAME",
    "VolumeLockTimeout",
    "WALK_ENTRY_FLOOR",
    "WALK_MIN_PART_BYTES",
    "WALK_SECONDS_BUDGET",
    "async_require_capacity",
    "async_volume_lock",
    "available_bytes",
    "capacity_observation",
    "charge_staged",
    "configured_reserve_bytes",
    "counter_is_usable",
    "decrement_staged",
    "ensure_staged_baseline",
    "ensure_usable_counter",
    "is_storage_exhausted",
    "lock_file_path",
    "preparing_reservation",
    "publish_walk",
    "read_staged_bytes",
    "reclaim_eligible_bytes",
    "record_budget_probe_failure",
    "record_decision",
    "require_capacity",
    "reserved_log_bytes",
    "rewrite_staged_bytes",
    "staged_counter_path",
    "staged_usage",
    "storage_unavailable_error",
    "volume_lock",
    "walk_entry_budget",
]
