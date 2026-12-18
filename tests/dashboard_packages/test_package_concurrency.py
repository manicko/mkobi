"""Post-lock state and authorization use independent root database sessions."""

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.orm.attributes import set_committed_value

from mkobi.core.permissions import DashboardSubject
from mkobi.db.advisory_lock import dashboard_rebuild_lock_key
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.user import User
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import (
    DashboardPermission,
    IngestionBatchStatus as State,
    UserRole,
)
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import (
    test_batch_publication as publication,
    test_package_lifecycle as lifecycle,
)
from tests.template_release_support import THEISS_RELEASE_ID

activate = lifecycle.activate
package_env = lifecycle.package_env
managed_case = publication.managed_case
admit = publication.admit
status_of = publication.status_of
snapshot = publication.snapshot


async def wait_for_lock_waiter(maker, dashboard_id):
    """Observe a real PostgreSQL wait before changing the holder's state."""
    key = dashboard_rebuild_lock_key(dashboard_id)
    async with asyncio.timeout(10):
        while True:
            async with maker() as observer:
                waiting = await observer.scalar(
                    text(
                        "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype = 'advisory' "
                        "AND NOT granted AND classid::bigint = :hi AND objid::bigint = :lo)"
                    ),
                    {"hi": (key & ((1 << 64) - 1)) >> 32, "lo": key & ((1 << 32) - 1)},
                )
                if waiting:
                    return
            await asyncio.sleep(0.01)


async def test_concurrent_syncs_reload_revision_and_hold_until_commit(
    package_env, monkeypatch
):
    maker, actor, first = package_env
    result = await activate(package_env)
    definition = first._load_definition("theiss").model_copy(deep=True)
    definition.charts[0].title += " first"
    second_definition = definition.model_copy(deep=True)
    second_definition.charts[0].title += " second"
    second = DashboardPackageService(ManagedDashboardGuard(actor_user_id=actor))
    monkeypatch.setattr(first, "_load_definition", lambda _: definition)
    monkeypatch.setattr(second, "_load_definition", lambda _: second_definition)
    request = DashboardPackageApplyRequest(dashboard_id=result.dashboard_id)
    async with maker() as holder, maker() as waiter:
        await waiter.get(Dashboard, result.dashboard_id)
        one = await first.apply("theiss", request, holder)
        task = asyncio.create_task(second.apply("theiss", request, waiter))
        try:
            await wait_for_lock_waiter(maker, result.dashboard_id)
            assert not task.done()
            await holder.commit()
            two = await asyncio.wait_for(task, 10)
            await waiter.commit()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        assert one.binding.definition_revision == 2
        assert two.binding.definition_revision == 3
        assert one.binding.runtime_ids == two.binding.runtime_ids


@pytest.mark.parametrize("change", ["binding", "role", "acl", "delete"])
async def test_waiting_operations_use_fresh_state_and_authorization(
    package_env, change
):
    maker, actor, service = package_env
    result = await activate(package_env)
    guard = service.guard
    async with maker() as holder, maker() as waiter:
        cached = await waiter.get(Dashboard, result.dashboard_id)
        if change == "binding":
            set_committed_value(cached, "config", {"graph_types": ["bar"]})
        await waiter.get(User, actor)
        await guard.lock_dashboard(result.dashboard_id, holder)
        if change == "role":
            user = await holder.get(User, actor)
            user.is_active = False
            await holder.flush()
        elif change == "acl":
            user = await holder.get(User, actor)
            user.role = UserRole.EDITOR
            await service.access_repo.grant_access(
                holder, actor, result.dashboard_id, DashboardPermission.VIEW
            )
            await holder.flush()
        elif change == "delete":
            await service.dashboard_repo.delete(result.dashboard_id, holder)
        operation = (
            guard.mutation(result.dashboard_id, waiter)
            if change == "binding"
            else service.apply(
                "theiss",
                DashboardPackageApplyRequest(dashboard_id=result.dashboard_id),
                waiter,
            )
        )
        task = asyncio.create_task(operation)
        try:
            await wait_for_lock_waiter(maker, result.dashboard_id)
            await holder.commit()
            with pytest.raises(AppException):
                await asyncio.wait_for(task, 10)
            await waiter.rollback()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)


async def test_unmanaged_editor_permission_is_preserved(package_env):
    maker, actor, package_service = package_env
    async with maker() as db:
        user = await db.get(User, actor)
        user.role = UserRole.EDITOR
        dashboard = Dashboard(
            name="Editor dashboard",
            created_by=actor,
            config={"graph_types": ["bar"]},
            template_release_id=THEISS_RELEASE_ID,
        )
        db.add(dashboard)
        await db.flush()
        await package_service.access_repo.grant_access(
            db, actor, dashboard.id, DashboardPermission.EDIT
        )
        await db.commit()
        service = DashboardService(
            DashboardRepository(), AccessRepository(), package_service.guard
        )
        updated = await service.update_dashboard(
            dashboard.id,
            db,
            DashboardSubject(user_id=actor, role=UserRole.EDITOR),
            update_data={"description": "Allowed"},
        )
        assert updated.description == "Allowed"


async def test_two_workers_publish_one_consistent_result(managed_case):
    """Two concurrent publications for one dashboard serialise on the rebuild lock.

    Neither publication loses its update or adds the other's rows twice: the
    second waits for the first (bounded), then reads the first's committed state
    and adds only its own disjoint keys.
    """
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    maker, _, activated, config = managed_case
    config.managed_batch = config.managed_batch.model_copy(
        update={"db_lock_timeout_seconds": 30}
    )
    first = await admit(
        managed_case,
        [[publication.source_row(researchDate="2024-01-03", RtgPerSum="100")]],
    )
    second = await admit(
        managed_case,
        [[publication.source_row(researchDate="2025-01-01", RtgPerSum="7")]],
    )
    await asyncio.gather(
        run_ingestion_batch(first.id, first.generation, maker=maker, config=config),
        run_ingestion_batch(second.id, second.generation, maker=maker, config=config),
    )
    assert (await status_of(managed_case, first.id)).status == State.COMPLETED
    assert (await status_of(managed_case, second.id)).status == State.COMPLETED
    rows, state, _ = await snapshot(managed_case)
    # Both publications landed exactly once: two revisions, no lost update.
    assert state.published_revision == 2
    base = activated.binding.runtime_ids.graphs["annual-brand-volume"]
    base_rows = [row for row in rows if row.graph_id == base]
    assert len(base_rows) == 2
    assert {row.dims["date"] for row in base_rows} == {"2024-01-03", "2025-01-01"}
    assert {row.metrics["RtgPerSum"] for row in base_rows} == {100.0, 7.0}
