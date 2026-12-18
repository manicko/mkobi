"""Request boundaries preserve atomicity and service authorization."""

from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from mkobi.api import deps
from mkobi.api.routes.dashboard_packages import apply_dashboard_package_endpoint
from mkobi.api.routes.dashboards import router as dashboard_router
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.models.user import User
from mkobi.models.dashboard_package import (
    DashboardPackageApplyRequest,
    DashboardPackagePreviewRequest,
    definition_fingerprints,
)
from mkobi.models.enums import (
    DashboardPermission,
    EnvironmentEnum,
    ErrorCode,
    UserRole,
)
from mkobi.models.user import UserRead
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException, add_exception_handlers
from tests.dashboard_packages import test_package_lifecycle as lifecycle
from tests.dashboard_packages.test_resource_contracts import (
    V1_THEISS_FINGERPRINTS,
    load_theiss_design_v2,
)
from tests.template_release_support import THEISS_RELEASE_ID

activate = lifecycle.activate
package_env = lifecycle.package_env


async def _owned_table_counts(maker) -> dict[str, int]:
    tables = (Dashboard, Layout, Graph, Filter, DashboardAccess, ProcessingConfig)
    async with maker() as observer:
        return {
            table.__name__: int(
                await observer.scalar(select(func.count()).select_from(table)) or 0
            )
            for table in tables
        }


async def test_apply_inserts_release_and_complete_config_on_first_write(
    package_env,
):
    """One INSERT carries the trusted release and final binding from the start."""
    maker, actor, service = package_env
    created_kwargs: list[dict] = []
    updates: list[dict] = []
    real_create = service.dashboard_repo.create
    real_update = service.dashboard_repo.update

    async def spy_create(db, **kwargs):
        created_kwargs.append(dict(kwargs))
        return await real_create(db, **kwargs)

    async def spy_update(id, db, **kwargs):
        updates.append(dict(kwargs))
        return await real_update(id, db, **kwargs)

    service.dashboard_repo.create = spy_create  # type: ignore[method-assign]
    service.dashboard_repo.update = spy_update  # type: ignore[method-assign]
    async with maker() as db:
        result = await service.apply(
            "theiss",
            DashboardPackageApplyRequest(name="First write release"),
            db,
        )
        await db.commit()
    assert len(created_kwargs) == 1
    insert = created_kwargs[0]
    assert insert["template_release_id"] == THEISS_RELEASE_ID
    config = insert["config"]
    assert config["package_binding"]["package_key"] == "theiss"
    assert config["package_binding"]["fingerprint"] == result.binding.fingerprint
    assert config["package_data_state"]["status"] == "empty"
    assert set(config["graph_types"]) == {"bar", "scatter"}
    assert config["title"] == "Theiss"
    # The new-instance path writes no second binding/config through generic update.
    assert all("config" not in call for call in updates)
    assert [set(call) for call in updates] == [{"layout_id"}]
    async with maker() as observer:
        row = await observer.get(Dashboard, result.dashboard_id)
        assert row is not None
        assert row.template_release_id == THEISS_RELEASE_ID
        assert row.layout_id == result.binding.runtime_ids.layouts["layout"]
        assert row.config["package_binding"] == result.binding.model_dump(mode="json")
        assert (
            len(
                list(
                    await observer.scalars(
                        select(Graph).where(Graph.dashboard_id == row.id)
                    )
                )
            )
            == 8
        )
        assert len(
            list(
                await observer.scalars(
                    select(Filter).where(Filter.name.startswith(f"pkg.{row.id}."))
                )
            )
        ) == len(result.binding.runtime_ids.filters)
        assert (
            await observer.scalar(
                select(func.count())
                .select_from(DashboardAccess)
                .where(
                    DashboardAccess.dashboard_id == row.id,
                    DashboardAccess.user_id == actor,
                )
            )
            == 1
        )
        assert (
            await observer.scalar(
                select(func.count())
                .select_from(ProcessingConfig)
                .where(ProcessingConfig.dashboard_id == row.id)
            )
            == 1
        )


async def test_apply_and_preview_refuse_missing_installed_release_without_writes(
    package_env, monkeypatch
):
    maker, actor, service = package_env
    before = await _owned_table_counts(maker)

    async def missing(*args, **kwargs):
        return None

    monkeypatch.setattr(service.release_repo, "get", missing)
    async with maker() as db:
        for call in (
            lambda: service.preview("theiss", DashboardPackagePreviewRequest(), db),
            lambda: service.apply("theiss", DashboardPackageApplyRequest(), db),
        ):
            with pytest.raises(AppException) as refusal:
                await call()
            assert refusal.value.code == ErrorCode.VALIDATION_ERROR
            assert "not installed" in refusal.value.detail
            await db.rollback()
    assert await _owned_table_counts(maker) == before


async def test_generic_create_route_and_service_are_retired_without_mutation(
    package_env,
):
    """The Generic blank-create route and service callable are gone."""
    maker, actor, service = package_env
    before = await _owned_table_counts(maker)
    from mkobi.db.repositories.access_repo import AccessRepository
    from mkobi.db.repositories.dashboard_repo import DashboardRepository
    from mkobi.services.dashboard_service import DashboardService

    assert not hasattr(DashboardService, "create_dashboard")
    assert not hasattr(
        DashboardService(DashboardRepository(), AccessRepository()), "create_dashboard"
    )
    async with maker() as db:
        current_user = UserRead.model_validate(await db.get(User, actor))
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/dashboards/", json={"name": "Blank refused over HTTP"}
        )
        assert response.status_code == 405, response.text
        # Shared authorized operations remain callable on the same router.
        assert (await client.get("/dashboards/my")).status_code == 200
        preview = await client.post("/dashboards/packages/theiss/preview", json={})
        assert preview.status_code == 200, preview.text
    assert await _owned_table_counts(maker) == before


async def test_autobegun_route_owns_commit_and_rollback(package_env, monkeypatch):
    maker, actor, service = package_env
    async with maker() as db:
        await db.get(User, actor)
        result = await apply_dashboard_package_endpoint(
            "theiss", DashboardPackageApplyRequest(), db, service
        )
    async with maker() as observer:
        assert await observer.get(Dashboard, result.dashboard_id)
    original = service._reconcile

    async def fail_late(*args, **kwargs):
        await original(*args, **kwargs)
        raise RuntimeError("late route failure")

    monkeypatch.setattr(service, "_reconcile", fail_late)
    async with maker() as db:
        await db.get(User, actor)
        with pytest.raises(RuntimeError):
            await apply_dashboard_package_endpoint(
                "theiss", DashboardPackageApplyRequest(name="Late failure"), db, service
            )
    async with maker() as observer:
        assert (
            len(
                list(
                    await observer.scalars(
                        select(Dashboard).where(Dashboard.created_by == actor)
                    )
                )
            )
            == 1
        )


@pytest.mark.parametrize("role", [UserRole.EDITOR, UserRole.VIEWER])
async def test_direct_service_authorization_and_admin_target_grant(package_env, role):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        user = await db.get(User, actor)
        user.role = role
        await db.commit()
        for request in (
            DashboardPackagePreviewRequest(),
            DashboardPackageApplyRequest(),
        ):
            method = (
                service.apply
                if isinstance(request, DashboardPackageApplyRequest)
                else service.preview
            )
            with pytest.raises(AppException):
                await method("theiss", request, db)
            await db.rollback()
        preview = await service.preview(
            "theiss",
            DashboardPackagePreviewRequest(dashboard_id=result.dashboard_id),
            db,
        )
        assert not preview.changes
        await service.access_repo.grant_access(
            db, actor, result.dashboard_id, DashboardPermission.VIEW
        )
        await db.commit()
        with pytest.raises(AppException):
            await service.apply(
                "theiss",
                DashboardPackageApplyRequest(dashboard_id=result.dashboard_id),
                db,
            )
        await db.rollback()
        anonymous = DashboardPackageService(ManagedDashboardGuard())
        with pytest.raises(AppException):
            await anonymous.apply("theiss", DashboardPackageApplyRequest(), db)


async def test_unmanaged_adoption_and_cross_package_rejected(package_env):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        ordinary = Dashboard(
            name="Ordinary",
            created_by=actor,
            config={"graph_types": ["bar"]},
            template_release_id=THEISS_RELEASE_ID,
        )
        db.add(ordinary)
        await db.commit()
        with pytest.raises(AppException):
            await service.preview(
                "theiss", DashboardPackagePreviewRequest(dashboard_id=ordinary.id), db
            )
        await db.rollback()
        with pytest.raises(AppException):
            await service._target("another_package", result.dashboard_id, db)


@pytest.mark.parametrize(
    "operation",
    [
        "bind",
        "unbind",
        "nested_graph",
        "graph_create",
        "graph_update",
        "graph_delete",
        "config_replace",
        "layout_bind",
        "template_release_swap",
    ],
)
async def test_http_retired_mutation_paths_and_structure_update_refuse_without_mutation(
    package_env, operation
):
    """Removed Generic mutation routes answer 404/405/422 and change no rows.

    The shared dashboard router still mounts the metadata update; ``config``,
    ``layout_id`` and ``template_release_id`` are undeclared fields there and
    are refused at the request boundary before any read or write.
    """
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        current_user = UserRead.model_validate(await db.get(User, actor))
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    dashboard_id = str(result.dashboard_id)
    graph_id = str(next(iter(result.binding.runtime_ids.graphs.values())))
    filter_id = str(next(iter(result.binding.runtime_ids.filters.values())))
    layout_id = str(result.binding.runtime_ids.layouts["layout"])
    graph = {
        "name": "Forbidden",
        "type": "bar",
        "dashboard_id": dashboard_id,
        "dimensions": [],
        "metrics": [],
        "config": {},
    }
    async with maker() as observer:
        before = {
            table.__name__: await observer.scalar(
                select(func.count()).select_from(table)
            )
            for table in (
                Dashboard,
                Layout,
                Graph,
                Filter,
                DashboardAccess,
                ProcessingConfig,
            )
        }
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        if operation == "bind":
            response = await client.post(
                f"/dashboards/{dashboard_id}/filters", params={"filter_id": filter_id}
            )
            expected = {404}
        elif operation == "unbind":
            response = await client.delete(
                f"/dashboards/{dashboard_id}/filters/{filter_id}"
            )
            expected = {404}
        elif operation == "nested_graph":
            response = await client.post(
                f"/dashboards/{dashboard_id}/graphs", json=graph
            )
            expected = {404}
        elif operation == "graph_create":
            response = await client.post("/graphs/", json=graph)
            expected = {404}
        elif operation == "graph_update":
            response = await client.put(
                f"/graphs/{graph_id}", json={"name": "Forbidden"}
            )
            expected = {404}
        elif operation == "graph_delete":
            response = await client.delete(f"/graphs/{graph_id}")
            expected = {404}
        elif operation == "config_replace":
            response = await client.put(
                f"/dashboards/{dashboard_id}",
                json={"config": {"graph_types": ["bar"]}},
            )
            expected = {422}
        elif operation == "layout_bind":
            response = await client.put(
                f"/dashboards/{dashboard_id}", json={"layout_id": layout_id}
            )
            expected = {422}
        else:
            response = await client.put(
                f"/dashboards/{dashboard_id}",
                json={"template_release_id": str(uuid4())},
            )
            expected = {422}
    assert response.status_code in expected, response.text
    if response.status_code == 422:
        assert response.headers["content-type"].startswith("application/problem+json")
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
    async with maker() as observer:
        after = {
            table.__name__: await observer.scalar(
                select(func.count()).select_from(table)
            )
            for table in (
                Dashboard,
                Layout,
                Graph,
                Filter,
                DashboardAccess,
                ProcessingConfig,
            )
        }
        dashboard = await observer.get(Dashboard, result.dashboard_id)
    assert after == before
    assert dashboard is not None
    assert dashboard.config["package_binding"] == result.binding.model_dump(mode="json")
    assert dashboard.template_release_id == THEISS_RELEASE_ID


@pytest.mark.parametrize(
    ("operation", "expected_status"),
    [
        ("reserved_layout", 404),
        ("dashboard_package_state", 405),
    ],
)
async def test_http_retired_create_entry_points_have_no_side_effects(
    package_env, operation, expected_status
):
    maker, actor, service = package_env
    tables = (Dashboard, Layout, Graph, Filter, DashboardAccess, ProcessingConfig)
    async with maker() as db:
        current_user = UserRead.model_validate(await db.get(User, actor))
        before = [
            await db.scalar(select(func.count()).select_from(table)) for table in tables
        ]
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        if operation == "reserved_layout":
            response = await client.post(
                "/layouts", json={"name": "pkg.reserved.layout", "definition": {}}
            )
        else:
            response = await client.post(
                "/dashboards/",
                json={
                    "name": "Forged managed dashboard",
                    "config": {
                        "graph_types": ["bar"],
                        "package_data_state": {"status": "empty", "reset_epoch": 0},
                    },
                },
            )
    assert response.status_code == expected_status, response.text
    async with maker() as observer:
        after = [
            await observer.scalar(select(func.count()).select_from(table))
            for table in tables
        ]
    assert after == before


async def test_http_package_preview_apply_and_noop_serialize_complete_contract(
    package_env,
):
    maker, actor, service = package_env
    async with maker() as db:
        current_user = UserRead.model_validate(await db.get(User, actor))
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        preview = await client.post("/dashboards/packages/theiss/preview", json={})
        assert preview.status_code == 200, preview.text
        assert preview.json()["dashboard_id"] is None
        assert (
            len([
                change
                for change in preview.json()["changes"]
                if change["entity"] == "graph"
            ])
            == 8
        )
        async with maker() as observer:
            assert not list(
                await observer.scalars(
                    select(Dashboard).where(Dashboard.created_by == actor)
                )
            )
        applied = await client.post(
            "/dashboards/packages/theiss/apply", json={"name": "HTTP managed instance"}
        )
        assert applied.status_code == 200, applied.text
        activated = applied.json()
        assert activated["changed"] is True
        assert len(activated["binding"]["snapshot"]["charts"]) == 11
        # The packaged resource is the accepted design and carries both headings.
        assert [
            row["heading"]
            for row in activated["binding"]["snapshot"]["layout"]["sections"]
            if "heading" in row
        ] == [
            "01 · Рынок и динамика",
            "02 · Структура размещения",
        ]
        assert (
            activated["binding"]["fingerprint"],
            activated["binding"]["data_contract_fingerprint"],
        ) == definition_fingerprints(load_theiss_design_v2())
        assert activated["binding"]["fingerprint"] != V1_THEISS_FINGERPRINTS[0]
        assert (
            activated["binding"]["data_contract_fingerprint"]
            != V1_THEISS_FINGERPRINTS[1]
        )
        assert len(activated["binding"]["runtime_ids"]["graphs"]) == 8
        assert activated["data_state"]["status"] == "empty"
        request = {"dashboard_id": activated["dashboard_id"]}
        target_preview = await client.post(
            "/dashboards/packages/theiss/preview", json=request
        )
        assert target_preview.status_code == 200, target_preview.text
        assert target_preview.json()["changes"] == []
        noop = await client.post("/dashboards/packages/theiss/apply", json=request)
        assert noop.status_code == 200, noop.text
        assert noop.json()["changed"] is False
        assert noop.json()["binding"] == activated["binding"]
    async with maker() as observer:
        dashboard = await observer.get(Dashboard, activated["dashboard_id"])
        assert dashboard.config["package_binding"] == activated["binding"]


def test_package_apply_openapi_exposes_typed_optional_section_heading():
    app = FastAPI()
    app.include_router(dashboard_router)
    openapi = app.openapi()
    response = openapi["paths"]["/dashboards/packages/{package_key}/apply"]["post"][
        "responses"
    ]["200"]

    def resolve(schema):
        return (
            openapi["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]
            if "$ref" in schema
            else schema
        )

    schema = resolve(response["content"]["application/json"]["schema"])
    for field in ("binding", "snapshot", "layout", "sections"):
        schema = resolve(schema["properties"][field])
    section = resolve(schema["items"])
    assert {"id", "chart_ids", "filter_ids"} <= set(section["required"])
    assert "heading" not in section["required"]
    heading = resolve(section["properties"]["heading"])
    assert {variant["type"] for variant in heading["anyOf"]} == {"string", "null"}


async def test_http_marked_presentation_apply_emits_headings_and_invalidates_retained_contract(
    package_env, monkeypatch
):
    maker, actor, service = package_env
    original = await activate(package_env)
    definition = load_theiss_design_v2()
    # The packaged resource is already this definition, so model the V1 instance
    # it upgrades: same runtime identities, the recorded V1 fingerprints and the
    # V1 presentation, with a stale definition revision.
    stale = original.binding.model_copy(
        update={
            "version": "1.0.0",
            "processor_version": 1,
            "fingerprint": V1_THEISS_FINGERPRINTS[0],
            "data_contract_fingerprint": V1_THEISS_FINGERPRINTS[1],
            "definition_revision": original.binding.definition_revision,
        }
    )
    async with maker() as db:
        dashboard = await db.get(Dashboard, original.dashboard_id)
        dashboard.config = {
            **dashboard.config,
            "package_binding": stale.model_dump(mode="json"),
        }
        await db.commit()
    monkeypatch.setattr(
        "mkobi.services.dashboard_package_service.load_dashboard_package",
        lambda _package_key: definition,
    )
    async with maker() as db:
        current_user = UserRead.model_validate(await db.get(User, actor))
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        # The processor version moves, so the retained contract changes: without
        # an explicit acknowledgement the apply is refused.
        refused = await client.post(
            "/dashboards/packages/theiss/apply",
            json={"dashboard_id": str(original.dashboard_id)},
        )
        assert refused.status_code == 422, refused.text
        assert refused.json()["code"] == "VALIDATION_ERROR"
        reply = await client.post(
            "/dashboards/packages/theiss/apply",
            json={
                "dashboard_id": str(original.dashboard_id),
                "acknowledge_data_invalidation": True,
            },
        )
    assert reply.status_code == 200, reply.text
    applied = reply.json()
    binding = applied["binding"]
    assert applied["changed"] is True
    assert (
        binding["fingerprint"],
        binding["data_contract_fingerprint"],
    ) == definition_fingerprints(definition)
    assert binding["fingerprint"] != V1_THEISS_FINGERPRINTS[0]
    assert binding["data_contract_fingerprint"] != V1_THEISS_FINGERPRINTS[1]
    assert binding["definition_revision"] == stale.definition_revision + 1
    assert (
        binding["runtime_ids"]["graphs"]
        == stale.model_dump(mode="json")["runtime_ids"]["graphs"]
    )
    # The retained-data contract changed, so the data epoch is invalidated.
    assert applied["data_state"]["reset_epoch"] == original.data_state.reset_epoch + 1
    rows = binding["snapshot"]["layout"]["sections"]
    assert [row["heading"] for row in rows if "heading" in row] == [
        row.heading for row in definition.layout.sections if row.heading
    ]
    assert [index for index, row in enumerate(rows) if "heading" in row] == [0, 3]
    async with maker() as db:
        saved = await db.get(Dashboard, original.dashboard_id)
        assert saved.config["package_binding"] == binding


def _apply_app(maker, service, actor):
    """Assemble the real dashboards router against the package environment's sessions."""
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    return app


async def _count_owned(maker) -> dict[str, int]:
    """Count every table a package apply owns, in one observer session."""
    async with maker() as observer:
        return {
            model.__name__: await observer.scalar(
                select(func.count()).select_from(model)
            )
            for model in (
                Dashboard,
                Layout,
                Graph,
                Filter,
                DashboardAccess,
                ProcessingConfig,
            )
        }


async def _prepare_actor(maker, actor):
    async with maker() as db:
        return UserRead.model_validate(await db.get(User, actor))


async def test_http_apply_duplicate_name_returns_409_and_no_extra_rows(
    package_env, monkeypatch
):
    maker, actor, service = package_env
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    # The discriminator must prove the identity from the preserved statement and
    # params in this stack (the asyncpg wrapper drops the constraint name).
    real_create = service.dashboard_repo.create
    seen: list[tuple[str | None, tuple | None, Exception | None]] = []

    async def spy_create(*args, **kwargs):
        try:
            return await real_create(*args, **kwargs)
        except IntegrityError as exc:
            seen.append((exc.statement, exc.params, exc.orig))
            raise

    monkeypatch.setattr(service.dashboard_repo, "create", spy_create)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = await client.post(
            "/dashboards/packages/theiss/apply", json={"name": "Конфликтный экземпляр"}
        )
        assert created.status_code == 200, created.text
        before = await _count_owned(maker)
        duplicate = await client.post(
            "/dashboards/packages/theiss/apply",
            json={"name": "Конфликтный экземпляр", "description": "discarded"},
        )
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.headers["content-type"].startswith("application/problem+json")
        problem = duplicate.json()
        assert problem["code"] == ErrorCode.DUPLICATE_RESOURCE
        assert problem["status"] == 409
        assert {"type", "title", "detail"}.issubset(problem)
        after_conflict = await _count_owned(maker)
        assert after_conflict == before
        assert duplicate.json()["details"] == {"name": "Конфликтный экземпляр"}
        # Real flush: the repository raised the driver error exactly once, with a
        # preserved statement/params identity and no constraint name (asyncpg wrapper).
        assert len(seen) == 1
        statement, params, orig = seen[0]
        assert statement is not None and statement.lstrip().lower().startswith(
            "insert into dashboards "
        )
        assert params is not None and "Конфликтный экземпляр" in params
        assert getattr(orig, "sqlstate", None) == "23505"
        assert getattr(orig, "constraint_name", None) is None
        # Session is not poisoned: a different name succeeds on the same stack.
        recovered = await client.post(
            "/dashboards/packages/theiss/apply", json={"name": "Recovered instance"}
        )
        assert recovered.status_code == 200, recovered.text
        assert recovered.json()["changed"] is True
    after = await _count_owned(maker)
    assert after["Dashboard"] == before["Dashboard"] + 1


async def test_http_apply_default_title_duplicate_returns_409(package_env):
    maker, actor, service = package_env
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post("/dashboards/packages/theiss/apply", json={})
        assert first.status_code == 200, first.text
        before = await _count_owned(maker)
        duplicate = await client.post("/dashboards/packages/theiss/apply", json={})
        assert duplicate.status_code == 409, duplicate.text
        assert duplicate.json()["code"] == ErrorCode.DUPLICATE_RESOURCE
        # The default title is the applied name; the hoisted resolution proves it.
        assert duplicate.json()["details"] == {"name": "Theiss"}
        assert await _count_owned(maker) == before


async def test_http_apply_description_persisted_and_compatible(package_env):
    maker, actor, service = package_env
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        described = await client.post(
            "/dashboards/packages/theiss/apply",
            json={"name": "Described instance", "description": "Café · рынок"},
        )
        assert described.status_code == 200, described.text
        empty = await client.post(
            "/dashboards/packages/theiss/apply", json={"name": "Empty body instance"}
        )
        assert empty.status_code == 200, empty.text
        omitted = await client.post("/dashboards/packages/theiss/apply", json={})
        assert omitted.status_code == 200, omitted.text
        too_long = await client.post(
            "/dashboards/packages/theiss/apply",
            json={"name": "Overlong instance", "description": "x" * 201},
        )
        assert too_long.status_code == 422, too_long.text
        assert too_long.headers["content-type"].startswith("application/problem+json")
        assert too_long.json()["code"] == "VALIDATION_ERROR"
    async with maker() as observer:
        described_row = await observer.get(Dashboard, described.json()["dashboard_id"])
        assert described_row.description == "Café · рынок"
        empty_row = await observer.get(Dashboard, empty.json()["dashboard_id"])
        assert empty_row.description is None
        omitted_row = await observer.get(Dashboard, omitted.json()["dashboard_id"])
        assert omitted_row.description is None


@pytest.mark.parametrize("description", ["edited metadata", None])
async def test_http_apply_explicit_description_on_existing_target_is_refused(
    package_env, description
):
    maker, actor, service = package_env
    original = await activate(package_env)
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    before = await _count_owned(maker)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        refused = await client.post(
            "/dashboards/packages/theiss/apply",
            json={
                "dashboard_id": str(original.dashboard_id),
                "description": description,
            },
        )
        assert refused.status_code == 422, refused.text
        assert refused.headers["content-type"].startswith("application/problem+json")
        assert refused.json()["code"] == "VALIDATION_ERROR"
    assert await _count_owned(maker) == before
    async with maker() as observer:
        unchanged = await observer.get(Dashboard, original.dashboard_id)
        assert unchanged.description is None
        assert unchanged.config["package_binding"] == original.binding.model_dump(
            mode="json"
        )


async def test_http_apply_existing_target_without_description_stays_idempotent(
    package_env,
):
    maker, actor, service = package_env
    original = await activate(package_env)
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        noop = await client.post(
            "/dashboards/packages/theiss/apply",
            json={"dashboard_id": str(original.dashboard_id)},
        )
    assert noop.status_code == 200, noop.text
    assert noop.json()["changed"] is False
    assert noop.json()["binding"] == original.binding.model_dump(mode="json")


async def test_http_apply_unrelated_integrity_failure_is_not_mislabeled(
    package_env, monkeypatch
):
    maker, actor, service = package_env
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user

    async def raise_foreign_key_violation(*args, **kwargs):
        original = Exception("insert or update violates foreign key constraint")
        original.sqlstate = "23503"  # type: ignore[attr-defined]
        raise IntegrityError(
            "INSERT INTO dashboards (id, name, description) VALUES ($1, $2, $3)",
            {},
            original,
        )

    monkeypatch.setattr(service.dashboard_repo, "create", raise_foreign_key_violation)
    before = await _count_owned(maker)
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/dashboards/packages/theiss/apply", json={"name": "Not a duplicate"}
        )
    assert response.status_code == 500, response.text
    assert response.json()["code"] == ErrorCode.INTERNAL_ERROR
    assert await _count_owned(maker) == before


async def test_production_environment_refuses_demo_service_before_mutation(
    package_env, monkeypatch
):
    from mkobi.config import get_config
    from mkobi.models.enums import EnvironmentEnum
    from mkobi.services import dashboard_package_service

    maker, actor, service = package_env
    production = get_config().model_copy(
        update={"environment": EnvironmentEnum.PRODUCTION}
    )
    monkeypatch.setattr(dashboard_package_service, "get_config", lambda: production)
    async with maker() as db:
        await db.get(User, actor)
        before = await _count_owned(maker)
        with pytest.raises(AppException) as preview_error:
            await service.preview("demo", DashboardPackagePreviewRequest(), db)
        with pytest.raises(AppException) as apply_error:
            await service.apply("demo", DashboardPackageApplyRequest(), db)
        await db.rollback()
        theiss = await service.preview("theiss", DashboardPackagePreviewRequest(), db)
        after = await _count_owned(maker)
    assert preview_error.value.code == ErrorCode.VALIDATION_ERROR
    assert apply_error.value.code == ErrorCode.VALIDATION_ERROR
    assert "not available in the 'production' environment" in preview_error.value.detail
    assert "not available in the 'production' environment" in apply_error.value.detail
    assert len([change for change in theiss.changes if change.entity == "graph"]) == 8
    assert after == before


@pytest.mark.parametrize(
    "environment", [EnvironmentEnum.TEST, EnvironmentEnum.DEVELOPMENT]
)
async def test_demo_preview_is_available_in_declared_environment(
    package_env, monkeypatch, environment
):
    from mkobi.config import get_config
    from mkobi.services import dashboard_package_service

    maker, actor, service = package_env
    config = get_config().model_copy(update={"environment": environment})
    monkeypatch.setattr(dashboard_package_service, "get_config", lambda: config)
    before = await _count_owned(maker)
    async with maker() as db:
        await db.get(User, actor)
        preview = await service.preview("demo", DashboardPackagePreviewRequest(), db)
    assert preview.package_key == "demo"
    assert len([change for change in preview.changes if change.entity == "graph"]) == 2
    assert {
        change.local_key for change in preview.changes if change.entity == "filter"
    } == {"audience"}
    assert {
        change.local_key for change in preview.changes if change.entity == "layout"
    } == {"layout"}
    assert await _count_owned(maker) == before


async def test_http_apply_demo_refused_in_production_without_mutation(
    package_env, monkeypatch
):
    from mkobi.config import get_config
    from mkobi.models.enums import EnvironmentEnum
    from mkobi.services import dashboard_package_service

    maker, actor, service = package_env
    current_user = await _prepare_actor(maker, actor)
    production = get_config().model_copy(
        update={"environment": EnvironmentEnum.PRODUCTION}
    )
    monkeypatch.setattr(dashboard_package_service, "get_config", lambda: production)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    before = await _count_owned(maker)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/dashboards/packages/demo/apply", json={})
        preview = await client.post("/dashboards/packages/demo/preview", json={})
    assert response.status_code == 422, response.text
    assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value
    assert "not available in the 'production' environment" in response.json()["detail"]
    assert preview.status_code == 422, preview.text
    assert preview.json()["code"] == ErrorCode.VALIDATION_ERROR.value
    assert await _count_owned(maker) == before


async def test_http_metadata_put_updates_package_bound_row_without_touching_template_structure(
    package_env,
):
    maker, actor, service = package_env
    original = await activate(package_env)
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with maker() as observer:
        row = await observer.get(Dashboard, original.dashboard_id)
        assert row is not None
        before_config = row.config
        before_layout = row.layout_id
        before_release = row.template_release_id
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.put(
            f"/dashboards/{original.dashboard_id}",
            json={"name": "Renamed managed", "description": "Metadata only"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["name"] == "Renamed managed"
        assert body["description"] == "Metadata only"
        assert body["permission"] == "admin"
    async with maker() as observer:
        row = await observer.get(Dashboard, original.dashboard_id)
        assert row is not None
        assert row.name == "Renamed managed"
        assert row.description == "Metadata only"
        assert row.config == before_config
        assert row.layout_id == before_layout
        assert row.template_release_id == before_release


async def test_metadata_put_structure_fields_and_direct_service_allowlist_refuse(
    package_env,
):
    from mkobi.core.permissions import DashboardSubject
    from mkobi.db.repositories.access_repo import AccessRepository
    from mkobi.db.repositories.dashboard_repo import DashboardRepository
    from mkobi.services.dashboard_service import DashboardService

    maker, actor, service = package_env
    original = await activate(package_env)
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with maker() as observer:
        row = await observer.get(Dashboard, original.dashboard_id)
        assert row is not None
        before = (
            row.name,
            row.description,
            row.config,
            row.layout_id,
            row.template_release_id,
        )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for field, value in (
            ("config", {"graph_types": ["bar"]}),
            ("layout_id", str(uuid4())),
            ("template_release_id", str(uuid4())),
        ):
            response = await client.put(
                f"/dashboards/{original.dashboard_id}",
                json={"name": "Must not persist", field: value},
            )
            assert response.status_code == 422, response.text
            assert response.headers["content-type"].startswith(
                "application/problem+json"
            )
            assert response.json()["code"] == ErrorCode.VALIDATION_ERROR
    direct = DashboardService(
        DashboardRepository(),
        AccessRepository(),
        ManagedDashboardGuard(actor_user_id=actor),
    )
    async with maker() as db:
        for payload in (
            {"config": {"graph_types": ["bar"]}},
            {"layout_id": str(uuid4())},
            {"template_release_id": str(uuid4())},
        ):
            with pytest.raises(AppException) as refusal:
                await direct.update_dashboard(
                    original.dashboard_id,
                    db,
                    DashboardSubject(user_id=actor, role=UserRole.ADMIN),
                    update_data=payload,
                )
            assert refusal.value.code == ErrorCode.VALIDATION_ERROR
            assert refusal.value.details == {"fields": list(payload)}
            await db.rollback()
    async with maker() as observer:
        row = await observer.get(Dashboard, original.dashboard_id)
        assert row is not None
        assert (
            row.name,
            row.description,
            row.config,
            row.layout_id,
            row.template_release_id,
        ) == before


async def test_http_template_refusal_matrix_unknown_retired_missing_without_mutation(
    package_env,
):
    maker, actor, service = package_env
    before = await _count_owned(maker)
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        for key in ("retired", "unknown"):
            for action in ("apply", "preview"):
                response = await client.post(
                    f"/dashboards/packages/{key}/{action}",
                    json={"name": f"Refused {key}"} if action == "apply" else {},
                )
                assert response.status_code == 422, response.text
                assert response.headers["content-type"].startswith(
                    "application/problem+json"
                )
                problem = response.json()
                assert problem["code"] == ErrorCode.VALIDATION_ERROR
                assert f"Unknown dashboard package: '{key}'" in problem["detail"]
    async with maker() as db:
        for method in (
            lambda: service.apply("", DashboardPackageApplyRequest(), db),
            lambda: service.preview("", DashboardPackagePreviewRequest(), db),
        ):
            with pytest.raises(AppException) as refusal:
                await method()
            assert refusal.value.code == ErrorCode.VALIDATION_ERROR
            await db.rollback()
    assert await _count_owned(maker) == before


async def test_http_template_create_unauthorized_refuses_without_mutation(
    package_env,
):
    maker, actor, service = package_env
    async with maker() as db:
        user = await db.get(User, actor)
        assert user is not None
        user.role = UserRole.EDITOR
        await db.commit()
    before = await _count_owned(maker)
    current_user = await _prepare_actor(maker, actor)
    app = _apply_app(maker, service, actor)
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/dashboards/packages/theiss/apply", json={"name": "Unauthorized"}
        )
    assert response.status_code == 403, response.text
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["code"] == ErrorCode.PERMISSION_DENIED
    assert problem["status"] == 403
    assert await _count_owned(maker) == before
