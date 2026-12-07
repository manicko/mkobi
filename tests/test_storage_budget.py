"""Disk headroom preflight for upload admission (ART-204).

The preflight measures the filesystem that holds the configured upload
directory and refuses admission with an RFC 9457 ``507`` problem when free
space is below the configurable reserve. These tests cover the helper itself
and the reserve setting; the admission-path refusals live with the route
fixtures in ``tests/dashboard_packages/test_batch_api.py``.
"""

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from mkobi.config import (
    DEFAULT_DATA_VOLUME_RESERVE_BYTES,
    Settings,
    UploadSettings,
)
from mkobi.models.enums import ErrorCode
from mkobi.services import storage_budget
from mkobi.services.storage_budget import (
    ARTIFACT_VOLUME_OPERATING_BUDGET_BYTES,
    measure_storage_headroom,
    require_storage_headroom,
)
from mkobi.utils.exceptions import AppException


def _usage(free_bytes: int, total_bytes: int = 100 * 1024**3):
    """Return a ``shutil.disk_usage``-shaped record with the given free bytes."""
    return SimpleNamespace(
        total=total_bytes, used=total_bytes - free_bytes, free=free_bytes
    )


def _config(tmp_path, reserve_bytes: int) -> SimpleNamespace:
    """A minimal settings-shaped object the preflight reads."""
    return SimpleNamespace(
        upload=UploadSettings(
            temp_dir=str(tmp_path), data_volume_reserve_bytes=reserve_bytes
        )
    )


def test_reserve_default_is_the_documented_four_gib():
    """The shipped default is the B07 approved 4 GiB floor."""
    assert DEFAULT_DATA_VOLUME_RESERVE_BYTES == 4 * 1024**3
    assert UploadSettings().data_volume_reserve_bytes == 4 * 1024**3


def test_zero_reserve_is_accepted_and_disables_the_floor():
    """Zero is the documented way to disable the check (the test harness uses it)."""
    assert UploadSettings(data_volume_reserve_bytes=0).data_volume_reserve_bytes == 0


def test_negative_reserve_is_refused():
    """A negative reserve is meaningless, so it fails at construction."""
    with pytest.raises(ValidationError):
        UploadSettings(data_volume_reserve_bytes=-1)


def test_reserve_is_configurable_from_the_environment(monkeypatch, tmp_path):
    """The reserve is an ordinary operator setting, not a fixed literal."""
    monkeypatch.setenv("UPLOAD__DATA_VOLUME_RESERVE_BYTES", "12345")
    monkeypatch.setenv("UPLOAD__TEMP_DIR", str(tmp_path))

    settings = Settings(_env_file=None)

    assert settings.upload.data_volume_reserve_bytes == 12345


def test_measure_reports_the_filesystem_usage(monkeypatch, tmp_path):
    """The measurement is a thin projection of ``shutil.disk_usage``."""
    monkeypatch.setattr(
        storage_budget.shutil, "disk_usage", lambda _path: _usage(7 * 1024**3)
    )

    headroom = measure_storage_headroom(tmp_path, 4 * 1024**3)

    assert headroom.free_bytes == 7 * 1024**3
    assert headroom.reserve_bytes == 4 * 1024**3
    assert headroom.satisfies_reserve is True


def test_require_passes_when_free_space_meets_the_reserve(monkeypatch, tmp_path):
    """Free space at or above the reserve admits the upload."""
    monkeypatch.setattr(
        storage_budget.shutil, "disk_usage", lambda _path: _usage(4 * 1024**3)
    )

    headroom = require_storage_headroom(_config(tmp_path, 4 * 1024**3))

    assert headroom.free_bytes == 4 * 1024**3


def test_require_refuses_below_the_reserve_with_a_507_problem(monkeypatch, tmp_path):
    """Insufficient free space is the stable 507 ``INSUFFICIENT_STORAGE`` refusal."""
    monkeypatch.setattr(
        storage_budget.shutil, "disk_usage", lambda _path: _usage(1024)
    )

    with pytest.raises(AppException) as raised:
        require_storage_headroom(_config(tmp_path, 4 * 1024**3))

    error = raised.value
    assert error.code is ErrorCode.INSUFFICIENT_STORAGE
    assert error.status_code == 507
    assert error.details == {
        "required_reserve_bytes": 4 * 1024**3,
        "available_free_bytes": 1024,
    }
    assert "4294967296" in error.detail
    assert "1024" in error.detail


def test_zero_reserve_always_passes_even_with_no_free_space(monkeypatch, tmp_path):
    """The disabled floor does not depend on the host's free space."""
    monkeypatch.setattr(storage_budget.shutil, "disk_usage", lambda _path: _usage(0))

    headroom = require_storage_headroom(_config(tmp_path, 0))

    assert headroom is None


def test_operating_budget_is_recorded_but_not_the_enforced_floor():
    """The 50 GB artefact/log budget is documentation, not the per-request cap."""
    assert ARTIFACT_VOLUME_OPERATING_BUDGET_BYTES == 50 * 1024**3
    assert ARTIFACT_VOLUME_OPERATING_BUDGET_BYTES != DEFAULT_DATA_VOLUME_RESERVE_BYTES
