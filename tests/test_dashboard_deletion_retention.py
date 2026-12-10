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
* deleting a bound filter or a referenced layout is one Core statement that
  loads no related table; the deployed cascade / ``SET NULL`` action still
  removes the link or clears the reference;
* the deployed foreign keys and ``Base.metadata`` agree in both directions;
* retained ingestion batches are detached, not orphaned;
* a non-admin uploader of a detached in-flight batch sees ``PERMISSION_DENIED``.
"""

import re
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
from mkobi.db.repositories.filter_repo import FilterRepository
from mkobi.db.repositories.graph_repo import GraphRepository
from mkobi.db.repositories.ingestion_batch_repo import IngestionBatchRepository
from mkobi.db.repositories.layout_repo import LayoutRepository
from mkobi.models.dashboard_package import DashboardPackageApplyRequest
from mkobi.models.enums import (
    DashboardPermission,
    ErrorCode,
    FilterType,
    GraphType,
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

#: Row counts per related table for the globals-delete profiles below.
SEEDED_CHILD_COUNTS = {
    "graphs": 1,
    "aggregated_data": ROWS_PER_GRAPH,
    "processing_logs": 1,
    "dashboard_filter_values": 1,
    "processing_configs": 1,
    "dashboard_access": 1,
}

#: Whole-request statement ceiling measured on the composite fixture
#: (3 graphs, 150 rows, 4 owned filters, 1 owned layout, populated sibling). One
#: statement per runtime id plus two deletes plus the fixed auth/lock/cleanup
#: statements. A hidden ``synchronize_session='fetch'`` SELECT or a re-introduced
#: eager load pushes the count past this value. Re-measured at 24 on the shipped
#: tree: 4 filter selects, 4 shared-filter reads, 3 filter deletes, 1 layout read,
#: 2 deletes and 9 fixed auth/lock statements. No statement in the delete path
#: reads a runtime graph id, so the 4-to-1 collapse does not move this count; the
#: previous 25 was a stale measurement (the delete path and this fixture are
#: byte-identical from the batch base). The earlier value was 31, which included
#: the flush-time ``Filter.dashboards`` cascade load for each owned filter.
STATEMENT_CEILING = 24

#: Tables that hold only the retained aggregate volume or a delete cascade's
#: materialised children. No statement after the advisory lock may read one.
#: ``dashboard_filters``, ``dashboard_access`` and ``users`` are deliberately
#: absent: the ownership guard reads one ``dashboard_filters.dashboard_id``
#: scalar and authorization reads one permission or role scalar. Those are
#: identifier/permission reads, not cascade loads; a statement that loads
#: dashboards *through* them is rejected by the ``dashboards`` table-set check.
RETAINED_TABLES = frozenset({
    "aggregated_data",
    "dashboard_filter_values",
    "graphs",
    "ingestion_batch_members",
    "ingestion_batches",
    "processing_configs",
    "processing_logs",
})

FK_DELETE_ACTIONS = {
    b"c": "CASCADE",
    b"n": "SET NULL",
    b"a": "NO ACTION",
    b"r": "RESTRICT",
}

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

        self._remove = lambda: event.remove(
            self.connection, "before_cursor_execute", _record
        )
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


#: ``FROM`` clause of a normalised statement, up to the next clause keyword.
_FROM_CLAUSE = re.compile(
    r"\bfrom\b(.*?)(?:\bwhere\b|\bgroup\b|\border\b|\blimit\b|\bfor\b|\bunion\b|$)"
)
#: A bare identifier: not a column reference (``dashboards.id``) and not the
#: tail of one, so only relation names in the clause remain.
_TABLE_TOKEN = re.compile(r"(?<![.\w])([a-z_][a-z0-9_]*)(?![\w.])")
#: ``_Recorder`` sees the raw statement, so aliases still carry SQLAlchemy's
#: ``_1`` suffix.
_ALIAS_SUFFIX = re.compile(r"_\d+$")
_CLAUSE_KEYWORDS = frozenset({
    "and",
    "as",
    "cross",
    "distinct",
    "full",
    "inner",
    "join",
    "lateral",
    "left",
    "natural",
    "on",
    "only",
    "or",
    "outer",
    "right",
    "using",
})


def _read_tables(statement: str) -> set[str]:
    """Relation names a statement reads in its ``FROM`` clause, aliases removed.

    The trace is raw SQL, so the table set is the only alias-proof way to say
    which relations a statement touches. A substring match such as
    ``" from dashboards"`` cannot see a comma-join (``FROM dashboards,
    dashboard_filters``) or a reordered selectin rendering, which is how a
    cascade load slipped past this contract once already.
    """
    match = _FROM_CLAUSE.search(" ".join(statement.lower().split()))
    if match is None:
        return set()
    clause = match.group(1).replace(",", " ")
    return {
        _ALIAS_SUFFIX.sub("", token) for token in _TABLE_TOKEN.findall(clause)
    } - _CLAUSE_KEYWORDS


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

    db.add_all([
        AggregatedData(
            dashboard_id=target_id,
            graph_id=graph_id,
            dims={"category": f"{tag}-{index}"},
            metrics={"value": index},
        )
        for graph_id in kept_graphs
        for index in range(ROWS_PER_GRAPH)
    ])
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
        db=db,
        user_id=non_admin.id,
        dashboard_id=target_id,
        permission=DashboardPermission.ADMIN,
    )
    await access.grant_access(
        db=db,
        user_id=viewer.id,
        dashboard_id=target_id,
        permission=DashboardPermission.VIEW,
    )

    settled_batch = await _add_batch(
        db,
        dashboard_id=target_id,
        uploader_id=non_admin.id,
        status=IngestionBatchStatus.COMPLETED,
        cleanup_status=IngestionCleanupStatus.PENDING,
        in_flight=False,
        tag=f"{tag}-settled",
    )
    inflight_batch = await _add_batch(
        db,
        dashboard_id=target_id,
        uploader_id=non_admin.id,
        status=IngestionBatchStatus.PREPARING,
        cleanup_status=IngestionCleanupStatus.PENDING,
        in_flight=True,
        tag=f"{tag}-inflight",
    )
    settled_members = sorted(
        str(value)
        for value in (
            await db.scalars(
                select(IngestionBatchMember.id).where(
                    IngestionBatchMember.batch_id == settled_batch
                )
            )
        ).all()
    )
    inflight_members = sorted(
        str(value)
        for value in (
            await db.scalars(
                select(IngestionBatchMember.id).where(
                    IngestionBatchMember.batch_id == inflight_batch
                )
            )
        ).all()
    )

    sibling = await DashboardService(
        DashboardRepository(),
        AccessRepository(),
        guard=ManagedDashboardGuard(actor_user_id=actor.id),
    ).create_dashboard(
        name=f"{tag}-sibling-{uuid4().hex[:6]}",
        config={"graph_types": ["bar"]},
        owner_id=actor.id,
        db=db,
    )
    sibling_id = sibling.id
    sibling_graph = await GraphService(GraphRepository()).create(
        GraphCreate(
            name="Sibling Graph",
            type="bar",
            dashboard_id=sibling_id,
            config={"title": "Sibling"},
            dimensions=["category"],
            metrics=["value"],
        ),
        db=db,
    )
    db.add_all([
        AggregatedData(
            dashboard_id=sibling_id,
            graph_id=sibling_graph.id,
            dims={"category": f"sibling-{index}"},
            metrics={"value": index},
        )
        for index in range(4)
    ])
    db.add(
        ProcessingLog(
            id=uuid4(),
            dashboard_id=sibling_id,
            status=ProcessingStatus.COMPLETED,
            message=f"{tag} sibling log",
            started_at=datetime.now(UTC) - timedelta(minutes=5),
            finished_at=datetime.now(UTC) - timedelta(minutes=4),
        )
    )
    sibling_batch = await _add_batch(
        db,
        dashboard_id=sibling_id,
        uploader_id=actor.id,
        status=IngestionBatchStatus.COMPLETED,
        cleanup_status=IngestionCleanupStatus.COMPLETED,
        in_flight=False,
        tag=f"{tag}-sibling",
    )
    # The sibling references one owned filter and the owned layout.
    await db.execute(
        update(Dashboard)
        .where(Dashboard.id == sibling_id)
        .values(layout_id=owned_layout)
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
            delete(IngestionBatchMember).where(
                IngestionBatchMember.batch_id.in_(batch_ids)
            )
        )
        await db.execute(delete(IngestionBatch).where(IngestionBatch.id.in_(batch_ids)))
        await db.execute(delete(Dashboard).where(Dashboard.id.in_([target, sibling])))
        await db.execute(
            delete(ProcessingLog).where(
                ProcessingLog.message.like(f"%{fixture['tag']} %")
            )
        )
        await db.execute(
            delete(Filter).where(Filter.id.in_(fixture["owned_filter_ids"]))
        )
        await db.execute(delete(Layout).where(Layout.id == fixture["owned_layout_id"]))
        await db.execute(
            delete(User).where(
                User.id.in_([
                    fixture["actor_id"],
                    fixture["non_admin_id"],
                    fixture["viewer_id"],
                ])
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
                    await db.scalar(
                        select(Dashboard.layout_id).where(Dashboard.id == sibling)
                    )
                ),
            },
            "graphs": {
                "target": await count(Graph, Graph.dashboard_id == target),
                "sibling_ids": await ids(Graph.id, Graph.dashboard_id == sibling),
            },
            "aggregated_data": {
                "target": await count(
                    AggregatedData, AggregatedData.dashboard_id == target
                ),
                "sibling_ids": await ids(
                    AggregatedData.id, AggregatedData.dashboard_id == sibling
                ),
            },
            "dashboard_access": {
                "target": await count(
                    DashboardAccess, DashboardAccess.dashboard_id == target
                ),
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
                "owned_present": await db.get(Layout, fixture["owned_layout_id"])
                is not None,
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
    deletes = [
        statement for statement in statements if statement.lower().startswith("delete")
    ]
    assert len(deletes) == 5, deletes
    assert deletes[0].startswith(
        "DELETE FROM processing_logs WHERE processing_logs.dashboard_id ="
    ), deletes
    assert deletes[1].startswith("DELETE FROM dashboards WHERE dashboards.id ="), (
        deletes
    )
    for statement in deletes[2:]:
        assert statement.startswith(
            "DELETE FROM filters WHERE filters.id ="
        ) or statement.startswith("DELETE FROM layouts WHERE layouts.id ="), statement
    for forbidden in (
        "DELETE FROM aggregated_data",
        "DELETE FROM graphs",
        "DELETE FROM dashboard_access",
        "DELETE FROM dashboard_filters",
        "DELETE FROM dashboard_filter_values",
        "DELETE FROM processing_configs",
    ):
        assert not any(statement.startswith(forbidden) for statement in statements), (
            statements
        )

    # AC01: no statement after the advisory lock reads the retained aggregate
    # volume, and every statement that reads ``dashboards`` reads that table
    # alone. The table set, not a substring, is the assertion: the filter delete
    # used to emit ``FROM dashboards, dashboard_filters`` (the unit-of-work
    # cascade load) and the baseline selectin rendering loaded dashboards through
    # ``FROM filters AS filters_1 JOIN ... JOIN dashboards``; both pass a
    # ``" from dashboards"`` check and neither is bounded.
    lock_index = _find(statements, "pg_advisory_xact_lock")
    after_lock = statements[lock_index + 1 :]
    selects = [
        statement for statement in after_lock if statement.lower().startswith("select")
    ]
    for statement in selects:
        tables = _read_tables(statement)
        assert not (tables & RETAINED_TABLES), statement
        if "dashboards" in tables:
            assert tables == {"dashboards"}, statement
    dashboard_reads = [
        statement for statement in selects if "dashboards" in _read_tables(statement)
    ]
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
    window = statements[lock_index + 1 : first_delete]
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
        if (
            "from processing_logs" in lowered
            or "from dashboard_filter_values" in lowered
        ):
            assert " in (" not in lowered, statement
    assert (
        sum(
            1
            for statement in window
            if "dashboard_access.permission" in statement.lower()
        )
        == 2
    ), window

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
    assert (
        after["ingestion_batches"]["settled_context"]
        == before["ingestion_batches"]["settled_context"]
    )
    assert (
        after["ingestion_batches"]["inflight_context"]
        == before["ingestion_batches"]["inflight_context"]
    )
    assert after["ingestion_batch_members"] == before["ingestion_batch_members"]

    # AC05: the sibling keeps one owned filter and the owned layout alive; the
    # other three owned filters are removed.
    assert after["filters"]["owned_present"] == [str(fixture["shared_filter_id"])]
    assert after["layouts"]["owned_present"] is True
    assert after["layouts"]["owned_referencing_dashboards"] == [
        str(fixture["sibling_id"])
    ]
    # AC04: the sibling itself is untouched row for row.
    assert _sibling_snapshot(after) == _sibling_snapshot(before)

    # AC11: no child row anywhere still references the deleted id.
    async with async_session_maker() as db:

        async def orphan_count(model, column) -> int:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(column == fixture["target_id"])
                )
                or 0
            )

        assert await orphan_count(Graph, Graph.dashboard_id) == 0
        assert await orphan_count(AggregatedData, AggregatedData.dashboard_id) == 0
        assert await orphan_count(DashboardAccess, DashboardAccess.dashboard_id) == 0
        assert (
            await orphan_count(DashboardFilterValue, DashboardFilterValue.dashboard_id)
            == 0
        )
        assert await orphan_count(ProcessingConfig, ProcessingConfig.dashboard_id) == 0
        assert await orphan_count(ProcessingLog, ProcessingLog.dashboard_id) == 0
        assert await orphan_count(IngestionBatch, IngestionBatch.dashboard_id) == 0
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


async def _seed_delete_target(db, *, tag: str) -> dict:
    """A dashboard rich in children, with a bound filter and a referenced layout.

    The children matter: a cascade load of ``Filter.dashboards`` or
    ``Layout.dashboards`` re-fires the dashboard's nested ``selectin``
    relationships and materialises them, so their presence is what makes the
    statement profile of a globals delete meaningful.
    """
    owner = await _make_user(db, role=UserRole.ADMIN)
    suffix = uuid4().hex[:8]
    now = datetime.now(UTC)
    layout = Layout(name=f"{tag}-layout-{suffix}", definition={"grid": []})
    filter_obj = Filter(
        name=f"{tag}_filter_{suffix}", type=FilterType.SELECT, config={}
    )
    db.add_all([layout, filter_obj])
    await db.flush()
    dashboard = Dashboard(
        name=f"{tag}-{suffix}",
        created_by=owner.id,
        config={"graph_types": ["bar"]},
        layout_id=layout.id,
    )
    db.add(dashboard)
    await db.flush()
    graph = Graph(
        id=uuid4(),
        dashboard_id=dashboard.id,
        name=f"{tag}-graph",
        type=GraphType.BAR,
        config={"title": tag},
        dimensions=["category"],
        metrics=["value"],
    )
    db.add(graph)
    await db.flush()
    db.add_all([
        AggregatedData(
            dashboard_id=dashboard.id,
            graph_id=graph.id,
            dims={"category": f"{tag}-{index}"},
            metrics={"value": index},
        )
        for index in range(ROWS_PER_GRAPH)
    ])
    db.add(
        ProcessingLog(
            id=uuid4(),
            dashboard_id=dashboard.id,
            status=ProcessingStatus.COMPLETED,
            message=f"{tag} deletion profile log",
            started_at=now - timedelta(minutes=2),
            finished_at=now - timedelta(minutes=1),
        )
    )
    db.add(
        DashboardFilterValue(
            dashboard_id=dashboard.id, filter_name=f"{tag}-f", filter_value="v"
        )
    )
    db.add(ProcessingConfig(dashboard_id=dashboard.id, settings={}))
    db.add(
        DashboardAccess(
            user_id=owner.id,
            dashboard_id=dashboard.id,
            permission=DashboardPermission.ADMIN,
        )
    )
    await db.execute(
        insert(dashboard_filters).values(
            dashboard_id=dashboard.id, filter_id=filter_obj.id
        )
    )
    seeded = {
        "owner_id": owner.id,
        "dashboard_id": dashboard.id,
        "filter_id": filter_obj.id,
        "layout_id": layout.id,
    }
    await db.commit()
    return seeded


async def _cleanup_delete_target(maker, seeded: dict) -> None:
    """Remove the seeded dashboard (cascading its children) and the globals."""
    async with maker() as db:
        await db.execute(
            delete(Dashboard).where(Dashboard.id == seeded["dashboard_id"])
        )
        await db.execute(delete(Filter).where(Filter.id == seeded["filter_id"]))
        await db.execute(delete(Layout).where(Layout.id == seeded["layout_id"]))
        await db.execute(delete(User).where(User.id == seeded["owner_id"]))
        await db.commit()


async def _child_counts(maker, dashboard_id: UUID) -> dict[str, int]:
    """Row counts per related table, read as scalars (no ORM relationship).

    The counts use scalar ``COUNT(*)`` selects so the assertion itself cannot
    load a relationship and mask what the delete did.
    """
    async with maker() as db:

        async def count(model, column) -> int:
            return int(
                await db.scalar(
                    select(func.count())
                    .select_from(model)
                    .where(column == dashboard_id)
                )
                or 0
            )

        return {
            "graphs": await count(Graph, Graph.dashboard_id),
            "aggregated_data": await count(AggregatedData, AggregatedData.dashboard_id),
            "processing_logs": await count(ProcessingLog, ProcessingLog.dashboard_id),
            "dashboard_filter_values": await count(
                DashboardFilterValue, DashboardFilterValue.dashboard_id
            ),
            "processing_configs": await count(
                ProcessingConfig, ProcessingConfig.dashboard_id
            ),
            "dashboard_access": await count(
                DashboardAccess, DashboardAccess.dashboard_id
            ),
        }


async def test_bound_filter_delete_has_no_cascade_load(
    async_session_maker,
) -> None:
    """A bound filter delete is one Core statement; only the FK cascade acts."""
    async with async_session_maker() as db:
        seeded = await _seed_delete_target(db, tag="filter-profile")
    try:
        async with async_session_maker() as db:
            connection = (await db.connection()).sync_connection
            with _Recorder(connection) as recorder:
                deleted = await FilterRepository().delete(seeded["filter_id"], db)
            await db.commit()

        assert deleted is True
        # One statement: no entity read, no flush-time ``Filter.dashboards``
        # load, and therefore none of the bound dashboard's retained volume.
        assert len(recorder.sql) == 1, recorder.sql
        assert recorder.sql[0].startswith("DELETE FROM filters WHERE filters.id ="), (
            recorder.sql
        )
        assert not any(
            _read_tables(statement) & RETAINED_TABLES for statement in recorder.sql
        ), recorder.sql

        async with async_session_maker() as db:
            link_count = await db.scalar(
                select(func.count())
                .select_from(dashboard_filters)
                .where(dashboard_filters.c.filter_id == seeded["filter_id"])
            )
            filter_count = await db.scalar(
                select(func.count())
                .select_from(Filter)
                .where(Filter.id == seeded["filter_id"])
            )
            dashboard_count = await db.scalar(
                select(func.count())
                .select_from(Dashboard)
                .where(Dashboard.id == seeded["dashboard_id"])
            )
        # The deployed ``dashboard_filters.filter_id -> filters.id ON DELETE
        # CASCADE`` rule drops the link; the filter row is gone.
        assert int(link_count or 0) == 0
        assert int(filter_count or 0) == 0
        # The dashboard and every child survive: nothing cascaded from the filter.
        assert int(dashboard_count or 0) == 1
        assert (
            await _child_counts(async_session_maker, seeded["dashboard_id"])
            == SEEDED_CHILD_COUNTS
        )

        async with async_session_maker() as db:
            assert await FilterRepository().delete(seeded["filter_id"], db) is False
            await db.commit()
    finally:
        await _cleanup_delete_target(async_session_maker, seeded)


async def test_referenced_layout_delete_has_no_cascade_load(
    async_session_maker,
) -> None:
    """A referenced layout delete is one Core statement; ``SET NULL`` keeps the row."""
    async with async_session_maker() as db:
        seeded = await _seed_delete_target(db, tag="layout-profile")
    try:
        async with async_session_maker() as db:
            connection = (await db.connection()).sync_connection
            with _Recorder(connection) as recorder:
                deleted = await LayoutRepository().delete(seeded["layout_id"], db)
            await db.commit()

        assert deleted is True
        # One statement: no entity read, no flush-time ``Layout.dashboards``
        # load, and therefore none of the referencing dashboard's retained volume.
        assert len(recorder.sql) == 1, recorder.sql
        assert recorder.sql[0].startswith("DELETE FROM layouts WHERE layouts.id ="), (
            recorder.sql
        )
        assert not any(
            _read_tables(statement) & RETAINED_TABLES for statement in recorder.sql
        ), recorder.sql

        async with async_session_maker() as db:
            layout_count = await db.scalar(
                select(func.count())
                .select_from(Layout)
                .where(Layout.id == seeded["layout_id"])
            )
            dashboard_count = await db.scalar(
                select(func.count())
                .select_from(Dashboard)
                .where(Dashboard.id == seeded["dashboard_id"])
            )
            layout_reference = await db.scalar(
                select(Dashboard.layout_id).where(
                    Dashboard.id == seeded["dashboard_id"]
                )
            )
        # The deployed ``dashboards.layout_id -> layouts.id ON DELETE SET NULL``
        # rule keeps the dashboard row and only clears the reference.
        assert int(layout_count or 0) == 0
        assert int(dashboard_count or 0) == 1
        assert layout_reference is None
        assert (
            await _child_counts(async_session_maker, seeded["dashboard_id"])
            == SEEDED_CHILD_COUNTS
        )

        async with async_session_maker() as db:
            assert await LayoutRepository().delete(seeded["layout_id"], db) is False
            await db.commit()
    finally:
        await _cleanup_delete_target(async_session_maker, seeded)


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
            assert (
                int(
                    await db.scalar(
                        select(func.count())
                        .select_from(dashboard_filters)
                        .where(dashboard_filters.c.dashboard_id == dashboard_id)
                    )
                    or 0
                )
                == 0
            )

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
    assert {
        table: action for (table, _), (_, action) in live.items()
    } == EXPECTED_CHILD_TABLES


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
            await service.status(fixture["target_id"], fixture["inflight_batch_id"], db)
        assert status_refusal.value.code is ErrorCode.PERMISSION_DENIED
        await db.rollback()

    async with async_session_maker() as db:
        batch = await repo.get(fixture["inflight_batch_id"], db)
        assert batch is not None and batch.dashboard_id is None
        assert batch.status == IngestionBatchStatus.PREPARING
        failed = await repo.fail(
            observation(batch),
            BatchFailure(
                code=ErrorCode.PERMISSION_DENIED, detail="Insufficient permission"
            ),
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
        assert fixture["inflight_batch_id"] in {
            candidate.id for candidate in candidates
        }
