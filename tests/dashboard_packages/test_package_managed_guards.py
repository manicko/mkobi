"""Managed ownership boundaries and deletion cleanup across real repositories."""

from uuid import uuid4

import pytest
from sqlalchemy.exc import InvalidRequestError

from mkobi.core.permissions import DashboardSubject
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.processing_config_repo import ProcessingConfigRepository
from mkobi.models.enums import ErrorCode, GraphType, UserRole
from mkobi.models.filters import FilterUpdate
from mkobi.models.layout import LayoutUpdate
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.filter_service import FilterService
from mkobi.services.graph_service import GraphService
from mkobi.services.layout_service import LayoutService
from mkobi.services.processing_config_service import ProcessingConfigService
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import test_package_lifecycle as lifecycle
from tests.template_release_support import THEISS_RELEASE_ID

activate = lifecycle.activate
package_env = lifecycle.package_env


@pytest.mark.parametrize(
    "operation",
    [
        "graph_create",
        "graph_update",
        "graph_delete",
        "filter",
        "layout",
        "processing",
        "binding",
        "attachment",
    ],
)
async def test_generic_managed_mutation_rejected(package_env, operation):
    maker, _, service = package_env
    result = await activate(package_env)
    guard = service.guard
    assert guard.actor_user_id is not None
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    filter_id = next(iter(result.binding.runtime_ids.filters.values()))
    layout_id = result.binding.runtime_ids.layouts["layout"]
    async with maker() as db:
        with pytest.raises(AppException):
            if operation == "graph_create":
                await GraphService(GraphRepository(), guard).create_graph(
                    result.dashboard_id, "New", "bar", {}, db, dimensions=[], metrics=[]
                )
            elif operation == "graph_update":
                await GraphService(GraphRepository(), guard).update_graph(
                    graph_id, db, name="New"
                )
            elif operation == "graph_delete":
                await GraphService(GraphRepository(), guard).delete_graph(graph_id, db)
            elif operation == "filter":
                await FilterService(guard.filter_repo, guard).update_filter(
                    filter_id, FilterUpdate(name="Changed"), db
                )
            elif operation == "layout":
                await LayoutService(guard.layout_repo, guard).update_layout(
                    layout_id, LayoutUpdate(name="Changed"), db
                )
            elif operation == "processing":
                await ProcessingConfigService(
                    ProcessingConfigRepository(), guard
                ).delete(result.dashboard_id, db)
            elif operation == "binding":
                await guard.mutation(result.dashboard_id, db)
            else:
                await guard.attachment(filter_id, db)


async def test_metadata_update_succeeds_on_managed_row_without_touching_binding(
    package_env,
):
    maker, _, service = package_env
    result = await activate(package_env)
    guard = service.guard
    assert guard.actor_user_id is not None
    async with maker() as observer:
        before = await observer.get(Dashboard, result.dashboard_id)
        assert before is not None
        before_config = before.config
        before_layout = before.layout_id
        before_release = before.template_release_id
    dashboard_service = DashboardService(
        DashboardRepository(), AccessRepository(), guard
    )
    async with maker() as db:
        with pytest.raises(AppException) as refusal:
            await dashboard_service.update_dashboard(
                result.dashboard_id,
                db,
                DashboardSubject(user_id=guard.actor_user_id, role=UserRole.ADMIN),
                update_data={"config": {"graph_types": ["bar"]}},
            )
        assert refusal.value.code is ErrorCode.VALIDATION_ERROR
        await db.rollback()
    async with maker() as db:
        updated = await dashboard_service.update_dashboard(
            result.dashboard_id,
            db,
            DashboardSubject(user_id=guard.actor_user_id, role=UserRole.ADMIN),
            update_data={"name": "Renamed managed", "description": "Metadata only"},
        )
        assert updated is not None
        assert updated.name == "Renamed managed"
        assert updated.description == "Metadata only"
    async with maker() as observer:
        row = await observer.get(Dashboard, result.dashboard_id)
        assert row is not None
        assert row.name == "Renamed managed"
        assert row.description == "Metadata only"
        assert row.config == before_config
        assert row.layout_id == before_layout
        assert row.template_release_id == before_release


async def test_mutation_returns_a_scalar_only_dashboard(package_env):
    """The shared gate hands back a metadata handle, not a navigable entity.

    ``mutation`` reloads with ``load_relationships=False``, so every dashboard
    relationship is refused on the returned instance and callers must not
    traverse them. The dashboard below really owns an aggregate row, so this is
    not vacuous: dropping the argument would load the collection instead of
    raising, which is exactly the dashboard-wide read the gate must not cause.
    """
    maker, actor, service = package_env
    result = await activate(package_env)
    guard = service.guard
    populated_id = uuid4()

    async with maker() as db:
        dashboard = Dashboard(
            id=populated_id,
            name=f"populated-{populated_id}",
            created_by=actor,
            config={},
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = Graph(
            id=uuid4(),
            dashboard_id=populated_id,
            name=f"chart-{populated_id}",
            type=GraphType.BAR,
            config={},
            dimensions=[],
            metrics=[],
        )
        db.add_all([dashboard, graph])
        await db.flush()
        db.add(
            AggregatedData(
                dashboard_id=populated_id,
                graph_id=graph.id,
                dims={"category": "a"},
                metrics={"revenue": 1},
            )
        )
        await db.flush()

        returned = await guard.mutation(populated_id, db)
        assert returned is not None
        assert returned.id == populated_id
        assert returned.config == {}
        with pytest.raises(InvalidRequestError):
            _ = returned.aggregated_data
        await db.rollback()

    async with maker() as db:
        assert await guard.mutation(uuid4(), db) is None
        with pytest.raises(AppException) as refusal:
            await guard.mutation(result.dashboard_id, db)
        assert refusal.value.code is ErrorCode.PERMISSION_DENIED
        assert refusal.value.detail == "Use package apply to change managed definitions"
        await db.rollback()


@pytest.mark.parametrize("layout", [False, True])
async def test_shared_reference_guard_checks_all_dashboards(package_env, layout):
    maker, actor, service = package_env
    result = await activate(package_env)
    guard = service.guard
    async with maker() as db:
        ordinary = Dashboard(
            id=uuid4(),
            name="Ordinary",
            created_by=actor,
            config={"graph_types": ["bar"]},
            template_release_id=THEISS_RELEASE_ID,
        )
        db.add(ordinary)
        obj = (
            Layout(name=f"shared-{uuid4()}", definition={})
            if layout
            else Filter(name=f"shared_{uuid4().hex}", type="select", config={})
        )
        db.add(obj)
        await db.flush()
        if layout:
            ordinary.layout_id = obj.id
            await guard.dashboard_repo.update(result.dashboard_id, db, layout_id=obj.id)
        else:
            await guard.dashboard_filter_repo.bind_filter(ordinary.id, obj.id, db)
            await guard.dashboard_filter_repo.bind_filter(
                result.dashboard_id, obj.id, db
            )
        object_id = obj.id
        await db.commit()
        try:
            with pytest.raises(AppException):
                await guard.global_mutation(obj.id, db, layout=layout)
        finally:
            await db.rollback()
            await db.delete(await db.get(Layout if layout else Filter, object_id))
            await db.commit()


async def test_reserved_names_and_metadata_rejected(package_env):
    maker, _, service = package_env
    async with maker() as db:
        with pytest.raises(AppException):
            await FilterService(service.guard.filter_repo, service.guard).create_filter(
                "pkg.fake.field", "select", {}, db
            )
        with pytest.raises(AppException):
            service.guard.reject_metadata({"package_binding": {"forged": True}})


@pytest.mark.parametrize("fail_cleanup", [False, True])
async def test_owned_global_delete_is_atomic(package_env, monkeypatch, fail_cleanup):
    maker, _, package_service = package_env
    result = await activate(package_env)
    guard = package_service.guard
    service = DashboardService(DashboardRepository(), AccessRepository(), guard)
    original = guard.cleanup_owned_globals

    async def fail_late(captured, db):
        await original(captured, db)
        raise RuntimeError("late cleanup failure")

    if fail_cleanup:
        monkeypatch.setattr(guard, "cleanup_owned_globals", fail_late)
    async with maker() as db:
        if fail_cleanup:
            with pytest.raises(RuntimeError):
                await service.delete_dashboard(result.dashboard_id, db)
        else:
            assert await service.delete_dashboard(result.dashboard_id, db)
    async with maker() as observer:
        assert (
            await observer.get(Dashboard, result.dashboard_id) is not None
        ) == fail_cleanup
        for identity in result.binding.runtime_ids.filters.values():
            assert (await observer.get(Filter, identity) is not None) == fail_cleanup
        assert (
            await observer.get(Layout, result.binding.runtime_ids.layouts["layout"])
            is not None
        ) == fail_cleanup


async def test_deletion_preserves_shared_and_unrelated_globals(package_env):
    maker, actor, package_service = package_env
    result = await activate(package_env)
    guard = package_service.guard
    filter_id = next(iter(result.binding.runtime_ids.filters.values()))
    layout_id = result.binding.runtime_ids.layouts["layout"]
    async with maker() as db:
        ordinary = Dashboard(
            name="Shared layout holder",
            created_by=actor,
            config={"graph_types": ["bar"]},
            layout_id=layout_id,
            template_release_id=THEISS_RELEASE_ID,
        )
        unrelated_filter = Filter(
            name=f"unrelated_{uuid4().hex}", type="select", config={}
        )
        unrelated_layout = Layout(name=f"unrelated-{uuid4()}", definition={})
        db.add_all([ordinary, unrelated_filter, unrelated_layout])
        await db.flush()
        unrelated_ids = unrelated_filter.id, unrelated_layout.id
        await guard.dashboard_filter_repo.bind_filter(ordinary.id, filter_id, db)
        await db.commit()
        service = DashboardService(DashboardRepository(), AccessRepository(), guard)
        assert await service.delete_dashboard(result.dashboard_id, db)
    async with maker() as observer:
        assert await observer.get(Filter, filter_id)
        assert await observer.get(Layout, layout_id)
        assert await observer.get(Filter, unrelated_ids[0])
        assert await observer.get(Layout, unrelated_ids[1])
        await observer.delete(await observer.get(Filter, unrelated_ids[0]))
        await observer.delete(await observer.get(Layout, unrelated_ids[1]))
        await observer.commit()


async def test_reset_clears_every_aggregate_row_and_bumps_the_epoch(package_env):
    """Reset is delete-all + EMPTY + epoch bump, taken under the managed lock."""
    from sqlalchemy import func, select

    from mkobi.services.ingestion_batch_service import IngestionBatchService
    from mkobi.services.managed_dashboard_guard import (
        ManagedDashboardGuard,
        package_data_state,
    )

    maker, actor, _ = package_env
    result = await activate(package_env)
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    async with maker() as db:
        db.add(
            AggregatedData(
                dashboard_id=result.dashboard_id,
                graph_id=graph_id,
                dims={"date": "2026-01-01"},
                metrics={"RtgPerSum": 1},
            )
        )
        await db.commit()
    service = IngestionBatchService(ManagedDashboardGuard(actor_user_id=actor))
    async with maker() as db:
        cleared = await service.clear(result.dashboard_id, db)
    assert cleared.data_state.status == "empty"
    assert cleared.data_state.reset_epoch == 1
    async with maker() as observer:
        remaining = await observer.scalar(
            select(func.count())
            .select_from(AggregatedData)
            .where(AggregatedData.dashboard_id == result.dashboard_id)
        )
        dashboard = await observer.get(Dashboard, result.dashboard_id)
    assert remaining == 0
    state = package_data_state(dashboard.config)
    assert state.status == "empty" and state.reset_epoch == 1
