"""Dashboard deletion: bounded reads and an explicit retention contract.

Deleting a dashboard used to load the whole retained aggregate volume several
times and delete every child row through the ORM unit of work. It also destroyed
``processing_logs`` even though the deployed foreign key says ``SET NULL``. The
implementation bounds the three seams (the lock read, the ownership capture and
the repository delete) and keeps every observed row disposition.

**Superseded:** ``197 §12`` ratified ``processing_logs.dashboard_id`` as
``ON DELETE CASCADE``; the deployed FK and the model now both say CASCADE.

These tests pin the result against real PostgreSQL and the real authenticated
route:

* no aggregate or graph row is selected after the advisory lock;
* no relationship-loading shape runs between the lock and the first ``DELETE``;
* exactly two deletes touch the dashboard's own rows, ``processing_logs`` then
  ``dashboards``, with no ``executemany``;
* the whole request stays under the measured statement ceiling;
* the full row-disposition matrix is pinned against row identities;
* shared package-owned globals survive and unreferenced ones are removed;
* a failure before cleanup rolls the whole transaction back;
* an unmanaged dashboard keeps its ordinary filter and layout;
* the deployed foreign keys and ``Base.metadata`` agree in both directions;
* retained ingestion batches are detached, not orphaned;
* a non-admin uploader of a detached in-flight batch sees ``PERMISSION_DENIED``.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import status
from httpx import AsyncClient
from sqlalchemy import delete, func, insert, select, text, update

from mkobi.db.base import Base
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.dashboard_filter_values import DashboardFilterValue
from mkobi.db.models.filters import Filter, dashboard_filters
from mkobi.db.models.graphs import Graph
from mkobi.db.models.ingestion_batch import IngestionBatch, IngestionBatchMember
from mkobi.db.models.layout import Layout
from mkobi.db.models.processing_configs import ProcessingConfig
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.models.user import User
from mkobi.db.repositories.access_repo import AccessRepository
from mkobi.db.repositories.dashboard_repo import DashboardRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    IngestionBatchStatus,
    IngestionCleanupStatus,
    IngestionMemberStatus,
    ProcessingStatus,
    UserRole,
)
from mkobi.models.graph import GraphCreate
from mkobi.models.ingestion_batch import BatchFailure
from mkobi.services.dashboard_package_service import DashboardPackageService
from mkobi.services.dashboard_service import DashboardService
from mkobi.services.graph_service import GraphService
from mkobi.services.ingestion_batch_service import IngestionBatchService, observation
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException

#: The package ``theiss`` owns four filters and one layout. The fixture keeps
#: three graphs (150 aggregate rows) and drops the rest of the package's graphs.
KEEP_GRAPHS = 3
ROWS_PER_GRAPH = 50

#: Whole-request statement ceiling measured on the first passing composite run
#: (3 graphs, 150 rows, 4 owned filters, 1 owned layout, populated sibling). One
#: statement per runtime id plus two deletes plus the fixed auth/lock/cleanup
#: statements. A hidden ``synchronize_session='fetch'`` SELECT or a re-introduced
#: eager load pushes the count past this value.
STATEMENT_CEILING = 31

FK_DELETE_ACTIONS = {b"c": "CASCADE", b"n": "SET NULL", b"a": "NO ACTION", b"r": "RESTRICT"}

EXPECTED_CHILD_TABLES = {
    "aggregated_data": "CASCADE",
    "dashboard_access": "CASCADE",
    "dashboard_filter_values": "CASCADE",
    "dashboard_filters": "CASCADE",
    "graphs": "CASCADE",
    "ingestion_batches": "SET NULL",
    "processing_configs": "CASCADE",
    "processing_logs": "CASCADE",
}


class _Recorder:
    """Ordered statement trace on one session connection."""

    def __init__(self, sync_connection) -> None:
        self.connection = sync_connection
        self.statements: list[tuple[str, bool]] = []

    def __enter__(self):
        from sqlalchemy import event

        @event.listens_for(self.connection, "before_cursor_execute")
        def _record(conn, cursor, statement, parameters, context, executemany):
            self.statements.append((" ".join(statement.split()), bool(executemany)))

        self._remove = lambda: event.remove(self.connection, "before_cursor_execute", _record)
        return self

    def __exit__(self, exc_type, exc, tb):
        self._remove()
        return False

    @property
    def sql(self) -> list[str]:
        return [statement for statement, _ in self.statements]

    @property
    def executemany_count(self) -> int:
        return sum(1 for _, flag in self.statements if flag)


def _find(statements: list[str], needle: str) -> int:
    lowered = needle.lower()
    for index, statement in enumerate(statements):
        if lowered in statement.lower():
            return index
    raise AssertionError(f"{needle!r} not found in {statements}")


async def _make_user(db, *, role: UserRole) -> User:
    user = User(
        id=uuid4(),
        email=f"{uuid4().hex[:10]}@t196.example.com",
        password_hash="unused",
        role=role,
    )
    db.add(user)
    await db.flush()
    return user


async def _add_batch(
    db,
    *,
    dashboard_id: UUID,
    uploader_id: UUID,
    status: IngestionBatchStatus,
    cleanup_status: IngestionCleanupStatus,
    in_flight: bool,
    tag: str,
) -> UUID:
    now = datetime.now(UTC)
    batch_id = uuid4()
    db.add(
        IngestionBatch(
            id=batch_id,
            dashboard_id=dashboard_id,
            uploader_id=uploader_id,
            context={"dashboard_id": str(dashboard_id), "tag": tag},
            expected_members=2,
            status=status,
            created_at=now - timedelta(minutes=5),
            updated_at=now,
            admission_deadline=now - timedelta(minutes=4),
            expires_at=now + timedelta(hours=2),
            finished_at=None if in_flight else now - timedelta(minutes=1),
            generation=1,
            job_id=f"t196-{tag}-{uuid4().hex[:8]}",
            attempts=0,
            execution_token=uuid4() if in_flight else None,
            lease_deadline=(now + timedelta(minutes=5)) if in_flight else None,
            incoming_dates=["2026-10-23"],
            warning_revision=None,
            confirmed_revision=None,
            result=None,
            error=None,
            cleanup_status=cleanup_status,
            cleanup_token=None,
            cleanup_deadline=None,
            cleanup_error=None,
        )
    )
    for ordinal in range(2):
        if in_flight:
            member_status = (
                IngestionMemberStatus.PREPARING
                if ordinal == 0
                else IngestionMemberStatus.DECLARED
            )
        else:
            member_status = IngestionMemberStatus.COMPLETED
        db.add(
            IngestionBatchMember(
                id=uuid4(),
                batch_id=batch_id,
                ordinal=ordinal,
                filename=f"{tag}-{ordinal}.csv.gz",
                original_reference=f"{tag}-{ordinal}-{uuid4().hex[:6]}.csv.gz",
                status=member_status,
                compressed_bytes=1024,
                expanded_bytes=2048,
                intermediate_bytes=None,
                preparation_generation=1,
                prepared_references=[],
                retired_references=[],
                counts=None,
                error=None,
            )
        )
    await db.flush()
    return batch_id


async def _populate(db, *, tag: str) -> dict:
    """A managed package dashboard with a populated sibling and shared globals."""
    actor = await _make_user(db, role=UserRole.ADMIN)
    applied = await DashboardPackageService(
        ManagedDashboardGuard(actor_user_id=actor.id)
    ).apply(
        "theiss",
        DashboardPackageApplyRequest(name=f"t196-{tag}-{uuid4().hex[:6]}"),
        db,
    )
    await db.commit()

    target_id = applied.dashboard_id
    all_graphs = list(applied.binding.runtime_ids.graphs.values())
    kept_graphs = all_graphs[:KEEP_GRAPHS]
    dropped = [graph_id for graph_id in all_graphs if graph_id not in kept_graphs]
    if dropped:
        await db.execute(delete(Graph).where(Graph.id.in_(dropped)))
    owned_filters = list(applied.binding.runtime_ids.filters.values())
    owned_layout = applied.binding.runtime_ids.layouts["layout"]

    db.add_all(
        [
            AggregatedData(
                dashboard_id=target_id,
                graph_id=graph_id,
                dims={"category": f"{tag}-{index}"},
                metrics={"value": index},
            )
            for graph_id in kept_graphs
            for index in range(ROWS_PER_GRAPH)
        ]
    )
    for index in range(3):
        db.add(
            ProcessingLog(
                id=uuid4(),
                dashboard_id=target_id,
                status=ProcessingStatus.COMPLETED,
                message=f"{tag} target log {index}",
                started_at=datetime.now(UTC) - timedelta(minutes=10 - index),
                finished_at=datetime.now(UTC) - timedelta(minutes=9 - index),
            )
        )
    for index in range(5):
        db.add(
            DashboardFilterValue(
                dashboard_id=target_id,
                filter_name=f"{tag}-filter",
                filter_value=f"value-{index}",
            )
        )

    non_admin = await _make_user(db, role=UserRole.EDITOR)
    viewer = await _make_user(db, role=UserRole.VIEWER)
    access = AccessRepository()
    await access.grant_access(
        db=db, user_id=non_admin.id, dashboard_id=target_id,
        permission=DashboardPermission.ADMIN,
    )
    await access.grant_access(
        db=db, user_id=viewer.id, dashboard_id=target_id,
        permission=DashboardPermission.VIEW,
    )

    settled_batch = await _add_batch(
        db, dashboard_id=target_id, uploader_id=non_admin.id,
        status=IngestionBatchStatus.COMPLETED,
        cleanup_status=IngestionCleanupStatus.PENDING, in_flight=False,
        tag=f"{tag}-settled",
    )
    inflight_batch = await _add_batch(
        db, dashboard_id=target_id, uploader_id=non_admin.id,
        status=IngestionBatchStatus.PREPARING,
        cleanup_status=IngestionCleanupStatus.PENDING, in_flight=True,
        tag=f"{tag}-inflight",
    )
    settled_members = sorted(
        str(value) for value in (
            await db.scalars(
                select(IngestionBatchMember.id).where(
                    IngestionBatchMember.batch_id == settled_batch
                )
            )
        ).all()
    )
    inflight_members = sorted(
        str(value) for value in (
            await db.scalars(
                select(IngestionBatchMember.id).where(
                    IngestionBatchMember.batch_id == inflight_batch
                )
            )
        ).all()
    )

    sibling = await DashboardService(
        DashboardRepository(), AccessRepository(),
        guard=ManagedDashboardGuard(actor_user_id=actor.id),
    ).create_dashboard(
        name=f"{tag}-sibling-{uuid4().hex[:6]}",
        config={"graph_types": ["bar"]},
        owner_id=actor.id, db=db,
    )
    sibling_id = sibling.id
    sibling_graph = await GraphService(GraphRepository()).create(
        GraphCreate(
            name="Sibling Graph", type="bar", dashboard_id=sibling_id,
            config={"title": "Sibling"}, dimensions=["category"], metrics=["value"],
        ),
        db=db,
    )
    db.add_all(
        [
            AggregatedData(
                dashboard_id=sibling_id, graph_id=sibling_graph.id,
                dims={"category": f"sibling-{index}"}, metrics={"value": index},
            )
            for index in range(4)
        ]
    )
    db.add(
        ProcessingLog(
            id=uuid4(), dashboard_id=sibling_id,
            status=ProcessingStatus.COMPLETED, message=f"{tag} sibling log",
            started_at=datetime.now(UTC) - timedelta(minutes=5),
            finished_at=datetime.now(UTC) - timedelta(minutes=4),
        )
    )
    sibling_batch = await _add_batch(
        db, dashboard_id=sibling_id, uploader_id=actor.id,
        status=IngestionBatchStatus.COMPLETED,
        cleanup_status=IngestionCleanupStatus.COMPLETED, in_flight=False,
        tag=f"{tag}-sibling",
    )
    # The sibling references one owned filter and the owned layout.
    await db.execute(
        update(Dashboard).where(Dashboard.id == sibling_id).values(layout_id=owned_layout)
    )
    await db.execute(
        insert(dashboard_filters).values(
            dashboard_id=sibling_id, filter_id=owned_filters[0]
        )
    )

    await db.commit()
    return {
        "tag": tag,
        "actor_id": actor.id,
        "target_id": target_id,
        "non_admin_id": non_admin.id,
        "viewer_id": viewer.id,
        "sibling_id": sibling_id,
        "sibling_graph_id": sibling_graph.id,
        "owned_filter_ids": owned_filters,
        "shared_filter_id": owned_filters[0],
        "owned_layout_id": owned_layout,
        "settled_batch_id": settled_batch,
        "inflight_batch_id": inflight_batch,
        "sibling_batch_id": sibling_batch,
        "settled_member_ids": settled_members,
        "inflight_member_ids": inflight_members,
    }


def _normalized_action(value) -> str:
    if isinstance(value, str) and value in {"c", "n", "a", "r"}:
        return FK_DELETE_ACTIONS[value.encode()]
    return FK_DELETE_ACTIONS[bytes(value)]


async def _cleanup(maker, fixture: dict) -> None:
    """Remove every row the fixture owns, including detached batches and logs."""
    target = fixture["target_id"]
    sibling = fixture["sibling_id"]
    batch_ids = [
        fixture["settled_batch_id"],
        fixture["inflight_batch_id"],
        fixture["sibling_batch_id"],
    ]
    async with maker() as db:
        await db.execute(
            delete(IngestionBatchMember).where(IngestionBatchMember.batch_id.in_(batch_ids))
        )
        await db.execute(delete(IngestionBatch).where(IngestionBatch.id.in_(batch_ids)))
        await db.execute(delete(Dashboard).where(Dashboard.id.in_([target, sibling])))
        await db.execute(
            delete(ProcessingLog).where(ProcessingLog.message.like(f"%{fixture['tag']} %"))
        )
        await db.execute(delete(Filter).where(Filter.id.in_(fixture["owned_filter_ids"])))
        await db.execute(delete(Layout).where(Layout.id == fixture["owned_layout_id"]))
        await db.execute(
            delete(User).where(
                User.id.in_(
                    [fixture["actor_id"], fixture["non_admin_id"], fixture["viewer_id"]]
                )
            )
        )
        await db.commit()


async def _snapshot(maker, fixture: dict) -> dict:
    target = fixture["target_id"]
    sibling = fixture["sibling_id"]
    async with maker() as db:
        async def count(model, *criteria) -> int:
            stmt = select(func.count()).select_from(model)
            for criterion in criteria:
                stmt = stmt.where(criterion)
            return int(await db.scalar(stmt) or 0)

        async def ids(column, *criteria) -> list[str]:
            stmt = select(column)
            for criterion in criteria:
                stmt = stmt.where(criterion)
            return sorted(str(value) for value in (await db.scalars(stmt)).all())

        return {
            "dashboards": {
                "target_exists": await db.get(Dashboard, target) is not None,
                "sibling_exists": await db.get(Dashboard, sibling) is not None,
                "sibling_layout_id": str(
                    await db.scalar(select(Dashboard.layout_id).where(Dashboard.id == sibling))
                ),
            },
            "graphs": {
                "target": await count(Graph, Graph.dashboard_id == target),
                "sibling_ids": await ids(Graph.id, Graph.dashboard_id == sibling),
            },
            "aggregated_data": {
                "target": await count(AggregatedData, AggregatedData.dashboard_id == target),
                "sibling_ids": await ids(
                    AggregatedData.id, AggregatedData.dashboard_id == sibling
                ),
            },
            "dashboard_access": {
                "target": await count(DashboardAccess, DashboardAccess.dashboard_id == target),
                "sibling_ids": await ids(
                    DashboardAccess.user_id, DashboardAccess.dashboard_id == sibling
                ),
            },
            "dashboard_filters": {
                "target_links": await count(
                    dashboard_filters, dashboard_filters.c.dashboard_id == target
                ),
                "sibling_ids": await ids(
                    dashboard_filters.c.filter_id,
                    dashboard_filters.c.dashboard_id == sibling,
                ),
            },
            "dashboard_filter_values": {
                "target": await count(
                    DashboardFilterValue, DashboardFilterValue.dashboard_id == target
                ),
            },
            "processing_configs": {
                "target": await count(
                    ProcessingConfig, ProcessingConfig.dashboard_id == target
                ),
            },
            "processing_logs": {
                "target_attached": await count(
                    ProcessingLog, ProcessingLog.dashboard_id == target
                ),
                "target_detached_by_message": await count(
                    ProcessingLog,
                    ProcessingLog.dashboard_id.is_(None),
                    ProcessingLog.message.like(f"%{fixture['tag']} target log%"),
                ),
                "sibling_ids": await ids(
                    ProcessingLog.id, ProcessingLog.dashboard_id == sibling
                ),
            },
            "ingestion_batches": {
                "target_attached": await count(
                    IngestionBatch, IngestionBatch.dashboard_id == target
                ),
                "sibling_ids": await ids(
                    IngestionBatch.id, IngestionBatch.dashboard_id == sibling
                ),
                "settled_dashboard_id": str(
                    await db.scalar(
                        select(IngestionBatch.dashboard_id).where(
                            IngestionBatch.id == fixture["settled_batch_id"]
                        )
                    )
                ),
                "settled_status": str(
                    await db.scalar(
                        select(IngestionBatch.status).where(
                            IngestionBatch.id == fixture["settled_batch_id"]
                        )
                    )
                ),
                "settled_context": await db.scalar(
                    select(IngestionBatch.context).where(
                        IngestionBatch.id == fixture["settled_batch_id"]
                    )
                ),
                "inflight_dashboard_id": str(
                    await db.scalar(
                        select(IngestionBatch.dashboard_id).where(
                            IngestionBatch.id == fixture["inflight_batch_id"]
                        )
                    )
                ),
                "inflight_status": str(
                    await db.scalar(
                        select(IngestionBatch.status).where(
                            IngestionBatch.id == fixture["inflight_batch_id"]
                        )
                    )
                ),
                "inflight_context": await db.scalar(
                    select(IngestionBatch.context).where(
                        IngestionBatch.id == fixture["inflight_batch_id"]
                    )
                ),
            },
            "ingestion_batch_members": {
                "settled": await ids(
                    IngestionBatchMember.id,
                    IngestionBatchMember.batch_id == fixture["settled_batch_id"],
                ),
                "inflight": await ids(
                    IngestionBatchMember.id,
                    IngestionBatchMember.batch_id == fixture["inflight_batch_id"],
                ),
            },
            "filters": {
                "owned_present": await ids(
                    Filter.id, Filter.id.in_(fixture["owned_filter_ids"])
                ),
            },
            "layouts": {
                "owned_present": await db.get(Layout, fixture["owned_layout_id"]) is not None,
                "owned_referencing_dashboards": await ids(
                    Dashboard.id, Dashboard.layout_id == fixture["owned_layout_id"]
                ),
            },
        }


def _sibling_snapshot(snapshot: dict) -> dict:
    return {
        "dashboards": {
            "sibling_exists": snapshot["dashboards"]["sibling_exists"],
            "sibling_layout_id": snapshot["dashboards"]["sibling_layout_id"],
        },
        "graphs": snapshot["graphs"]["sibling_ids"],
        "aggregated_data": snapshot["aggregated_data"]["sibling_ids"],
        "dashboard_access": snapshot["dashboard_access"]["sibling_ids"],
        "dashboard_filters": snapshot["dashboard_filters"]["sibling_ids"],
        "processing_logs": snapshot["processing_logs"]["sibling_ids"],
        "ingestion_batches": snapshot["ingestion_batches"]["sibling_ids"],
    }


@pytest.fixture
async def deletion_fixture(async_session_maker):
    """Build populated fixtures and remove them (and their detached rows) after."""
    built: list[dict] = []

    async def build(tag: str) -> dict:
        async with async_session_maker() as db:
            fixture = await _populate(db, tag=tag)
        built.append(fixture)
        return fixture

    try:
        yield build
    finally:
        for fixture in built:
            await _cleanup(async_session_maker, fixture)


async def _as_user(client: AsyncClient, maker, user_id: UUID) -> None:
    from mkobi.core.security import create_access_token

    async with maker() as db:
        user = await db.get(User, user_id)
    token = create_access_token({"user_id": str(user.id), "email": user.email})
    client.headers.update({"Authorization": f"Bearer {token}"})


async def test_bounded_deletion_capture(
    deletion_fixture, authenticated_client, async_db_session, async_session_maker
) -> None:
    """AC01-AC05, AC07, AC09, AC11: the full request profile and disposition."""
    fixture = await deletion_fixture("bounded")
    await _as_user(authenticated_client, async_session_maker, fixture["non_admin_id"])
    before = await _snapshot(async_session_maker, fixture)

    connection = (await async_db_session.connection()).sync_connection
    with _Recorder(connection) as recorder:
        response = await authenticated_client.delete(
            f"/dashboards/{fixture['target_id']}"
        )

    assert response.status_code == status.HTTP_204_NO_CONTENT, response.text
    statements = recorder.sql

    # AC09: the whole request stays at the ceiling measured on this fixture.
    # Equality, not `<=`: a single added statement (for example a
    # `synchronize_session='fetch'` SELECT) must fail alongside an eager load.
    assert len(statements) == STATEMENT_CEILING, statements
    # AC03/AC07: no executemany anywhere, and the two dashboard-owned deletes
    # are ordered processing_logs then dashboards.
    assert recorder.executemany_count == 0, recorder.statements
    deletes = [statement for statement in statements if statement.lower().startswith("delete")]
    assert len(deletes) == 5, deletes
    assert deletes[0].startswith("DELETE FROM processing_logs WHERE processing_logs.dashboard_id ="), deletes
    assert deletes[1].startswith("DELETE FROM dashboards WHERE dashboards.id ="), deletes
    for statement in deletes[2:]:
        assert (
            statement.startswith("DELETE FROM filters WHERE filters.id =")
            or statement.startswith("DELETE FROM layouts WHERE layouts.id =")
        ), statement
    for forbidden in (
        "DELETE FROM aggregated_data",
        "DELETE FROM graphs",
        "DELETE FROM dashboard_access",
        "DELETE FROM dashboard_filters",
        "DELETE FROM dashboard_filter_values",
        "DELETE FROM processing_configs",
    ):
        assert not any(statement.startswith(forbidden) for statement in statements), statements

    # AC01: zero aggregate/graph SELECTs after the advisory lock, and every
    # `FROM dashboards` read is the scalar lock read or the cleanup layout read.
    lock_index = _find(statements, "pg_advisory_xact_lock")
    after_lock = statements[lock_index + 1:]
    assert not any(" from aggregated_data" in statement.lower() for statement in after_lock), after_lock
    assert not any(" from graphs" in statement.lower() for statement in after_lock), after_lock
    dashboard_reads = [s for s in after_lock if " from dashboards" in s.lower()]
    assert dashboard_reads, "expected the lock read and the cleanup layout read"
    for statement in dashboard_reads:
        lowered = statement.lower()
        assert (
            "where dashboards.id = $1" in lowered
            or "where dashboards.layout_id = " in lowered
        ), statement

    # AC02: no eager relationship-loading shape between the lock and the first
    # DELETE. The two single-row authorize scalars are allowed and expected.
    first_delete = _find(statements, "DELETE FROM")
    window = statements[lock_index + 1:first_delete]
    forbidden_shapes = (
        "dashboard_id in (",
        "graph_id in (",
        "layout_id in (",
        "join dashboards as",
        "join dashboard_access as",
        "join users on users.id = dashboard_access_1.user_id",
    )
    for statement in window:
        lowered = statement.lower()
        for shape in forbidden_shapes:
            assert shape not in lowered, statement
        if "from processing_logs" in lowered or "from dashboard_filter_values" in lowered:
            assert " in (" not in lowered, statement
    assert sum(
        1 for statement in window if "dashboard_access.permission" in statement.lower()
    ) == 2, window

    # AC04/AC05/AC11: row disposition, shared globals and detached batches.
    after = await _snapshot(async_session_maker, fixture)
    assert after["dashboards"]["target_exists"] is False
    assert after["graphs"]["target"] == 0
    assert after["aggregated_data"]["target"] == 0
    assert after["dashboard_access"]["target"] == 0
    assert after["dashboard_filters"]["target_links"] == 0
    assert after["dashboard_filter_values"]["target"] == 0
    assert after["processing_configs"]["target"] == 0
    assert after["processing_logs"]["target_attached"] == 0
    # D1: the logs are destroyed, not retained with a NULL dashboard id.
    assert after["processing_logs"]["target_detached_by_message"] == 0
    assert after["ingestion_batches"]["target_attached"] == 0

    assert after["ingestion_batches"]["settled_dashboard_id"] == "None"
    assert after["ingestion_batches"]["inflight_dashboard_id"] == "None"
    assert after["ingestion_batches"]["settled_status"] == "completed"
    assert after["ingestion_batches"]["inflight_status"] == "preparing"
    assert after["ingestion_batches"]["settled_context"] == before["ingestion_batches"]["settled_context"]
    assert after["ingestion_batches"]["inflight_context"] == before["ingestion_batches"]["inflight_context"]
    assert after["ingestion_batch_members"] == before["ingestion_batch_members"]

    # AC05: the sibling keeps one owned filter and the owned layout alive; the
    # other three owned filters are removed.
    assert after["filters"]["owned_present"] == [str(fixture["shared_filter_id"])]
    assert after["layouts"]["owned_present"] is True
    assert after["layouts"]["owned_referencing_dashboards"] == [str(fixture["sibling_id"])]
    # AC04: the sibling itself is untouched row for row.
    assert _sibling_snapshot(after) == _sibling_snapshot(before)

    # AC11: no child row anywhere still references the deleted id.
    async with async_session_maker() as db:
        async def orphan_count(model, column) -> int:
            return int(
                await db.scalar(
                    select(func.count()).select_from(model).where(column == fixture["target_id"])
                )
                or 0
            )

        assert await orphan_count(Graph, Graph.dashboard_id) == 0
        assert await orphan_count(AggregatedData, AggregatedData.dashboard_id) == 0
        assert await orphan_count(DashboardAccess, DashboardAccess.dashboard_id) == 0
        assert await orphan_count(
            DashboardFilterValue, DashboardFilterValue.dashboard_id
        ) == 0
        assert await orphan_count(
            ProcessingConfig, ProcessingConfig.dashboard_id
        ) == 0
        assert await orphan_count(ProcessingLog, ProcessingLog.dashboard_id) == 0
        assert await orphan_count(
            IngestionBatch, IngestionBatch.dashboard_id
        ) == 0
        link_count = await db.scalar(
            select(func.count())
            .select_from(dashboard_filters)
            .where(dashboard_filters.c.dashboard_id == fixture["target_id"])
        )
        assert int(link_count or 0) == 0
        # Retained batches keep their parent-member links and frozen context.
        for batch_id, member_ids in (
            (fixture["settled_batch_id"], fixture["settled_member_ids"]),
            (fixture["inflight_batch_id"], fixture["inflight_member_ids"]),
        ):
            batch = await db.get(IngestionBatch, batch_id)
            assert batch is not None and batch.dashboard_id is None
            assert str(batch.context["dashboard_id"]) == str(fixture["target_id"])
            members = (
                await db.scalars(
                    select(IngestionBatchMember).where(
                        IngestionBatchMember.batch_id == batch_id
                    )
                )
            ).all()
            assert sorted(str(member.id) for member in members) == member_ids
            assert all(str(member.batch_id) == str(batch_id) for member in members)


async def test_early_cleanup_failure_is_atomic(
    deletion_fixture, authenticated_client, async_session_maker, monkeypatch
) -> None:
    """AC06: a failure before cleanup rolls parent, logs, batches and globals back."""
    fixture = await deletion_fixture("atomic")
    await _as_user(authenticated_client, async_session_maker, fixture["non_admin_id"])
    before = await _snapshot(async_session_maker, fixture)

    async def boom(self, captured, db):
        raise RuntimeError("t196 injected early cleanup failure")

    monkeypatch.setattr(ManagedDashboardGuard, "cleanup_owned_globals", boom)
    response = await authenticated_client.delete(f"/dashboards/{fixture['target_id']}")

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    assert "INTERNAL_ERROR" in response.text
    after = await _snapshot(async_session_maker, fixture)
    assert after == before


async def test_unmanaged_delete_retains_plain_globals(
    authenticated_client, async_session_maker
) -> None:
    """AC08: an unmanaged dashboard removes its link but keeps filter and layout."""
    async with async_session_maker() as db:
        owner = await _make_user(db, role=UserRole.ADMIN)
        layout = Layout(name=f"plain-layout-{uuid4().hex[:8]}", definition={})
        filter_obj = Filter(
            name=f"plain_filter_{uuid4().hex[:8]}", type="select", config={}
        )
        db.add_all([layout, filter_obj])
        await db.flush()
        dashboard = Dashboard(
            name=f"plain-{uuid4().hex[:8]}",
            created_by=owner.id,
            config={"graph_types": ["bar"]},
            layout_id=layout.id,
        )
        db.add(dashboard)
        await db.flush()
        await db.execute(
            insert(dashboard_filters).values(
                dashboard_id=dashboard.id, filter_id=filter_obj.id
            )
        )
        dashboard_id, filter_id, layout_id = dashboard.id, filter_obj.id, layout.id
        await db.commit()

    try:
        response = await authenticated_client.delete(f"/dashboards/{dashboard_id}")
        assert response.status_code == status.HTTP_204_NO_CONTENT, response.text

        async with async_session_maker() as db:
            assert await db.get(Dashboard, dashboard_id) is None
            assert await db.get(Filter, filter_id) is not None
            assert await db.get(Layout, layout_id) is not None
            assert int(
                await db.scalar(
                    select(func.count())
                    .select_from(dashboard_filters)
                    .where(dashboard_filters.c.dashboard_id == dashboard_id)
                )
                or 0
            ) == 0

        missing = await authenticated_client.delete(f"/dashboards/{uuid4()}")
        assert missing.status_code == status.HTTP_404_NOT_FOUND
    finally:
        async with async_session_maker() as db:
            await db.execute(delete(Dashboard).where(Dashboard.id == dashboard_id))
            await db.execute(delete(Filter).where(Filter.id == filter_id))
            await db.execute(delete(Layout).where(Layout.id == layout_id))
            await db.execute(delete(User).where(User.id == owner.id))
            await db.commit()


async def test_bidirectional_fk_inventory(async_db_session) -> None:
    """AC10: live ``pg_constraint`` and ``Base.metadata`` agree in both directions."""
    result = await async_db_session.execute(
        text(
            """
            SELECT child.relname AS child_table,
                   att.attname AS child_column,
                   confatt.attname AS target_column,
                   con.confdeltype AS delete_action
            FROM pg_constraint con
            JOIN pg_class child ON child.oid = con.conrelid
            JOIN pg_class parent ON parent.oid = con.confrelid
            JOIN pg_attribute att ON att.attrelid = con.conrelid
              AND att.attnum = con.conkey[1]
            JOIN pg_attribute confatt ON confatt.attrelid = con.confrelid
              AND confatt.attnum = con.confkey[1]
            WHERE parent.relname = 'dashboards' AND con.contype = 'f'
            """
        )
    )
    live = {
        (row.child_table, row.child_column): (
            row.target_column,
            _normalized_action(row.delete_action),
        )
        for row in result
    }

    declared: dict[tuple[str, str], tuple[str, str]] = {}
    for table in Base.metadata.tables.values():
        for column in table.columns:
            for foreign_key in column.foreign_keys:
                if foreign_key.column.table.name == "dashboards":
                    declared[(table.name, column.name)] = (
                        foreign_key.column.name,
                        (foreign_key.ondelete or "").upper(),
                    )

    assert set(live) == set(declared), (live, declared)
    assert live == declared
    assert {table for table, _ in live} == set(EXPECTED_CHILD_TABLES)
    assert {table: action for (table, _), (_, action) in live.items()} == EXPECTED_CHILD_TABLES


async def test_non_admin_detached_batch_is_permission_denied(
    deletion_fixture, authenticated_client, async_session_maker
) -> None:
    """AC12: the production uploader sees PERMISSION_DENIED, and cleanup still owns it."""
    fixture = await deletion_fixture("detached")
    await _as_user(authenticated_client, async_session_maker, fixture["non_admin_id"])
    response = await authenticated_client.delete(f"/dashboards/{fixture['target_id']}")
    assert response.status_code == status.HTTP_204_NO_CONTENT, response.text

    repo = IngestionBatchRepository()
    service = IngestionBatchService(
        ManagedDashboardGuard(actor_user_id=fixture["non_admin_id"]), repo
    )
    async with async_session_maker() as db:
        with pytest.raises(AppException) as refusal:
            await service.managed_target(fixture["target_id"], db)
        assert refusal.value.code is ErrorCode.PERMISSION_DENIED
        await db.rollback()

    async with async_session_maker() as db:
        with pytest.raises(AppException) as status_refusal:
            await service.status(
                fixture["target_id"], fixture["inflight_batch_id"], db
            )
        assert status_refusal.value.code is ErrorCode.PERMISSION_DENIED
        await db.rollback()

    async with async_session_maker() as db:
        batch = await repo.get(fixture["inflight_batch_id"], db)
        assert batch is not None and batch.dashboard_id is None
        assert batch.status == IngestionBatchStatus.PREPARING
        failed = await repo.fail(
            observation(batch),
            BatchFailure(code=ErrorCode.PERMISSION_DENIED, detail="Insufficient permission"),
            db,
        )
        assert failed is True
        await db.commit()

    async with async_session_maker() as db:
        batch = await db.get(IngestionBatch, fixture["inflight_batch_id"])
        assert batch is not None
        assert batch.status == IngestionBatchStatus.FAILED
        assert batch.dashboard_id is None
        assert batch.execution_token is None
        candidates = await repo.cleanup_candidates(db, limit=50)
        assert fixture["inflight_batch_id"] in {candidate.id for candidate in candidates}
