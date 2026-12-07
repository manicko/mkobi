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
import importlib
import logging
import os
import shutil
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# Name of the permanent volume lock file. It must never match the ``*.csv*``
# glob used by the stale-file sweep, so a cleanup pass cannot unlink it.
VOLUME_LOCK_FILE_NAME = ".staging_volume.lock"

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
    """

    observed_free_bytes: int | None = None
    last_required_bytes: int | None = None
    effective_reserve_bytes: int | None = None
    refusal_count: int = 0


# The process-wide observation record. Replaced as a whole under the guard, so a
# reader sees one complete observation and never a half-updated mixture of two.
_OBSERVATION_GUARD = threading.Lock()
_observation = CapacityObservation()


def capacity_observation() -> CapacityObservation:
    """Return the process-wide capacity snapshot for the health surface.

    Returns:
        CapacityObservation: The latest observed byte accounting and the
            cumulative refusal count.
    """
    with _OBSERVATION_GUARD:
        return _observation


def _record_capacity_observation(snapshot: CapacitySnapshot) -> None:
    """Publish one probe's byte accounting, leaving the refusal count untouched."""
    global _observation
    with _OBSERVATION_GUARD:
        _observation = CapacityObservation(
            observed_free_bytes=snapshot.available_bytes,
            last_required_bytes=snapshot.required_bytes,
            effective_reserve_bytes=snapshot.reserve_bytes,
            refusal_count=_observation.refusal_count,
        )


def _record_capacity_refusal() -> None:
    """Count one capacity refusal; the byte fields keep the last observation."""
    global _observation
    with _OBSERVATION_GUARD:
        _observation = CapacityObservation(
            observed_free_bytes=_observation.observed_free_bytes,
            last_required_bytes=_observation.last_required_bytes,
            effective_reserve_bytes=_observation.effective_reserve_bytes,
            refusal_count=_observation.refusal_count + 1,
        )


def storage_unavailable_error(
    reason: str, *, retry_after_seconds: int = RETRY_AFTER_SECONDS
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
    ``refusal_count`` honest without instrumenting each call site.

    Args:
        reason: A path-free, content-free sentence fragment naming why the write
            cannot be admitted (a byte-count accounting or a filesystem verdict).
        retry_after_seconds: Finite interval published in ``Retry-After``.

    Returns:
        AppException: ``UPLOAD_STORAGE_UNAVAILABLE`` (HTTP 503) carrying a
            ``Retry-After`` header.
    """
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
) -> CapacitySnapshot:
    """Refuse the write when the volume cannot hold it above the reserve.

    The caller is expected to already hold :func:`volume_lock` around this check
    and the following bounded write so the decision is not stale by the time the
    bytes are written. This function itself performs no locking: it observes the
    volume and raises.

    Args:
        path: A path on the target staging volume.
        required_bytes: Bytes the pending write needs; must be non-negative.
        reserve_bytes: Free bytes that must remain after the write; non-negative.
        retry_after_seconds: Finite interval published in ``Retry-After``.

    Returns:
        CapacitySnapshot: The observed free/required/reserve accounting; only
            returned when the write fits.

    Raises:
        ValueError: If a byte count is not a non-negative integer.
        AppException: With ``UPLOAD_STORAGE_UNAVAILABLE`` (HTTP 503 and a
            ``Retry-After`` header) when the write does not fit above the reserve.
    """
    _validate_byte_count("required_bytes", required_bytes)
    _validate_byte_count("reserve_bytes", reserve_bytes)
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
    return snapshot


def _validate_byte_count(name: str, value: int) -> None:
    """Refuse a negative or non-integer byte count before it reaches the math."""
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer, got {value!r}")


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
) -> CapacitySnapshot:
    """Async counterpart of :func:`require_capacity`; the disk probe is offloaded."""
    return await asyncio.to_thread(
        require_capacity,
        path,
        required_bytes,
        reserve_bytes,
        retry_after_seconds=retry_after_seconds,
    )


__all__ = [
    "CapacityObservation",
    "CapacitySnapshot",
    "DEFAULT_LOCK_POLL_SECONDS",
    "DEFAULT_LOCK_TIMEOUT_SECONDS",
    "RETRY_AFTER_SECONDS",
    "VOLUME_LOCK_FILE_NAME",
    "VolumeLockTimeout",
    "async_require_capacity",
    "async_volume_lock",
    "available_bytes",
    "capacity_observation",
    "configured_reserve_bytes",
    "is_storage_exhausted",
    "lock_file_path",
    "require_capacity",
    "storage_unavailable_error",
    "volume_lock",
]
