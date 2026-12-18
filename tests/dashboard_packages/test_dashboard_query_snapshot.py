"""Snapshot isolation, generation consistency and authorization for managed queries.

These tests exercise the request-wide Repeatable Read contract with *independent
root sessions*: a concurrent writer commits from its own session while a managed
query snapshot is already open, and the query must still observe one coherent
generation. The isolation level is asserted against the live PostgreSQL session
rather than assumed.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import delete, literal, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.db.repositories.dashboard_query_repo import (
    _TOTAL_ROWS,
    DashboardQueryRepository,
)
from mkobi.models.dashboard_query import (
    ExpectedGeneration,
)
from mkobi.models.enums import ErrorCode, UserRole
from mkobi.services.dashboard_query_service import DashboardQueryService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException
from tests.dashboard_packages import query_fixtures as fx
from tests.template_release_support import THEISS_RELEASE_ID

pytestmark = pytest.mark.usefixtures("setup_test_database")


@pytest.fixture
async def snapshot_env(async_session_maker):
    """Activate one dashboard and seed bases; expose an independent root maker.

    ``async_session_maker`` opens independent root connections (NullPool), so a
    "concurrent writer" here is a genuinely separate PostgreSQL session able to
    commit while the query snapshot is open.
    """
    actor = uuid4()
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor,
                email=f"{actor}@snap.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    result = await fx.activated(async_session_maker, actor)
    await fx.seed_bases(async_session_maker, result)
    try:
        yield async_session_maker, actor, result
    finally:
        async with async_session_maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == result.dashboard_id
                )
            )
            await db.execute(
                delete(Dashboard).where(Dashboard.id == result.dashboard_id)
            )
            await db.execute(
                delete(Filter).where(
                    Filter.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(
                delete(Layout).where(
                    Layout.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(delete(User).where(User.id == actor))
            await db.commit()


def _request(result, **kwargs):
    return fx.scoped_request(
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G01")],
        **kwargs,
    )


# --- Isolation level and lifecycle ------------------------------------------


async def test_snapshot_uses_repeatable_read_and_closes(snapshot_env):
    """The dedicated session runs at REPEATABLE READ and is closed afterwards."""
    maker, actor, result = snapshot_env
    observed: dict[str, object] = {}
    closed = {"value": False}

    @asynccontextmanager
    async def probing_factory():
        db: AsyncSession = maker()
        try:
            await db.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
            observed["isolation"] = await db.scalar(text("SHOW transaction_isolation"))
            yield db
        finally:
            try:
                await db.rollback()
            finally:
                await db.close()
                closed["value"] = True

    service = DashboardQueryService(
        ManagedDashboardGuard(actor_user_id=actor),
        session_factory=probing_factory,
    )
    await service.query(result.dashboard_id, _request(result))
    assert str(observed["isolation"]).lower().replace(" ", "_") in {
        "repeatable_read",
        "repeatable read",
    }
    assert closed["value"] is True


async def test_snapshot_closes_on_error(snapshot_env):
    """The snapshot session is closed even when the query raises."""
    maker, actor, result = snapshot_env
    closed = {"value": False}

    @asynccontextmanager
    async def probing_factory():
        db: AsyncSession = maker()
        try:
            await db.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
            yield db
        finally:
            try:
                await db.rollback()
            finally:
                await db.close()
                closed["value"] = True

    service = DashboardQueryService(
        ManagedDashboardGuard(actor_user_id=uuid4()),  # unrelated actor -> denial
        session_factory=probing_factory,
    )
    with pytest.raises(AppException):
        await service.query(result.dashboard_id, _request(result))
    assert closed["value"] is True


# --- Generation consistency across a concurrent publication -----------------


async def test_concurrent_publish_keeps_one_coherent_generation(
    snapshot_env, monkeypatch
):
    """A commit mid-snapshot does not change any part of the served generation.

    The writer is an independent root session. The query pauses after binding
    load (before any chart read), the writer commits a new publication revision
    and a fresh aggregate row, then the query resumes: every chart, option and
    metadata value must still describe the generation captured at the start.
    """
    maker, actor, result = snapshot_env

    original = DashboardQueryService._query_in_snapshot

    async def paused(self, dashboard_id, request, db):
        # A concurrent publication commits from an independent root session
        # before any chart is read inside the still-open query snapshot.
        async with maker() as writer:
            dashboard = await writer.get(Dashboard, dashboard_id)
            state = dict(dashboard.config.get("package_data_state") or {})
            state.update({
                "status": "compatible",
                "published_revision": 7,
                "published_contract_fingerprint": result.binding.data_contract_fingerprint,
            })
            dashboard.config = {**dashboard.config, "package_data_state": state}
            graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
            writer.add(
                AggregatedData(
                    dashboard_id=dashboard_id,
                    graph_id=graph_id,
                    dims={
                        "date": "2026-02-01",
                        "audience": fx.AUDIENCE,
                        "category": fx.CATEGORY,
                        "advertiser": fx.ADVERTISER,
                        "brand": "NEW",
                        "channel": "C1",
                        "duration_seconds": 5.0,
                        "ad_type": "T",
                        "distribution": "D",
                        "prime_status": "Prime",
                        "position": "P1",
                    },
                    metrics={m: 999.0 for m in fx.MEASURES},
                )
            )
            await writer.commit()
        return await original(self, dashboard_id, request, db)

    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", paused)
    service = fx.build_service(maker, actor)
    response = await service.query(result.dashboard_id, _request(result))
    # The whole response describes the pre-publication generation.
    assert response.generation.published_revision is None
    chart = response.charts[0]
    total = sum(r.values["value"].value for r in chart.rows if r.key["year"] == 2026)
    # NEW (999) must not appear: the snapshot cannot see the concurrent commit.
    assert total == 500.0


async def test_later_request_sees_complete_new_generation(snapshot_env):
    """After a publication commits, the next request reads the new generation."""
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)
    first = await service.query(result.dashboard_id, _request(result))
    assert first.generation.published_revision is None

    async with maker() as writer:
        dashboard = await writer.get(Dashboard, result.dashboard_id)
        state = dict(dashboard.config.get("package_data_state") or {})
        state.update({
            "status": "compatible",
            "published_revision": 3,
            "published_contract_fingerprint": result.binding.data_contract_fingerprint,
        })
        dashboard.config = {**dashboard.config, "package_data_state": state}
        await writer.commit()

    second = await service.query(result.dashboard_id, _request(result))
    assert second.generation.published_revision == 3


# --- Expected generation conflict -------------------------------------------


async def _set_state(maker, dashboard_id, **state):
    async with maker() as db:
        dashboard = await db.get(Dashboard, dashboard_id)
        current = dict(dashboard.config.get("package_data_state") or {})
        current.update(state)
        dashboard.config = {**dashboard.config, "package_data_state": current}
        await db.commit()


async def test_expected_null_revision_differs_from_one(snapshot_env):
    """A client expecting revision 1 is in conflict when nothing is published."""
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)
    expected = ExpectedGeneration(
        published_revision=1,
        reset_epoch=0,
        definition_revision=1,
        fingerprint=result.binding.fingerprint,
    )
    with pytest.raises(AppException) as error:
        await service.query(
            result.dashboard_id, _request(result, expected_generation=expected)
        )
    assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT
    assert error.value.details["actual"]["published_revision"] is None
    assert error.value.details["expected"]["published_revision"] == 1


async def test_matching_expected_generation_is_accepted(snapshot_env):
    """An exactly matching expected generation is served without conflict."""
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)
    expected = ExpectedGeneration(
        published_revision=None,
        reset_epoch=0,
        definition_revision=1,
        fingerprint=result.binding.fingerprint,
    )
    response = await service.query(
        result.dashboard_id, _request(result, expected_generation=expected)
    )
    assert response.generation.published_revision is None


async def test_definition_sync_conflict_is_generation_conflict(snapshot_env):
    """A definition-revision mismatch is a generation conflict with safe details."""
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)
    expected = ExpectedGeneration(
        published_revision=None,
        reset_epoch=0,
        definition_revision=2,
        fingerprint=result.binding.fingerprint,
    )
    with pytest.raises(AppException) as error:
        await service.query(
            result.dashboard_id, _request(result, expected_generation=expected)
        )
    assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT


async def test_incompatible_data_yields_distinct_incompatible_error(snapshot_env):
    """Real incompatibility keeps the incompatible error, not the conflict one."""
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)
    await _set_state(maker, result.dashboard_id, status="reupload_required")
    with pytest.raises(AppException) as error:
        await service.query(result.dashboard_id, _request(result))
    assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE


# --- Authorization ----------------------------------------------------------


async def test_unrelated_actor_is_denied(snapshot_env):
    """An actor with no access to the dashboard is denied inside the snapshot."""
    maker, _, result = snapshot_env
    async with maker() as db:
        other = uuid4()
        db.add(
            User(
                id=other,
                email=f"{other}@nobody.example.com",
                password_hash="unused",
                role=UserRole.VIEWER,
            )
        )
        await db.commit()
    try:
        service = fx.build_service(maker, other)
        with pytest.raises(AppException) as error:
            await service.query(result.dashboard_id, _request(result))
        assert error.value.code == ErrorCode.PERMISSION_DENIED
    finally:
        async with maker() as db:
            await db.execute(delete(User).where(User.id == other))
            await db.commit()


async def test_inactive_actor_is_denied(snapshot_env):
    """A force-password-change actor is refused inside the snapshot."""
    maker, actor, result = snapshot_env
    async with maker() as db:
        target = await db.get(User, actor)
        target.force_password_change = True
        await db.commit()
        try:
            service = fx.build_service(maker, actor)
            with pytest.raises(AppException) as error:
                await service.query(result.dashboard_id, _request(result))
            assert error.value.code == ErrorCode.PERMISSION_DENIED
        finally:
            target = await db.get(User, actor)
            target.force_password_change = False
            await db.commit()


async def test_revoked_acl_next_request_is_denied(snapshot_env):
    """A fresh request after an ACL revocation is denied."""
    maker, actor, result = snapshot_env
    # Downgrade to a non-admin user and remove the dashboard grant.
    async with maker() as db:
        target = await db.get(User, actor)
        target.role = UserRole.VIEWER
        await db.execute(
            delete(DashboardAccess).where(
                DashboardAccess.user_id == actor,
                DashboardAccess.dashboard_id == result.dashboard_id,
            )
        )
        await db.commit()
    try:
        service = fx.build_service(maker, actor)
        with pytest.raises(AppException) as error:
            await service.query(result.dashboard_id, _request(result))
        assert error.value.code == ErrorCode.PERMISSION_DENIED
    finally:
        async with maker() as db:
            target = await db.get(User, actor)
            target.role = UserRole.ADMIN
            await db.commit()


async def test_unknown_chart_reference_is_rejected(snapshot_env):
    """A chart id that is not in the frozen snapshot is refused."""
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)
    with pytest.raises(AppException) as error:
        await service.query(
            result.dashboard_id,
            fx.scoped_request(audience=fx.AUDIENCE, chart_ids=["no-such-chart"]),
        )
    assert error.value.code == ErrorCode.VALIDATION_ERROR


async def test_unmanaged_dashboard_is_refused(snapshot_env):
    """A dashboard with no activated package cannot use the managed route."""
    maker, actor, _ = snapshot_env
    async with maker() as db:
        plain = Dashboard(
            id=uuid4(),
            name="Unmanaged",
            created_by=actor,
            config={},
            template_release_id=THEISS_RELEASE_ID,
        )
        db.add(plain)
        await db.commit()
    try:
        service = fx.build_service(maker, actor)
        with pytest.raises(AppException):
            await service.query(plain.id, fx.scoped_request(chart_ids=[]))
    finally:
        async with maker() as db:
            await db.execute(delete(Dashboard).where(Dashboard.id == plain.id))
            await db.commit()


async def test_budget_recovers_after_overflow(snapshot_env):
    """An overflowed chart consumes no budget, so a later chart completes."""
    from datetime import date

    from mkobi.models.dashboard_query import QueryDateInterval

    maker, actor, result = snapshot_env
    bounded = DashboardQueryService(
        ManagedDashboardGuard(actor_user_id=actor),
        session_factory=fx.snapshot_factory(maker),
        max_rows_per_graph=2,
        max_rows_total=64,
    )
    # Two selected brands and one calendar year: G01/G03/G10 each fit in two
    # rows while G04/G06 exceed two and are refused without partial payloads.
    response = await bounded.query(
        result.dashboard_id,
        fx.scoped_request(
            audience=fx.AUDIENCE,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
            date_interval=QueryDateInterval(
                start=date(2026, 1, 1), end=date(2026, 12, 31)
            ),
        ),
    )
    statuses = {c.chart_id: c.status.value for c in response.charts}
    assert "output_limit" in statuses.values()
    assert "complete" in statuses.values()
    assert response.output_limit_reached is True


# --- Statement-timeout cancellation -----------------------------------------


class _SleepingRepository:
    """A stand-in repository whose first read sleeps past ``statement_timeout``.

    It keeps the real repository's call surface used by the annual chart path
    but issues a ``pg_sleep`` for a duration far longer than the snapshot's tiny
    ``statement_timeout``. PostgreSQL therefore cancels the statement with
    SQLSTATE ``57014`` and asyncpg raises ``QueryCanceledError``, which SQLAlchemy
    wraps as a ``DBAPIError``. This exercises the genuine server-side
    cancellation rather than a simulated exception type.
    """

    async def market_entity_rank(self, graph_id, dashboard_id, scope, budget, db):
        # The marked resource ranks entities before any chart read; sleep here so
        # the timeout fires on the first data statement of the snapshot.
        await db.execute(text("SELECT pg_sleep(30)"))
        return []

    async def annual_totals(self, graph_id, dashboard_id, scope, budget, db):
        await db.execute(text("SELECT pg_sleep(30)"))
        return 0, []


async def test_statement_timeout_raises_service_unavailable(snapshot_env):
    """A statement-timeout cancellation becomes 503, not the generic 500.

    The service installs a transaction-local ``statement_timeout`` of one second
    and the stubbed repository sleeps thirty, so the real PostgreSQL query
    cancellation fires. The service must translate only this SQLSTATE into
    ``SERVICE_UNAVAILABLE`` and must release the snapshot on the way out.
    """
    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor, timeout_seconds=1)
    service.repo = _SleepingRepository()
    with pytest.raises(AppException) as error:
        await service.query(result.dashboard_id, _request(result))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert error.value.status_code == 503


async def test_statement_timeout_releases_snapshot(snapshot_env):
    """The snapshot session is rolled back and closed on a statement timeout."""
    maker, actor, result = snapshot_env
    closed = {"value": False}

    @asynccontextmanager
    async def probing_factory():
        db: AsyncSession = maker()
        try:
            await db.connection(
                execution_options={"isolation_level": "REPEATABLE READ"}
            )
            yield db
        finally:
            try:
                await db.rollback()
            finally:
                await db.close()
                closed["value"] = True

    service = DashboardQueryService(
        ManagedDashboardGuard(actor_user_id=actor),
        session_factory=probing_factory,
        timeout_seconds=1,
    )
    service.repo = _SleepingRepository()
    with pytest.raises(AppException):
        await service.query(result.dashboard_id, _request(result))
    assert closed["value"] is True
    # The session that leaked the sleep transaction is gone: a fresh snapshot
    # still satisfies the isolation contract and runs a trivial statement.
    async with fx.snapshot_factory(maker)() as db:
        assert await db.scalar(text("SELECT 1")) == 1


async def test_unrelated_db_error_is_not_reclassified_as_timeout(
    snapshot_env, monkeypatch
):
    """A non-timeout DBAPIError keeps its original type, never 503.

    The managed path converts only SQLSTATE ``57014``; a different error (here a
    syntax-class ``ProgrammingError``) must propagate unchanged so unrelated
    failures are not mislabelled as a retryable timeout.
    """
    from sqlalchemy import select as sa_select
    from sqlalchemy.exc import ProgrammingError

    maker, actor, result = snapshot_env
    service = fx.build_service(maker, actor)

    async def exploding(self, dashboard_id, request, db):
        await db.execute(sa_select(text("this is not valid sql")))

    monkeypatch.setattr(type(service), "_query_in_snapshot", exploding)
    with pytest.raises(ProgrammingError):
        await service.query(result.dashboard_id, _request(result))


@pytest.mark.parametrize("options_only", [False, True])
@pytest.mark.parametrize("drift", ["missing", "foreign", "duplicate"])
async def test_all_mapped_graphs_are_verified_in_snapshot(
    managed_query_env, options_only, drift
):
    """Even an unrequested mapped graph must exist and belong to this dashboard."""
    from mkobi.db.models.graphs import Graph
    from mkobi.models.dashboard_query import QueryOptionControl

    maker, _, service, result = managed_query_env
    chart_ids = list(result.binding.runtime_ids.graphs)
    foreign_dashboard_id = None
    async with maker() as writer:
        dashboard = await writer.get(Dashboard, result.dashboard_id)
        binding = result.binding.model_dump(mode="json")
        graphs = dict(binding["runtime_ids"]["graphs"])
        if drift == "duplicate":
            graphs[chart_ids[-1]] = graphs[chart_ids[0]]
        elif drift == "missing":
            graphs[chart_ids[-1]] = str(uuid4())
        else:
            foreign_dashboard_id = uuid4()
            writer.add(
                Dashboard(
                    id=foreign_dashboard_id,
                    name="Foreign graph owner",
                    config={},
                    template_release_id=THEISS_RELEASE_ID,
                )
            )
            await writer.flush()
            graph = await writer.get(
                Graph, result.binding.runtime_ids.graphs[chart_ids[-1]]
            )
            graph.dashboard_id = foreign_dashboard_id
        binding["runtime_ids"] = {**binding["runtime_ids"], "graphs": graphs}
        dashboard.config = {**dashboard.config, "package_binding": binding}
        await writer.commit()
    try:
        request = fx.scoped_request(
            chart_ids=[] if options_only else [chart_ids[0]],
            audience=fx.AUDIENCE,
            options=[QueryOptionControl(control_id="audience")] if options_only else [],
        )
        with pytest.raises(AppException) as error:
            await service.query(result.dashboard_id, request)
        assert error.value.code == (
            ErrorCode.VALIDATION_ERROR
            if drift == "duplicate"
            else ErrorCode.GRAPH_NOT_FOUND
        )
        assert error.value.details is None
    finally:
        if foreign_dashboard_id is not None:
            async with maker() as writer:
                graph = await writer.get(
                    Graph, result.binding.runtime_ids.graphs[chart_ids[-1]]
                )
                graph.dashboard_id = result.dashboard_id
                await writer.execute(
                    delete(Dashboard).where(Dashboard.id == foreign_dashboard_id)
                )
                await writer.commit()


async def test_shared_graph_rows_are_verified_by_identity(managed_query_env):
    """Several charts may resolve to one owned row; an identity drift is refused.

    The packaged declaration collapses G01-G04 onto one stored graph, so a fresh
    apply already provisions the shared row this test exercises.
    """
    maker, _, service, result = managed_query_env
    snapshot = result.binding.snapshot
    graphs = dict(result.binding.runtime_ids.graphs)
    graph_by_chart = {
        chart.id: graphs[chart.stored_graph_key] for chart in snapshot.charts
    }
    owner = next(chart.id for chart in snapshot.charts if chart.code == "G01")
    share_id = next(chart.id for chart in snapshot.charts if chart.code == "G02")
    assert graph_by_chart[owner] == graph_by_chart[share_id]
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        chart_ids=[owner, share_id],
        entity_scope=fx.entity_scope(entities=["A", "B"]),
    )
    response = await service.query(result.dashboard_id, request)
    assert {chart.chart_id for chart in response.charts} == {owner, share_id}
    assert all(chart.status.value == "complete" for chart in response.charts)
    # The shared row is changed out of band: identity, not the duplicate count,
    # is what refuses it now.
    async with maker() as writer:
        await writer.execute(
            update(Graph)
            .where(Graph.id == graph_by_chart[owner])
            .values(dimensions=["date"])
        )
        await writer.commit()
    with pytest.raises(AppException) as error:
        await service.query(result.dashboard_id, request)
    assert error.value.code == ErrorCode.VALIDATION_ERROR
    assert error.value.details is None


async def test_reduction_page_and_total_cannot_be_split_by_a_publication(
    managed_query_env, monkeypatch
):
    """One statement states the page and its total; a writer cannot split them.

    The reduction carries its exact total as a window column, so a publication
    committed after the statement executes is invisible to both the returned page
    and the stated total of the request that read it, and the next request sees
    it. The old guard defended a count and a fetch that a snapshot could separate;
    with one statement that separation no longer exists.
    """
    from dataclasses import replace
    from datetime import date

    from mkobi.models.dashboard_query import QueryDateInterval

    maker, _, service, result = managed_query_env
    chart_id = fx.chart_id_for(result.binding.snapshot, "G01")
    service.max_rows_per_graph = service.max_rows_total = 3
    original_execute = AsyncSession.execute
    published = False

    async def publish_after_reduction(db, statement, *args, **kwargs):
        nonlocal published
        outcome = await original_execute(db, statement, *args, **kwargs)
        if not published and "COUNT(*) OVER ()" in str(statement).upper():
            published = True
            async with maker() as writer:
                await fx.insert_bases(
                    writer,
                    result.dashboard_id,
                    {"test": result.binding.runtime_ids.graphs[chart_id]},
                    (
                        replace(
                            fx.CURRENT_ROWS[0], brand="C", ratings=(123, 123, 123, 123)
                        ),
                    ),
                )
                dashboard = await writer.get(Dashboard, result.dashboard_id)
                state = dict(dashboard.config.get("package_data_state") or {})
                state.update(
                    status="compatible",
                    published_revision=1,
                    published_contract_fingerprint=result.binding.data_contract_fingerprint,
                )
                dashboard.config = {**dashboard.config, "package_data_state": state}
                await writer.commit()
        return outcome

    monkeypatch.setattr(AsyncSession, "execute", publish_after_reduction)
    request = fx.scoped_request(
        audience=fx.AUDIENCE,
        chart_ids=[chart_id],
        entity_scope=fx.entity_scope(entities=["A", "B", "C"]),
        date_interval=QueryDateInterval(start=date(2026, 1, 1), end=date(2026, 12, 31)),
    )
    with fx.capture_query_reads(maker) as reads:
        first = await service.query(result.dashboard_id, request)
    assert published
    assert first.generation.published_revision is None
    assert first.charts[0].true_row_count == first.charts[0].returned_row_count == 2
    assert {
        row.key["group"]: row.values["value"].value for row in first.charts[0].rows
    } == {"brand:A": 250, "brand:B": 250}
    reduction = next(
        read
        for read in reads
        if "count(*) over ()" in read.sql.lower() and 'COLLATE "C"' not in read.sql
    )
    assert reduction.limit() == 4
    assert reduction.transferred_rows == 2
    second = await service.query(result.dashboard_id, request)
    assert second.generation.published_revision == 1
    assert second.charts[0].true_row_count == second.charts[0].returned_row_count == 3
    assert {
        row.key["group"]: row.values["value"].value for row in second.charts[0].rows
    } == {"brand:A": 250, "brand:B": 250, "brand:C": 123}


class _Pages:
    """A statement result holding an explicitly stated page and its totals."""

    def __init__(self, totals: tuple[int, ...]) -> None:
        self._rows = [
            SimpleNamespace(_mapping={_TOTAL_ROWS: total}) for total in totals
        ]

    def all(self) -> list[SimpleNamespace]:
        return list(self._rows)

    def __iter__(self) -> Iterator[SimpleNamespace]:
        return iter(self._rows)


class _PagesSession:
    """A session stand-in answering the one page statement with fixed rows."""

    def __init__(self, totals: tuple[int, ...]) -> None:
        self._pages = _Pages(totals)

    async def execute(self, statement: Any) -> _Pages:
        return self._pages


@pytest.mark.parametrize(
    ("totals", "budget"),
    [
        pytest.param((2, 3), 2, id="disagreeing-totals"),
        pytest.param((5, 5), 2, id="page-shorter-than-its-total"),
        pytest.param((2, 2, 2), 2, id="page-longer-than-its-total"),
    ],
)
async def test_reduction_invariant_raises_when_page_and_total_disagree(
    totals: tuple[int, ...], budget: int
) -> None:
    """The surviving invariant is an internal check on the single result.

    Every returned row must carry the same window total and the page length must
    equal ``min(total, budget + 1)``. A statement that violates it is a
    construction defect, not a data condition, and must raise rather than serve a
    page and a count that disagree.
    """
    repo = DashboardQueryRepository()
    session = _PagesSession(totals)
    with pytest.raises(RuntimeError):
        await repo._count_and_fetch(select(literal(1)), budget, session)
