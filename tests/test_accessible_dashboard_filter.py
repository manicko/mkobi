"""Tests for the shared accessible-dashboard filter on collection endpoints.

Three surfaces are covered:

* ``api/deps.py::get_accessible_dashboard_ids`` — the single implementation of
  the set-shaped rule, including the admin bypass.
* ``GET /graphs/`` — the graphs collection now routed through that filter.
* ``GET /layouts`` — the layouts collection now routed through that filter.

Isolation follows the harness contract: rows are created with ``flush()`` only,
so the SAVEPOINT that ``async_db_session`` opens is rolled back at teardown and
nothing leaks into later tests. ``async_client`` overrides ``get_db_dependency``
with that same session, so flushed rows are visible to the request. Callers are
authenticated with a token rather than a login round-trip.

The admin tests assert a **superset** (``>=``), because the admin branch reads
the whole table, including rows other tests committed. The non-admin tests
assert **exact** sets, because the caller's grant set is exactly the one
dashboard each test grants.
"""

import inspect
from datetime import UTC
from typing import Any
from uuid import UUID, uuid4

from fastapi import status
from httpx import AsyncClient

from mkobi.api.deps import get_accessible_dashboard_ids
from mkobi.core.security import create_access_token
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.layout_repo import LayoutRepository
from mkobi.db.repositories.user_repo import UserRepository
from mkobi.models.dashboard import DashboardSummary
from mkobi.models.enums import DashboardPermission, GraphType, UserRole
from mkobi.models.user import UserRead
from tests.template_release_support import THEISS_RELEASE_ID

#: The collection is read page by page; this bounds a traversal so a route that
#: stops shortening its pages fails instead of looping forever.
_MAX_PAGES = 1000


def _authenticate(client: AsyncClient, user: UserRead) -> None:
    """Attach a bearer token for ``user`` to the client headers."""
    token = create_access_token({"user_id": str(user.id), "email": user.email})
    client.headers.update({"Authorization": f"Bearer {token}"})


def _default_page_size(endpoint: Any) -> int:
    """The collection route's own default page size, read from its signature."""
    parameter = inspect.signature(endpoint).parameters["limit"]
    default = parameter.default
    return int(getattr(default, "default", default))


async def _default_page_ids(client: AsyncClient, path: str = "/graphs/") -> set[str]:
    """The ids the collection answers through its default page, as a test reads it."""
    response = await client.get(path)
    assert response.status_code == status.HTTP_200_OK
    return {item["id"] for item in response.json()}


async def _all_ids(client: AsyncClient, path: str) -> set[str]:
    """Every id a collection answers, traversed page by page.

    Both collections are unordered and default to ``limit=100``, so a single
    page-1 read observes an arbitrary subset once the table outgrows one page.
    The traversal asks for ``limit=1`` until a page comes back short, so crossing
    the default page size is exercised by the route's own pagination rather than
    bypassed with one large request. The route answers ``200`` and an empty page
    past the end of the collection.
    """
    ids: set[str] = set()
    skip = 0
    for _ in range(_MAX_PAGES):
        response = await client.get(path, params={"skip": skip, "limit": 1})
        assert response.status_code == status.HTTP_200_OK
        page = response.json()
        assert len(page) <= 1
        ids.update(item["id"] for item in page)
        if len(page) < 1:
            return ids
        skip += len(page)
    raise AssertionError(f"{path} did not terminate within {_MAX_PAGES} pages")


async def _all_graph_ids(client: AsyncClient) -> set[str]:
    """Every graph id the collection answers, traversed page by page."""
    return await _all_ids(client, "/graphs/")


async def _all_layout_ids(client: AsyncClient) -> set[str]:
    """Every layout id the collection answers, traversed page by page."""
    return await _all_ids(client, "/layouts")


def _user_read(user_id: UUID, role: UserRole) -> UserRead:
    """Build a ``UserRead`` from the fields the dependency reads."""
    from datetime import datetime

    now = datetime.now(UTC)
    return UserRead(
        id=user_id,
        email=f"{user_id.hex[:8]}@example.com",
        role=role,
        is_active=True,
        created_at=now,
    )


class _StubDashboardService:
    """Minimal stand-in whose ``get_user_dashboards`` is observable."""

    def __init__(self, dashboards: list[DashboardSummary]) -> None:
        self._dashboards = dashboards
        self.call_count = 0
        self.last_user_role: Any = None

    async def get_user_dashboards(
        self, user_id: UUID, user_role: Any, db: Any
    ) -> list[DashboardSummary]:
        self.call_count += 1
        self.last_user_role = user_role
        return self._dashboards


class _ExplodingDashboardService:
    """A service that fails if the dependency reaches it at all."""

    async def get_user_dashboards(
        self, user_id: UUID, user_role: Any, db: Any
    ) -> list[DashboardSummary]:
        raise AssertionError("admin bypass must not query the dashboard service")


class TestAccessibleDashboardIdsDependency:
    """Unit tests for the shared set-shaped dependency."""

    async def test_admin_role_caller_yields_no_dashboard_filter(self) -> None:
        """An admin short-circuits to ``None`` before any query runs."""
        admin = _user_read(uuid4(), UserRole.ADMIN)

        result = await get_accessible_dashboard_ids(
            user=admin,
            db=None,  # type: ignore[arg-type]
            dashboard_service=_ExplodingDashboardService(),
        )

        assert result is None

    async def test_non_admin_caller_yields_the_dashboards_the_service_reports(
        self,
    ) -> None:
        """A non-admin caller receives exactly the ids the service reports."""
        from datetime import datetime

        now = datetime.now(UTC)
        first_id = uuid4()
        second_id = uuid4()
        dashboards = [
            DashboardSummary(
                id=first_id,
                name="first",
                description=None,
                permission=DashboardPermission.VIEW,
                created_at=now,
            ),
            DashboardSummary(
                id=second_id,
                name="second",
                description=None,
                permission=DashboardPermission.VIEW,
                created_at=now,
            ),
        ]
        service = _StubDashboardService(dashboards)
        editor = _user_read(uuid4(), UserRole.EDITOR)

        result = await get_accessible_dashboard_ids(
            user=editor,
            db=None,  # type: ignore[arg-type]
            dashboard_service=service,
        )

        assert result == [first_id, second_id]
        assert service.call_count == 1
        assert service.last_user_role == UserRole.EDITOR


class TestGraphsListAccessScope:
    """Access-scope tests for ``GET /graphs/``."""

    async def test_admin_role_caller_sees_every_graph(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An admin with no grant rows still sees every graph.

        The assertion reads the whole collection through the route's pagination,
        never its default page: ``GET /graphs/`` is unordered and defaults to
        ``limit=100``, so a page-1 read observes an arbitrary subset once other
        modules have committed graphs, and then cannot prove a superset.
        """
        user_repo = UserRepository()
        await user_repo.create(
            db=async_db_session,
            email=f"graphs_owner_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        admin = await user_repo.create(
            db=async_db_session,
            email=f"graphs_admin_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.ADMIN,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard_a = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-admin-a-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        dashboard_b = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-admin-b-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_a = await graph_repo.create(
            db=async_db_session,
            name=f"graph-a-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard_a.id,
        )
        graph_b = await graph_repo.create(
            db=async_db_session,
            name=f"graph-b-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard_b.id,
        )
        await async_db_session.flush()
        assert graph_a is not None and graph_b is not None

        _authenticate(async_client, admin)
        returned = await _all_graph_ids(async_client)

        assert returned >= {str(graph_a.id), str(graph_b.id)}

    async def test_admin_superset_holds_when_the_population_exceeds_one_page(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The admin assertion reads the whole collection, not its default page.

        ``GET /graphs/`` defaults to ``limit=100`` with no ``ORDER BY``, so its
        first page is a partial cut of the collection. Once the table holds more
        than one page, a page-1 read cannot prove a superset: the caller's own
        graphs may land on page 2. The population here is deliberately larger
        than one page, so the superset is satisfiable only by a read that
        traverses the collection.

        The test also pins the assertion's own weakness: the same population read
        through the route's default page is asserted to be partial. That is the
        read the original assertion made, so it shows the traversal below is the
        part that makes the superset hold and not an incidental large page.
        """
        from mkobi.api.routes.graphs import get_graphs_endpoint

        user_repo = UserRepository()
        admin = await user_repo.create(
            db=async_db_session,
            email=f"graphs_paged_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.ADMIN,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-paged-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        page_size = _default_page_size(get_graphs_endpoint)
        population = page_size + 20
        created = [
            await graph_repo.create(
                db=async_db_session,
                name=f"graph-paged-{index}-{uuid4().hex[:8]}",
                type=GraphType.BAR,
                dashboard_id=dashboard.id,
            )
            for index in range(population)
        ]
        await async_db_session.flush()
        expected = {str(graph.id) for graph in created}
        assert len(expected) == population > page_size

        _authenticate(async_client, admin)
        everything = await _all_graph_ids(async_client)
        page_one = await _default_page_ids(async_client)

        # The collection is genuinely larger than one page ...
        assert len(everything) > page_size
        # ... and the default page really is partial, so the superset below is
        # proven by the traversal and not by a page that happens to fit it.
        assert len(page_one) <= page_size
        assert len(page_one) < len(everything)
        assert everything >= expected

    async def test_admin_superset_fails_for_a_caller_without_access(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The same assertion fails when the caller holds no grant to the graph.

        This is the negative control for the admin superset: the assertion is
        not a tautology about the whole table. A caller without a grant reads an
        empty collection, so the superset fails exactly as the missing access
        says it must.
        """
        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"graphs_noaccess_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-noaccess-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()
        graph = await graph_repo.create(
            db=async_db_session,
            name=f"graph-noaccess-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard.id,
        )
        await async_db_session.flush()
        assert graph is not None

        _authenticate(async_client, editor)
        everything = await _all_graph_ids(async_client)

        assert not everything >= {str(graph.id)}

    async def test_non_admin_sees_only_graphs_on_granted_dashboards(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An editor granted VIEW on A sees A's graph and not B's."""
        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"graphs_editor_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard_a = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-granted-a-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        dashboard_b = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-granted-b-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        graph_a = await graph_repo.create(
            db=async_db_session,
            name=f"graph-granted-a-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard_a.id,
        )
        await graph_repo.create(
            db=async_db_session,
            name=f"graph-granted-b-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard_b.id,
        )
        await async_db_session.flush()
        assert graph_a is not None

        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=dashboard_a.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        _authenticate(async_client, editor)
        returned = await _all_graph_ids(async_client)

        assert returned == {str(graph_a.id)}

    async def test_non_admin_without_grants_sees_empty_collection(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An editor with no grants gets 200 and an empty list, not 403 or 500."""
        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"graphs_nogrant_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        dashboard_repo = DashboardRepository()
        graph_repo = GraphRepository()
        dashboard_a = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-empty-a-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        dashboard_b = await dashboard_repo.create(
            db=async_db_session,
            name=f"graphs-empty-b-{uuid4().hex[:8]}",
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        await graph_repo.create(
            db=async_db_session,
            name=f"graph-empty-a-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard_a.id,
        )
        await graph_repo.create(
            db=async_db_session,
            name=f"graph-empty-b-{uuid4().hex[:8]}",
            type=GraphType.BAR,
            dashboard_id=dashboard_b.id,
        )
        await async_db_session.flush()

        _authenticate(async_client, editor)
        response = await async_client.get("/graphs/")

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == []


class TestLayoutsListAccessScope:
    """Access-scope tests for ``GET /layouts``."""

    async def test_admin_role_caller_sees_every_layout_including_unbound(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An admin with no grant rows sees an unbound layout and a bound one."""
        user_repo = UserRepository()
        owner = await user_repo.create(
            db=async_db_session,
            email=f"layouts_owner_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        admin = await user_repo.create(
            db=async_db_session,
            email=f"layouts_admin_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.ADMIN,
        )
        await async_db_session.flush()

        layout_repo = LayoutRepository()
        layout_l1 = await layout_repo.create(
            db=async_db_session,
            name=f"layout-unbound-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        layout_l2 = await layout_repo.create(
            db=async_db_session,
            name=f"layout-bound-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout_l1 is not None and layout_l2 is not None

        dashboard_repo = DashboardRepository()
        await dashboard_repo.create(
            db=async_db_session,
            name=f"layouts-admin-dash-{uuid4().hex[:8]}",
            created_by=owner.id,
            layout_id=layout_l2.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        _authenticate(async_client, admin)
        returned = await _all_layout_ids(async_client)

        assert returned >= {str(layout_l1.id), str(layout_l2.id)}

    async def test_non_admin_sees_only_layouts_bound_to_granted_dashboards(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An editor granted VIEW on A sees exactly A's layout, not B's."""
        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"layouts_editor_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        layout_repo = LayoutRepository()
        layout_l1 = await layout_repo.create(
            db=async_db_session,
            name=f"layout-granted-a-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        layout_l2 = await layout_repo.create(
            db=async_db_session,
            name=f"layout-granted-b-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout_l1 is not None and layout_l2 is not None

        dashboard_repo = DashboardRepository()
        dashboard_a = await dashboard_repo.create(
            db=async_db_session,
            name=f"layouts-granted-a-{uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=layout_l1.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await dashboard_repo.create(
            db=async_db_session,
            name=f"layouts-granted-b-{uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=layout_l2.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=dashboard_a.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        _authenticate(async_client, editor)
        returned = await _all_layout_ids(async_client)

        assert returned == {str(layout_l1.id)}

    async def test_non_admin_without_grants_sees_empty_collection(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """An editor with no grants gets 200 and an empty list, not 403 or 500."""
        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"layouts_nogrant_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        layout_repo = LayoutRepository()
        layout_l1 = await layout_repo.create(
            db=async_db_session,
            name=f"layout-empty-a-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        layout_l2 = await layout_repo.create(
            db=async_db_session,
            name=f"layout-empty-b-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert layout_l1 is not None and layout_l2 is not None

        dashboard_repo = DashboardRepository()
        await dashboard_repo.create(
            db=async_db_session,
            name=f"layouts-empty-a-{uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=layout_l1.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await dashboard_repo.create(
            db=async_db_session,
            name=f"layouts-empty-b-{uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=layout_l2.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()

        _authenticate(async_client, editor)
        response = await async_client.get("/layouts")

        assert response.status_code == status.HTTP_200_OK
        assert response.json() == []

    async def test_collection_and_detail_agree_for_the_same_principal(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """The detail read answers exactly what the collection filter decides.

        A granted layout is in the collection and readable by detail; an unbound
        layout is in neither for a non-admin (detail ``404``); a layout bound
        only to an ungranted dashboard is absent from the collection and detail
        refuses it (``403``), rather than leaking it through the item path.
        """
        user_repo = UserRepository()
        editor = await user_repo.create(
            db=async_db_session,
            email=f"layouts_agree_{uuid4().hex[:8]}@example.com",
            password_hash="hash",
            role=UserRole.EDITOR,
        )
        await async_db_session.flush()

        layout_repo = LayoutRepository()
        granted_layout = await layout_repo.create(
            db=async_db_session,
            name=f"agree-granted-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        unbound_layout = await layout_repo.create(
            db=async_db_session,
            name=f"agree-unbound-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        ungranted_layout = await layout_repo.create(
            db=async_db_session,
            name=f"agree-ungranted-{uuid4().hex[:8]}",
            definition={"grid": []},
        )
        await async_db_session.flush()
        assert granted_layout and unbound_layout and ungranted_layout

        dashboard_repo = DashboardRepository()
        granted_dashboard = await dashboard_repo.create(
            db=async_db_session,
            name=f"agree-granted-dash-{uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=granted_layout.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await dashboard_repo.create(
            db=async_db_session,
            name=f"agree-ungranted-dash-{uuid4().hex[:8]}",
            created_by=editor.id,
            layout_id=ungranted_layout.id,
            template_release_id=THEISS_RELEASE_ID,
        )
        await async_db_session.flush()
        await AccessRepository().grant_access(
            db=async_db_session,
            user_id=editor.id,
            dashboard_id=granted_dashboard.id,
            permission=DashboardPermission.VIEW,
        )
        await async_db_session.flush()

        _authenticate(async_client, editor)
        collected = await _all_layout_ids(async_client)
        assert str(granted_layout.id) in collected
        assert str(unbound_layout.id) not in collected
        assert str(ungranted_layout.id) not in collected

        granted_detail = await async_client.get(f"/layouts/{granted_layout.id}")
        assert granted_detail.status_code == status.HTTP_200_OK

        unbound_detail = await async_client.get(f"/layouts/{unbound_layout.id}")
        assert unbound_detail.status_code == status.HTTP_404_NOT_FOUND

        ungranted_detail = await async_client.get(f"/layouts/{ungranted_layout.id}")
        assert ungranted_detail.status_code == status.HTTP_403_FORBIDDEN
