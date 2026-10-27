"""Request boundaries preserve atomicity and service authorization."""

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from mkobi.api.routes.dashboard_packages import apply_dashboard_package_endpoint
from mkobi.api import deps
from mkobi.api.routes.dashboards import router as dashboard_router
from mkobi.api.routes.graphs import router as graph_router
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.user import User
from mkobi.models.dashboard_package import DashboardPackageApplyRequest, DashboardPackagePreviewRequest
from mkobi.models.enums import DashboardPermission, UserRole
from mkobi.models.user import UserRead
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException, add_exception_handlers
from tests.dashboard_packages import test_package_lifecycle as lifecycle

activate = lifecycle.activate
package_env = lifecycle.package_env


async def test_autobegun_route_owns_commit_and_rollback(package_env, monkeypatch):
    maker, actor, service = package_env
    async with maker() as db:
        await db.get(User, actor)
        result = await apply_dashboard_package_endpoint("theiss", DashboardPackageApplyRequest(), db, service)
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
            await apply_dashboard_package_endpoint("theiss", DashboardPackageApplyRequest(name="Late failure"), db, service)
    async with maker() as observer:
        assert len(list(await observer.scalars(select(Dashboard).where(Dashboard.created_by == actor)))) == 1


@pytest.mark.parametrize("role", [UserRole.EDITOR, UserRole.VIEWER])
async def test_direct_service_authorization_and_admin_target_grant(package_env, role):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        user = await db.get(User, actor)
        user.role = role
        await db.commit()
        for request in (DashboardPackagePreviewRequest(), DashboardPackageApplyRequest()):
            method = service.apply if isinstance(request, DashboardPackageApplyRequest) else service.preview
            with pytest.raises(AppException):
                await method("theiss", request, db)
            await db.rollback()
        preview = await service.preview("theiss", DashboardPackagePreviewRequest(dashboard_id=result.dashboard_id), db)
        assert not preview.changes
        await service.access_repo.grant_access(db, actor, result.dashboard_id, DashboardPermission.VIEW)
        await db.commit()
        with pytest.raises(AppException):
            await service.apply("theiss", DashboardPackageApplyRequest(dashboard_id=result.dashboard_id), db)
        await db.rollback()
        anonymous = DashboardPackageService(ManagedDashboardGuard())
        with pytest.raises(AppException):
            await anonymous.apply("theiss", DashboardPackageApplyRequest(), db)


async def test_unmanaged_adoption_and_cross_package_rejected(package_env):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        ordinary = Dashboard(name="Ordinary", created_by=actor, config={"graph_types": ["bar"]})
        db.add(ordinary)
        await db.commit()
        with pytest.raises(AppException):
            await service.preview("theiss", DashboardPackagePreviewRequest(dashboard_id=ordinary.id), db)
        await db.rollback()
        with pytest.raises(AppException):
            await service._target("another_package", result.dashboard_id, db)


@pytest.mark.parametrize("operation", ["bind", "unbind", "nested_graph", "graph_create", "graph_update", "graph_delete", "config_replace"])
async def test_http_managed_mutation_paths_reject_system_admin(package_env, operation):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        current_user = UserRead.model_validate(await db.get(User, actor))
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(dashboard_router)
    app.include_router(graph_router)

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[deps.get_db_dependency] = session
    app.dependency_overrides[deps.get_current_user_dependency] = lambda: current_user
    app.dependency_overrides[deps.get_managed_dashboard_guard] = lambda: service.guard
    dashboard_id = str(result.dashboard_id)
    graph_id = str(next(iter(result.binding.runtime_ids.graphs.values())))
    filter_id = str(next(iter(result.binding.runtime_ids.filters.values())))
    graph = {"name": "Forbidden", "type": "bar", "dashboard_id": dashboard_id,
             "dimensions": [], "metrics": [], "config": {}}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        if operation == "bind":
            response = await client.post(f"/dashboards/{dashboard_id}/filters", params={"filter_id": filter_id})
        elif operation == "unbind":
            response = await client.delete(f"/dashboards/{dashboard_id}/filters/{filter_id}")
        elif operation == "nested_graph":
            response = await client.post(f"/dashboards/{dashboard_id}/graphs", json=graph)
        elif operation == "graph_create":
            response = await client.post("/graphs/", json=graph)
        elif operation == "graph_update":
            response = await client.put(f"/graphs/{graph_id}", json={"name": "Forbidden"})
        elif operation == "graph_delete":
            response = await client.delete(f"/graphs/{graph_id}")
        else:
            response = await client.put(f"/dashboards/{dashboard_id}", json={"config": {"graph_types": ["bar"]}})
    assert response.status_code == 403, response.text
    assert response.json()["code"] == "PERMISSION_DENIED"
