"""Server-owned staging paths; lifecycle ownership stays in the database."""

import os
from pathlib import Path, PurePosixPath
from uuid import UUID

from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException


class BatchStaging:
    """Resolve every operation against the configured owned batch root."""

    def __init__(self, temp_dir: str | Path, batch_id: UUID) -> None:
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
