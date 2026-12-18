"""ASGI admission and safe managed lifecycle response contracts."""

import gzip
import types
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.api.deps import (
    get_current_user_dependency,
    get_data_service,
    get_db_dependency,
    get_ingestion_batch_service,
)
from mkobi.api.routes.ingestion_batches import router
from mkobi.api.routes.upload import router as upload_router
from mkobi.config import clear_config_cache, get_config
from mkobi.core import task_queue

# Captured at import, before the autouse Redis double replaces the module
# attribute. The managed upload quota is proven against the real test Redis, so
# this reference restores the process's own factory for one test.
from mkobi.core.redis_client import (
    get_async_redis_client as _real_async_redis_client,
)
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
from mkobi.db.models.user import User
from mkobi.models.data import UploadResponse
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FileExtensionEnum,
    IngestionBatchStatus as State,
    ProcessingStatus,
    UserRole,
)
from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput
from mkobi.models.user import UserRead
from mkobi.services.ingestion_batch_service import IngestionBatchService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException, add_exception_handlers
from tests import test_task_queue as legacy_queue
from tests.dashboard_packages import test_batch_publication as publication
from tests.dashboard_packages.test_batch_preparation import input_bytes
from tests.dashboard_packages.test_theiss_preprocessing import source_row
from tests.template_release_support import THEISS_RELEASE_ID

managed_case = publication.managed_case
package_env = publication.package_env


@pytest.fixture
async def api_case(managed_case):
    maker, service, activated, _ = managed_case
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(router)

    async def database():
        async with maker() as db:
            await db.scalar(
                select(User.id).where(User.id == service.guard.actor_user_id)
            )
            yield db

    actor = service.guard.actor_user_id
    app.dependency_overrides[get_db_dependency] = database
    app.dependency_overrides[get_ingestion_batch_service] = lambda: service
    # The capabilities route resolves the shared write-access gate, whose first
    # step is the authenticated actor. The managed fixture's actor is an admin;
    # individual tests demote it to drive the refusing side.
    app.dependency_overrides[get_current_user_dependency] = lambda: UserRead(
        id=actor,
        email=f"{actor}@package.example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, f"/dashboards/{activated.dashboard_id}", managed_case


def _member_declarations(count):
    """Short descriptors, so the count policy is what refuses, not the JSON bound."""
    return [
        {"filename": f"member{i:04d}.csv", "extension": "csv"} for i in range(count)
    ]


def _large_rows():
    """Repeated synthetic rows, enough to exceed the whole-MiB legacy cap."""
    return [source_row() for _ in range(5_000)]


def _large_csv():
    """A valid CSV above 1 MiB, so a whole-MiB legacy cap can discriminate."""
    payload = input_bytes(_large_rows())
    assert 1024**2 < len(payload) < 2 * 1024**2, len(payload)
    return payload


async def _persisted_counts(maker, dashboard_id):
    """Return ``(batches, members)`` currently stored for one dashboard."""
    async with maker() as db:
        batches = (
            await db.scalars(
                select(IngestionBatch.id).where(
                    IngestionBatch.dashboard_id == dashboard_id
                )
            )
        ).all()
        members = (
            await db.scalars(
                select(IngestionBatchMember.id)
                .join(IngestionBatch)
                .where(IngestionBatch.dashboard_id == dashboard_id)
            )
        ).all()
    return len(batches), len(members)


async def _create_through_service(service, dashboard_id, maker, declarations):
    """Create one batch directly through the service, outside the HTTP route."""
    from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput
    from mkobi.utils.exceptions import AppException

    request = BatchCreateRequest(
        members=tuple(
            BatchInput(filename=item["filename"], extension=item["extension"])
            for item in declarations
        )
    )
    async with maker() as db:
        try:
            created = await service.create(dashboard_id, request, db)
        except AppException as exc:
            return exc
    return created


@pytest.fixture
def real_rate_limit_redis(monkeypatch):
    """Point the managed upload limiter at the real test Redis.

    ``tests/conftest.py`` hands every test an in-memory Redis double, which can
    prove counting but not the deployed quota path. The quota cases must act on
    the real counter, so this restores the process factory for one test. Nothing
    is cleared and no actor is rotated: each case runs with the fresh actor the
    fixture created, which has no key of its own yet.
    """
    import mkobi.core.redis_client as redis_module

    monkeypatch.setattr(
        redis_module, "get_async_redis_client", _real_async_redis_client
    )


class _StubDataService:
    """The legacy route's processing step, answered without doing the work.

    The upload quota is decided before the file reaches the data service, so a
    stub keeps the route's real key, allowance and 429 exactly as deployed while
    the 100-request loop stays cheap.
    """

    async def process_upload(self, **kwargs) -> UploadResponse:
        return UploadResponse(
            task_id=uuid4(),
            filename="legacy.csv",
            dashboard_id=kwargs["dashboard_id"],
            status=ProcessingStatus.UPLOADED,
            message="File uploaded successfully",
            uploaded_at=datetime.now(tz=UTC),
        )


@pytest.fixture
def legacy_upload_settings(tmp_path, monkeypatch):
    """The redirected configuration the legacy upload route resolves.

    One object is patched onto every binding this path reads: the residence
    resolver's lazy ``mkobi.config.get_config`` target and the route's own
    import-time ``get_config``. It is returned so a test that tunes a threshold
    (for example the disk reserve) tunes the value the request actually sees.
    """
    from mkobi.config import get_config

    real_settings = get_config()
    settings = real_settings.model_copy(
        update={
            "upload": real_settings.upload.model_copy(
                update={"temp_dir": str(tmp_path / "legacy-uploads")}
            )
        }
    )
    for target in (
        "mkobi.config.get_config",
        "mkobi.api.routes.upload.get_config",
    ):
        monkeypatch.setattr(target, lambda: settings)
    return settings


@pytest.fixture
async def legacy_upload_client(api_case, legacy_upload_settings):
    """Mount the legacy single-file upload route for the same authenticated actor.

    What is redirected: ``mkobi.config.get_config`` (the residence resolver's
    lazy import target) and ``api.routes.upload.get_config`` (the route's
    capacity root and reserve), both through ``legacy_upload_settings``. What is
    not: the data service is stubbed, so the processing path is not exercised,
    and infrastructure readers such as ``core.task_queue`` keep their own
    bindings and read the real settings.
    """
    _, _, case = api_case
    maker, service, activated, _ = case
    actor = service.guard.actor_user_id

    async def database():
        async with maker() as db:
            yield db

    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(upload_router)
    app.dependency_overrides[get_db_dependency] = database
    app.dependency_overrides[get_current_user_dependency] = lambda: UserRead(
        id=actor,
        email=f"{actor}@package.example.com",
        role=UserRole.ADMIN,
        is_active=True,
        created_at=datetime.now(tz=UTC),
    )
    app.dependency_overrides[get_data_service] = _StubDataService
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client, str(activated.dashboard_id)


async def _transfer_declared_members(client, base, value):
    """Upload one tiny CSV into every declared member, in declaration order."""
    path = base + "/ingestion-batches/" + value["id"]
    payload = input_bytes([source_row()])
    for member in value["members"]:
        uploaded = await client.put(
            path + "/members/" + member["id"],
            files={"file": ("member.csv", payload, "text/csv")},
        )
        assert uploaded.status_code == 200, uploaded.text
    return path


@pytest.mark.parametrize("compressed", [False, True])
async def test_asgi_create_upload_finalize_status_cancel_clear_and_safe_payload(
    api_case, compressed
):
    client, base, case = api_case
    extension = "csv.gz" if compressed else "csv"
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small." + extension, "extension": extension}]},
    )
    assert created.status_code == 201, created.text
    value = created.json()
    batch = base + "/ingestion-batches/" + value["id"]
    member = batch + "/members/" + value["members"][0]["id"]
    payload = input_bytes([source_row()])
    uploaded = await client.put(
        member,
        files={
            "file": (
                "untrusted-name.csv",
                gzip.compress(payload) if compressed else payload,
                "image/jpeg",
            )
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["uploaded_members"] == 1
    assert (
        await client.put(member, files={"file": ("again.csv", payload)})
    ).status_code == 400
    finalized = await client.post(batch + "/finalize")
    assert finalized.status_code == 202 and finalized.json()["status"] == "queued"
    assert (await client.get(batch)).status_code == 200
    assert (await client.post(batch + "/cancel")).json()["status"] == "cancelled"
    assert (
        await client.post(
            batch + "/load", json={"generation": 1, "warning_revision": 0}
        )
    ).status_code == 400
    cleared = await client.delete(base + "/data")
    assert (
        cleared.status_code == 200 and cleared.json()["data_state"]["reset_epoch"] == 1
    )
    serialized = finalized.text
    for private in (
        "original_reference",
        "prepared_references",
        "execution_token",
        "context",
        str(case[3].upload.temp_dir),
    ):
        assert private not in serialized


async def test_configured_member_limit_returns_problem_without_durable_admission(
    api_case,
):
    client, base, case = api_case
    maker, _, activated, config = case
    config.managed_batch.max_members = 1
    declarations = [
        {"filename": "first.csv", "extension": "csv"},
        {"filename": "second.csv", "extension": "csv"},
    ]

    refused = await client.post(
        base + "/ingestion-batches", json={"members": declarations}
    )

    assert refused.status_code == 422, refused.text
    assert refused.headers["content-type"] == "application/problem+json"
    problem = refused.json()
    assert problem["type"] == "https://api.mkobi.com/errors/validation_error"
    assert problem["title"] == "Validation error"
    assert problem["status"] == 422
    assert problem["detail"] == "Managed batch member limit exceeded"
    assert problem["code"] == ErrorCode.VALIDATION_ERROR
    async with maker() as observer:
        assert (
            await observer.scalars(
                select(IngestionBatch.id).where(
                    IngestionBatch.dashboard_id == activated.dashboard_id
                )
            )
        ).all() == []
        assert (
            await observer.scalars(
                select(IngestionBatchMember.id)
                .join(IngestionBatch)
                .where(IngestionBatch.dashboard_id == activated.dashboard_id)
            )
        ).all() == []

    accepted = await client.post(
        base + "/ingestion-batches", json={"members": declarations[:1]}
    )

    assert accepted.status_code == 201, accepted.text
    value = accepted.json()
    assert len(value["members"]) == 1
    async with maker() as observer:
        assert (
            await observer.scalars(
                select(IngestionBatch.id).where(
                    IngestionBatch.dashboard_id == activated.dashboard_id
                )
            )
        ).all() == [UUID(value["id"])]
        assert (
            await observer.scalars(
                select(IngestionBatchMember.id)
                .join(IngestionBatch)
                .where(IngestionBatch.dashboard_id == activated.dashboard_id)
            )
        ).all() == [UUID(value["members"][0]["id"])]


@pytest.mark.parametrize(
    ("configured", "requested", "accepted"),
    [
        (1, 1, True),
        (None, 64, True),
        (100, 100, True),
        (500, 500, True),
        (500, 501, False),
    ],
    ids=["one", "default", "custom", "operator-qualified", "over-limit"],
)
@pytest.mark.parametrize("transport", ["http", "service"])
async def test_member_policy_bounds_are_enforced_in_both_paths(
    api_case, transport, configured, requested, accepted
):
    """The configured count is the single admission policy for both paths."""
    client, base, case = api_case
    maker, service, activated, config = case
    if configured is None:
        assert config.managed_batch.max_members == 64
    else:
        config.managed_batch.max_members = configured
    declarations = _member_declarations(requested)

    if transport == "http":
        response = await client.post(
            base + "/ingestion-batches", json={"members": declarations}
        )
        if accepted:
            assert response.status_code == 201, response.text
            assert len(response.json()["members"]) == requested
        else:
            assert response.status_code == 422, response.text
            assert response.headers["content-type"] == "application/problem+json"
            assert response.json()["detail"] == "Managed batch member limit exceeded"
    else:
        result = await _create_through_service(
            service, activated.dashboard_id, maker, declarations
        )
        if accepted:
            assert len(result.members) == requested
        else:
            assert isinstance(result, Exception)
            assert result.code == ErrorCode.VALIDATION_ERROR

    assert await _persisted_counts(maker, activated.dashboard_id) == (
        (1, requested) if accepted else (0, 0)
    )


@pytest.mark.parametrize("transport", ["http", "service"])
async def test_over_limit_refusal_never_takes_the_write_lock(
    api_case, monkeypatch, transport
):
    """A 501-descriptor refusal is decided before the dashboard advisory lock."""
    client, base, case = api_case
    maker, service, activated, config = case
    config.managed_batch.max_members = 500
    calls = []

    async def spy(*args, **kwargs):
        calls.append(1)
        raise AssertionError("the write lock must not be taken for a refusal")

    monkeypatch.setattr(
        "mkobi.services.managed_dashboard_guard.acquire_dashboard_rebuild_lock", spy
    )
    declarations = _member_declarations(501)

    if transport == "http":
        response = await client.post(
            base + "/ingestion-batches", json={"members": declarations}
        )
        assert response.status_code == 422, response.text
        assert response.headers["content-type"] == "application/problem+json"
        assert response.json()["detail"] == "Managed batch member limit exceeded"
    else:
        result = await _create_through_service(
            service, activated.dashboard_id, maker, declarations
        )
        assert isinstance(result, Exception)
        assert result.code == ErrorCode.VALIDATION_ERROR

    assert calls == []
    assert await _persisted_counts(maker, activated.dashboard_id) == (0, 0)


async def test_unauthorized_caller_does_not_learn_the_member_limit(api_case):
    """403 precedes the count gate, so a refusal cannot disclose the limit."""
    client, base, case = api_case
    maker, service, activated, config = case
    config.managed_batch.max_members = 1
    actor = service.guard.actor_user_id
    async with maker() as db:
        await db.execute(
            update(User).where(User.id == actor).values(role=UserRole.VIEWER)
        )
        await db.execute(
            update(DashboardAccess)
            .where(DashboardAccess.user_id == actor)
            .values(permission=DashboardPermission.VIEW)
        )
        await db.commit()

    response = await client.post(
        base + "/ingestion-batches", json={"members": _member_declarations(2)}
    )

    assert response.status_code == 403, response.text
    assert response.json()["code"] == ErrorCode.PERMISSION_DENIED
    assert await _persisted_counts(maker, activated.dashboard_id) == (0, 0)


def test_published_batch_schema_has_no_static_member_maximum():
    """The public create contract publishes no deployment-derived ``maxItems``."""
    from mkobi.main import app

    members = app.openapi()["components"]["schemas"]["BatchCreateRequest"][
        "properties"
    ]["members"]
    assert "maxItems" not in members
    assert members["minItems"] == 1


@pytest.mark.parametrize(
    ("filename", "extension", "reason"),
    [
        # An unsupported declared kind is rejected by the closed enum field
        # before the model validator runs.
        ("archive.zip", "zip", "Input should be 'csv' or 'csv.gz'"),
        # A ZIP display name declared as CSV reaches the model validator, which
        # requires the name to match the declared kind.
        ("archive.zip", "csv", "Filename must match declared input kind"),
        # A non-ZIP name with an unsupported kind follows the enum path too.
        ("table.xlsx", "xlsx", "Input should be 'csv' or 'csv.gz'"),
    ],
)
async def test_zip_or_unsupported_batch_admission_is_refused_without_durable_rows(
    api_case, filename, extension, reason
):
    """Unsupported batch input is refused by request validation, with no batch row.

    The refusal is FastAPI's body-model validation, not a service error: the
    problem is 422 ``application/problem+json`` with the stable validation code
    and an ``errors`` array naming the member. The member-limit ``detail`` string
    belongs to the other path and is not asserted here.
    """
    client, base, case = api_case
    maker, _, activated, _ = case

    refused = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": filename, "extension": extension}]},
    )

    assert refused.status_code == 422, refused.text
    assert refused.headers["content-type"] == "application/problem+json"
    problem = refused.json()
    assert problem["type"] == "https://api.mkobi.com/errors/validation_error"
    assert problem["status"] == 422
    assert problem["code"] == ErrorCode.VALIDATION_ERROR
    # The request-validation handler adds the structured error list; the
    # offending member carries the refusal reason.
    assert isinstance(problem["errors"], list) and problem["errors"]
    member_errors = [
        error
        for error in problem["errors"]
        if error["loc"][:3] == ["body", "members", 0]
    ]
    assert member_errors, problem["errors"]
    assert any(reason in error["msg"] for error in member_errors), member_errors

    # Nothing became durable: the refused declaration never reached admission.
    async with maker() as observer:
        assert (
            await observer.scalars(
                select(IngestionBatch.id).where(
                    IngestionBatch.dashboard_id == activated.dashboard_id
                )
            )
        ).all() == []
        assert (
            await observer.scalars(
                select(IngestionBatchMember.id)
                .join(IngestionBatch)
                .where(IngestionBatch.dashboard_id == activated.dashboard_id)
            )
        ).all() == []


async def test_foreign_batch_member_and_closed_request_contracts(api_case):
    client, base, _ = api_case
    assert (
        await client.post(
            base + "/ingestion-batches",
            json={
                "members": [
                    {"filename": "x.csv", "extension": "csv", "id": str(uuid4())}
                ]
            },
        )
    ).status_code == 422
    assert (
        await client.post(
            base + "/ingestion-batches",
            json={"members": [{"filename": "../x.csv", "extension": "csv"}]},
        )
    ).status_code == 422
    created = (
        await client.post(
            base + "/ingestion-batches",
            json={"members": [{"filename": "x.csv", "extension": "csv"}]},
        )
    ).json()
    batch = base + "/ingestion-batches/" + created["id"]
    foreign = await client.get(
        f"/dashboards/{uuid4()}/ingestion-batches/" + created["id"]
    )
    assert foreign.status_code == 404 and foreign.json()["code"] == ErrorCode.NOT_FOUND
    response = await client.put(
        batch + "/members/" + str(uuid4()), files={"file": ("x.csv", b"a,b\n1,2\n")}
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "restriction", ["view", "unrelated", "inactive", "forced", "actorless"]
)
async def test_service_authorization_is_fresh_for_every_operation(
    managed_case, restriction
):
    from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput

    maker, service, activated, config = managed_case
    request = BatchCreateRequest(
        members=(BatchInput(filename="x.csv", extension="csv"),)
    )
    async with maker() as db:
        batch = await service.create(activated.dashboard_id, request, db)
        actor = service.guard.actor_user_id
        if restriction == "actorless":
            restricted = IngestionBatchService(ManagedDashboardGuard(), config=config)
        else:
            restricted = service
            if restriction in ("view", "unrelated"):
                await db.execute(
                    update(User).where(User.id == actor).values(role=UserRole.VIEWER)
                )
                await db.execute(
                    update(DashboardAccess)
                    .where(DashboardAccess.user_id == actor)
                    .values(permission=DashboardPermission.VIEW)
                )
                if restriction == "unrelated":
                    from sqlalchemy import delete

                    await db.execute(
                        delete(DashboardAccess).where(DashboardAccess.user_id == actor)
                    )
            else:
                await db.execute(
                    update(User)
                    .where(User.id == actor)
                    .values(**{
                        "is_active"
                        if restriction == "inactive"
                        else "force_password_change": restriction == "forced"
                    })
                )
            await db.commit()
        if restriction == "view":
            assert (
                await restricted.status(activated.dashboard_id, batch.id, db)
            ).id == batch.id
        else:
            with pytest.raises(AppException):
                await restricted.status(activated.dashboard_id, batch.id, db)
            await db.rollback()
        for operation in (
            lambda: restricted.create(activated.dashboard_id, request, db),
            lambda: restricted.finalize(activated.dashboard_id, batch.id, db),
            lambda: restricted.cancel(activated.dashboard_id, batch.id, db),
            lambda: restricted.clear(activated.dashboard_id, db),
        ):
            with pytest.raises(AppException) as caught:
                await operation()
            assert caught.value.code == ErrorCode.PERMISSION_DENIED
            await db.rollback()


@pytest.mark.parametrize("kind", ["spoof", "mismatch", "overflow", "rate"])
async def test_actual_admission_limits_mime_and_rate_policy(
    api_case, monkeypatch, kind
):
    client, base, case = api_case
    if kind == "overflow":
        case[3].managed_batch.max_member_compressed_bytes = 5
    created = (
        await client.post(
            base + "/ingestion-batches",
            json={"members": [{"filename": "x.csv", "extension": "csv"}]},
        )
    ).json()
    if kind == "rate":

        async def limited(*args, **kwargs):
            return False, 12

        monkeypatch.setattr(
            "mkobi.services.ingestion_batch_service.AsyncRateLimiter.check_rate_limit",
            limited,
        )
    data = (
        b"\x89PNG\r\n\x1a\n"
        if kind == "spoof"
        else gzip.compress(input_bytes([source_row()]))
        if kind == "mismatch"
        else input_bytes([source_row()])
    )
    path = base + "/ingestion-batches/" + created["id"]
    response = await client.put(
        path + "/members/" + created["members"][0]["id"],
        files={"file": ("x.csv", data, "text/csv")},
    )
    assert (
        response.status_code
        == {"spoof": 415, "mismatch": 415, "overflow": 413, "rate": 429}[kind]
    ), response.text
    assert response.json()["code"] and response.json()["status"] == response.status_code
    assert (await client.get(path)).json()["uploaded_members"] == 0


async def test_empty_member_upload_keeps_the_managed_validation_refusal_class(api_case):
    """An empty member keeps the batch's deliberate admission refusal class.

    ``validate_file`` now raises typed ``AppException`` codes. The managed
    admission arm deliberately still reports the non-file-type validation faults
    (empty content here) as ``VALIDATION_ERROR`` with the fixed "Invalid batch
    input" detail, so the batch contract does not silently change class when the
    source became typed. The content-type verdict is covered separately by the
    spoof case above, which keeps ``INVALID_FILE_TYPE`` (415).
    """
    client, base, case = api_case
    created = await _create_one_member(client, base)
    path = base + "/ingestion-batches/" + created["id"]

    response = await client.put(
        path + "/members/" + created["members"][0]["id"],
        files={"file": ("empty.csv", b"", "text/csv")},
    )

    assert response.status_code == 422, response.text
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["code"] == ErrorCode.VALIDATION_ERROR
    assert body["detail"] == "Invalid batch input"
    assert (await client.get(path)).json()["uploaded_members"] == 0


def test_managed_upload_attempt_allowance_is_the_max_of_floor_inventory_and_cap():
    """The derivation is pure: no Redis, no settings object, no I/O."""
    from mkobi.models.ingestion_batch import (
        MANAGED_UPLOAD_ATTEMPT_FLOOR,
        managed_upload_attempt_allowance,
    )

    assert MANAGED_UPLOAD_ATTEMPT_FLOOR == 100
    assert (
        managed_upload_attempt_allowance(max_members=1, expected_members=1)
        == MANAGED_UPLOAD_ATTEMPT_FLOOR
    )
    assert managed_upload_attempt_allowance(max_members=500, expected_members=1) == 500
    assert managed_upload_attempt_allowance(max_members=1, expected_members=500) == 500
    assert (
        managed_upload_attempt_allowance(max_members=64, expected_members=35)
        == MANAGED_UPLOAD_ATTEMPT_FLOOR
    )
    assert (
        managed_upload_attempt_allowance(max_members=500, expected_members=137) == 500
    )


async def test_managed_upload_quota_covers_the_full_admitted_inventory(
    api_case, real_rate_limit_redis
):
    """One fresh actor transfers all 500 admitted members inside one hour.

    The batch is admitted with the operator-qualified 500-member policy and the
    transfer clears no Redis key and never changes actor, so the only reason
    member 101 can be accepted is a quota sized to the accepted inventory. The
    admission window is widened for this case: 500 sequential HTTP uploads in
    the test container exceed the 120-second default admission window, which is
    a pacing bound unrelated to the per-hour quota under test.
    """
    client, base, case = api_case
    _, _, _, config = case
    config.managed_batch.max_members = 500
    config.managed_batch.admission_timeout_seconds = 900
    created = await client.post(
        base + "/ingestion-batches", json={"members": _member_declarations(500)}
    )
    assert created.status_code == 201, created.text
    value = created.json()

    path = await _transfer_declared_members(client, base, value)

    status = (await client.get(path)).json()
    assert status["uploaded_members"] == 500
    assert status["prepared_members"] == 0


async def test_lowered_max_members_keeps_the_accepted_inventory_quota(
    api_case, real_rate_limit_redis
):
    """Narrowing the live admission bound never shrinks an accepted batch's quota.

    The batch accepted 120 members and the deployment then lowers
    ``MANAGED_BATCH__MAX_MEMBERS`` to 64: a live-only derivation would stop at
    attempt 100, so a complete transfer discriminates the persisted inventory
    term from the live one.
    """
    client, base, case = api_case
    _, _, _, config = case
    config.managed_batch.max_members = 120
    created = await client.post(
        base + "/ingestion-batches", json={"members": _member_declarations(120)}
    )
    assert created.status_code == 201, created.text
    value = created.json()
    config.managed_batch.max_members = 64

    path = await _transfer_declared_members(client, base, value)

    assert (await client.get(path)).json()["uploaded_members"] == 120


async def test_spent_managed_quota_refuses_across_batches_with_retry_after(
    api_case, real_rate_limit_redis
):
    """A spent per-actor quota refuses the next batch and another actor is free."""
    client, base, case = api_case
    maker, _, activated, config = case
    config.managed_batch.max_members = 100
    created = await client.post(
        base + "/ingestion-batches", json={"members": _member_declarations(100)}
    )
    assert created.status_code == 201, created.text
    spent = created.json()
    await _transfer_declared_members(client, base, spent)

    later = await _create_one_member(client, base)
    later_path = base + "/ingestion-batches/" + later["id"]
    refused = await client.put(
        later_path + "/members/" + later["members"][0]["id"],
        files={"file": ("later.csv", input_bytes([source_row()]), "text/csv")},
    )

    assert refused.status_code == 429, refused.text
    assert refused.json()["code"] == ErrorCode.RATE_LIMIT_EXCEEDED
    assert refused.json()["detail"] == "Rate limit exceeded for uploads"
    assert int(refused.headers["retry-after"]) > 0
    # The refusal precedes staging, so the second batch published no work.
    after = (await client.get(later_path)).json()
    assert after["uploaded_members"] == 0
    assert after["prepared_members"] == 0
    async with maker() as db:
        recorded = (
            await db.scalars(
                select(IngestionBatchMember.compressed_bytes).where(
                    IngestionBatchMember.batch_id == UUID(later["id"])
                )
            )
        ).all()
    assert recorded == [None]

    other = User(
        id=uuid4(),
        email=f"{uuid4()}@quota.example.com",
        password_hash="unused",
        role=UserRole.ADMIN,
    )
    async with maker() as db:
        db.add(other)
        await db.commit()
    try:
        other_service = IngestionBatchService(
            ManagedDashboardGuard(other.id), config=config
        )
        async with maker() as db:
            granted = await other_service.create(
                activated.dashboard_id,
                BatchCreateRequest(
                    members=(
                        BatchInput(
                            filename="other.csv",
                            extension=FileExtensionEnum.CSV,
                        ),
                    )
                ),
                db,
            )

        async def chunks():
            yield input_bytes([source_row()])

        async with maker() as db:
            uploaded = await other_service.upload_member(
                activated.dashboard_id,
                granted.id,
                granted.members[0].id,
                chunks(),
                "text/csv",
                db,
            )
        assert uploaded.uploaded_members == 1
    finally:
        async with maker() as db:
            await db.execute(delete(User).where(User.id == other.id))
            await db.commit()


async def test_managed_refusal_leaves_the_legacy_upload_quota_intact(
    api_case, legacy_upload_client, real_rate_limit_redis
):
    """A spent managed quota does not consume the legacy route's own hour."""
    client, base, case = api_case
    _, _, _, config = case
    config.managed_batch.max_members = 100
    created = await client.post(
        base + "/ingestion-batches", json={"members": _member_declarations(100)}
    )
    assert created.status_code == 201, created.text
    await _transfer_declared_members(client, base, created.json())

    later = await _create_one_member(client, base)
    managed = await client.put(
        base
        + "/ingestion-batches/"
        + later["id"]
        + "/members/"
        + later["members"][0]["id"],
        files={"file": ("later.csv", input_bytes([source_row()]), "text/csv")},
    )
    assert managed.status_code == 429, managed.text

    legacy, dashboard_id = legacy_upload_client
    request = {"file": ("legacy.csv", b"measure,value\nrevenue,1\n", "text/csv")}
    for attempt in range(100):
        accepted = await legacy.post(f"/upload/{dashboard_id}", files=request)
        assert accepted.status_code == 201, (attempt, accepted.text)
    exhausted = await legacy.post(f"/upload/{dashboard_id}", files=request)

    assert exhausted.status_code == 429, exhausted.text
    assert exhausted.json()["code"] == ErrorCode.RATE_LIMIT_EXCEEDED
    assert exhausted.json()["detail"] == "Rate limit exceeded for uploads"
    assert int(exhausted.headers["retry-after"]) > 0


async def test_http_load_serializes_current_warning_generation(api_case):
    client, base, case = api_case
    await publication.run(case, await publication.admit(case, [[source_row()]]))
    warning = await publication.run(
        case, await publication.admit(case, [[source_row(RtgPerSum="150")]])
    )
    path = base + "/ingestion-batches/" + str(warning.id)
    digest = warning.overlap.digest if warning.overlap else None
    refused = await client.post(
        path + "/load",
        json={
            "generation": warning.generation + 1,
            "warning_revision": warning.warning_revision,
            "report_digest": digest,
        },
    )
    assert (
        refused.status_code == 400
        and refused.json()["code"] == ErrorCode.INVALID_TRANSITION
    )
    accepted = await client.post(
        path + "/load",
        json={
            "generation": warning.generation,
            "warning_revision": warning.warning_revision,
            "report_digest": digest,
        },
    )
    assert accepted.status_code == 202, accepted.text
    assert accepted.json()["generation"] == warning.generation + 1
    assert (
        accepted.json()["status"] == "queued"
        and accepted.json()["prepared_members"] == 0
    )


async def test_http_load_stale_digest_returns_current_report(api_case):
    """A stale digest is a re-read, not a dead end: the current report is returned."""
    client, base, case = api_case
    await publication.run(case, await publication.admit(case, [[source_row()]]))
    warning = await publication.run(
        case, await publication.admit(case, [[source_row(RtgPerSum="150")]])
    )
    path = base + "/ingestion-batches/" + str(warning.id)
    stale = await client.post(
        path + "/load",
        json={
            "generation": warning.generation,
            "warning_revision": warning.warning_revision,
            "report_digest": "stale-digest",
        },
    )
    assert stale.status_code == 400, stale.text
    assert stale.headers["content-type"] == "application/problem+json"
    problem = stale.json()
    assert problem["code"] == ErrorCode.INVALID_TRANSITION
    current = problem["details"]["current_report"]
    assert current["level"] == "date_overlap"
    assert current["confirmation_required"] is True
    assert current["overlapping_dates"] == ["2024-01-03"]
    # The batch stayed loadable: re-confirming against the returned report works.
    accepted = await client.post(
        path + "/load",
        json={
            "generation": warning.generation,
            "warning_revision": warning.warning_revision,
            "report_digest": current["digest"],
        },
    )
    assert accepted.status_code == 202, accepted.text


async def test_cancelled_admission_rolls_back_owned_transaction_and_lock(
    managed_case, monkeypatch
):
    import asyncio

    from sqlalchemy import text

    from mkobi.db.advisory_lock import dashboard_rebuild_lock_key
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.models.ingestion_batch import BatchCreateRequest, BatchInput

    maker, service, activated, _ = managed_case
    identities = []
    original = service.repo.create_admission

    async def interrupted(admission, *args):
        await original(admission, *args)
        identities.append(admission.id)
        raise asyncio.CancelledError

    monkeypatch.setattr(service.repo, "create_admission", interrupted)
    async with maker() as db:
        with pytest.raises(asyncio.CancelledError):
            await service.create(
                activated.dashboard_id,
                BatchCreateRequest(
                    members=(BatchInput(filename="x.csv", extension="csv"),)
                ),
                db,
            )
        assert not db.in_transaction()
    async with maker() as observer:
        assert await observer.get(IngestionBatch, identities[0]) is None
        assert await observer.scalar(
            text("SELECT pg_try_advisory_xact_lock(:key)"),
            {"key": dashboard_rebuild_lock_key(activated.dashboard_id)},
        )


async def _admit_through_api(client, base, *, compressed=False):
    """Create and upload one member through the ASGI routes."""
    extension = "csv.gz" if compressed else "csv"
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small." + extension, "extension": extension}]},
    )
    assert created.status_code == 201, created.text
    value = created.json()
    batch = base + "/ingestion-batches/" + value["id"]
    member = batch + "/members/" + value["members"][0]["id"]
    payload = input_bytes([source_row()])
    uploaded = await client.put(
        member,
        files={
            "file": (
                "upload.csv",
                gzip.compress(payload) if compressed else payload,
                "text/csv",
            )
        },
    )
    assert uploaded.status_code == 200, uploaded.text
    return created.json(), batch, member, uploaded.json()


@pytest.mark.parametrize(
    ("timeout_seconds", "advertised"),
    [(2400, 2700), (1800, 2100), (900, 1200)],
)
async def test_status_advertises_the_observation_window(
    api_case, timeout_seconds, advertised
):
    """Every status response advertises the managed deadline plus the allowance.

    The value is deployment-derived, so one deployment reports one number on the
    create, upload, finalize, cancel and GET responses that share the status
    projection.
    """
    client, base, case = api_case
    config = case[3]
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": timeout_seconds}
    )
    created, batch, member, uploaded = await _admit_through_api(client, base)

    finalized = await client.post(batch + "/finalize")
    assert finalized.status_code == 202, finalized.text
    fetched = await client.get(batch)
    cancelled = await client.post(batch + "/cancel")

    for response in (
        created,
        uploaded,
        finalized.json(),
        fetched.json(),
        cancelled.json(),
    ):
        assert response["observation_window_seconds"] == advertised
    assert fetched.status_code == 200 and cancelled.status_code == 200


async def test_status_projects_the_persisted_deadline_and_database_server_time(
    api_case,
):
    """Status pairs the persisted deadline with the database instant that saw it.

    The admitted execution duration stays authoritative after a live setting
    change, and ``server_time`` is the PostgreSQL clock, not the process clock.
    """
    from mkobi.models.ingestion_batch import OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS

    client, base, case = api_case
    maker, _, _, config = case
    admitted_seconds = 2400
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": admitted_seconds}
    )
    created = await _create_one_member(client, base)
    batch_id = UUID(created["id"])

    # The live value changes after acceptance; the admitted advice and the
    # persisted deadline must not move with it.
    config.managed_batch = config.managed_batch.model_copy(
        update={"job_timeout_seconds": 5}
    )
    async with maker() as db:
        persisted = await db.get(IngestionBatch, batch_id)
        observed_at = await db.scalar(select(func.clock_timestamp()))
    assert persisted is not None

    response = await client.get(base + "/ingestion-batches/" + str(batch_id))
    assert response.status_code == 200, response.text
    value = response.json()
    deadline = datetime.fromisoformat(value["admission_deadline"])
    server_time = datetime.fromisoformat(value["server_time"])

    assert abs((deadline - persisted.admission_deadline).total_seconds()) < 0.001
    assert abs((server_time - observed_at).total_seconds()) < 5
    # One coherent pair: the client-derived remaining window matches the
    # persisted relation within this test's read latency, never a process clock.
    assert (
        abs(
            (
                (deadline - server_time) - (persisted.admission_deadline - observed_at)
            ).total_seconds()
        )
        < 5
    )
    assert value["observation_window_seconds"] == (
        admitted_seconds + OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS
    )


def test_observation_window_is_optional_and_positive():
    """The field is optional and rejects a non-positive window."""
    from pydantic import ValidationError

    from mkobi.models.ingestion_batch import (
        OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS,
        BatchStatus,
    )

    field = BatchStatus.model_fields["observation_window_seconds"]
    assert not field.is_required() and field.default is None
    assert OBSERVATION_SETTLEMENT_ALLOWANCE_SECONDS == 300

    base = {
        "id": uuid4(),
        "dashboard_id": uuid4(),
        "generation": 0,
        "status": "queued",
        "members": (),
        "uploaded_members": 0,
        "prepared_members": 0,
        "progress": 0,
        "cleanup_status": "pending",
        "server_time": datetime.now(UTC),
    }
    assert BatchStatus(**base).observation_window_seconds is None
    accepted = BatchStatus(**base, observation_window_seconds=2700)
    assert accepted.observation_window_seconds == 2700
    for rejected in (0, -1):
        with pytest.raises(ValidationError):
            BatchStatus(**base, observation_window_seconds=rejected)


def test_openapi_exposes_the_observation_window_on_batch_status():
    """The generated schema declares the optional field on BatchStatus."""
    from mkobi.main import app

    schema = app.openapi()
    status_schema = schema["components"]["schemas"]["BatchStatus"]
    assert "observation_window_seconds" in status_schema["properties"]
    assert "observation_window_seconds" not in status_schema.get("required", [])
    # The timing pair is part of the published contract too: the instant and the
    # database clock origin it was observed with.
    assert "admission_deadline" in status_schema["properties"]
    assert "admission_deadline" not in status_schema.get("required", [])
    assert "server_time" in status_schema["properties"]
    assert "server_time" in status_schema.get("required", [])
    # Plan 94 D1: the additive stage/timing contract is published but every new
    # member is optional, so a legacy payload (and an older client) stays valid.
    required = status_schema.get("required", [])
    for optional in (
        "created_at",
        "finished_at",
        "stage",
        "stage_started_at",
        "stages",
        "attempts",
    ):
        assert optional in status_schema["properties"]
        assert optional not in required
    member_schema = schema["components"]["schemas"]["BatchMemberStatus"]
    member_required = member_schema.get("required", [])
    for optional in ("preparing_started_at", "prepared_at", "compressed_bytes"):
        assert optional in member_schema["properties"]
        assert optional not in member_required
    compressed_bytes = member_schema["properties"]["compressed_bytes"]
    compressed_variants = compressed_bytes.get("anyOf", [])
    assert {"integer", "null"} <= {
        variant.get("type") for variant in compressed_variants
    }
    integer_variant = next(
        variant for variant in compressed_variants if variant.get("type") == "integer"
    )
    assert integer_variant.get("minimum") == 0
    stage_schema = schema["components"]["schemas"]["BatchStageSpan"]
    assert {"stage", "started_at", "ended_at"} <= set(stage_schema["properties"])


async def test_status_projects_the_observed_member_compressed_bytes(api_case):
    """Status yields each member's stored compressed bytes from the loaded row.

    The value is unobserved (``null`` or absent) before the upload, equals the
    received compressed bytes afterwards, and survives a status read.
    """
    client, base, case = api_case
    maker, _, _, _ = case
    created = await _create_one_member(client, base)
    assert created["members"][0].get("compressed_bytes") is None
    batch = base + "/ingestion-batches/" + created["id"]
    member = batch + "/members/" + created["members"][0]["id"]
    payload = input_bytes([source_row()])
    uploaded = await client.put(
        member,
        files={"file": ("observed.csv", payload, "text/csv")},
    )
    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["members"][0]["compressed_bytes"] == len(payload)

    fetched = await client.get(batch)
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["members"][0]["compressed_bytes"] == len(payload)
    async with maker() as db:
        recorded = await db.scalar(
            select(IngestionBatchMember.compressed_bytes).where(
                IngestionBatchMember.batch_id == UUID(created["id"])
            )
        )
    assert recorded == len(payload)


def test_member_status_compressed_bytes_is_optional_nullable_and_non_negative():
    """Legacy payloads stay valid; invalid negative observations are rejected."""
    from pydantic import ValidationError

    from mkobi.models.ingestion_batch import BatchMemberStatus

    field = BatchMemberStatus.model_fields["compressed_bytes"]
    assert not field.is_required() and field.default is None

    legacy = {
        "id": uuid4(),
        "ordinal": 0,
        "filename": "legacy.csv",
        "extension": "csv",
        "status": "declared",
    }
    assert BatchMemberStatus.model_validate(legacy).compressed_bytes is None
    observed = BatchMemberStatus.model_validate({**legacy, "compressed_bytes": 333})
    assert observed.compressed_bytes == 333
    zero = BatchMemberStatus.model_validate({**legacy, "compressed_bytes": 0})
    assert zero.compressed_bytes == 0
    for rejected in (-1, "not-an-integer"):
        with pytest.raises(ValidationError):
            BatchMemberStatus.model_validate({**legacy, "compressed_bytes": rejected})


async def _stored_policy(maker, batch_id):
    """The persisted ``accepted_execution_policy`` object of one batch."""
    async with maker() as db:
        batch = await db.get(IngestionBatch, batch_id)
        assert batch is not None
        return batch.accepted_execution_policy


async def _create_one_member(client, base):
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    return created.json()


async def test_accepted_execution_policy_round_trips_the_effective_bounds(api_case):
    """A new row freezes the effective member bound and re-reads it unchanged."""
    client, base, case = api_case
    maker, _, _, config = case
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 4_000_000,
            "max_total_compressed_bytes": 8_388_608,
            "max_member_expanded_bytes": 4_000_000,
            "max_total_expanded_bytes": 4_000_000,
            "max_intermediate_bytes": 4_000_000,
            "max_aggregate_rows": 5000,
            "job_timeout_seconds": 600,
        }
    )
    # The legacy cap is the smaller bound, so the frozen effective value is the
    # cap, not the managed 4 MB.
    config.upload.max_file_size_mb = 2

    value = await _create_one_member(client, base)

    from mkobi.models.ingestion_batch import AcceptedExecutionPolicy

    stored = await _stored_policy(maker, UUID(value["id"]))
    assert stored == {
        "version": 2,
        "max_member_compressed_bytes": 2 * 1024**2,
        "max_total_compressed_bytes": 8_388_608,
        "max_member_expanded_bytes": 4_000_000,
        "max_total_expanded_bytes": 4_000_000,
        "max_intermediate_bytes": 4_000_000,
        "max_aggregate_rows": 5000,
        "execution_duration_seconds": 600,
    }
    assert set(stored) == set(AcceptedExecutionPolicy.model_fields)

    # Simulated restart: a fresh read under different settings keeps the frozen
    # value, because a version 2 payload is already effective.
    from mkobi.models.ingestion_batch import execution_policy_of

    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 1,
            "max_total_compressed_bytes": 1,
        }
    )
    config.upload.max_file_size_mb = 100
    async with maker() as db:
        batch = await db.get(IngestionBatch, UUID(value["id"]))
        assert batch is not None
        replayed = execution_policy_of(
            batch.accepted_execution_policy,
            config.managed_batch,
            config.max_file_size,
        )
    assert replayed == AcceptedExecutionPolicy.model_validate(stored)


def test_accepted_execution_policy_is_a_closed_versioned_value():
    """The stored snapshot is version-first and refuses anything it cannot trust."""
    from pydantic import ValidationError

    from mkobi.models.ingestion_batch import (
        AcceptedExecutionPolicy,
        AcceptedExecutionPolicyError,
        accepted_execution_policy_of,
    )

    bounds = {
        "max_member_compressed_bytes": 1,
        "max_total_compressed_bytes": 2,
        "max_member_expanded_bytes": 3,
        "max_total_expanded_bytes": 4,
        "max_intermediate_bytes": 5,
        "max_aggregate_rows": 6,
        "execution_duration_seconds": 7,
    }
    version_one = AcceptedExecutionPolicy(version=1, **bounds)
    version_two = AcceptedExecutionPolicy(version=2, **bounds)
    assert list(AcceptedExecutionPolicy.model_fields) == ["version", *bounds]
    assert accepted_execution_policy_of(None) is None
    assert accepted_execution_policy_of(version_one.model_dump()) == version_one
    assert accepted_execution_policy_of(version_two.model_dump()) == version_two
    for corrupt in (
        {**version_two.model_dump(), "version": 3},
        {**version_two.model_dump(), "max_members": 64},
        {
            key: item
            for key, item in version_two.model_dump().items()
            if key != "version"
        },
        {**version_two.model_dump(), "max_aggregate_rows": 0},
    ):
        with pytest.raises(AcceptedExecutionPolicyError):
            accepted_execution_policy_of(corrupt)
    with pytest.raises(ValidationError):
        AcceptedExecutionPolicy(version=2, **{**bounds, "unexpected": 1})


@pytest.mark.parametrize("direction", ["managed-wider", "managed-narrower"])
async def test_upload_compressed_bound_is_the_effective_value_frozen_at_admission(
    api_case, direction
):
    """Moving the legacy cap after acceptance never changes the frozen bound."""
    client, base, case = api_case
    maker, _, _, config = case
    payload = _large_csv()
    config.managed_batch = config.managed_batch.model_copy(
        update={"max_total_compressed_bytes": 8 * 1024**2}
    )
    if direction == "managed-wider":
        # The legacy cap is the smaller bound at admission; the frozen value is
        # the cap. Raising it afterwards must not widen the accepted batch.
        config.managed_batch = config.managed_batch.model_copy(
            update={"max_member_compressed_bytes": 4 * 1024**2}
        )
        config.upload.max_file_size_mb = 1
        frozen_bytes = 1 * 1024**2
    else:
        # The managed bound is the smaller one; the frozen value is the managed
        # bound. Lowering the cap afterwards must not refuse an accepted member.
        config.managed_batch = config.managed_batch.model_copy(
            update={"max_member_compressed_bytes": 2 * 1024**2}
        )
        config.upload.max_file_size_mb = 100
        frozen_bytes = 2 * 1024**2
    declarations = [
        {"filename": f"large{index}.csv", "extension": "csv"} for index in range(2)
    ]
    created = await client.post(
        base + "/ingestion-batches", json={"members": declarations}
    )
    assert created.status_code == 201, created.text
    value = created.json()
    batch_path = base + "/ingestion-batches/" + value["id"]
    assert (await _stored_policy(maker, UUID(value["id"])))[
        "max_member_compressed_bytes"
    ] == frozen_bytes

    def member(index):
        return batch_path + "/members/" + value["members"][index]["id"]

    if direction == "managed-wider":
        config.upload.max_file_size_mb = 100
        refused = await client.put(
            member(0), files={"file": ("large.csv", payload, "text/csv")}
        )
        assert refused.status_code == 413, refused.text
        assert refused.json()["code"] == ErrorCode.FILE_TOO_LARGE
        assert refused.json()["detail"] == (
            "Managed batch compressed input limit exceeded"
        )
        # The frozen bound is still usable for a member that fits inside it.
        accepted = await client.put(
            member(1),
            files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["uploaded_members"] == 1
    else:
        config.upload.max_file_size_mb = 1
        accepted = await client.put(
            member(0), files={"file": ("large.csv", payload, "text/csv")}
        )
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["uploaded_members"] == 1
        # Raising the cap again changes nothing for the accepted batch.
        config.upload.max_file_size_mb = 100
        again = await client.put(
            member(1), files={"file": ("large.csv", payload, "text/csv")}
        )
        assert again.status_code == 200, again.text
        assert again.json()["uploaded_members"] == 2


async def test_stored_version_one_policy_keeps_the_live_legacy_minimum(api_case):
    """An explicit version 1 row still resolves ``min(live cap, stored managed)``."""
    client, base, case = api_case
    maker, _, _, config = case
    payload = _large_csv()
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 4 * 1024**2,
            "max_total_compressed_bytes": 8 * 1024**2,
        }
    )
    config.upload.max_file_size_mb = 100
    declarations = [
        {"filename": f"v1-{index}.csv", "extension": "csv"} for index in range(2)
    ]
    created = await client.post(
        base + "/ingestion-batches", json={"members": declarations}
    )
    assert created.status_code == 201, created.text
    value = created.json()
    # Rewrite the accepted payload to the version 1 shape, which predates the
    # effective snapshot and keeps the live legacy minimum.
    stored = dict(await _stored_policy(maker, UUID(value["id"])))
    stored["version"] = 1
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == UUID(value["id"]))
            .values(accepted_execution_policy=stored)
        )
        await db.commit()
    batch_path = base + "/ingestion-batches/" + value["id"]

    def member(index):
        return batch_path + "/members/" + value["members"][index]["id"]

    # The live cap now narrows below the stored managed bound.
    config.upload.max_file_size_mb = 1
    refused = await client.put(
        member(0), files={"file": ("large.csv", payload, "text/csv")}
    )
    assert refused.status_code == 413, refused.text
    assert refused.json()["detail"] == "Managed batch compressed input limit exceeded"

    # A wider live cap admits the member because the stored managed bound allows it.
    config.upload.max_file_size_mb = 100
    accepted = await client.put(
        member(1), files={"file": ("large.csv", payload, "text/csv")}
    )
    assert accepted.status_code == 200, accepted.text


async def test_legacy_null_policy_follows_the_live_resolution(api_case):
    """A row without a snapshot resolves through the live managed and legacy caps."""
    client, base, case = api_case
    maker, _, _, config = case
    payload = _large_csv()
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 4 * 1024**2,
            "max_total_compressed_bytes": 8 * 1024**2,
        }
    )
    config.upload.max_file_size_mb = 100
    declarations = [
        {"filename": f"null-{index}.csv", "extension": "csv"} for index in range(3)
    ]
    created = await client.post(
        base + "/ingestion-batches", json={"members": declarations}
    )
    assert created.status_code == 201, created.text
    value = created.json()
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == UUID(value["id"]))
            .values(accepted_execution_policy=None)
        )
        await db.commit()
    assert await _stored_policy(maker, UUID(value["id"])) is None
    batch_path = base + "/ingestion-batches/" + value["id"]

    def member(index):
        return batch_path + "/members/" + value["members"][index]["id"]

    # A live managed narrowing is followed.
    config.managed_batch = config.managed_batch.model_copy(
        update={"max_member_compressed_bytes": 1 * 1024**2}
    )
    narrowed_managed = await client.put(
        member(0), files={"file": ("large.csv", payload, "text/csv")}
    )
    assert narrowed_managed.status_code == 413, narrowed_managed.text
    assert narrowed_managed.json()["code"] == ErrorCode.FILE_TOO_LARGE

    # A live legacy narrowing is followed even with a wide live managed bound.
    config.managed_batch = config.managed_batch.model_copy(
        update={"max_member_compressed_bytes": 100 * 1024**2}
    )
    config.upload.max_file_size_mb = 1
    narrowed_legacy = await client.put(
        member(1), files={"file": ("large.csv", payload, "text/csv")}
    )
    assert narrowed_legacy.status_code == 413, narrowed_legacy.text
    assert narrowed_legacy.json()["code"] == ErrorCode.FILE_TOO_LARGE

    # Both live bounds wide: the legacy row admits the accepted member.
    config.upload.max_file_size_mb = 100
    accepted = await client.put(
        member(2), files={"file": ("large.csv", payload, "text/csv")}
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["uploaded_members"] == 1


@pytest.mark.parametrize(
    "stored",
    [
        {
            "version": 3,
            "max_member_compressed_bytes": 424242,
            "max_total_compressed_bytes": 424242,
            "max_member_expanded_bytes": 424242,
            "max_total_expanded_bytes": 424242,
            "max_intermediate_bytes": 424242,
            "max_aggregate_rows": 424242,
            "execution_duration_seconds": 424242,
        },
        {"version": 2, "max_member_compressed_bytes": 424242},
    ],
    ids=["unknown-version", "truncated-shape"],
)
async def test_unreadable_stored_policy_is_refused_without_coercion(api_case, stored):
    """An unknown stored version is corrupt inventory, never silently upgraded."""
    client, base, case = api_case
    maker, _, _, _ = case
    value = await _create_one_member(client, base)
    async with maker() as db:
        await db.execute(
            update(IngestionBatch)
            .where(IngestionBatch.id == UUID(value["id"]))
            .values(accepted_execution_policy=stored)
        )
        await db.commit()

    member = (
        base
        + "/ingestion-batches/"
        + value["id"]
        + "/members/"
        + value["members"][0]["id"]
    )
    refused = await client.put(
        member, files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")}
    )

    assert refused.status_code == 500, refused.text
    assert refused.headers["content-type"] == "application/problem+json"
    assert refused.json()["code"] == ErrorCode.PROCESSING_FAILED
    assert refused.json()["detail"] == (
        "Stored managed batch workload policy is corrupt"
    )
    # Nothing of the refused payload or its values is echoed, and nothing landed.
    assert "424242" not in refused.text
    assert "max_member_compressed_bytes" not in refused.text
    async with maker() as db:
        recorded = (
            await db.scalars(
                select(IngestionBatchMember.compressed_bytes).where(
                    IngestionBatchMember.batch_id == UUID(value["id"])
                )
            )
        ).all()
    assert recorded == [None]


async def test_worker_preparation_uses_the_frozen_effective_bound_after_the_cap_moves(
    api_case,
):
    """The worker prepares at the accepted effective bound, not a newly read cap."""
    _, _, case = api_case
    maker, service, activated, config = case
    raw = input_bytes(_large_rows())
    assert len(raw) > 1024**2
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 2 * 1024**2,
            "max_total_compressed_bytes": 8 * 1024**2,
        }
    )
    config.upload.max_file_size_mb = 100
    async with maker() as db:
        created = await service.create(
            activated.dashboard_id,
            BatchCreateRequest(
                members=(
                    BatchInput(filename="large.csv", extension=FileExtensionEnum.CSV),
                )
            ),
            db,
        )

        async def chunks():
            for offset in range(0, len(raw), 8192):
                yield raw[offset : offset + 8192]

        await service.upload_member(
            activated.dashboard_id,
            created.id,
            created.members[0].id,
            chunks(),
            "text/csv",
            db,
        )
        admitted = await service.finalize(activated.dashboard_id, created.id, db)
    assert admitted.status == State.QUEUED

    # Both the managed bound and the legacy cap drop below the prepared input.
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 1,
            "max_total_compressed_bytes": 1,
            "max_member_expanded_bytes": 1,
            "max_total_expanded_bytes": 1,
            "max_intermediate_bytes": 1,
            "max_aggregate_rows": 1,
        }
    )
    config.upload.max_file_size_mb = 1
    result = await publication.run(case, admitted)

    assert result.status == State.COMPLETED, result.error
    assert result.result is not None
    assert result.result.counts.source_rows == 5_000


async def test_worker_pass_under_a_changed_deployment_uses_the_admitted_budget(
    api_case,
):
    """An accepted batch prepares after budgets change and the worker restarts."""
    client, base, case = api_case
    _, _, _, config = case
    admitted = await publication.admit(case, [[source_row()]])
    assert admitted.status == State.QUEUED

    # Every admitted workload budget is lowered far below the prepared input.
    # A preparation that still read live settings would refuse this batch.
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 1,
            "max_total_compressed_bytes": 1,
            "max_member_expanded_bytes": 1,
            "max_total_expanded_bytes": 1,
            "max_intermediate_bytes": 1,
            "max_aggregate_rows": 1,
        }
    )
    result = await publication.run(case, admitted)

    assert result.status == State.COMPLETED, result.error
    assert result.result is not None and result.result.counts.source_rows == 1


async def test_capabilities_route_resolves_and_publishes_the_allow_listed_fields(
    api_case,
):
    """``/capabilities`` resolves before ``/{batch_id}`` and exposes only the policy.

    A ``200`` proves the literal segment was not captured as a batch identifier
    (that path would fail UUID validation with ``422``). The payload is the exact
    allow-list: no settings dump, topology or unrelated policy.
    """
    client, base, case = api_case
    config = case[3]
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_members": 500,
            "max_member_compressed_bytes": 200 * 1024**2,
            "max_total_compressed_bytes": 512 * 1024**2,
            "admission_timeout_seconds": 90,
        }
    )

    response = await client.get(base + "/ingestion-batches/capabilities")

    assert response.status_code == 200, response.text
    value = response.json()
    assert set(value) == {
        "max_members",
        "max_member_compressed_bytes",
        "max_total_compressed_bytes",
        "accepted_extensions",
        "admission_timeout_seconds",
    }
    assert value["max_members"] == 500
    assert value["max_total_compressed_bytes"] == 512 * 1024**2
    assert value["accepted_extensions"] == ["csv", "csv.gz"]
    assert value["admission_timeout_seconds"] == 90
    assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("direction", ["legacy-smaller", "managed-smaller"])
async def test_capabilities_publish_the_value_a_new_admission_freezes(
    api_case, direction
):
    """The advertised member bound is exactly what the next admission stores."""
    client, base, case = api_case
    maker, _, _, config = case
    if direction == "legacy-smaller":
        managed = 200 * 1024**2
        cap_mb = 10
    else:
        managed = 10 * 1024**2
        cap_mb = 100
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": managed,
            "max_total_compressed_bytes": 512 * 1024**2,
        }
    )
    config.upload.max_file_size_mb = cap_mb

    response = await client.get(base + "/ingestion-batches/capabilities")

    assert response.status_code == 200, response.text
    value = response.json()
    advertised = value["max_member_compressed_bytes"]
    assert advertised == min(cap_mb * 1024**2, managed)
    accepted = await _create_one_member(client, base)
    assert (await _stored_policy(maker, UUID(accepted["id"])))[
        "max_member_compressed_bytes"
    ] == advertised


async def test_new_admissions_see_changed_settings_while_accepted_batches_keep_theirs(
    api_case,
):
    """A settings change applies to the next admission only."""
    client, base, case = api_case
    maker, _, _, config = case
    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 2 * 1024**2,
            "max_total_compressed_bytes": 8 * 1024**2,
        }
    )
    config.upload.max_file_size_mb = 100
    first = await _create_one_member(client, base)
    assert (await _stored_policy(maker, UUID(first["id"])))[
        "max_member_compressed_bytes"
    ] == 2 * 1024**2

    config.managed_batch = config.managed_batch.model_copy(
        update={
            "max_member_compressed_bytes": 3 * 1024**2,
            "max_total_compressed_bytes": 8 * 1024**2,
        }
    )
    config.upload.max_file_size_mb = 1
    second = await _create_one_member(client, base)

    assert (await _stored_policy(maker, UUID(second["id"])))[
        "max_member_compressed_bytes"
    ] == 1 * 1024**2
    assert (await _stored_policy(maker, UUID(first["id"])))[
        "max_member_compressed_bytes"
    ] == 2 * 1024**2


async def test_capabilities_authorization_for_editor_and_viewer(api_case):
    """An editor reads the policy; a viewer is refused by the shared write gate."""
    client, base, case = api_case
    maker, service, activated, _ = case
    actor = service.guard.actor_user_id

    async def grant(role, permission):
        async with maker() as db:
            await db.execute(update(User).where(User.id == actor).values(role=role))
            await db.execute(
                update(DashboardAccess)
                .where(DashboardAccess.user_id == actor)
                .where(DashboardAccess.dashboard_id == activated.dashboard_id)
                .values(permission=permission)
            )
            await db.commit()

    await grant(UserRole.EDITOR, DashboardPermission.EDIT)
    editor = await client.get(base + "/ingestion-batches/capabilities")
    assert editor.status_code == 200, editor.text

    await grant(UserRole.VIEWER, DashboardPermission.VIEW)
    viewer = await client.get(base + "/ingestion-batches/capabilities")
    assert viewer.status_code == 403, viewer.text
    assert viewer.json()["code"] == ErrorCode.PERMISSION_DENIED


async def test_capabilities_refuses_a_non_managed_dashboard(api_case):
    """A dashboard without a package binding has no managed upload policy."""
    client, _, case = api_case
    maker, service, _, _ = case
    actor = service.guard.actor_user_id
    dashboard_id = uuid4()
    async with maker() as db:
        db.add(
            Dashboard(
                id=dashboard_id,
                name=f"plain-{dashboard_id}",
                config={},
                created_by=actor,
                template_release_id=THEISS_RELEASE_ID,
            )
        )
        await db.commit()

    response = await client.get(
        f"/dashboards/{dashboard_id}/ingestion-batches/capabilities"
    )

    assert response.status_code == 422, response.text
    assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
    assert response.json()["detail"] == "A managed dashboard is required"


async def test_capabilities_takes_no_write_lock_and_writes_nothing(api_case):
    """The capability read revalidates without locking or persisting anything."""
    client, base, case = api_case
    maker, _, activated, _ = case
    lock_calls = []

    async def forbidden_lock(*args, **kwargs):
        lock_calls.append(1)
        raise AssertionError("capabilities must not take the dashboard write lock")

    async def forbidden_write(*args, **kwargs):
        raise AssertionError("capabilities must not write or commit")

    # Scope the patches to the request so fixture teardown can still commit.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(
            "mkobi.services.managed_dashboard_guard.acquire_dashboard_rebuild_lock",
            forbidden_lock,
        )
        patch.setattr(AsyncSession, "add", forbidden_write)
        patch.setattr(AsyncSession, "commit", forbidden_write)

        before = await _persisted_counts(maker, activated.dashboard_id)
        response = await client.get(base + "/ingestion-batches/capabilities")
        after = await _persisted_counts(maker, activated.dashboard_id)

    assert response.status_code == 200, response.text
    assert lock_calls == []
    assert before == after == (0, 0)


def _fake_disk_usage(free_bytes: int):
    """A ``shutil.disk_usage`` double with a fixed free-space result."""
    total = 100 * 1024**3
    return lambda _path: types.SimpleNamespace(
        total=total, used=total - free_bytes, free=free_bytes
    )


async def test_managed_upload_refuses_below_the_disk_reserve(api_case, monkeypatch):
    """Managed admission answers the retryable RFC 9457 503 when free space is short."""
    client, base, case = api_case
    config = case[3]
    config.upload.data_volume_reserve_bytes = 4 * 1024**3
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    value = created.json()
    member = (
        base
        + "/ingestion-batches/"
        + value["id"]
        + "/members/"
        + value["members"][0]["id"]
    )
    monkeypatch.setattr("shutil.disk_usage", _fake_disk_usage(1024))

    refused = await client.put(
        member,
        files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
    )

    assert refused.status_code == 503, refused.text
    assert refused.headers["content-type"] == "application/problem+json"
    assert refused.headers["retry-after"].isdigit()
    problem = refused.json()
    assert problem["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
    assert problem["status"] == 503
    assert problem["type"] == "https://api.mkobi.com/errors/upload_storage_unavailable"
    assert "Retry after" in problem["detail"]


async def test_managed_upload_succeeds_with_room_above_the_reserve(
    api_case, monkeypatch
):
    """The same admission proceeds when the volume holds the reserve."""
    client, base, case = api_case
    config = case[3]
    config.upload.data_volume_reserve_bytes = 4 * 1024**3
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    value = created.json()
    member = (
        base
        + "/ingestion-batches/"
        + value["id"]
        + "/members/"
        + value["members"][0]["id"]
    )
    monkeypatch.setattr("shutil.disk_usage", _fake_disk_usage(10 * 1024**3))

    uploaded = await client.put(
        member,
        files={"file": ("small.csv", input_bytes([source_row()]), "text/csv")},
    )

    assert uploaded.status_code == 200, uploaded.text
    assert uploaded.json()["uploaded_members"] == 1


async def test_legacy_upload_refuses_below_the_disk_reserve(
    legacy_upload_client, legacy_upload_settings, monkeypatch
):
    """The legacy single-file route answers the same retryable 503 before writing."""
    client, dashboard_id = legacy_upload_client
    monkeypatch.setattr(
        legacy_upload_settings.upload, "data_volume_reserve_bytes", 4 * 1024**3
    )
    monkeypatch.setattr("shutil.disk_usage", _fake_disk_usage(1024))

    refused = await client.post(
        f"/upload/{dashboard_id}",
        files={"file": ("data.csv", b"measure,value\nrevenue,1\n", "text/csv")},
    )

    assert refused.status_code == 503, refused.text
    assert refused.headers["content-type"] == "application/problem+json"
    assert refused.headers["retry-after"].isdigit()
    problem = refused.json()
    assert problem["code"] == ErrorCode.UPLOAD_STORAGE_UNAVAILABLE.value
    assert problem["status"] == 503
    assert problem["type"] == "https://api.mkobi.com/errors/upload_storage_unavailable"


async def test_legacy_upload_succeeds_with_room_above_the_reserve(
    legacy_upload_client, legacy_upload_settings, monkeypatch
):
    """The legacy admission proceeds when the volume holds the reserve."""
    client, dashboard_id = legacy_upload_client
    monkeypatch.setattr(
        legacy_upload_settings.upload, "data_volume_reserve_bytes", 4 * 1024**3
    )
    monkeypatch.setattr("shutil.disk_usage", _fake_disk_usage(10 * 1024**3))

    accepted = await client.post(
        f"/upload/{dashboard_id}",
        files={"file": ("data.csv", b"measure,value\nrevenue,1\n", "text/csv")},
    )

    assert accepted.status_code == 201, accepted.text


# ---------------------------------------------------------------------------
# Admission queue pressure (PERF-204)
# ---------------------------------------------------------------------------


@pytest.fixture
def admission_queue(monkeypatch):
    """A dedicated real-Redis queue the admission gate reads."""
    name = f"mkobi_test_batch_admit_{uuid4().hex[:8]}"
    queue = legacy_queue._test_redis_connection(name)
    monkeypatch.setattr(task_queue, "get_rq_queue", lambda: queue)
    # The shipped waiting budget, so the derived depth is the real four; the
    # suite's global budget is deliberately huge to tolerate the shared queue's
    # ambient residue.
    monkeypatch.setenv("QUEUE__WAITING_BUDGET_SECONDS", "3600")
    clear_config_cache()
    permit_key = task_queue.admission_permit_key(name)
    refusal_key = task_queue.admission_refusal_key(name)

    def _clear() -> None:
        queue.connection.delete(queue.key, permit_key, refusal_key)

    _clear()
    try:
        yield queue
    finally:
        _clear()
        queue.connection.close()


def _depth() -> int:
    config = get_config()
    return task_queue.admission_depth(
        config.managed_batch.job_timeout_seconds,
        config.queue.waiting_budget_seconds,
    )


def _fill(queue, count: int) -> None:
    if count > 0:
        queue.connection.rpush(
            queue.key, *[f"admission-filler-{uuid4().hex}" for _ in range(count)]
        )


async def _upload_single_member(client, base):
    created = await client.post(
        base + "/ingestion-batches",
        json={"members": [{"filename": "small.csv", "extension": "csv"}]},
    )
    assert created.status_code == 201, created.text
    value = created.json()
    batch = base + "/ingestion-batches/" + value["id"]
    member = batch + "/members/" + value["members"][0]["id"]
    uploaded = await client.put(
        member,
        files={"file": ("member.csv", input_bytes([source_row()]), "text/csv")},
    )
    assert uploaded.status_code == 200, uploaded.text
    return batch, value["id"]


async def test_refused_finalize_leaves_batch_admitting_and_staged_bytes_intact(
    api_case, admission_queue
):
    """A full queue refuses finalize before the durable acceptance transition."""
    client, base, case = api_case
    maker, _, _, _ = case
    batch, batch_id = await _upload_single_member(client, base)

    _fill(admission_queue, _depth())
    refused = await client.post(batch + "/finalize")

    assert refused.status_code == 503, refused.text
    assert int(refused.headers["Retry-After"]) >= 1
    assert refused.json()["code"] == "UPLOAD_QUEUE_UNAVAILABLE"

    status = (await client.get(batch)).json()
    assert status["status"] == "admitting"
    assert status["generation"] == 1
    assert all(member["status"] == "uploaded" for member in status["members"])

    # The staged bytes are still present, so a retry needs no re-upload.
    async with maker() as db:
        references = (
            await db.scalars(
                select(IngestionBatchMember.original_reference).where(
                    IngestionBatchMember.batch_id == UUID(batch_id)
                )
            )
        ).all()
    assert references
    for reference in references:
        assert (
            Path(case[3].upload.temp_dir) / "batches" / batch_id / reference
        ).exists()

    # Retry after drain succeeds exactly once against the same identity.
    admission_queue.connection.delete(admission_queue.key)
    retried = await client.post(batch + "/finalize")
    assert retried.status_code == 202, retried.text
    assert retried.json()["status"] == "queued"
    assert retried.json()["generation"] == 1


async def test_refused_load_keeps_generation_warning_and_prepared_references(
    api_case, admission_queue
):
    """A full queue refuses load before confirm_load, preserving the retry tuple."""
    client, base, case = api_case
    maker, _, _, _ = case
    await publication.run(case, await publication.admit(case, [[source_row()]]))
    warning = await publication.run(
        case,
        await publication.admit(case, [[source_row(RtgPerSum="150")]]),
    )
    assert warning.status == State.AWAITING_CONFIRMATION

    _fill(admission_queue, _depth())
    tuple_body = {
        "generation": warning.generation,
        "warning_revision": warning.warning_revision,
        "report_digest": warning.overlap.digest if warning.overlap else None,
    }
    refused = await client.post(
        base + f"/ingestion-batches/{warning.id}/load", json=tuple_body
    )

    assert refused.status_code == 503, refused.text
    assert refused.json()["code"] == "UPLOAD_QUEUE_UNAVAILABLE"

    after = (await client.get(base + f"/ingestion-batches/{warning.id}")).json()
    assert after["status"] == "awaiting_confirmation"
    # D4 projection: the pause is published as its own measured stage.
    assert after["stage"] == "awaiting_confirmation"
    assert after["generation"] == warning.generation
    assert after["warning_revision"] == warning.warning_revision

    async with maker() as db:
        batch_row = await db.get(IngestionBatch, warning.id)
    assert batch_row is not None
    assert batch_row.status == State.AWAITING_CONFIRMATION
    # Preparation is intact: a refused load destroyed neither the prepared
    # references nor the worker's prepared member count.
    assert after["prepared_members"] >= 1

    # Retry after drain: the exact tuple is accepted and bumps the generation.
    admission_queue.connection.delete(admission_queue.key)
    loaded = await client.post(
        base + f"/ingestion-batches/{warning.id}/load", json=tuple_body
    )
    assert loaded.status_code == 202, loaded.text
    assert loaded.json()["generation"] == warning.generation + 1
