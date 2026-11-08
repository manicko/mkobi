"""Server-owned staging paths; lifecycle ownership stays in the database."""

import os
import importlib
import sys
import time
from contextlib import contextmanager
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath
from uuid import UUID

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException


class BatchStaging:
    """Resolve every operation against the configured owned batch root."""

    def __init__(self, temp_dir: str | Path, batch_id: UUID) -> None:
        self.batch_id = batch_id
        self.temp_root = Path(temp_dir).resolve()
        self.base = self.temp_root / "batches"
        self.root = self.base / str(batch_id)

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

    @contextmanager
    def namespace_lock(self) -> Iterator[bool]:
        """Hold a stable native mutex outside the removable namespace; never unlink it."""
        lock_root = self.temp_root / "batch_locks"
        if self.temp_root.resolve() != self.temp_root or lock_root.resolve() != lock_root:
            raise AppException(ErrorCode.VALIDATION_ERROR, detail="Unsafe batch lock root")
        lock_root.mkdir(parents=True, exist_ok=True)
        lock_path = lock_root / f"{self.batch_id}.lock"
        if lock_path.is_symlink() or lock_path.resolve() != lock_path:
            raise AppException(ErrorCode.VALIDATION_ERROR, detail="Unsafe batch lock identity")
        descriptor = os.open(lock_path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
        acquired = False
        try:
            if os.fstat(descriptor).st_size == 0:
                os.write(descriptor, b"\0")
            os.lseek(descriptor, 0, os.SEEK_SET)
            try:
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl = importlib.import_module("fcntl")
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except (BlockingIOError, PermissionError):
                pass
            except OSError as exc:
                if exc.errno not in (11, 13, 35, 36):
                    raise
            yield acquired
        finally:
            if acquired:
                os.lseek(descriptor, 0, os.SEEK_SET)
                if sys.platform == "win32":
                    import msvcrt
                    msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                else:
                    fcntl = importlib.import_module("fcntl")
                    fcntl.flock(descriptor, fcntl.LOCK_UN)
            os.close(descriptor)

    def cleanup_pass(self, max_entries: int, max_seconds: float, check_live: Callable[[], None] | None = None) -> bool:
        """Delete a bounded pass of the fixed namespace shape; refuse unsafe entries."""
        if max_entries <= 0 or max_seconds <= 0:
            raise ValueError("Cleanup bounds must be positive")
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
                        raise AppException(ErrorCode.VALIDATION_ERROR, detail="Unsafe batch cleanup entry")
                    self.resolve(reference)
                    is_directory = entry.is_dir(follow_symlinks=False)
                    parts = path.relative_to(self.root).parts
                    valid = False
                    if depth == 0:
                        valid = is_directory and entry.name in ("originals", "generations")
                    elif parts[0] == "originals":
                        valid = depth == 1 and not is_directory
                    elif depth == 1:
                        valid = is_directory and entry.name.isdigit() and int(entry.name) > 0
                    elif depth == 2:
                        try:
                            valid = is_directory and str(UUID(entry.name)) == entry.name
                        except ValueError:
                            valid = False
                    elif depth == 3:
                        valid = not is_directory
                    if not valid:
                        raise AppException(ErrorCode.VALIDATION_ERROR, detail="Unexpected batch cleanup shape")
                    if is_directory:
                        if not visit(path, depth + 1):
                            return False
                    else:
                        if check_live is not None:
                            check_live()
                        if time.monotonic() >= deadline:
                            return False
                        self.resolve(reference).unlink(missing_ok=True)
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