"""Independent arithmetic fixtures and environment wiring for managed query tests.

Every expected value in the accompanying test modules is a **literal** number
derived by hand from the source rows written here; none is obtained from the
production query builders, SQL helpers or a response. The fixture inserts
independently specified retained bases under the real Theiss graphs (via the
accepted lifecycle helpers) so the managed repository reads exactly the same
shape the processor would persist.

The module also owns the test environment: activation of the real Theiss
package, seeding of the bases, a deterministic business clock and the pytest
fixture that binds a managed query service to the test engine's snapshot factory.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, replace
from datetime import date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import event
from sqlalchemy.engine import Connection, ExecutionContext
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.models.enums import PackagePeriodPolicy
from mkobi.models.ingestion_batch import COVERAGE_KEY
from mkobi.services.dashboard_query_service import BusinessClock, DashboardQueryService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from tests.dashboard_packages import test_package_lifecycle as lifecycle

# --- Independent source rows -------------------------------------------------

# The four resource measures, in resource order. The literal arithmetic checks
# index these positions: [RtgPerSum, StandRtgPerSum, SalesRtgPerSum,
# StandSalesRtgPerSum].
MEASURES: tuple[str, ...] = (
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
)

#: The declared raw/standard duration families, in resource order.
DURATION_FAMILIES: tuple[tuple[str, str], ...] = (
    ("RtgPerSum", "StandRtgPerSum"),
    ("SalesRtgPerSum", "StandSalesRtgPerSum"),
)

AUDIENCE = "A1"
CATEGORY = "Cat"
ADVERTISER = "Adv"


@dataclass(frozen=True)
class SourceRow:
    """One independently specified retained base row.

    ``ratings`` is the four-measure rating tuple in :data:`MEASURES` order.
    ``channel`` is the canonical display channel (the derived ``channel`` field);
    ``source_channel`` is the raw television company field. The raw channel is a
    preprocessing input only, so this fixture never stores it: G10 groups by the
    derived ``channel``.
    """

    day: date
    brand: str
    duration: float
    segment: str
    channel: str
    source_channel: str
    ratings: tuple[float, float, float, float]
    ad_type: str = "T"
    distribution: str = "D"
    prime_status: str = "Prime"
    position: str = "P1"
    audience: str = AUDIENCE
    category: str = CATEGORY
    advertiser: str = ADVERTISER


# --- The three current-profile rows (independent literal source) ------------
# A on 2026-01-05, duration 10, segment1, channel C1(network) [100,50,300,90]
# A on 2026-01-12, duration 20, segment2, channel C1(internet) [150,150,200,140]
# B on 2026-01-12, duration 0, segment2, channel C2 [250,0,500,0]
#
# Each supplied profile segment is given a distinct value per row so G06 (ad
# type), G07 (distribution), G08 (prime status) and G09 (position) each resolve
# the two A rows into two segments. G08 uses the canonical ``Unknown`` label on
# one row; G09 uses a three-position 20/50/30 fixture.
CURRENT_ROWS: tuple[SourceRow, ...] = (
    SourceRow(
        day=date(2026, 1, 5),
        brand="A",
        duration=10.0,
        segment="segment1",
        channel="C1",
        source_channel="C1 (network)",
        ratings=(100.0, 50.0, 300.0, 90.0),
        ad_type="T1",
        distribution="D1",
        prime_status="Prime",
        position="20",
    ),
    SourceRow(
        day=date(2026, 1, 12),
        brand="A",
        duration=20.0,
        segment="segment2",
        channel="C1",
        source_channel="C1 (internet)",
        ratings=(150.0, 150.0, 200.0, 140.0),
        ad_type="T2",
        distribution="D2",
        prime_status="Unknown",
        position="50",
    ),
    SourceRow(
        day=date(2026, 1, 12),
        brand="B",
        duration=0.0,
        segment="segment2",
        channel="C2",
        source_channel="C2",
        ratings=(250.0, 0.0, 500.0, 0.0),
        ad_type="T2",
        distribution="D2",
        prime_status="Prime",
        position="30",
    ),
)

# --- The two prior-year rows (independent literal source) -------------------
# A on 2025-01-06 (ISO week 2) [40,10,70,35]
# B on 2025-01-06 (ISO week 2) [60,20,130,65]
PRIOR_ROWS: tuple[SourceRow, ...] = (
    SourceRow(
        day=date(2025, 1, 6),
        brand="A",
        duration=10.0,
        segment="segment1",
        channel="C1",
        source_channel="C1 (network)",
        ratings=(40.0, 10.0, 70.0, 35.0),
    ),
    SourceRow(
        day=date(2025, 1, 6),
        brand="B",
        duration=10.0,
        segment="segment1",
        channel="C2",
        source_channel="C2",
        ratings=(60.0, 20.0, 130.0, 65.0),
    ),
)


def stored_row(row: SourceRow) -> dict[str, Any]:
    """Project an independent source row into one stored base dictionary."""
    dims: dict[str, Any] = {
        "date": row.day.isoformat(),
        "audience": row.audience,
        "category": row.category,
        "advertiser": row.advertiser,
        "brand": row.brand,
        "channel": row.channel,
        "duration_seconds": row.duration,
        "ad_type": row.ad_type,
        "distribution": row.distribution,
        "prime_status": row.prime_status,
        "position": row.position,
    }
    metrics = {measure: row.ratings[index] for index, measure in enumerate(MEASURES)}
    return {"dims": dims, "metrics": metrics}


def with_ratings(
    row: SourceRow, ratings: tuple[float, float, float, float]
) -> SourceRow:
    """One source row restated with independently chosen measure values."""
    return replace(row, ratings=ratings)


def observed_row(
    row: SourceRow,
    *,
    covered: tuple[str, ...] = MEASURES,
    blank: bool = False,
    pair_sums: dict[tuple[str, str], tuple[float, float]] | None = None,
) -> dict[str, Any]:
    """Project one source row that carries the reserved coverage object.

    ``covered`` names the measures this fact observed; any other measure is
    stored as a real JSON ``null`` and counted as unobserved, exactly as a blank
    source cell is aggregated. ``blank`` drops the row's duration, modelling a
    fact whose numeric chart dimension is missing while the fact itself remains
    eligible for every chart that does not group by it.

    The object states what the worker (task 124) stores: the eligible fact once,
    the per-measure observation count, and per raw/standard family the joint
    count with the sums reduced over the *jointly* observed facts. A fact that
    observed both members stores its own values as those sums by default.
    ``pair_sums`` restates one family's ``(raw sum, standard sum)`` independently,
    which is how a test states a joint sum that differs from the marginal measure
    values a reduction could read instead.
    """
    stored = stored_row(row)
    metrics: dict[str, Any] = {}
    for measure in MEASURES:
        metrics[measure] = stored["metrics"][measure] if measure in covered else None
    pairs: dict[str, Any] = {}
    for raw, standard in DURATION_FAMILIES:
        family = (raw, standard)
        if pair_sums and family in pair_sums:
            pairs[f"{raw}__{standard}"] = {
                "joint_observed": 1,
                "raw_sum": pair_sums[family][0],
                "standard_sum": pair_sums[family][1],
            }
            continue
        joint = raw in covered and standard in covered
        pairs[f"{raw}__{standard}"] = {
            "joint_observed": 1 if joint else 0,
            "raw_sum": stored["metrics"][raw] if joint else None,
            "standard_sum": stored["metrics"][standard] if joint else None,
        }
    metrics[COVERAGE_KEY] = {
        "eligible_facts": 1,
        "measures": {
            measure: {"observed": 1 if measure in covered else 0}
            for measure in MEASURES
        },
        "pairs": pairs,
    }
    if blank:
        stored["dims"]["duration_seconds"] = None
    stored["metrics"] = metrics
    return stored


def base_rows(
    rows: tuple[SourceRow, ...] = CURRENT_ROWS + PRIOR_ROWS,
) -> list[dict[str, Any]]:
    return [stored_row(row) for row in rows]


async def insert_bases(
    db: Any,
    dashboard_id: UUID,
    graphs: dict[str, UUID],
    rows: tuple[SourceRow, ...] = CURRENT_ROWS + PRIOR_ROWS,
) -> None:
    """Insert the independent bases under every mapped graph.

    The managed repository reads one frozen mapped graph per chart; writing the
    same independent bases under each keeps every chart on the same literal
    arithmetic while still exercising the real per-chart graph dispatch. The
    caller owns the transaction and commits.
    """
    payload = base_rows(rows)
    for graph_id in graphs.values():
        for item in payload:
            db.add(
                AggregatedData(
                    dashboard_id=dashboard_id,
                    graph_id=graph_id,
                    dims=item["dims"],
                    metrics=item["metrics"],
                )
            )


def insert_observed(
    db: Any,
    dashboard_id: UUID,
    graphs: dict[str, UUID],
    payload: list[dict[str, Any]],
) -> None:
    """Insert already-projected stored rows under every mapped graph."""
    for graph_id in graphs.values():
        for item in payload:
            db.add(
                AggregatedData(
                    dashboard_id=dashboard_id,
                    graph_id=graph_id,
                    dims=item["dims"],
                    metrics=item["metrics"],
                )
            )


async def seed_observed(maker: Any, result: Any, payload: list[dict[str, Any]]) -> None:
    """Persist projected coverage rows under every mapped graph and commit."""
    async with maker() as db:
        insert_observed(
            db, result.dashboard_id, result.binding.runtime_ids.graphs, payload
        )
        await db.commit()


def chart_id_for(definition: Any, code: str) -> str:
    """Resolve a chart id by its declared ``Gnn`` code, never by UUID/title."""
    return str(next(chart.id for chart in definition.charts if chart.code == code))


def stored_graph_key_for(definition: Any, code: str) -> str:
    """Resolve the stored-graph key a chart's code shares (G01-G04 collapse)."""
    return str(
        next(
            chart.stored_graph_key for chart in definition.charts if chart.code == code
        )
    )


def entity_scope(
    *, mode: str = "brand", entities: Iterable[str] = ()
) -> dict[str, Any]:
    """A minimal V2 entity scope for requests against the packaged resource.

    The packaged Theiss resource declares ``entity_scope_v2``, so every request
    carries an explicit scope and never the legacy entity fields.
    """
    return {"dimension_mode": mode, "entity_ids": list(entities)}


def scoped_request(**kwargs: Any) -> Any:
    """Build a query request with the packaged resource's required V2 scope."""
    from mkobi.models.dashboard_query import DashboardPackageQueryRequest

    kwargs.setdefault("entity_scope", entity_scope())
    return DashboardPackageQueryRequest(**kwargs)


def charts_by_code(definition: Any) -> dict[str, Any]:
    return {chart.code: chart for chart in definition.charts}


def profile_chart_ids(definition: Any) -> list[str]:
    """The six charts that share one calendar profile year (G05-G10)."""
    return [
        chart.id
        for chart in definition.charts
        if chart.period == PackagePeriodPolicy.PROFILE_YEAR
    ]


# --- Test environment --------------------------------------------------------


class FrozenClock(BusinessClock):
    """A deterministic business clock pinned to one Podgorica date.

    The captured reference date is the independent input to G11's ISO window;
    freezing it removes the wall-clock dependency from the arithmetic checks.
    """

    def __init__(self, timezone_name: str, frozen: date) -> None:
        super().__init__(timezone_name)
        self._frozen = frozen

    def reference_date(self, instant: datetime | None = None) -> date:
        return self._frozen

    def now(self, instant: datetime | None = None) -> datetime:
        return datetime.combine(
            self._frozen, datetime.min.time(), tzinfo=ZoneInfo(self.timezone_name)
        )


def snapshot_factory(maker: Any) -> Any:
    """A REPEATABLE READ session factory over the test engine.

    Mirrors ``db.session.get_dashboard_query_session``: a fresh session whose
    connection is set to REPEATABLE READ before its first statement, rolled back
    and closed on every exit path. Injecting it keeps the service's snapshot
    contract intact while binding the connection to the test harness's engine.
    """

    @asynccontextmanager
    async def factory():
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

    return factory


def build_service(
    maker: Any, actor: UUID, *, clock: BusinessClock | None = None, **kwargs: Any
) -> DashboardQueryService:
    """A service bound to the test engine's snapshot factory and the actor."""
    guard = ManagedDashboardGuard(actor_user_id=actor)
    return DashboardQueryService(
        guard, session_factory=snapshot_factory(maker), clock=clock, **kwargs
    )


async def activated(maker: Any, actor: UUID) -> Any:
    """Activate the Theiss package and return the apply result.

    Uses the accepted lifecycle helper so activation, provisioning and the
    frozen runtime mapping are the real production path.
    """
    service = lifecycle.DashboardPackageService(
        ManagedDashboardGuard(actor_user_id=actor)
    )
    async with maker() as db:
        result = await service.apply(
            "theiss", lifecycle.DashboardPackageApplyRequest(), db
        )
        await db.commit()
        return result


async def seed_bases(
    maker: Any, result: Any, rows: tuple[Any, ...] = CURRENT_ROWS + PRIOR_ROWS
) -> None:
    """Persist the independent bases under every mapped graph and commit."""
    async with maker() as db:
        await insert_bases(
            db, result.dashboard_id, result.binding.runtime_ids.graphs, rows
        )
        await db.commit()


@dataclass(frozen=True)
class QueryRead:
    """Actual SQL and driver-reported rows transferred by a managed data read."""

    sql: str
    parameters: tuple[object, ...]
    transferred_rows: int

    def limit(self) -> int | None:
        """Read the PostgreSQL LIMIT binding from executed SQL, independently of helpers."""
        import re

        match = re.search(r"LIMIT \$(\d+)", self.sql)
        return int(self.parameters[int(match.group(1)) - 1]) if match else None


@contextmanager
def capture_query_reads(
    maker: async_sessionmaker[AsyncSession],
) -> Iterator[list[QueryRead]]:
    """Observe real SELECT transfers without consuming or modifying their results."""
    engine = maker.kw["bind"].sync_engine
    reads: list[QueryRead] = []

    def record(
        _connection: Connection,
        cursor: Any,
        statement: str,
        parameters: Any,
        _context: ExecutionContext,
        _executemany: bool,
    ) -> None:
        if "aggregated_data" in statement and statement.lstrip().lower().startswith(
            "select"
        ):
            reads.append(QueryRead(statement, tuple(parameters), cursor.rowcount))

    event.listen(engine, "after_cursor_execute", record)
    try:
        yield reads
    finally:
        event.remove(engine, "after_cursor_execute", record)


def explain_statement(read: QueryRead) -> tuple[str, dict[str, object]]:
    """One captured statement re-addressable for ``EXPLAIN`` with its own values.

    The production statement is planned exactly as the driver issued it: the
    captured text keeps every scalar cast and predicate order, and the ``$n``
    parameters become named binds for the planning call. A statement rebuilt by
    hand in a test would plan a different query, so tests assert the plan of
    what actually ran. A driver-level ``$n::TYPE`` becomes ``CAST(:pn AS TYPE)``
    because a bind followed by ``::`` is not parsed by the statement text.
    """
    import re

    sql = " ".join(read.sql.split())
    sql = re.sub(r"\$(\d+)::([A-Za-z_]+(?:\[\])?)", r"CAST(:p\1 AS \2)", sql)
    sql = re.sub(r"\$(\d+)", r":p\1", sql)
    return sql, {f"p{index}": value for index, value in enumerate(read.parameters, 1)}
