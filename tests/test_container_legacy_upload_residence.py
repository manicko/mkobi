"""Container-shaped residence coverage for the legacy upload route (task 318).

The legacy upload route streams the request body into the uploader's per-user
staging directory and records the final artefact path on the submitted job.
Task 279 moved that residence onto the single configured staging root
(``<UploadSettings.temp_dir>/users/<uuid>``); this module proves the container
shape of that residence and keeps proving it if the helper or the configured
base moves.

The module is collected only by the container lane: its import graph reaches
libmagic, so the host lane cannot collect it. Run it through
``.\\Makefile.ps1 test-select tests/test_container_legacy_upload_residence.py -q``.

The module owns no harness behaviour. It adds no session-wide platformdirs mask
and does not edit ``tests/conftest.py``: the session mask installed by
``_configure_upload_staging_isolation`` must stay task 283's to replace, so the
platformdirs assertions here hold whether or not that replacement has landed.
"""

import logging
from pathlib import Path
from unittest.mock import MagicMock, patch
from uuid import uuid4

import platformdirs
import pytest
from fastapi import status
from httpx import AsyncClient

from mkobi.db.models.dashboard import Dashboard
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.models.enums import DashboardPermission
from mkobi.utils.file_utils import (
    USERS_SEGMENT,
    get_user_temp_dir,
    resolve_user_temp_dir,
)
from tests.template_release_support import THEISS_RELEASE_ID

logger = logging.getLogger(__name__)

#: CSV bytes libmagic detects as ``text/csv`` in the container image. The same
#: bytes are uploaded and later compared with the recorded final artefact.
CSV_PAYLOAD = (
    b"category,region,sales,profit,date,qty\n"
    b"A,North,100.50,25.25,2023-01-01,10\n"
    b"B,South,200.75,50.00,2023-01-02,20\n"
    b"C,East,150.00,37.50,2023-01-03,15\n"
    b"D,West,300.25,75.00,2023-01-04,25\n"
)


@pytest.fixture
def configured_container_root(tmp_path, monkeypatch) -> Path:
    """Point the lazily resolved staging root at a per-test directory.

    Mirrors ``tests/test_file_utils.py::configured_root``: the helper imports
    ``mkobi.config.get_config`` lazily, so replacing the attribute on the
    configuration module is what the creating resolver, the non-creating
    resolver, the route and the processing service all observe. No
    session-wide mask is added here.

    The replacement is a copy of the run's real settings with only
    ``upload.temp_dir`` redirected. The whole request graph reads
    ``get_config()`` for its own settings (authentication and e-mail rules for
    example), so a bare object with one attribute would fail those readers
    before the residence is ever resolved.
    """
    from mkobi.config import get_config

    root = tmp_path / "staging"
    real_settings = get_config()
    settings = real_settings.model_copy(
        update={
            "upload": real_settings.upload.model_copy(update={"temp_dir": str(root)})
        }
    )
    monkeypatch.setattr("mkobi.config.get_config", lambda: settings)
    return root


@pytest.fixture
async def upload_dashboard(async_db_session, test_user) -> Dashboard:
    """A dashboard the test user may upload to."""
    dashboard = await DashboardRepository().create(
        db=async_db_session,
        name=f"residence_{uuid4().hex[:8]}",
        description="Dashboard for the container upload residence tests",
        template_release_id=THEISS_RELEASE_ID,
    )
    await async_db_session.commit()
    await AccessRepository().grant_access(
        db=async_db_session,
        user_id=test_user["id"],
        dashboard_id=dashboard.id,
        permission=DashboardPermission.EDIT,
    )
    await async_db_session.commit()
    return dashboard


async def _submit_legacy_upload(
    client: AsyncClient, dashboard: Dashboard
) -> tuple[int, MagicMock]:
    """POST the payload and return the status and the recording queue double.

    The submission seam is patched at the layering boundary
    (``mkobi.core.task_queue.get_rq_queue``), so the real admission, commit,
    move and delivery chain runs and the recording queue receives the job that
    carries the path the API recorded as the upload's final location.
    """
    queue = MagicMock()
    queue.enqueue.return_value = MagicMock(id="rq-job-residence")
    with patch("mkobi.core.task_queue.get_rq_queue", return_value=queue):
        response = await client.post(
            f"/upload/{dashboard.id}",
            files={"file": ("residence.csv", CSV_PAYLOAD, "text/csv")},
        )
    return response.status_code, queue


def _recorded_final_path(queue: MagicMock) -> Path:
    """The final artefact path the API recorded on the submitted job."""
    return Path(queue.enqueue.call_args.kwargs["file_path_str"])


async def test_legacy_upload_resolves_under_the_configured_users_segment(
    authenticated_client: AsyncClient,
    test_user: dict,
    upload_dashboard: Dashboard,
    configured_container_root: Path,
    monkeypatch,
) -> None:
    """The writer's directory is the helper's residence under the configured root."""
    observed: dict[str, Path] = {}
    real_get_user_temp_dir = get_user_temp_dir

    def _recording_get_user_temp_dir(user_id) -> Path:
        directory = real_get_user_temp_dir(user_id)
        observed["directory"] = directory
        return directory

    monkeypatch.setattr(
        "mkobi.api.routes.upload.get_user_temp_dir",
        _recording_get_user_temp_dir,
    )

    status_code, queue = await _submit_legacy_upload(
        authenticated_client, upload_dashboard
    )

    assert status_code == status.HTTP_201_CREATED
    writer_directory = observed["directory"]

    # Through the helper's own symbols, never a repeated path literal: the
    # writer agrees with the resolver, and both agree with the configured base.
    assert writer_directory == resolve_user_temp_dir(test_user["id"])
    assert writer_directory == (
        configured_container_root / USERS_SEGMENT / str(test_user["id"])
    )
    assert writer_directory.is_dir()
    assert _recorded_final_path(queue).parent == writer_directory


async def test_api_final_path_is_readable_by_the_rq_worker(
    authenticated_client: AsyncClient,
    upload_dashboard: Dashboard,
    configured_container_root: Path,
) -> None:
    """The recorded final path is readable from the configured root, byte for byte.

    The read stands in for the RQ worker: a separate open of the recorded path
    with no handle inherited from the request. The deployed worker runs as the
    container image's non-root account, which can read the shared staging
    volume; the container lane supplies that identity, so it is not replayed
    here.
    """
    status_code, queue = await _submit_legacy_upload(
        authenticated_client, upload_dashboard
    )

    assert status_code == status.HTTP_201_CREATED
    recorded = _recorded_final_path(queue)

    assert recorded.is_absolute()
    assert recorded.is_relative_to(configured_container_root)
    assert recorded.suffix == ".csv"

    with open(recorded, "rb") as handle:
        assert handle.read() == CSV_PAYLOAD


async def test_platformdirs_user_cache_dir_is_never_called(
    authenticated_client: AsyncClient,
    test_user: dict,
    upload_dashboard: Dashboard,
    configured_container_root: Path,
    monkeypatch,
) -> None:
    """A raising ``user_cache_dir`` leaves the uploaded residence untouched."""
    # The session mask is installed for the whole session and is present
    # whatever this module does; capture its base before making the call fail.
    cache_base = Path(platformdirs.user_cache_dir("mkobi", appauthor=False))

    def _refuse(*_args, **_kwargs):
        raise AssertionError(
            "the legacy upload residence must not consult platformdirs.user_cache_dir"
        )

    monkeypatch.setattr(platformdirs, "user_cache_dir", _refuse)

    status_code, queue = await _submit_legacy_upload(
        authenticated_client, upload_dashboard
    )

    assert status_code == status.HTTP_201_CREATED
    recorded = _recorded_final_path(queue)
    residence = resolve_user_temp_dir(test_user["id"])

    assert residence == (
        configured_container_root / USERS_SEGMENT / str(test_user["id"])
    )
    assert recorded.parent == residence
    assert not residence.is_relative_to(cache_base)
    assert not recorded.is_relative_to(cache_base)


async def test_budget_refusal_leaves_no_partial_in_the_residence(
    authenticated_client: AsyncClient,
    upload_dashboard: Dashboard,
    configured_container_root: Path,
    monkeypatch,
) -> None:
    """The legacy block path keeps its no-partial guarantee under the budget."""
    from types import SimpleNamespace

    from mkobi.api.routes import upload as upload_route
    from mkobi.config import get_config
    from mkobi.utils import staging_capacity

    base = get_config()
    settings = base.model_copy(
        update={
            "upload": base.upload.model_copy(update={"data_volume_budget_bytes": 1})
        }
    )
    monkeypatch.setattr(upload_route, "get_config", lambda: settings)
    monkeypatch.setattr(
        staging_capacity.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(
            total=64 * 1024 * 1024, used=0, free=64 * 1024 * 1024
        ),
    )

    status_code, _queue = await _submit_legacy_upload(
        authenticated_client, upload_dashboard
    )

    assert status_code == status.HTTP_503_SERVICE_UNAVAILABLE
    assert list(configured_container_root.rglob("*.csv*")) == []


async def test_residence_leaves_the_platformdirs_cache_base_untouched(
    authenticated_client: AsyncClient,
    upload_dashboard: Dashboard,
    configured_container_root: Path,
) -> None:
    """An upload adds nothing under the session mask's user-cache base.

    The harness eagerly creates ``TEST_RUN_ROOT / "cache"`` and points
    ``platformdirs.user_cache_dir`` at it for the whole session, so the base is
    present before this test runs. The snapshot therefore compares entries, not
    existence: the eagerly created directory shows up in both snapshots and is
    never mistaken for a side effect of this module.
    """
    cache_base = Path(platformdirs.user_cache_dir("mkobi", appauthor=False))

    def _snapshot() -> tuple[str, ...]:
        """Every path under the masked cache base, the base itself included."""
        assert cache_base.is_dir(), (
            f"the session mask's cache base must already exist: {cache_base}"
        )
        entries = (cache_base, *cache_base.rglob("*"))
        return tuple(
            sorted(entry.relative_to(cache_base.parent).as_posix() for entry in entries)
        )

    before = _snapshot()

    status_code, queue = await _submit_legacy_upload(
        authenticated_client, upload_dashboard
    )

    after = _snapshot()
    recorded = _recorded_final_path(queue)
    residence = recorded.parent

    logger.info(
        "platformdirs cache base %s: before=%s after=%s",
        cache_base,
        before,
        after,
    )

    assert status_code == status.HTTP_201_CREATED
    assert after == before, (
        f"the upload created entries under the platformdirs cache base: "
        f"before={before} after={after}"
    )
    assert residence.is_relative_to(configured_container_root)
    assert not residence.is_relative_to(cache_base)
    assert not recorded.is_relative_to(cache_base)
