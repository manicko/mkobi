"""Disk headroom preflight for upload admission.

The shared ``app_data`` volume holds uploads, logs and temporary files, but
nothing used to admit against its free space: an upload could be accepted and
then fail mid-write with ``ENOSPC``. This module adds one bounded preflight that
both multipart admission paths call before they admit an upload into the
application's upload directory.

Scope: the check measures free space on the filesystem that holds the configured
upload directory and guards application-directory admission. It does not bound
the multipart body spool: FastAPI/Starlette spools the body to ``TMPDIR``
before the route runs, so a spool that fills its filesystem surfaces as
``ENOSPC`` mid-request until the ASGI request bound (plan 07) lands.

Two numbers are involved and they are deliberately separate:

* ``upload.data_volume_reserve_bytes`` - the **enforced** floor. The preflight
  refuses admission when the filesystem holding the configured upload directory
  has less free space than this reserve. It defaults to the documented B07
  approved ``minimum_free_bytes_before_live_run`` (4 GiB) and is configurable.
* ``ARTIFACT_VOLUME_OPERATING_BUDGET_BYTES`` - the **documented** 50 GB operating
  budget for the artefact/log volume. It is recorded for operators and alerting
  and is *not* enforced as a per-request ceiling; plan 06 owns the artifact-area
  admission ceiling.

The final production sizing remains gated on plan 06 (artifact ceiling) and
plan 11 (measured amplification); this module implements the mechanism against
the documented values.
"""

import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from mkobi.config import Settings
from mkobi.core.logging_config import get_logger
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = get_logger(__name__)

# Documented operating budget for the shared ``app_data`` artefact/log volume
# (50 GB). Recorded, never enforced as a per-request limit: the enforced floor
# is ``upload.data_volume_reserve_bytes``. Kept here rather than in ``config``
# because it is an operating note, not a setting an operator changes.
ARTIFACT_VOLUME_OPERATING_BUDGET_BYTES: Final[int] = 50 * 1024**3


@dataclass(frozen=True)
class StorageHeadroom:
    """One measurement of a filesystem against the configured reserve."""

    total_bytes: int
    used_bytes: int
    free_bytes: int
    reserve_bytes: int

    @property
    def satisfies_reserve(self) -> bool:
        """Whether the free space is at or above the configured reserve."""
        return self.free_bytes >= self.reserve_bytes


def measure_storage_headroom(
    path: str | Path, reserve_bytes: int
) -> StorageHeadroom:
    """Measure free space on the filesystem that holds ``path``.

    Args:
        path: Directory whose filesystem is measured. It must exist; the
            settings layer creates the configured upload directory at start-up.
        reserve_bytes: The reserve the measurement is compared against.

    Returns:
        StorageHeadroom: The measured totals and the reserve it is checked
            against.
    """
    usage = shutil.disk_usage(path)
    return StorageHeadroom(
        total_bytes=usage.total,
        used_bytes=usage.used,
        free_bytes=usage.free,
        reserve_bytes=reserve_bytes,
    )


def require_storage_headroom(config: Settings) -> StorageHeadroom | None:
    """Refuse an upload when the data volume is below its free-space reserve.

    The measurement is a single ``shutil.disk_usage`` call against the
    configured upload directory, which in the shipped topology lives on the
    shared ``app_data`` volume. A configuration with a zero reserve disables the
    check and returns ``None`` without touching the filesystem, so the hermetic
    test harness can turn it off without special casing the call sites.

    This guards application-directory admission only. It does not bound the
    multipart body spool, which Starlette writes to ``TMPDIR`` before the route
    runs; a spool that fills its filesystem surfaces as ``ENOSPC`` mid-request
    until the ASGI request bound (plan 07) lands.

    Args:
        config: The resolved settings whose ``upload.temp_dir`` names the
            directory to measure and whose ``upload.data_volume_reserve_bytes``
            is the enforced floor.

    Returns:
        StorageHeadroom | None: The measurement that satisfied the reserve, or
            ``None`` when the reserve is disabled.

    Raises:
        AppException: 507 ``INSUFFICIENT_STORAGE`` when free space is below the
            reserve. The detail carries the required reserve and the available
            free bytes so an operator can act without seeing an internal path.
    """
    reserve_bytes = config.upload.data_volume_reserve_bytes
    if reserve_bytes <= 0:
        return None

    headroom = measure_storage_headroom(config.upload.temp_dir, reserve_bytes)
    if headroom.satisfies_reserve:
        return headroom

    logger.warning(
        "Upload refused: data volume free space below reserve "
        "(free_bytes=%s reserve_bytes=%s)",
        headroom.free_bytes,
        headroom.reserve_bytes,
    )
    raise AppException(
        code=ErrorCode.INSUFFICIENT_STORAGE,
        detail=(
            "Insufficient storage headroom for upload: the data volume "
            f"requires at least {headroom.reserve_bytes} bytes free but only "
            f"{headroom.free_bytes} bytes are available."
        ),
        details={
            "required_reserve_bytes": headroom.reserve_bytes,
            "available_free_bytes": headroom.free_bytes,
        },
    )
