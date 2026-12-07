"""File utilities for the application.

Provides the configured upload staging residence and validation helpers.
"""

import logging
import shutil
from pathlib import Path
from uuid import UUID

from mkobi.models.enums import FileExtensionEnum, MimeTypeEnum

logger = logging.getLogger(__name__)

# Owned segment of the single configured staging root. Per-user directories live
# at ``<UploadSettings.temp_dir>/users/<uuid>``. The segment name is owned here so
# the creating resolver, the non-creating resolver and the cleanup sweep cannot
# disagree about the residence.
USERS_SEGMENT = "users"


def _configured_users_root() -> Path:
    """Resolve the owned per-user root under the configured staging directory.

    ``mkobi.config`` imports ``mkobi.models``, which transitively executes
    ``mkobi.utils`` (this module) while the configuration module is still being
    imported. A module-level ``from mkobi.config import get_config`` therefore
    re-enters a partially initialized ``mkobi.config`` and raises ``ImportError``.
    Importing lazily, per call, breaks the cycle: by the time a caller resolves a
    residence the configuration module is fully initialized.

    Returns:
        Path: ``<UploadSettings.temp_dir>/users``.
    """
    from mkobi.config import get_config

    return Path(get_config().upload.temp_dir) / USERS_SEGMENT


def _validated_user_id(user_id: UUID | str) -> UUID:
    """Return the user identifier as a ``UUID`` or refuse it.

    The identifier becomes a single path segment, so it must be a UUID and
    nothing else: arbitrary text, including a traversal sequence, is refused
    rather than coerced.

    Args:
        user_id: A user identifier, already a ``UUID`` or its canonical string.

    Returns:
        UUID: The validated identifier.

    Raises:
        ValueError: If ``user_id`` is not a UUID.
    """
    if isinstance(user_id, UUID):
        return user_id
    try:
        return UUID(user_id)
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError(f"User id must be a UUID: {user_id!r}") from exc


def resolve_user_temp_dir(user_id: UUID | str) -> Path:
    """Resolve the per-user staging directory without creating it.

    This is the non-creating counterpart of :func:`get_user_temp_dir`. The
    cleanup sweep must enumerate the residence without a side effect, so it never
    calls ``mkdir``.

    Args:
        user_id: User identifier, a ``UUID`` or its canonical string.

    Returns:
        Path: ``<UploadSettings.temp_dir>/users/<uuid>``.

    Raises:
        ValueError: If ``user_id`` is not a UUID, or the resolved directory would
            escape the owned ``users`` segment.
    """
    users_root = _configured_users_root()
    candidate = users_root / str(_validated_user_id(user_id))
    # Defence in depth: the UUID validation already prevents traversal, but a
    # symlinked ``users/<uuid>`` could still resolve outside the owned segment,
    # so compare the fully resolved paths and refuse any escape.
    if not candidate.resolve().is_relative_to(users_root.resolve()):
        raise ValueError(
            f"Refusing user temp directory outside the owned root: {candidate}"
        )
    return candidate


def get_user_temp_dir(user_id: UUID | str) -> Path:
    """Get the per-user staging directory under the configured staging root.

    Creates ``<UploadSettings.temp_dir>/users/<uuid>`` (and its parents) when it
    does not exist. The staging directory and the final move target both live
    here, so the final ``replace`` stays on one filesystem and is atomic.

    Args:
        user_id: User identifier, a ``UUID`` or its canonical string.

    Returns:
        Path: Temporary directory path for the user.

    Raises:
        ValueError: If ``user_id`` is not a UUID, or the resolved directory would
            escape the owned ``users`` segment.
    """
    temp_dir = resolve_user_temp_dir(user_id)
    temp_dir.mkdir(parents=True, exist_ok=True)
    logger.info("User temp directory: user_id=%s, path=%s", user_id, temp_dir)
    return temp_dir


def cleanup_temp_dir(temp_dir: Path) -> None:
    """Clean up temporary directory after processing.

    Args:
        temp_dir: Path to temporary directory to delete.
    """
    try:
        if temp_dir.exists() and temp_dir.is_dir():
            shutil.rmtree(temp_dir)
            logger.info("Temp directory cleaned up: path=%s", temp_dir)
    except OSError as e:
        logger.error("Failed to cleanup temp directory %s: %s", temp_dir, e)


def validate_file_extension(filename: str) -> bool:
    """Validate file extension for upload.

    Args:
        filename: Name of the file to validate.

    Returns:
        bool: True if extension is allowed, False otherwise.
    """
    allowed_extensions = {ext.value for ext in FileExtensionEnum}
    file_ext = Path(filename).suffix.lower()
    # Handle .csv.gz case
    if file_ext == ".gz":
        stem = Path(filename).stem
        if Path(stem).suffix.lower() == ".csv":
            file_ext = "csv.gz"
    is_valid = file_ext in allowed_extensions
    logger.info("File extension validation: filename=%s, valid=%s", filename, is_valid)
    return is_valid


def validate_mime_type(mime_type: str) -> bool:
    """Validate MIME type for upload.

    Args:
        mime_type: MIME type to validate.

    Returns:
        bool: True if MIME type is allowed, False otherwise.
    """
    allowed_mime_types = {mime.value for mime in MimeTypeEnum}
    is_valid = mime_type.lower() in allowed_mime_types
    logger.info("MIME type validation: mime_type=%s, valid=%s", mime_type, is_valid)
    return is_valid
