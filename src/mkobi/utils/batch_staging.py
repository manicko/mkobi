"""Server-owned staging paths; lifecycle ownership stays in the database."""

import importlib
import os
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from enum import StrEnum
from pathlib import Path, PurePosixPath
from uuid import UUID

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

# Lock metadata is bounded by design, never by batch history: each batch maps
# to one of these permanent locator stripes, so the shared root holds a fixed
# number of files no matter how many batches were ever admitted. The count is a
# module constant rather than a setting because every process must agree on the
# mapping without coordination.
LOCATOR_STRIPE_COUNT = 64
LOCATOR_DIRECTORY = "stripes"
# The stripe is held only for one open and one non-blocking attempt, so a
# collision is a scheduling artifact rather than real contention. A bounded,
# sub-millisecond retry keeps ``acquired False`` reporting the per-batch mutex
# for single-attempt callers; it never waits on the mutex itself.
LOCATOR_ATTEMPTS = 8
LOCATOR_RETRY_SECONDS = 0.0005
# Every per-batch mutex in the shared lock root carries this suffix; the
# historical pass treats a canonical ``<uuid>.lock`` regular file as the only
# retirement candidate and everything else as foreign.
LOCK_SUFFIX = ".lock"


class LockProof(StrEnum):
    """The proof a caller supplies before a per-batch mutex may be unlinked."""

    ELIGIBLE = "eligible"
    RETAINED = "retained"
    UNSAFE = "unsafe"


class LockRetirement(StrEnum):
    """The outcome of one retirement attempt on a per-batch mutex."""

    ABSENT = "absent"
    RECLAIMED = "reclaimed"
    RETAINED = "retained"
    BUSY = "busy"
    UNSAFE = "unsafe"


def locator_stripe(batch_id: UUID) -> int:
    """Map one batch onto its permanent locator stripe, identically everywhere."""
    return batch_id.int % LOCATOR_STRIPE_COUNT


def _try_lock(descriptor: int) -> bool:
    """Try the native exclusive lock exactly once on this descriptor; never wait."""
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
        else:
            fcntl = importlib.import_module("fcntl")
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, PermissionError):
        return False
    except OSError as exc:
        if exc.errno not in (11, 13, 35, 36):
            raise
        return False
    return True


def _try_locator(descriptor: int) -> bool:
    """Try one shared stripe for a bounded, sub-millisecond number of attempts."""
    for attempt in range(LOCATOR_ATTEMPTS):
        if _try_lock(descriptor):
            return True
        if attempt + 1 < LOCATOR_ATTEMPTS:
            time.sleep(LOCATOR_RETRY_SECONDS)
    return False


def _unlock(descriptor: int) -> None:
    """Release a lock this process holds; the byte range is always offset zero."""
    os.lseek(descriptor, 0, os.SEEK_SET)
    if sys.platform == "win32":
        import msvcrt

        msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
    else:
        fcntl = importlib.import_module("fcntl")
        fcntl.flock(descriptor, fcntl.LOCK_UN)


def _resolves_to_itself(path: Path) -> bool:
    """Whether an owned lock path resolves to its own spelling, symlinks aside.

    A freshly created directory can be reported once through its Windows
    extended-length form, which names the same file rather than a changed
    identity; case is folded because that filesystem is case-insensitive.
    """
    resolved = os.path.normcase(str(path.resolve()))
    if resolved.startswith("\\\\?\\"):
        resolved = resolved[4:]
    return resolved == os.path.normcase(str(path))


def _open_lock_file(path: Path, detail: str) -> int:
    """Open one owned lock file through a fresh descriptor; never follow a link."""
    if path.is_symlink() or not _resolves_to_itself(path):
        raise AppException(ErrorCode.VALIDATION_ERROR, detail=detail)
    return os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)


def _open_existing_lock_file(path: Path, detail: str) -> int:
    """Open a lock file that must already exist, so retirement never creates one."""
    if path.is_symlink() or not _resolves_to_itself(path):
        raise AppException(ErrorCode.VALIDATION_ERROR, detail=detail)
    return os.open(path, os.O_RDWR | getattr(os, "O_NOFOLLOW", 0))


def _seed_lock_file(descriptor: int) -> None:
    """Give a lock file its one locked byte, only while this handle holds it.

    Writing the byte before taking the lock would race a concurrent holder: on
    Windows a write into an already locked byte range fails with ``EACCES``.
    """
    if os.fstat(descriptor).st_size == 0:
        os.write(descriptor, b"\0")
    os.lseek(descriptor, 0, os.SEEK_SET)


class BatchStaging:
    """Resolve every operation against the configured owned batch root."""

    def __init__(self, temp_dir: str | Path, batch_id: UUID) -> None:
        self.batch_id = batch_id
        # Bytes the most recent ``cleanup_pass`` actually unlinked. The
        # reconciler applies the matching counter decrement after finishing the
        # cleanup claim; a deletion may never leave a permanently high counter.
        self.last_removed_bytes = 0
        self.temp_root = Path(temp_dir).resolve()
        self.base = self.temp_root / "batches"
        self.root = self.base / str(batch_id)
        # Lock metadata sits beside the removable namespace and outside it:
        # ``cleanup_pass`` only ever visits this batch's own root.
        self.lock_root = self.temp_root / "batch_locks"
        self.locator_root = self.lock_root / LOCATOR_DIRECTORY
        self.lock_path = self.lock_root / f"{batch_id}{LOCK_SUFFIX}"
        self.locator_path = (
            self.locator_root / f"{locator_stripe(batch_id):02d}{LOCK_SUFFIX}"
        )

    def resolve(self, reference: str) -> Path:
        """Anchor identity before resolving children, including directory symlinks."""
        parts = PurePosixPath(reference).parts
        if (
            not reference
            or "\\" in reference
            or ":" in reference
            or reference.startswith("/")
            or any(part in ("..", ".", "") for part in reference.split("/"))
        ):
            raise AppException(
                ErrorCode.VALIDATION_ERROR, detail="Invalid batch artifact reference"
            )
        if (
            self.temp_root.resolve() != self.temp_root
            or self.base.resolve() != self.base
            or self.root.resolve() != self.root
        ):
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Batch staging directory identity changed",
            )
        candidate = self.root.joinpath(*parts).resolve()
        if not candidate.is_relative_to(self.root) or candidate == self.root:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Batch artifact escaped its owned root",
            )
        return candidate

    @staticmethod
    def generation_reference(generation: int, token: UUID, filename: str) -> str:
        """Execution tokens isolate outputs even within one delivery generation."""
        if (
            generation < 1
            or not filename
            or any(c in filename for c in ("/", "\\", ":"))
            or filename in (".", "..")
        ):
            raise AppException(
                ErrorCode.VALIDATION_ERROR, detail="Invalid generation artifact"
            )
        return f"generations/{generation}/{token}/{filename}"

    def create_parent(self, reference: str) -> Path:
        """Create only an already-validated owned parent, then recheck resolution."""
        candidate = self.resolve(reference)
        candidate.parent.mkdir(parents=True, exist_ok=True)
        return self.resolve(reference)

    def publish_partial(self, partial_reference: str, final_reference: str) -> None:
        """Atomically publish a completed local file without replacing originals."""
        partial, final = self.resolve(partial_reference), self.resolve(final_reference)
        if (
            partial.parent != final.parent
            or not partial.name.endswith(".partial")
            or final.exists()
        ):
            raise AppException(
                ErrorCode.VALIDATION_ERROR, detail="Invalid batch artifact rename"
            )
        os.rename(partial, final)

    def remove(self, reference: str) -> None:
        """Remove one explicitly owned file; never recurse or perform age sweeps."""
        self.resolve(reference).unlink(missing_ok=True)

    def _prepare_lock_roots(self) -> None:
        """Reject changed identity, then create the two owned lock directories."""
        for directory in (self.lock_root, self.locator_root):
            if not _resolves_to_itself(self.temp_root) or not _resolves_to_itself(
                directory
            ):
                raise AppException(
                    ErrorCode.VALIDATION_ERROR, detail="Unsafe batch lock root"
                )
        self.locator_root.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def namespace_lock(self) -> Iterator[bool]:
        """Hold a stable native mutex outside the removable namespace.

        The locator stripe is permanent shared metadata: it is never unlinked,
        and it is held only while the per-batch mutex is opened and tried once,
        so an opener can never be handed an inode the retirement path replaces.
        A busy attempt closes the per-batch descriptor *before* the locator is
        released. The per-batch mutex is never waited on: the caller's bounded
        loop is the only retry mechanism, which also keeps a re-entrant
        acquisition from deadlocking against the caller's own held mutex.
        """
        self._prepare_lock_roots()
        locator = _open_lock_file(self.locator_path, "Unsafe batch locator identity")
        descriptor: int | None = None
        locator_held = False
        acquired = False
        try:
            locator_held = _try_locator(locator)
            if locator_held:
                _seed_lock_file(locator)
                descriptor = _open_lock_file(
                    self.lock_path, "Unsafe batch lock identity"
                )
                acquired = _try_lock(descriptor)
                if acquired:
                    _seed_lock_file(descriptor)
                else:
                    # Close before releasing the locator: a waiter must never be
                    # able to acquire an inode that no longer names the mutex.
                    os.close(descriptor)
                    descriptor = None
        except BaseException:
            if descriptor is not None:
                os.close(descriptor)
            raise
        finally:
            if locator_held:
                _unlock(locator)
            os.close(locator)
        try:
            yield acquired
        finally:
            if descriptor is not None:
                _unlock(descriptor)
                os.close(descriptor)

    def retire_lock(self, verify: Callable[[], LockProof]) -> LockRetirement:
        """Unlink one per-batch mutex while the locator stripe excludes openers.

        ``verify`` is invoked with the locator held and must re-prove that this
        batch can no longer legitimately open the mutex. The per-batch mutex is
        then opened and tried exactly once, non-blocking: a contending holder
        always wins, so a busy mutex is left untouched. On success the mutex
        descriptor is closed *before* the unlink (Windows cannot remove an open
        file) while the locator is still held, so no compliant opener can be
        handed an inode the retirement path replaces. The locator stripe itself
        is permanent and is never unlinked here.
        """
        self._prepare_lock_roots()
        if not self.lock_path.exists():
            return LockRetirement.ABSENT
        locator = _open_lock_file(self.locator_path, "Unsafe batch locator identity")
        descriptor: int | None = None
        locator_held = False
        try:
            locator_held = _try_locator(locator)
            if not locator_held:
                return LockRetirement.BUSY
            _seed_lock_file(locator)
            proof = verify()
            if proof is LockProof.RETAINED:
                return LockRetirement.RETAINED
            if proof is not LockProof.ELIGIBLE:
                return LockRetirement.UNSAFE
            try:
                descriptor = _open_existing_lock_file(
                    self.lock_path, "Unsafe batch lock identity"
                )
            except FileNotFoundError:
                return LockRetirement.ABSENT
            if not _try_lock(descriptor):
                os.close(descriptor)
                descriptor = None
                return LockRetirement.BUSY
            os.close(descriptor)
            descriptor = None
            self.lock_path.unlink(missing_ok=True)
            return LockRetirement.RECLAIMED
        finally:
            if descriptor is not None:
                os.close(descriptor)
            if locator_held:
                _unlock(locator)
            os.close(locator)

    def iter_lock_files(self, after: str | None, limit: int) -> list[str]:
        """List validated per-batch mutex names after a cursor.

        Only regular files named by a canonical UUID directly under the owned
        lock root are candidates. The permanent stripe directory, symlinks and
        any foreign name never match, so the historical pass can never reclaim
        them. The names are sorted and the pass continues after ``after`` (the
        last inspected name), which lets a bounded pass resume instead of
        rescanning the same first entries and starving later ones.
        """
        if limit <= 0:
            raise ValueError("Lock scan bound must be positive")
        if not self.lock_root.is_dir():
            return []
        names: list[str] = []
        with os.scandir(self.lock_root) as entries:
            for entry in entries:
                name = entry.name
                if not name.endswith(LOCK_SUFFIX):
                    continue
                stem = name[: -len(LOCK_SUFFIX)]
                try:
                    identity = UUID(stem)
                except ValueError:
                    continue
                if str(identity) != stem:
                    continue
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    continue
                names.append(name)
        return sorted(name for name in names if after is None or name > after)[:limit]

    def cleanup_pass(
        self,
        max_entries: int,
        max_seconds: float,
        check_live: Callable[[], None] | None = None,
    ) -> bool:
        """Delete a bounded pass of the fixed namespace shape; refuse unsafe entries."""
        if max_entries <= 0 or max_seconds <= 0:
            raise ValueError("Cleanup bounds must be positive")
        self.last_removed_bytes = 0
        self.resolve("originals/probe")
        deadline, visited = time.monotonic() + max_seconds, 0

        def visit(directory: Path, depth: int) -> bool:
            nonlocal visited
            if not directory.exists():
                return True
            with os.scandir(directory) as entries:
                for entry in entries:
                    if visited >= max_entries or time.monotonic() >= deadline:
                        return False
                    path = Path(entry.path)
                    reference = path.relative_to(self.root).as_posix()
                    if entry.is_symlink():
                        raise AppException(
                            ErrorCode.VALIDATION_ERROR,
                            detail="Unsafe batch cleanup entry",
                        )
                    self.resolve(reference)
                    is_directory = entry.is_dir(follow_symlinks=False)
                    parts = path.relative_to(self.root).parts
                    valid = False
                    if depth == 0:
                        valid = is_directory and entry.name in (
                            "originals",
                            "generations",
                        )
                    elif parts[0] == "originals":
                        valid = depth == 1 and not is_directory
                    elif depth == 1:
                        valid = (
                            is_directory
                            and entry.name.isdigit()
                            and int(entry.name) > 0
                        )
                    elif depth == 2:
                        try:
                            valid = is_directory and str(UUID(entry.name)) == entry.name
                        except ValueError:
                            valid = False
                    elif depth == 3:
                        valid = not is_directory
                    if not valid:
                        raise AppException(
                            ErrorCode.VALIDATION_ERROR,
                            detail="Unexpected batch cleanup shape",
                        )
                    if is_directory:
                        if not visit(path, depth + 1):
                            return False
                    else:
                        if check_live is not None:
                            check_live()
                        if time.monotonic() >= deadline:
                            return False
                        try:
                            size = entry.stat(follow_symlinks=False).st_size
                        except FileNotFoundError:
                            size = 0
                        self.resolve(reference).unlink(missing_ok=True)
                        self.last_removed_bytes += size
                        visited += 1
            if visited >= max_entries or time.monotonic() >= deadline:
                return False
            if check_live is not None:
                check_live()
            if time.monotonic() >= deadline:
                return False
            visited += 1
            if directory != self.root:
                self.resolve(directory.relative_to(self.root).as_posix()).rmdir()
            else:
                self.resolve("originals/probe")
                directory.rmdir()
            return True

        return visit(self.root, 0)

    def usage_bytes(self, entry_budget: int, seconds_budget: float) -> int | None:
        """Measure this batch's namespace bytes without deleting anything.

        The walk applies the same ``resolve`` identity guard ``cleanup_pass``
        uses (so a symlink or an escaped reference is refused) and is bounded by
        the same entry/second budget. It returns ``None`` when the budget is
        exceeded, so a caller can treat an incomplete measurement as
        no-information rather than as a zero footprint.
        """
        if entry_budget <= 0 or seconds_budget <= 0:
            raise ValueError("Usage bounds must be positive")
        total = 0
        visited = 0
        deadline = time.monotonic() + seconds_budget

        def visit(directory: Path) -> bool:
            nonlocal total, visited
            if not directory.exists():
                return True
            with os.scandir(directory) as entries:
                for entry in entries:
                    visited += 1
                    if visited > entry_budget or time.monotonic() >= deadline:
                        return False
                    path = Path(entry.path)
                    reference = path.relative_to(self.root).as_posix()
                    if entry.is_symlink():
                        raise AppException(
                            ErrorCode.VALIDATION_ERROR,
                            detail="Unsafe batch usage entry",
                        )
                    self.resolve(reference)
                    if entry.is_dir(follow_symlinks=False):
                        if not visit(path):
                            return False
                    elif entry.is_file(follow_symlinks=False):
                        try:
                            total += entry.stat(follow_symlinks=False).st_size
                        except FileNotFoundError:
                            continue
            return True

        try:
            complete = visit(self.root)
        except FileNotFoundError:
            return 0
        return total if complete else None
