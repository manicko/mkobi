"""Managed dashboard query planning, calculation and typed assembly.

The service owns one request-wide Repeatable Read snapshot (via an injectable
session factory), re-authorizes the authenticated actor, scalar-loads the frozen
binding and data state, verifies every requested runtime graph belongs to the
dashboard, compares the expected generation and then executes all charts and
option pages in that same snapshot. Repositories count complete SQL reductions
before bounded transfer; this service derives typed shares, duration averages,
AWW and population means from complete accepted inputs. Repositories are
commit-free; the snapshot
is rolled back and closed on every path.

Business rules follow
``.ai/problems/01_theiss_real_data_dashboard_spec.md`` exactly. The service
never dispatches on a Theiss UUID or title: it dispatches on the activated
resource's chart kind/period/segment/denominator capabilities.
"""

from __future__ import annotations

import asyncio
import logging
from calendar import monthrange
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, datetime
from typing import cast
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload

from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    PackageChartDefinition,
    PackageFilterDefinition,
    chart_is_period_source,
)
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.repositories.dashboard_query_repo import (
    DashboardQueryRepository,
    FamilyRatio,
    ObservedBounds,
    ObservedBucket,
    ObservedMeasure,
    OptionVocabularyRequest,
    RowScope,
    SegmentShare,
)
from mkobi.db.session import DashboardQuerySessionOwnership, get_dashboard_query_session
from mkobi.interfaces.repository_interfaces import IDashboardQueryRepository
from mkobi.models.dashboard_package import (
    DashboardPackageBinding,
    DashboardPackageDataState,
)
from mkobi.models.dashboard_query import (
    ChartAnnotation,
    ChartObservedRange,
    ChartResult,
    ComparableYTD,
    ComparableYTDWindow,
    ComparisonLine,
    CoverageMetadata,
    DashboardMeasures,
    DashboardPackageQueryRequest,
    DashboardPackageQueryResponse,
    DashboardQueryGeneration,
    GroupIdentity,
    MeasureCoverage,
    MeasureCoverageValue,
    MeasureOption,
    OptionContextSlot,
    OptionControl,
    OptionPage,
    OptionValue,
    ProfileScatter,
    ProfileScatterPoint,
    QueryContext,
    QueryEntityScope,
    QueryOptionControl,
    QueryScope,
    QueryWeekScope,
    ScatterPoint,
    ScatterSummary,
    SelectedValueValidity,
    TypedRow,
    TypedValue,
)
from mkobi.models.enums import (
    DashboardPackageCapability,
    DashboardPermission,
    DashboardQueryAnnotationKind,
    DashboardQueryCoverage,
    DashboardQueryDimensionMode,
    DashboardQueryGroupKind,
    DashboardQueryRowStatus,
    DashboardQueryValueReason,
    ErrorCode,
    PackageChartKind,
    PackageDenominator,
    PackagePeriodPolicy,
)
from mkobi.services.dashboard_package_service import (
    _graph_projection,
    _stored_graph_local_key,
)
from mkobi.services.managed_dashboard_guard import (
    ManagedDashboardGuard,
    assert_readable_configuration,
    package_binding,
    package_data_state,
)
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)

# Period policies that share one calendar profile year.
_PROFILE_PERIODS = frozenset({PackagePeriodPolicy.PROFILE_YEAR})
_V1_ENTITY_FIELDS = frozenset({
    "category",
    "advertisers",
    "display_brands",
    "active_week_threshold",
})
_V2_MARKET_CALCULATIONS = frozenset({
    (
        PackageChartKind.STACKED_BAR,
        PackagePeriodPolicy.CALENDAR_YEAR,
        PackageDenominator.NONE,
    ),
    (
        PackageChartKind.SHARE_BAR,
        PackagePeriodPolicy.CALENDAR_YEAR,
        PackageDenominator.ELIGIBLE_YEAR,
    ),
    (
        PackageChartKind.BAR_LINE,
        PackagePeriodPolicy.ISO_WEEK_PREVIOUS_YEAR,
        PackageDenominator.NONE,
    ),
})
_V2_PROFILE_SHARE_SEGMENTS = frozenset({
    "ad_type",
    "distribution",
    "prime_status",
    "position",
    "channel",
})
# The four distinct rating measures, in resource order.
_DURATION_SCALE_DEFAULT = 20.0

# Task 374: the request slots an option context can read, per package shape. A
# V2 request carries ``entity_scope`` and refuses the legacy entity fields; a V1
# request has no entity scope. ``_option_context_slots`` probes exactly these
# candidates and publishes the subset that moves the executed read.
_OPTION_CONTEXT_SLOTS_V2 = (
    OptionContextSlot.AUDIENCE,
    OptionContextSlot.CATEGORY_IDS,
    OptionContextSlot.DATE_INTERVAL,
    OptionContextSlot.DIMENSION_MODE,
    OptionContextSlot.ENTITY_IDS,
    OptionContextSlot.MEASURE,
    OptionContextSlot.PROFILE_YEAR,
)
_OPTION_CONTEXT_SLOTS_V1 = (
    OptionContextSlot.AUDIENCE,
    OptionContextSlot.CATEGORY,
    OptionContextSlot.ADVERTISERS,
    OptionContextSlot.DISPLAY_BRANDS,
    OptionContextSlot.DATE_INTERVAL,
    OptionContextSlot.MEASURE,
    OptionContextSlot.PROFILE_YEAR,
)
# Two distinct sentinel values per probed slot, so changing a slot always changes
# the rendered predicate when the predicate reads it.
_PROBE_DATE_A = date(2001, 1, 1)
_PROBE_DATE_B = date(2002, 2, 2)
_PROBE_DATE_C = date(2001, 12, 31)
_PROBE_DATE_D = date(2002, 12, 30)
_PROBE_YEAR_A = 2001
_PROBE_YEAR_B = 2002

# PostgreSQL SQLSTATE for a cancelled statement (``query_canceled``). The
# transaction-local ``statement_timeout`` aborts a running query with exactly
# this SQLSTATE, and only this code means the managed snapshot exceeded its
# bounded time budget.
_QUERY_CANCELED_SQLSTATE = "57014"

_SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]
_work_deadline: ContextVar[float | None] = ContextVar(
    "managed_query_work_deadline", default=None
)


class _QueryDeadlineExceeded(TimeoutError):
    """Only the managed operation's own deadline or teardown grace expired."""


# --- Metric coverage --------------------------------------------------------
#
# A stored aggregate states, beside its measures, how many facts observed them
# (the reserved ``__mkobi_coverage`` object). A chart reports that evidence as
# ``metric_coverage`` whenever the reduction that fed it read covered rows. A
# legacy binding stores no such object, so its buckets carry no such evidence and
# its charts keep exactly the pre-coverage payload.


@dataclass(frozen=True)
class _ScopeCensus:
    """A chart scope's source-fact population and coverage state.

    ``facts`` and ``covered_facts`` are **source facts** summed from the stored
    ``__mkobi_coverage.eligible_facts``, the same unit as every chart count and
    as task 124's own coverage object. ``store_covered`` states whether the
    store holds any covered row at all, which is what a chart that read nothing
    needs in order to keep the three states total.
    """

    facts: int
    covered_facts: int
    store_covered: bool
    observed: int | None = None
    observed_start: date | None = None
    observed_end: date | None = None

    @property
    def store_is_legacy(self) -> bool:
        """Whether this scope read no covered row, so its payload stays legacy."""
        return not self.store_covered


async def _census(
    repository: IDashboardQueryRepository,
    graph_id: UUID,
    dashboard_id: UUID,
    scope: RowScope,
    db: AsyncSession,
) -> _ScopeCensus:
    """The source-fact census of a chart's own frozen scope.

    The population is read with the chart's full scope predicate (audience,
    category, advertisers, entity selection and profile year), so it is the
    same population the chart's buckets are drawn from and the denominator of
    "N of M facts observed" always describes the chart the user is looking at.
    The same statement carries the scope's inclusive observed dates.
    """
    (
        facts,
        covered_facts,
        store_covered,
        observed,
        bounds,
    ) = await repository.scope_census(
        graph_id,
        dashboard_id,
        scope,
        db,
    )
    return _ScopeCensus(
        facts=facts,
        covered_facts=covered_facts,
        store_covered=store_covered,
        observed=observed,
        observed_start=bounds.start,
        observed_end=bounds.end,
    )


async def _bucket_facts(
    repository: IDashboardQueryRepository,
    graph_id: UUID,
    dashboard_id: UUID,
    scope: RowScope,
    buckets: Sequence[ObservedBucket],
    db: AsyncSession,
) -> _ChartFacts:
    """The coverage of a chart whose own reduction states each bucket's facts.

    The annual and weekly relations group the chart's **whole** scope by their
    display keys and carry every bucket's ``sum(eligible_facts)``, read under the
    same ``row_conditions`` the census statement applies. Every stored row of the
    scope therefore lands in exactly one bucket, so summing the buckets states the
    population the census summed -- obtained from the execution the chart had
    already performed instead of a second scan of the same rows. A bucket's
    ``available`` is its own ``bool_or(row_covered)``, so any available bucket
    means the chart's rows carry coverage and the chart is covered.

    An empty bucket list cannot answer whether the *store* carries coverage at
    all: no row was folded, so neither the population nor the coverage state has
    a witness, and "covered store over an empty window" would collapse into "no
    rows at all". Derivation is blind exactly there, which is why the chart keeps
    the bounded ``_graph_is_covered`` probe behind the census statement for that
    one case instead of claiming a state the reduction never saw.
    """
    if not buckets:
        return _ChartFacts(
            (), await _census(repository, graph_id, dashboard_id, scope, db)
        )
    facts = sum(bucket.facts for bucket in buckets)
    return _ChartFacts(
        tuple(buckets),
        _ScopeCensus(
            facts=facts,
            # One bucket can fold covered and legacy rows together, so the part
            # carried by covered rows is not separable at bucket grain. Nothing
            # reads this field (audit F-17), and it must not earn a statement of
            # its own, so it states the population of the covering buckets.
            covered_facts=sum(bucket.facts for bucket in buckets if bucket.available),
            store_covered=any(bucket.available for bucket in buckets),
        ),
        scoped_population=facts,
    )


@dataclass(frozen=True)
class _ChartFacts:
    """What one chart read, all in the ``__mkobi_coverage`` source-fact unit.

    ``scoped_population`` overrides the census when the chart's reduction can
    state its own population more precisely than a second query can: the
    entity-dimension scatter sums the selected entities' ``eligible_facts`` from
    the rows it already read, which is the exact numerator's population, and the
    annual and weekly families sum their own buckets' facts, which is the whole
    scoped population under their grouping keys.
    """

    buckets: tuple[ObservedBucket, ...]
    census: _ScopeCensus
    observed_total: int | None = None
    scoped_population: int | None = None

    @property
    def covered(self) -> bool:
        """Whether the chart has any coverage evidence to report at all.

        The store's own coverage decides, so the states are total: a scope with
        no stored row is legacy (nothing was read), a scope whose rows are all
        legacy is legacy, and a covered store is covered even when the chart's
        own window reads no row.
        """
        return not self.census.store_is_legacy

    @property
    def observed(self) -> list[int]:
        """Source facts that carried the measure.

        Per bucket when the chart produced buckets, otherwise the chart-wide
        count a reduction that does not fold buckets per fact reports.
        """
        if self.observed_total is not None:
            return [self.observed_total]
        return [bucket.measure.facts for bucket in self.buckets]

    @property
    def population(self) -> int:
        """The chart's source-fact population: every fact in the chart's scope.

        This is the same unit as the stored ``eligible_facts``. It is the
        denominator of "N of M facts observed", so it never depends on how many
        chart rows the reduction happens to render, and a reduction that knows
        its own exact population (the entity scatter) states it here.
        """
        if self.scoped_population is not None:
            return self.scoped_population
        return self.census.facts

    @property
    def measured(self) -> int:
        """Source facts the chart's reductions actually read."""
        return sum(bucket.measured for bucket in self.buckets)


def _measure_coverage(
    measure: str,
    facts: _ChartFacts,
    *,
    relevant_facts: int | None = None,
    missing_dimension_facts: int = 0,
    ratio_observed_weeks: int | None = None,
    measured_facts: int | None = None,
) -> MeasureCoverage | None:
    """The per-measure evidence of one chart, or ``None`` for a legacy store.

    The counts are all **source facts**: the numerator is the number of facts
    that carried the measure and the denominator the chart's whole population,
    both summed from the stored ``eligible_facts`` / ``measures[m].observed``.
    A measure no fact observed is unavailable with ``NO_DATA``; the population
    that scope read is still reported beside it.

    ``measured_facts`` is stated in the same **source-fact** unit: the facts the
    reduction actually read. The entity-dimension scatter passes the source-fact
    population behind its **emitted** points (the selected entities that are
    actually plotted), so a limited response with no point states 0 while the
    scoped population and observation counts stay stated; the drawable point
    count is reported separately as the chart's row count.
    """
    if not facts.covered:
        return None
    count = sum(facts.observed)
    return MeasureCoverage(
        observed_facts=facts.population,
        applicable_facts=facts.population if relevant_facts is None else relevant_facts,
        measured_facts=facts.measured if measured_facts is None else measured_facts,
        missing_dimension_facts=missing_dimension_facts,
        ratio_observed_weeks=ratio_observed_weeks,
        measures={measure: MeasureCoverageValue(observed=count, available=count > 0)},
        unavailable_reason=(None if count > 0 else DashboardQueryValueReason.NO_DATA),
    )


def _census_coverage(
    measure: str,
    census: _ScopeCensus,
    *,
    missing_dimension_facts: int = 0,
) -> MeasureCoverage | None:
    """Coverage a refused chart states from its census alone.

    The chart was refused before its bounded fetch, so it states the census
    population and the facts its segment dimension could place, and no bucket.
    The status guard keeps a refusal from ever being read as a completion.
    """
    applicable = max(census.facts - missing_dimension_facts, 0)
    return _measure_coverage(
        measure,
        _ChartFacts((), census, observed_total=census.observed),
        relevant_facts=applicable,
        missing_dimension_facts=missing_dimension_facts,
        measured_facts=applicable,
    )


def _observed_value(total: ObservedMeasure) -> TypedValue:
    """A bucket total.

    A null-aware observation (``observed`` not ``None``) is unavailable with
    ``NO_DATA`` when it counted no observation, which is never a zero. A legacy
    bucket keeps the value-only rule: a stored zero is served as zero.
    """
    if total.facts == 0 and not total.legacy:
        return TypedValue.unavailable(DashboardQueryValueReason.NO_DATA)
    return TypedValue.of(total.value)


def _family_bucket(ratio: FamilyRatio) -> ObservedBucket:
    """One duration profile group: its source facts and the pair's joint count."""
    # G05 semantics: the bucket's observation is the stored family pair's joint
    # count, so the chart's ``measures[m].observed`` states the facts that
    # observed *both* raw/standard members on the graph's own dimension key
    # (which includes ``duration_seconds`` for G05 ``duration-mix``). It is never
    # a per-measure marginal: a fact that observed only one member is a marginal
    # observation but not a joint one, so ``observed`` may be legitimately below
    # the marginal count for the selected measure.
    return ObservedBucket(
        facts=ratio.facts,
        available=ratio.raw.observed is not None,
        measure=ObservedMeasure(value=ratio.raw.value, observed=ratio.joint_facts),
    )


def _family_average(ratio: FamilyRatio, scale: float) -> TypedValue:
    """The duration average over facts that observed both family members.

    The ratio reads the jointly observed sums when the group carries coverage,
    so a fact that observed neither member, or only one, neither contributes to
    the ratio nor stands in for a missing observation. Its zero-denominator rule
    is unchanged: a zero raw denominator is still unavailable.
    """
    raw_total = ratio.joint_raw if ratio.raw.observed is not None else ratio.raw.value
    standard_total = (
        ratio.joint_standard
        if ratio.standard.observed is not None
        else ratio.standard.value
    )
    if raw_total:
        return TypedValue.of(scale * (standard_total or 0.0) / raw_total)
    return TypedValue.unavailable(DashboardQueryValueReason.ZERO_DENOMINATOR)


def _scatter_coverage(
    measure: str,
    entities: Sequence[tuple[str, float, int, int, int, int]],
    census: _ScopeCensus,
    *,
    scoped_facts: int,
) -> MeasureCoverage | None:
    """Coverage of one observed profile scatter chart.

    The chart plots one point per rated entity, but its coverage is stated in the
    common **source-fact** unit: ``observed_facts`` and ``applicable_facts`` are
    ``scoped_facts`` — the source-fact population of the **selected** entities,
    unrated ones included — the measure's own observation count is the summed
    stored observed counts of the selected measure, and ``measured_facts`` is the
    source-fact population behind the **emitted** points (the selected entities
    that are actually plotted). ``ratio_observed_weeks`` reports the summed
    **rated** weeks of those points, so the drawable point count stays a separate
    ``true_row_count`` rather than a fact count.

    Numerator and denominator therefore describe the same scope: a selected
    entity that never observed the measure adds to its population and to nothing
    else, exactly as the rendered "N of M facts observed" sentence reads. A
    limited response emits no point, so ``measured_facts`` is zero while the
    scoped population and observation counts stay stated.
    """
    if not census.store_covered:
        return None
    rated_weeks = sum(entity[3] for entity in entities)
    observed_facts = sum(entity[4] for entity in entities)
    measured_facts = sum(entity[5] for entity in entities)
    return _measure_coverage(
        measure,
        _ChartFacts(
            buckets=(),
            census=census,
            observed_total=observed_facts,
            scoped_population=scoped_facts,
        ),
        relevant_facts=scoped_facts,
        ratio_observed_weeks=rated_weeks,
        measured_facts=measured_facts,
    )


def _weekly_scatter_coverage(
    measure: str,
    counts: Sequence[tuple[str, str | None, int, int]],
    census: _ScopeCensus,
    observed_facts: int,
) -> MeasureCoverage | None:
    """Source-fact coverage of the weekly-weight scatter chart.

    Numerator and denominator are the source facts of the same current and prior
    weekly windows the pooled points are drawn from: ``observed_facts`` is the
    summed stored observation count of the selected measure over those windows and
    ``census`` is their source-fact population, so "N of M facts observed"
    describes exactly the facts the weekly calculations read. ``counts`` is one
    display group's (observed weeks, rating weeks) per window, reported separately
    so a week observed without the selected rating stays visible.
    """
    if not census.store_covered:
        return None
    return _measure_coverage(
        measure,
        _ChartFacts(
            (),
            census,
            observed_total=observed_facts,
            scoped_population=census.facts,
        ),
        relevant_facts=census.facts,
        ratio_observed_weeks=sum(entry[3] for entry in counts),
        measured_facts=census.facts,
    )


async def _assembly_checkpoint(index: int = 0) -> None:
    """Yield between bounded chunks and reject overdue synchronous assembly."""
    if index % 128:
        return
    deadline = _work_deadline.get()
    if deadline is not None and asyncio.get_running_loop().time() >= deadline:
        raise _QueryDeadlineExceeded
    await asyncio.sleep(0)
    if deadline is not None and asyncio.get_running_loop().time() >= deadline:
        raise _QueryDeadlineExceeded


class BusinessClock:
    """A timezone-aware server clock captured once per request.

    The reference business date is derived through the resource's declared
    ``ZoneInfo``; there is no client override and no fallback to the latest
    uploaded data year.
    """

    def __init__(self, timezone_name: str) -> None:
        self.timezone_name = timezone_name

    def _local(self, instant: datetime | None) -> datetime:
        zone = ZoneInfo(self.timezone_name)
        moment = instant if instant is not None else datetime.now(tz=zone)
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=zone)
        return moment.astimezone(zone)

    def reference_date(self, instant: datetime | None = None) -> date:
        """Return the business-local date for one captured instant."""
        return self._local(instant).date()

    def now(self, instant: datetime | None = None) -> datetime:
        """Return the captured instant in the business timezone."""
        return self._local(instant)


class DashboardQueryService:
    """Authenticated managed query service owning the request-wide snapshot."""

    def __init__(
        self,
        guard: ManagedDashboardGuard,
        repository: IDashboardQueryRepository | None = None,
        session_factory: _SessionFactory | None = None,
        clock: BusinessClock | None = None,
        max_rows_per_graph: int | None = None,
        max_rows_total: int | None = None,
        timeout_seconds: int | None = None,
        teardown_grace_seconds: float | None = None,
    ) -> None:
        from mkobi.config import get_config

        settings = get_config().data
        self.guard = guard
        self.repo = repository or DashboardQueryRepository()
        self._session_factory = session_factory
        self.clock = clock
        self.max_rows_per_graph = (
            settings.max_rows_per_graph
            if max_rows_per_graph is None
            else max_rows_per_graph
        )
        self.max_rows_total = (
            settings.max_rows_total if max_rows_total is None else max_rows_total
        )
        self.timeout_seconds = (
            settings.managed_query_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        self.teardown_grace_seconds = (
            settings.managed_query_teardown_grace_seconds
            if teardown_grace_seconds is None
            else teardown_grace_seconds
        )

    # --- Entry point --------------------------------------------------------

    async def query(
        self, dashboard_id: UUID, request: DashboardPackageQueryRequest
    ) -> DashboardPackageQueryResponse:
        """Own the snapshot until work and finite teardown have both finished."""
        deadline = asyncio.get_running_loop().time() + self.timeout_seconds
        ownership = DashboardQuerySessionOwnership(self.teardown_grace_seconds)
        task = asyncio.create_task(
            self._run_snapshot(dashboard_id, request, ownership, deadline),
            name="managed-query-snapshot",
        )
        try:
            return await self._await_snapshot(task, ownership, deadline)
        except _QueryDeadlineExceeded as exc:
            raise AppException(
                ErrorCode.SERVICE_UNAVAILABLE,
                detail="Managed query exceeded its time budget",
            ) from exc
        except DBAPIError as exc:
            if _is_statement_timeout(exc):
                logger.warning(
                    "Managed query statement timeout: dashboard_id=%s, timeout_seconds=%s",
                    dashboard_id,
                    self.timeout_seconds,
                )
                raise AppException(
                    ErrorCode.SERVICE_UNAVAILABLE,
                    detail="Managed query exceeded its time budget",
                ) from exc
            raise

    async def _run_snapshot(
        self,
        dashboard_id: UUID,
        request: DashboardPackageQueryRequest,
        ownership: DashboardQuerySessionOwnership,
        deadline: float,
    ) -> DashboardPackageQueryResponse:
        token = _work_deadline.set(deadline)
        factory = self._session_factory
        try:
            context = (
                factory()
                if factory is not None
                else get_dashboard_query_session(ownership)
            )
            async with context as db:
                await self._install_timeout(db)
                response = await self._query_in_snapshot(dashboard_id, request, db)
                await _assembly_checkpoint()
            return response
        finally:
            _work_deadline.reset(token)

    async def _await_snapshot(
        self,
        task: asyncio.Task[DashboardPackageQueryResponse],
        ownership: DashboardQuerySessionOwnership,
        deadline: float,
    ) -> DashboardPackageQueryResponse:
        work_timeout = asyncio.timeout_at(deadline)
        teardown_timeout: asyncio.Timeout | None = None
        try:
            async with work_timeout:
                done, _ = await asyncio.wait(
                    (task, ownership.teardown_started),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if task in done:
                    return task.result()
                teardown_timeout = asyncio.timeout_at(ownership.start_grace())
                async with teardown_timeout:
                    return await asyncio.shield(task)
        except (TimeoutError, asyncio.CancelledError) as exc:
            caller_cancelled = isinstance(exc, asyncio.CancelledError)
            owned_expiry = (
                work_timeout.expired()
                or (teardown_timeout is not None and teardown_timeout.expired())
                or isinstance(exc, _QueryDeadlineExceeded)
            )
            if not caller_cancelled and not owned_expiry:
                raise
            ownership.start_grace()
            # A cancellation of work starts cleanup once. If normal cleanup is
            # already running, let it use the same remaining grace directly.
            if not task.done() and not ownership.teardown_started.done():
                task.cancel()
            cancelled_during_drain = await self._drain_snapshot(task, ownership)
            if caller_cancelled or cancelled_during_drain:
                raise asyncio.CancelledError from exc
            raise _QueryDeadlineExceeded from exc

    @staticmethod
    async def _drain_snapshot(
        task: asyncio.Task[DashboardPackageQueryResponse],
        ownership: DashboardQuerySessionOwnership,
    ) -> bool:
        caller_cancelled = False
        caller = asyncio.current_task()
        cancellation_count = caller.cancelling() if caller is not None else 0
        forced = False
        while not task.done():
            grace = asyncio.timeout_at(None if forced else ownership.start_grace())
            try:
                async with grace:
                    await asyncio.shield(task)
            except TimeoutError:
                if not grace.expired():
                    break
                ownership.force_discard()
                forced = True
                # Never inject a second cancellation into native acquisition
                # cleanup before its session/connection handles exist.
                if ownership.teardown_started.done():
                    task.cancel()
            except asyncio.CancelledError:
                if caller is not None and caller.cancelling() > cancellation_count:
                    caller_cancelled = True
            except Exception:
                break
        # Retrieve every result/exception, including completion at the expiry
        # boundary. The recorded caller outcome still takes precedence.
        if not task.cancelled():
            task.exception()
        if caller is not None and caller.cancelling() > cancellation_count:
            caller_cancelled = True
        return caller_cancelled

    async def _install_timeout(self, db: AsyncSession) -> None:
        """A transaction-local, bounded statement timeout for this snapshot."""
        await db.execute(
            text("SELECT set_config(:name, :value, true)"),
            {
                "name": "statement_timeout",
                "value": f"{max(1, int(self.timeout_seconds * 1000))}ms",
            },
        )

    async def _query_in_snapshot(
        self,
        dashboard_id: UUID,
        request: DashboardPackageQueryRequest,
        db: AsyncSession,
    ) -> DashboardPackageQueryResponse:
        # Re-authorize the active actor VIEW inside the snapshot.
        await self.guard.authorize(
            db, dashboard_id, DashboardPermission.VIEW, required=True
        )
        dashboard = await db.scalar(
            select(Dashboard)
            .where(Dashboard.id == dashboard_id)
            .options(raiseload("*"))
            .execution_options(populate_existing=True)
        )
        if dashboard is None:
            raise AppException(
                ErrorCode.DASHBOARD_NOT_FOUND, detail="Dashboard not found"
            )
        binding = package_binding(dashboard.config)
        if binding is None:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Managed dashboard query requires an activated package",
            )
        assert_readable_configuration(dashboard.config)
        state = package_data_state(dashboard.config)
        self._compare_generation(dashboard_id, request, binding, state)

        definition = binding.snapshot
        graphs = binding.runtime_ids.graphs
        charts = {chart.id: chart for chart in definition.charts}
        measures = {measure.id: measure for measure in definition.metrics.measures}

        self._validate_entity_request(request, definition)
        requested_chart_ids = self._resolve_chart_ids(request, definition)
        requested_charts = [charts[chart_id] for chart_id in requested_chart_ids]
        if request.entity_scope is not None:
            self._validate_v2_chart_set(requested_charts)
        self._validate_all_profile_years_request(request, requested_charts)
        await self._verify_graph_ownership(
            requested_chart_ids, graphs, charts, definition, dashboard_id, db
        )
        # Several charts may resolve to one stored row; the pipeline below
        # addresses that row by chart id.
        graph_by_chart = {
            chart.id: graphs[chart.stored_graph_key] for chart in definition.charts
        }

        selected_measure = request.measure or definition.metrics.default
        if selected_measure not in measures:
            raise AppException(ErrorCode.VALIDATION_ERROR, detail="Unknown measure")

        active_week_threshold = self._resolve_threshold(request, definition)

        clock = self.clock or BusinessClock(self._business_timezone(definition))
        reference_date = clock.reference_date()

        generation = self._generation(dashboard_id, binding, state)
        context = self._context(definition, selected_measure, reference_date)
        scope_base = self._base_scope(request, definition)

        ordered_ids = self._ordered_chart_ids(requested_chart_ids, definition)
        results: list[ChartResult] = []
        profile_years: list[int] | None = None
        if request.entity_scope is not None:
            if any(
                selected_measure not in chart.measure_ids for chart in requested_charts
            ):
                raise AppException(
                    ErrorCode.VALIDATION_ERROR,
                    detail="Selected measure is not bound to every chart",
                )
        if request.all_profile_years:
            (
                results,
                output_limit,
                profile_years,
            ) = await self._all_profile_years_results(
                definition,
                charts,
                graph_by_chart,
                dashboard_id,
                scope_base,
                requested_chart_ids,
                selected_measure,
                db,
            )
        else:
            market_rank: dict[str, int] | None = None
            structure_scope: RowScope | None = None
            structure_rank: dict[str, int] | None = None
            if request.entity_scope is not None:
                needs_market = any(
                    self._is_v2_market_chart(chart) for chart in requested_charts
                )
                needs_structure = any(
                    self._is_v2_structure_chart(chart) for chart in requested_charts
                )
                if needs_market or needs_structure:
                    rank_chart = self._market_rank_source(definition, selected_measure)
                    rank_graph_id = graph_by_chart[rank_chart.id]
                    rank_scope = self._chart_scope(
                        rank_chart, scope_base, selected_measure, None
                    )
                    if needs_structure:
                        structure_scope = await self._resolve_v2_structure_scope(
                            rank_graph_id,
                            dashboard_id,
                            rank_scope,
                            request.profile_year,
                            db,
                        )
                        if structure_scope.date_start is not None:
                            structure_rank = await self._entity_rank(
                                rank_graph_id, dashboard_id, structure_scope, db
                            )
                    if needs_market:
                        market_rank = await self._entity_rank(
                            rank_graph_id, dashboard_id, rank_scope, db
                        )

            remaining_budget = self.max_rows_total
            output_limit = False
            for chart_id in ordered_ids:
                await _assembly_checkpoint()
                chart = charts[chart_id]
                graph_id = graph_by_chart.get(chart_id)
                if graph_id is None:
                    raise AppException(
                        ErrorCode.GRAPH_NOT_FOUND, detail="Chart graph not found"
                    )
                result, consumed = await self._chart_result(
                    definition,
                    chart,
                    graph_id,
                    dashboard_id,
                    scope_base,
                    request,
                    selected_measure,
                    active_week_threshold,
                    reference_date,
                    remaining_budget,
                    db,
                    market_rank=market_rank,
                    structure_scope=structure_scope,
                    structure_rank=structure_rank,
                )
                if result.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
                    output_limit = True
                else:
                    remaining_budget -= consumed
                results.append(result)

        options = await self._option_pages(
            definition, dashboard_id, request, scope_base, graph_by_chart, db
        )
        # The `chart_ids` guard (task 372, permanent for this read): an
        # options-only request (`chart_ids` empty) computes no chart and pays for
        # no full-relation coverage aggregate, whose result every client discards;
        # it states that boundary explicitly instead. A request that asks for
        # charts keeps the exact aggregate. Task 365's census work must preserve
        # this guard rather than reinstate a coverage read on the option path.
        coverage = (
            await self._coverage(definition, dashboard_id, request, graph_by_chart, db)
            if requested_chart_ids
            else CoverageMetadata(coverage=DashboardQueryCoverage.UNCOMPUTED)
        )
        returned = sum(r.returned_row_count for r in results)
        response = DashboardPackageQueryResponse(
            generation=generation,
            context=context,
            charts=results,
            options=options,
            coverage=coverage,
            total_returned_rows=returned,
            output_limit_reached=output_limit,
            entity_scope=request.entity_scope,
            profile_years=profile_years,
        )
        await _assembly_checkpoint()
        return response

    # --- Planning -----------------------------------------------------------

    @staticmethod
    def _validate_entity_request(
        request: DashboardPackageQueryRequest,
        definition: DashboardPackageDefinition,
    ) -> None:
        marked = (
            DashboardPackageCapability.ENTITY_SCOPE_V2
            in definition.manifest.required_capabilities
        )
        if marked:
            if request.entity_scope is None or _V1_ENTITY_FIELDS.intersection(
                request.model_fields_set
            ):
                raise AppException(
                    ErrorCode.VALIDATION_ERROR,
                    detail="This package requires entity_scope without legacy entity fields",
                )
        elif "entity_scope" in request.model_fields_set:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="This package does not support entity_scope",
            )

        controls = {control.id: control for control in definition.filters}
        for page in request.options:
            if "search" not in page.model_fields_set:
                continue
            control = controls.get(page.control_id)
            if (
                not marked
                or control is None
                or not (
                    control.field == "category" or control.parameter == "entity_ids"
                )
            ):
                raise AppException(
                    ErrorCode.VALIDATION_ERROR,
                    detail="Search is not supported for this option control",
                )

    @staticmethod
    def _is_v2_market_chart(chart: PackageChartDefinition) -> bool:
        return (
            (chart.kind, chart.period, chart.denominator) in _V2_MARKET_CALCULATIONS
            and chart.segment_field is None
            and (
                chart.kind != PackageChartKind.BAR_LINE
                or chart.previous_year_total_line
            )
        )

    @staticmethod
    def _is_v2_structure_chart(chart: PackageChartDefinition) -> bool:
        if chart.is_observed_scatter:
            return True
        if chart.is_duration_profile:
            return bool(chart.show_duration_average)
        return bool(
            chart.kind == PackageChartKind.SHARE_BAR
            and chart.period == PackagePeriodPolicy.PROFILE_YEAR
            and chart.denominator == PackageDenominator.DISPLAY_GROUP
            and chart.segment_field in _V2_PROFILE_SHARE_SEGMENTS
        )

    def _validate_v2_chart_set(self, charts: list[PackageChartDefinition]) -> None:
        unsupported = [
            chart.id
            for chart in charts
            if chart.period != PackagePeriodPolicy.COMPARABLE_YTD
            and not self._is_v2_market_chart(chart)
            and not self._is_v2_structure_chart(chart)
        ]
        if unsupported:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Entity scope is not supported for every requested chart",
                details={"charts": unsupported},
            )

    def _validate_all_profile_years_request(
        self,
        request: DashboardPackageQueryRequest,
        requested_charts: list[PackageChartDefinition],
    ) -> None:
        """Refuse an all-profile-years request outside the V2 structure surface."""
        if not request.all_profile_years:
            return
        if request.entity_scope is None:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="all_profile_years requires entity_scope",
            )
        if not requested_charts:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="all_profile_years requires at least one structure chart",
            )
        non_structure = [
            chart.id
            for chart in requested_charts
            if not self._is_v2_structure_chart(chart)
        ]
        if non_structure:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="all_profile_years supports only structure charts",
                details={"charts": non_structure},
            )

    def _market_rank_source(
        self,
        definition: DashboardPackageDefinition,
        selected_measure: str,
    ) -> PackageChartDefinition:
        for chart in definition.charts:
            if (
                self._is_v2_market_chart(chart)
                and chart_is_period_source(chart, definition)
                and selected_measure in chart.measure_ids
            ):
                return chart
        raise AppException(
            ErrorCode.VALIDATION_ERROR,
            detail="No retained market rank source for selected measure",
        )

    async def _entity_rank(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> dict[str, int]:
        budget = min(self.max_rows_per_graph, self.max_rows_total)
        _, ranked_ids = await self.repo.market_entity_rank(
            graph_id, dashboard_id, scope, budget, db
        )
        return {group_id: index for index, group_id in enumerate(ranked_ids)}

    async def _entity_rank_by_year(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> dict[int, dict[str, int]]:
        """One statement resolves every year's per-year market rank map."""
        budget = min(self.max_rows_per_graph, self.max_rows_total)
        ranked = await self.repo.market_entity_rank_by_year(
            graph_id, dashboard_id, scope, budget, db
        )
        return {
            year: {group_id: index for index, group_id in enumerate(ranked_ids)}
            for year, (_count, ranked_ids) in ranked.items()
        }

    async def _graph_covered_state(
        self,
        cache: dict[UUID, bool],
        graph_id: UUID,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> bool:
        """Resolve a graph's covered state once per request, never once per year."""
        if graph_id not in cache:
            cache[graph_id] = await self.repo.graph_is_covered(
                graph_id, dashboard_id, db
            )
        return cache[graph_id]

    @staticmethod
    def _structure_base_scope(global_scope: RowScope) -> RowScope:
        """The global structure row context shared by all years of one read."""
        return RowScope(
            audience=global_scope.audience,
            measure=global_scope.measure,
            entity_scope=global_scope.entity_scope,
            profile_year=None,
            date_start=global_scope.date_start,
            date_end=global_scope.date_end,
            allowed_measures=global_scope.allowed_measures,
        )

    @staticmethod
    def _structure_scope_for_year(
        global_scope: RowScope,
        year: int | None,
    ) -> RowScope:
        """The existing single-year clipping rule, shared by both read modes."""
        date_start: date | None = None
        date_end: date | None = None
        if year is not None:
            if not date.min.year <= year <= date.max.year:
                raise AppException(
                    ErrorCode.VALIDATION_ERROR,
                    detail="Structure year must be from 1 to 9999",
                )
            year_start, year_end = date(year, 1, 1), date(year, 12, 31)
            start = max(global_scope.date_start or year_start, year_start)
            end = min(global_scope.date_end or year_end, year_end)
            if start <= end:
                date_start, date_end = start, end
        return RowScope(
            audience=global_scope.audience,
            measure=global_scope.measure,
            entity_scope=global_scope.entity_scope,
            profile_year=year,
            date_start=date_start,
            date_end=date_end,
            allowed_measures=global_scope.allowed_measures,
        )

    async def _resolve_v2_structure_scope(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        global_scope: RowScope,
        year: int | None,
        db: AsyncSession,
    ) -> RowScope:
        if year is None:
            year = await self.repo.latest_profile_year(
                graph_id, dashboard_id, global_scope, db
            )
        return self._structure_scope_for_year(global_scope, year)

    def _resolve_chart_ids(
        self,
        request: DashboardPackageQueryRequest,
        definition: DashboardPackageDefinition,
    ) -> list[str]:
        declared = [chart.id for chart in definition.charts]
        if request.chart_ids is None:
            return list(declared)
        unknown = [cid for cid in request.chart_ids if cid not in set(declared)]
        if unknown:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Unknown chart reference",
                details={"charts": unknown},
            )
        return list(request.chart_ids)

    async def _verify_graph_ownership(
        self,
        chart_ids: list[str],
        graphs: dict[str, UUID],
        charts: dict[str, PackageChartDefinition],
        definition: DashboardPackageDefinition,
        dashboard_id: UUID,
        db: AsyncSession,
    ) -> None:
        """Every chart must resolve to an owned row that carries its graph identity.

        Several charts may resolve to one stored graph; a shared row is accepted
        only while its type, dimensions, metrics and orientation still match the
        chart's declaration, so a row changed out of band is refused here rather
        than read under a mapping the package no longer describes.
        """
        projection = _graph_projection(definition)
        if set(graphs) != set(projection) or len(set(graphs.values())) != len(graphs):
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Runtime graph mapping is inconsistent",
            )
        if any(
            cid not in charts or _stored_graph_local_key(charts[cid]) not in graphs
            for cid in chart_ids
        ):
            raise AppException(
                ErrorCode.GRAPH_NOT_FOUND, detail="Chart graph not found"
            )
        mapped_ids = set(graphs.values())
        rows = {
            row.id: row
            for row in (
                await db.execute(
                    select(
                        Graph.id,
                        Graph.dashboard_id,
                        Graph.type,
                        Graph.dimensions,
                        Graph.metrics,
                        Graph.config,
                    ).where(
                        Graph.id.in_(mapped_ids),
                        Graph.dashboard_id == dashboard_id,
                    )
                )
            ).all()
        }
        if set(rows) != mapped_ids:
            raise AppException(
                ErrorCode.GRAPH_NOT_FOUND, detail="Chart graph not found"
            )
        for chart in definition.charts:
            key = _stored_graph_local_key(chart)
            fields = projection[key]
            row = rows[graphs[key]]
            if (
                row.type != fields["type"]
                or row.dimensions != fields["dimensions"]
                or row.metrics != fields["metrics"]
                or (row.config or {}).get("orientation")
                != fields["config"]["orientation"]
            ):
                raise AppException(
                    ErrorCode.VALIDATION_ERROR,
                    detail="Runtime graph identity is inconsistent",
                )

    def _ordered_chart_ids(
        self, requested: list[str], definition: DashboardPackageDefinition
    ) -> list[str]:
        """Allocate in frozen resource layout order, independent of request order."""
        layout = [
            cid for section in definition.layout.sections for cid in section.chart_ids
        ]
        requested_set = set(requested)
        ordered = [cid for cid in layout if cid in requested_set]
        ordered += [cid for cid in requested if cid not in set(layout)]
        return ordered

    def _resolve_threshold(
        self,
        request: DashboardPackageQueryRequest,
        definition: DashboardPackageDefinition,
    ) -> float:
        if request.active_week_threshold is not None:
            return float(request.active_week_threshold)
        threshold_id = next(
            (
                c.scatter.threshold_filter
                for c in definition.charts
                if c.scatter is not None
            ),
            None,
        )
        for control in definition.filters:
            if control.id == threshold_id and isinstance(control.default, float):
                return float(control.default)
        return 0.0

    def _compare_generation(
        self,
        dashboard_id: UUID,
        request: DashboardPackageQueryRequest,
        binding: DashboardPackageBinding,
        state: DashboardPackageDataState,
    ) -> None:
        expected = request.expected_generation
        if expected is None:
            return
        actual = self._generation(dashboard_id, binding, state)
        if (
            expected.published_revision != actual.published_revision
            or expected.reset_epoch != actual.reset_epoch
            or expected.definition_revision != actual.definition_revision
            or expected.fingerprint != actual.fingerprint
        ):
            raise AppException(
                ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT,
                detail="Dashboard generation changed",
                details={
                    "expected": expected.model_dump(mode="json"),
                    "actual": {
                        "published_revision": actual.published_revision,
                        "reset_epoch": actual.reset_epoch,
                        "definition_revision": actual.definition_revision,
                        "fingerprint": actual.fingerprint,
                    },
                },
            )

    def _generation(
        self,
        dashboard_id: UUID,
        binding: DashboardPackageBinding,
        state: DashboardPackageDataState,
    ) -> DashboardQueryGeneration:
        return DashboardQueryGeneration(
            dashboard_id=dashboard_id,
            package_key=binding.package_key,
            schema_version=binding.schema_version,
            version=binding.version,
            definition_revision=binding.definition_revision,
            data_contract_fingerprint=binding.data_contract_fingerprint,
            fingerprint=binding.fingerprint,
            published_revision=state.published_revision,
            reset_epoch=state.reset_epoch,
        )

    @staticmethod
    def _business_timezone(definition: DashboardPackageDefinition) -> str:
        for chart in definition.charts:
            if chart.scatter is not None:
                return str(chart.scatter.business_timezone)
        return "UTC"

    def _context(
        self,
        definition: DashboardPackageDefinition,
        selected_measure: str,
        reference_date: date,
    ) -> QueryContext:
        measure = next(
            m for m in definition.metrics.measures if m.id == selected_measure
        )
        catalog = [
            MeasureOption(
                id=m.id, label=m.label, family=m.family, standardized=m.standardized
            )
            for m in definition.metrics.measures
        ]
        # The declaration is published per control, derived from the executed
        # option read rather than transcribed (task 374).
        entity_scope_mode = (
            DashboardPackageCapability.ENTITY_SCOPE_V2
            in definition.manifest.required_capabilities
        )
        controls = [
            OptionControl(
                control_id=c.id,
                label=c.label,
                kind=c.kind,
                scope=c.scope,
                binding=c.binding,
                default_policy=c.default_policy,
                default=c.default,
                multiple=c.multiple,
                required=c.required,
                context_slots=self._option_context_slots(
                    c,
                    entity_scope_mode=entity_scope_mode,
                    measure=selected_measure,
                    allowed_measures=frozenset(
                        item.id for item in definition.metrics.measures
                    ),
                ),
            )
            for c in definition.filters
        ]
        return QueryContext(
            measures=DashboardMeasures(
                selected=measure.id,
                selected_label=measure.label,
                family=measure.family,
                standardized=measure.standardized,
                catalog=catalog,
            ),
            controls=controls,
            business_timezone=self._business_timezone(definition),
            reference_date=reference_date,
        )

    def _base_scope(
        self,
        request: DashboardPackageQueryRequest,
        definition: DashboardPackageDefinition,
    ) -> RowScope:
        return RowScope(
            audience=request.audience,
            measure=definition.metrics.default,
            category=request.category,
            advertisers=tuple(request.advertisers),
            date_start=request.date_interval.start if request.date_interval else None,
            date_end=request.date_interval.end if request.date_interval else None,
            display_brands=tuple(request.display_brands),
            entity_scope=request.entity_scope,
            allowed_measures=frozenset(
                measure.id for measure in definition.metrics.measures
            ),
        )

    def _chart_scope(
        self,
        chart: PackageChartDefinition,
        scope_base: RowScope,
        selected_measure: str,
        profile_year: int | None,
    ) -> RowScope:
        is_scatter = chart.period == PackagePeriodPolicy.CURRENT_ISO_YTD
        return RowScope(
            audience=scope_base.audience,
            measure=selected_measure,
            category=scope_base.category,
            advertisers=scope_base.advertisers,
            date_start=None if is_scatter else scope_base.date_start,
            date_end=None if is_scatter else scope_base.date_end,
            profile_year=None if is_scatter else profile_year,
            display_brands=scope_base.display_brands,
            entity_scope=scope_base.entity_scope,
            allowed_measures=scope_base.allowed_measures,
        )

    # --- Chart dispatch -----------------------------------------------------

    def _measure_family_pair(
        self, definition: DashboardPackageDefinition, measure_id: str
    ) -> tuple[str, str]:
        measure = next(m for m in definition.metrics.measures if m.id == measure_id)
        for pair in definition.metrics.duration_families:
            if pair.family == measure.family:
                return pair.raw_measure, pair.standard_measure
        raise AppException(
            ErrorCode.VALIDATION_ERROR, detail="No duration family for selected measure"
        )

    async def _chart_result(
        self,
        definition: DashboardPackageDefinition,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        request: DashboardPackageQueryRequest,
        selected_measure: str,
        active_week_threshold: float,
        reference_date: date,
        remaining_budget: int,
        db: AsyncSession,
        *,
        market_rank: dict[str, int] | None,
        structure_scope: RowScope | None,
        structure_rank: dict[str, int] | None,
    ) -> tuple[ChartResult, int]:
        if chart.period == PackagePeriodPolicy.COMPARABLE_YTD:
            return await self._comparable_ytd_chart(
                chart,
                graph_id,
                dashboard_id,
                scope_base,
                selected_measure,
                remaining_budget,
                db,
            )
        if chart.is_observed_scatter:
            if structure_scope is None:
                raise AppException(
                    ErrorCode.INTERNAL_ERROR,
                    detail="Profile scatter requires a structure scope",
                )
            return await self._profile_scatter_chart(
                chart,
                graph_id,
                dashboard_id,
                structure_scope,
                remaining_budget,
                db,
                structure_rank=structure_rank,
            )
        if chart.period in _PROFILE_PERIODS:
            return await self._profile_chart(
                definition,
                chart,
                graph_id,
                dashboard_id,
                scope_base,
                request,
                selected_measure,
                remaining_budget,
                db,
                structure_scope=structure_scope,
                structure_rank=structure_rank,
            )
        if chart.period == PackagePeriodPolicy.CURRENT_ISO_YTD:
            return await self._scatter_chart(
                chart,
                graph_id,
                dashboard_id,
                scope_base,
                selected_measure,
                active_week_threshold,
                reference_date,
                remaining_budget,
                db,
            )
        if chart.period == PackagePeriodPolicy.ISO_WEEK_PREVIOUS_YEAR:
            return await self._weekly_chart(
                chart,
                graph_id,
                dashboard_id,
                scope_base,
                selected_measure,
                remaining_budget,
                db,
                market_rank=market_rank,
            )
        return await self._annual_chart(
            chart,
            graph_id,
            dashboard_id,
            scope_base,
            selected_measure,
            remaining_budget,
            db,
            market_rank=market_rank,
        )

    # --- Annual (G01-G03) ---------------------------------------------------

    async def _comparable_ytd_chart(
        self,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        selected_measure: str,
        remaining_budget: int,
        db: AsyncSession,
    ) -> tuple[ChartResult, int]:
        scope = self._chart_scope(chart, scope_base, selected_measure, None)
        earliest, cutoff = await self.repo.comparable_ytd_bounds(
            graph_id, dashboard_id, scope, db
        )
        if earliest is None or cutoff is None:
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                observed_range=self._chart_observed_range(None, None),
            )

        first_year = (scope.date_start or earliest).year
        budget = min(self.max_rows_per_graph, remaining_budget)
        count, totals, bounds = await self.repo.comparable_ytd_totals(
            graph_id,
            dashboard_id,
            scope,
            first_year,
            cutoff,
            budget,
            db,
        )
        observed_range = self._chart_observed_range(bounds.start, bounds.end)
        facts, observed_facts, store_covered = await self.repo.comparable_ytd_census(
            graph_id,
            dashboard_id,
            scope,
            first_year,
            cutoff,
            db,
        )
        coverage = _measure_coverage(
            selected_measure,
            _ChartFacts(
                (),
                _ScopeCensus(
                    facts=facts, covered_facts=facts, store_covered=store_covered
                ),
                observed_total=observed_facts,
                scoped_population=facts,
            ),
            relevant_facts=facts,
            measured_facts=facts,
        )
        # Coverage states the census, never the outcome: an ``output_limit``
        # chart is never complete though ``measured_facts == applicable_facts``,
        # so guard on ``status`` before stating or exporting completeness.
        if count > budget:
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                count_override=count,
                metric_coverage=coverage,
                observed_range=observed_range,
            )

        rows: list[TypedRow] = []
        windows: dict[int, ComparableYTDWindow] = {}
        names: set[str] = set()
        latest_totals: dict[str, float] = {}
        for index, (
            year,
            kind,
            value,
            total,
            observed_start,
            observed_end,
        ) in enumerate(totals):
            await _assembly_checkpoint(index)
            group_id = self._group_id(kind, value)
            rows.append(
                TypedRow(
                    key={"year": year, "group": group_id},
                    values={"value": TypedValue.of(total)},
                )
            )
            if group_id != "others":
                names.add(group_id)
                if year == cutoff.year and total is not None:
                    latest_totals[group_id] = total
            if year not in windows:
                last_day = min(cutoff.day, monthrange(year, cutoff.month)[1])
                windows[year] = ComparableYTDWindow(
                    year=year,
                    start=date(year, 1, 1),
                    end=date(year, cutoff.month, last_day),
                    observed_start=observed_start,
                    observed_end=observed_end,
                )

        ranked_names = sorted(
            latest_totals, key=lambda group_id: (-latest_totals[group_id], group_id)
        )
        ranked_names.extend(sorted(names.difference(latest_totals)))
        metadata = ComparableYTD(
            cutoff=cutoff, windows=[windows[year] for year in sorted(windows)]
        )
        return self._finalize(
            chart,
            rows,
            [],
            [],
            [],
            [],
            scope,
            remaining_budget,
            market_rank={
                group_id: index for index, group_id in enumerate(ranked_names)
            },
            comparable_ytd=metadata,
            metric_coverage=coverage,
            observed_range=observed_range,
        )

    async def _annual_chart(
        self,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        selected_measure: str,
        remaining_budget: int,
        db: AsyncSession,
        *,
        market_rank: dict[str, int] | None,
    ) -> tuple[ChartResult, int]:
        scope = self._chart_scope(chart, scope_base, selected_measure, None)
        budget = min(self.max_rows_per_graph, remaining_budget)
        rows: list[TypedRow] = []
        buckets: list[ObservedBucket] = []
        if chart.denominator == PackageDenominator.ELIGIBLE_YEAR:
            count, shares, bounds = await self.repo.annual_shares(
                graph_id, dashboard_id, scope, budget, db
            )
            observed_range = self._chart_observed_range(bounds.start, bounds.end)
            if count > budget:
                return self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    scope,
                    remaining_budget,
                    count_override=count,
                    observed_range=observed_range,
                )
            for index, share in enumerate(shares):
                await _assembly_checkpoint(index)
                year, kind, value, total, year_total = share.row
                # A share needs an observed numerator and an observed
                # denominator; an all-missing bucket is already NO_DATA in its
                # value and must never read as a zero share.
                numerator = share.coverage.measure
                available = numerator.facts > 0 or numerator.legacy
                denominator = share.denominator.measure
                rows.append(
                    TypedRow(
                        key={"year": year, "group": self._group_id(kind, value)},
                        values={
                            "value": _observed_value(share.coverage.measure),
                            "share": (
                                TypedValue.of((total or 0.0) / year_total)
                                if available
                                and denominator.facts > 0
                                and total is not None
                                and year_total
                                else TypedValue.unavailable(
                                    DashboardQueryValueReason.ZERO_DENOMINATOR
                                )
                            ),
                        },
                    )
                )
                buckets.append(share.coverage)
        else:
            count, totals, bounds = await self.repo.annual_totals(
                graph_id, dashboard_id, scope, budget, db
            )
            observed_range = self._chart_observed_range(bounds.start, bounds.end)
            if count > budget:
                return self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    scope,
                    remaining_budget,
                    count_override=count,
                    observed_range=observed_range,
                )
            for index, annual in enumerate(totals):
                await _assembly_checkpoint(index)
                year, kind, value, _sum = annual.row
                rows.append(
                    TypedRow(
                        key={"year": year, "group": self._group_id(kind, value)},
                        values={"value": _observed_value(annual.coverage.measure)},
                    )
                )
                buckets.append(annual.coverage)
        annotations = (
            await self._stack_annotations(rows, weekly=False)
            if chart.show_totals
            else []
        )
        return self._finalize(
            chart,
            rows,
            [],
            annotations,
            [],
            [],
            scope,
            remaining_budget,
            market_rank=market_rank,
            metric_coverage=_measure_coverage(
                selected_measure,
                await _bucket_facts(
                    self.repo,
                    graph_id,
                    dashboard_id,
                    scope,
                    buckets,
                    db,
                ),
            ),
            observed_range=observed_range,
        )

    # --- Weekly comparison (G04) --------------------------------------------

    async def _weekly_chart(
        self,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        selected_measure: str,
        remaining_budget: int,
        db: AsyncSession,
        *,
        market_rank: dict[str, int] | None,
    ) -> tuple[ChartResult, int]:
        scope = self._chart_scope(chart, scope_base, selected_measure, None)
        budget = min(self.max_rows_per_graph, remaining_budget)
        count, current, bounds = await self.repo.weekly_current(
            graph_id, dashboard_id, scope, budget, db
        )
        observed_range = self._chart_observed_range(bounds.start, bounds.end)
        if count > budget:
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                count_override=count,
                observed_range=observed_range,
            )
        # The baseline matches each displayed current week against the SAME week
        # in the prior ISO year, so the pairs requested are (year - 1, week). The
        # prior reduction does not inherit the current date bounds.
        pairs = tuple(sorted({(row.row[0] - 1, row.row[1]) for row in current}))
        prior = await self.repo.weekly_prior(graph_id, dashboard_id, scope, pairs, db)
        rows: list[TypedRow] = []
        comparisons: list[ComparisonLine] = []
        buckets: list[ObservedBucket] = []
        for index, weekly in enumerate(current):
            await _assembly_checkpoint(index)
            year, week, kind, value, _total = weekly.row
            gid = self._group_id(kind, value)
            key = {"iso_year": year, "iso_week": week, "group": gid}
            rows.append(
                TypedRow(
                    key=key, values={"value": _observed_value(weekly.coverage.measure)}
                )
            )
            buckets.append(weekly.coverage)
            prior_iso_year = year - 1
            prior_value = prior.get((prior_iso_year, week))
            if prior_value is not None:
                comparison = TypedValue.of(prior_value)
            elif week == 53 and self._iso_year_lacks_week53(prior_iso_year):
                comparison = TypedValue.unavailable(
                    DashboardQueryValueReason.MISSING_ISO_WEEK
                )
            else:
                comparison = TypedValue.unavailable(
                    DashboardQueryValueReason.NO_PRIOR_DATA
                )
            comparisons.append(ComparisonLine(key=key, values={"prior": comparison}))
        periods: list[QueryWeekScope] = []
        for index, (year, week) in enumerate(
            sorted({(row.row[0], row.row[1]) for row in current})
        ):
            await _assembly_checkpoint(index)
            week_start = date.fromisocalendar(year, week, 1)
            week_end = date.fromisocalendar(year, week, 7)
            effective_start = max(scope.date_start or week_start, week_start)
            effective_end = min(scope.date_end or week_end, week_end)
            missing_prior = week == 53 and self._iso_year_lacks_week53(year - 1)
            periods.append(
                QueryWeekScope(
                    iso_year=year,
                    iso_week=week,
                    week_start=week_start,
                    week_end=week_end,
                    effective_start=effective_start,
                    effective_end=effective_end,
                    current_partial_week=effective_start != week_start
                    or effective_end != week_end,
                    prior_start=None
                    if missing_prior
                    else date.fromisocalendar(year - 1, week, 1),
                    prior_end=None
                    if missing_prior
                    else date.fromisocalendar(year - 1, week, 7),
                    prior_reason=DashboardQueryValueReason.MISSING_ISO_WEEK
                    if missing_prior
                    else None,
                )
            )
        chart_scope = self._query_scope(scope).model_copy(
            update={
                "weekly_periods": periods,
                "current_partial_week": any(
                    period.current_partial_week for period in periods
                ),
            }
        )
        annotations = (
            await self._stack_annotations(rows, weekly=True)
            if chart.show_totals
            else []
        )
        return self._finalize(
            chart,
            rows,
            comparisons,
            annotations,
            [],
            [],
            scope,
            remaining_budget,
            scope_override=chart_scope,
            market_rank=market_rank,
            metric_coverage=_measure_coverage(
                selected_measure,
                await _bucket_facts(
                    self.repo,
                    graph_id,
                    dashboard_id,
                    scope,
                    buckets,
                    db,
                ),
            ),
            observed_range=observed_range,
        )

    @staticmethod
    def _iso_year_lacks_week53(iso_year: int) -> bool:
        """An ISO year has week 53 only when it starts on Thursday or a leap Wednesday."""
        jan1 = date(iso_year, 1, 1)
        weekday = jan1.isoweekday()
        if weekday == 4:
            return False
        if weekday == 3 and _is_leap(iso_year):
            return False
        return True

    # --- Profile (G05-G10) --------------------------------------------------

    async def _profile_chart(
        self,
        definition: DashboardPackageDefinition,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        request: DashboardPackageQueryRequest,
        selected_measure: str,
        remaining_budget: int,
        db: AsyncSession,
        *,
        structure_scope: RowScope | None,
        structure_rank: dict[str, int] | None,
    ) -> tuple[ChartResult, int]:
        if structure_scope is not None:
            scope = structure_scope
            if scope.date_start is None:
                unbounded_range = await self._scope_chart_observed_range(
                    graph_id, dashboard_id, scope, db
                )
                return self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    scope,
                    remaining_budget,
                    observed_range=unbounded_range,
                )
        else:
            profile_year = request.profile_year
            if profile_year is None:
                pending = self._chart_scope(chart, scope_base, selected_measure, None)
                profile_year = await self.repo.latest_profile_year(
                    graph_id, dashboard_id, pending, db
                )
            scope = self._chart_scope(chart, scope_base, selected_measure, profile_year)
        budget = min(self.max_rows_per_graph, remaining_budget)
        if chart.segment_field is None:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Profile chart requires a segment field",
            )
        rank_segments = structure_scope is not None and chart.segment_field == "channel"
        count, segments, bounds = await self.repo.profile_segments(
            graph_id,
            dashboard_id,
            scope,
            chart.segment_field,
            budget,
            db,
            rank_segments=rank_segments,
        )
        observed_range: ChartObservedRange | None = None
        if count > budget:
            observed_range = self._chart_observed_range(bounds.start, bounds.end)
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                count_override=count,
                observed_range=observed_range,
            )
        if segments:
            observed_range = self._chart_observed_range(bounds.start, bounds.end)
        families: dict[tuple[str, str | None], FamilyRatio] = {}
        if chart.show_duration_average and segments:
            raw_measure, standard_measure = self._measure_family_pair(
                definition, selected_measure
            )
            families = await self.repo.duration_family_totals(
                graph_id,
                dashboard_id,
                scope,
                raw_measure,
                standard_measure,
                len({(item.row[0], item.row[1]) for item in segments}),
                db,
            )
        census, missing = await self._profile_scope(
            graph_id, dashboard_id, scope, chart, segments, db
        )
        if observed_range is None:
            observed_range = self._chart_observed_range(
                census.observed_start, census.observed_end
            )
        return await self._profile_result(
            definition,
            chart,
            selected_measure,
            scope,
            remaining_budget,
            count=count,
            segments=segments,
            families=families,
            census=census,
            missing=missing,
            market_rank=structure_rank,
            rank_segments=rank_segments,
            observed_range=observed_range,
        )

    async def _profile_result(
        self,
        definition: DashboardPackageDefinition,
        chart: PackageChartDefinition,
        selected_measure: str,
        scope: RowScope,
        remaining_budget: int,
        *,
        count: int,
        segments: Sequence[SegmentShare],
        families: dict[tuple[str, str | None], FamilyRatio],
        census: _ScopeCensus,
        missing: int,
        market_rank: dict[str, int] | None,
        rank_segments: bool,
        observed_range: ChartObservedRange | None,
    ) -> tuple[ChartResult, int]:
        """Assemble one profile chart result from already-fetched year data."""
        budget = min(self.max_rows_per_graph, remaining_budget)
        if count > budget:
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                count_override=count,
                observed_range=observed_range,
            )
        segment_order = (
            list(dict.fromkeys(item.row[2] for item in segments))
            if rank_segments
            else None
        )
        rows: list[TypedRow] = []
        for index, item in enumerate(segments):
            await _assembly_checkpoint(index)
            kind, value, segment, _segment_total, _group_total = item.row
            segment_measure = item.coverage.measure
            available = segment_measure.facts > 0 or segment_measure.legacy
            denominator = item.group.measure
            rows.append(
                TypedRow(
                    key={"group": self._group_id(kind, value), "segment": segment},
                    values={
                        "value": _observed_value(item.coverage.measure),
                        "share": (
                            TypedValue.of(
                                (_segment_total or 0.0) / (_group_total or 0.0)
                            )
                            if available and denominator.facts > 0 and _group_total
                            else TypedValue.unavailable(
                                DashboardQueryValueReason.ZERO_DENOMINATOR
                            )
                        ),
                    },
                )
            )
        rows = self._sort_profile_rows(rows, chart.segment_field)
        annotations: list[ChartAnnotation] = []
        if chart.show_duration_average and segments:
            # Duration-average annotations require a declared scale; the
            # reviewed package contract enforces it (an absent scale already
            # fails at the average calculation, never silently as a value).
            scale = cast(float, definition.metrics.duration_scale_seconds)
            for index, ((kind, value), ratio) in enumerate(
                sorted(
                    families.items(),
                    key=lambda entry: (entry[0][0], entry[0][1] or ""),
                )
            ):
                await _assembly_checkpoint(index)
                annotations.append(
                    ChartAnnotation(
                        key=self._group_id(kind, value),
                        kind=DashboardQueryAnnotationKind.DURATION_AVERAGE,
                        dimensions={"group": self._group_id(kind, value)},
                        value=_family_average(ratio, scale),
                    )
                )
        buckets, missing_dimension_facts, relevant_facts = self._profile_coverage(
            chart,
            segments,
            families,
            census,
            missing,
        )
        return self._finalize(
            chart,
            rows,
            [],
            annotations,
            [],
            [],
            scope,
            remaining_budget,
            market_rank=market_rank,
            segment_order=segment_order,
            metric_coverage=_measure_coverage(
                selected_measure,
                _ChartFacts(buckets, census),
                relevant_facts=relevant_facts,
                missing_dimension_facts=missing_dimension_facts,
            ),
            observed_range=observed_range,
        )

    async def _profile_scope(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        chart: PackageChartDefinition,
        segments: Sequence[SegmentShare],
        db: AsyncSession,
    ) -> tuple[_ScopeCensus, int]:
        """One profile chart's completeness census and its missing-dimension facts.

        G06-G10 derive both from the segment reduction: the retained null-segment
        row partitions the scope with the rendered segments, so ``scope.facts`` on
        every rendered row is the whole scope's population and
        ``scope.missing_facts`` is the null facts of the groups that placed no
        segment. Neither a separate census nor ``group_missing_dimension_facts``
        runs for them.

        G05 is the stated exception, not an oversight: it keeps its own census and
        its ``group_missing_dimension_facts`` statement because
        ``duration_family_totals`` is limit-bounded by the group budget, so a
        group whose facts are all null-duration can be cut and a bucket sum would
        under-state the population.

        When the reduction rendered no segment (a whole scope of null segments, or
        an empty window) the retained row has no page row to carry the totals, so
        the census falls back to the bounded statement exactly as the annual and
        weekly derivation does; every fact is then a missing-dimension fact
        because no segment was placed.
        """
        if chart.show_duration_average:
            census = await _census(self.repo, graph_id, dashboard_id, scope, db)
            missing = await self._missing_segment_facts(
                graph_id, dashboard_id, scope, chart, db
            )
            return census, missing
        derived = segments[0].scope if segments else None
        if derived is not None:
            return (
                _ScopeCensus(
                    facts=derived.facts,
                    covered_facts=derived.covered_facts,
                    store_covered=derived.store_covered,
                ),
                derived.missing_facts,
            )
        census = await _census(self.repo, graph_id, dashboard_id, scope, db)
        return census, census.facts

    async def _missing_segment_facts(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        chart: PackageChartDefinition,
        db: AsyncSession,
    ) -> int:
        """Eligible facts this chart's segment dimension cannot place in a row.

        A chart that groups by a dimension the retained base may not carry (a
        blank numeric source cell becomes a missing duration) cannot render that
        fact as a segment. The fact stays eligible for every other chart, so the
        count is reported beside a reduced coverage instead of a zero segment.

        This stays the G05 path only: its census comes from the limit-bounded
        ``duration_family_totals``, so its missing count cannot be closed against a
        bucket set that derivation does not have.
        """
        if chart.segment_field is None:
            return 0
        missing_by_group = await self.repo.group_missing_dimension_facts(
            graph_id,
            dashboard_id,
            scope,
            chart.segment_field,
            db,
        )
        return sum(missing_by_group.values())

    @staticmethod
    def _profile_coverage(
        chart: PackageChartDefinition,
        segments: Sequence[SegmentShare],
        families: dict[tuple[str, str | None], FamilyRatio],
        census: _ScopeCensus,
        missing: int,
    ) -> tuple[tuple[ObservedBucket, ...], int, int]:
        """One profile chart's buckets, its excluded facts and its applicable facts.

        A chart that groups by a dimension renders one row per segment (or one
        row per group), so a fact belongs to it only when that dimension can place
        it: a fact whose numeric dimension is missing (a blank duration) is
        outside the chart's population and is reported in
        ``missing_dimension_facts`` instead of becoming a zero segment. A chart
        that groups by nothing renders its rows per year/group and every fact in
        its scope applies.

        All counts are **source facts**: the grouped case is the source facts
        whose segment was retained, the ungrouped case the scope census.
        ``missing`` is supplied by :meth:`_profile_scope`: derived from the
        segment reduction for G06-G10 and read from ``group_missing_dimension_facts``
        for G05.
        """
        if chart.segment_field is None:
            return (
                tuple(
                    ObservedBucket(
                        facts=census.facts,
                        available=True,
                        measure=item.coverage.measure,
                    )
                    for item in segments
                ),
                0,
                census.facts,
            )
        applicable = max(census.facts - missing, 0)
        if not chart.show_duration_average:
            return (
                tuple(
                    ObservedBucket(
                        facts=item.coverage.facts,
                        available=item.coverage.available,
                        measure=item.coverage.measure,
                    )
                    for item in segments
                ),
                missing,
                applicable,
            )
        return (
            tuple(_family_bucket(ratio) for ratio in families.values()),
            missing,
            applicable,
        )

    @staticmethod
    def _sort_profile_rows(
        rows: list[TypedRow], segment_key: str | None
    ) -> list[TypedRow]:
        """Group order first (selected brands alphabetical, pooled OTHERS last),
        then segment order (numeric for durations, label otherwise).

        This keeps the display grouping identical across compared periods while
        preserving numeric duration ordering inside each group.
        """

        def group_rank(row: TypedRow) -> tuple[int, str]:
            group = str(row.key.get("group"))
            # The pooled others group (``id == "others"``) sorts last.
            return (1 if group == "others" else 0, group)

        def segment_rank(row: TypedRow) -> tuple[float, str]:
            segment = row.key.get("segment")
            if segment_key == "duration_seconds":
                return (_numeric_key(segment), "")
            return (0.0, str(segment))

        return sorted(rows, key=lambda r: (group_rank(r), segment_rank(r)))

    # --- All-profile-years structure reads ----------------------------------

    async def _all_profile_years_results(
        self,
        definition: DashboardPackageDefinition,
        charts: dict[str, PackageChartDefinition],
        graph_by_chart: dict[str, UUID],
        dashboard_id: UUID,
        scope_base: RowScope,
        requested_chart_ids: list[str],
        selected_measure: str,
        db: AsyncSession,
    ) -> tuple[list[ChartResult], bool, list[int]]:
        """Build chart-order x year-ascending results from one pass per reduction."""
        ordered_ids = self._ordered_chart_ids(requested_chart_ids, definition)
        rank_chart = self._market_rank_source(definition, selected_measure)
        rank_graph_id = graph_by_chart[rank_chart.id]
        rank_scope = self._chart_scope(rank_chart, scope_base, selected_measure, None)
        available_years = sorted(
            await self.repo.profile_years(rank_graph_id, dashboard_id, rank_scope, db)
        )
        results: list[ChartResult] = []
        remaining_budget = self.max_rows_total
        output_limit = False
        if not available_years:
            empty_scope = self._structure_scope_for_year(rank_scope, None)
            for chart_id in ordered_ids:
                await _assembly_checkpoint()
                chart = charts[chart_id]
                if chart.is_observed_scatter:
                    observed_range = self._chart_observed_range(None, None)
                else:
                    graph_id = graph_by_chart.get(chart_id)
                    if graph_id is None:
                        raise AppException(
                            ErrorCode.GRAPH_NOT_FOUND, detail="Chart graph not found"
                        )
                    observed_range = await self._scope_chart_observed_range(
                        graph_id, dashboard_id, empty_scope, db
                    )
                result, _consumed = self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    empty_scope,
                    remaining_budget,
                    observed_range=observed_range,
                )
                results.append(result)
            return results, output_limit, []
        base_scope = self._structure_base_scope(rank_scope)
        per_year_scopes = {
            year: self._structure_scope_for_year(rank_scope, year)
            for year in available_years
        }
        rank_by_year = await self._entity_rank_by_year(
            rank_graph_id, dashboard_id, base_scope, db
        )
        graph_covered: dict[UUID, bool] = {}
        for chart_id in ordered_ids:
            await _assembly_checkpoint()
            chart = charts[chart_id]
            graph_id = graph_by_chart.get(chart_id)
            if graph_id is None:
                raise AppException(
                    ErrorCode.GRAPH_NOT_FOUND, detail="Chart graph not found"
                )
            if chart.is_observed_scatter:
                (
                    chart_results,
                    remaining_budget,
                    chart_limit,
                ) = await self._all_profile_scatter_years(
                    chart,
                    graph_id,
                    dashboard_id,
                    base_scope,
                    per_year_scopes,
                    rank_by_year,
                    available_years,
                    remaining_budget,
                    db,
                    graph_covered,
                )
            else:
                (
                    chart_results,
                    remaining_budget,
                    chart_limit,
                ) = await self._all_profile_chart_years(
                    definition,
                    chart,
                    graph_id,
                    dashboard_id,
                    base_scope,
                    per_year_scopes,
                    rank_by_year,
                    available_years,
                    selected_measure,
                    remaining_budget,
                    db,
                    graph_covered,
                )
            if chart_limit:
                output_limit = True
            results.extend(chart_results)
        return results, output_limit, [int(year) for year in available_years]

    async def _all_profile_chart_years(
        self,
        definition: DashboardPackageDefinition,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        base_scope: RowScope,
        per_year_scopes: dict[int, RowScope],
        rank_by_year: dict[int, dict[str, int]],
        available_years: list[int],
        selected_measure: str,
        remaining_budget: int,
        db: AsyncSession,
        graph_covered: dict[UUID, bool],
    ) -> tuple[list[ChartResult], int, bool]:
        """One reduction execution per statement, then per-year assembly."""
        if chart.segment_field is None:
            raise AppException(
                ErrorCode.VALIDATION_ERROR,
                detail="Profile chart requires a segment field",
            )
        rank_segments = chart.segment_field == "channel"
        segment_years = await self.repo.profile_segments_by_year(
            graph_id,
            dashboard_id,
            base_scope,
            chart.segment_field,
            self.max_rows_per_graph,
            db,
            rank_segments=rank_segments,
        )
        families_by_year: dict[int, dict[tuple[str, str | None], FamilyRatio]] = {}
        census_by_year: dict[int, tuple[int, int, bool, int, ObservedBounds]] = {}
        missing_by_year: dict[int, int] = {}
        if chart.show_duration_average:
            # The G05 family statement runs once for every year with each year's
            # own group budget: the distinct groups on that year's returned
            # segment page, simulated in the same chart-order x year order the
            # response budget rule applies.
            group_budgets: dict[int, int] = {}
            simulated = remaining_budget
            for year in available_years:
                data = segment_years.get(year)
                count = data.count if data is not None else 0
                budget = min(self.max_rows_per_graph, simulated)
                refused = count > budget
                page_segments = data.segments if data is not None else ()
                group_budgets[year] = (
                    len({(item.row[0], item.row[1]) for item in page_segments})
                    if not refused and count > 0 and page_segments
                    else 0
                )
                if not refused:
                    simulated -= count
            raw_measure, standard_measure = self._measure_family_pair(
                definition, selected_measure
            )
            families_by_year = await self.repo.duration_family_totals_by_year(
                graph_id,
                dashboard_id,
                base_scope,
                raw_measure,
                standard_measure,
                group_budgets,
                db,
            )
            census_by_year = await self.repo.scope_census_by_year(
                graph_id, dashboard_id, base_scope, db
            )
            missing_groups = await self.repo.group_missing_dimension_facts_by_year(
                graph_id,
                dashboard_id,
                base_scope,
                chart.segment_field,
                db,
            )
            missing_by_year = {
                year: sum(groups.values()) for year, groups in missing_groups.items()
            }
        results: list[ChartResult] = []
        remaining = remaining_budget
        output_limit = False
        for year in available_years:
            await _assembly_checkpoint()
            scope = per_year_scopes[year]
            if scope.date_start is None:
                result, consumed = self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    scope,
                    remaining,
                    observed_range=self._chart_observed_range(None, None),
                )
                if result.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
                    output_limit = True
                else:
                    remaining -= consumed
                results.append(result)
                continue
            data = segment_years.get(year)
            count = data.count if data is not None else 0
            segments: list[SegmentShare] = (
                list(data.segments) if data is not None else []
            )
            budget = min(self.max_rows_per_graph, remaining)
            if count > budget:
                summary_scope = data.scope if data is not None else None
                observed_range = self._chart_observed_range(
                    summary_scope.observed_start if summary_scope is not None else None,
                    summary_scope.observed_end if summary_scope is not None else None,
                )
                result, _consumed = self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    scope,
                    remaining,
                    count_override=count,
                    observed_range=observed_range,
                )
                output_limit = True
                results.append(result)
                continue
            census: _ScopeCensus
            if chart.show_duration_average:
                census_entry = census_by_year.get(year)
                if census_entry is None:
                    store_covered = await self._graph_covered_state(
                        graph_covered, graph_id, dashboard_id, db
                    )
                    census = _ScopeCensus(
                        facts=0,
                        covered_facts=0,
                        store_covered=store_covered,
                        observed=0,
                    )
                else:
                    (
                        facts_y,
                        covered_facts_y,
                        store_covered_y,
                        observed_y,
                        bounds_y,
                    ) = census_entry
                    census = _ScopeCensus(
                        facts=facts_y,
                        covered_facts=covered_facts_y,
                        store_covered=store_covered_y,
                        observed=observed_y,
                        observed_start=bounds_y.start,
                        observed_end=bounds_y.end,
                    )
                missing = missing_by_year.get(year, 0)
                families = families_by_year.get(year, {}) if segments else {}
                if segments and segments[0].scope is not None:
                    derived_scope = segments[0].scope
                    observed_range = self._chart_observed_range(
                        derived_scope.observed_start, derived_scope.observed_end
                    )
                elif data is not None and data.scope is not None:
                    summary_scope = data.scope
                    observed_range = self._chart_observed_range(
                        summary_scope.observed_start, summary_scope.observed_end
                    )
                else:
                    observed_range = self._chart_observed_range(
                        census.observed_start, census.observed_end
                    )
            elif segments:
                derived = segments[0].scope
                if derived is None:
                    raise AppException(
                        ErrorCode.INTERNAL_ERROR,
                        detail="Profile segment scope is missing",
                    )
                census = _ScopeCensus(
                    facts=derived.facts,
                    covered_facts=derived.covered_facts,
                    store_covered=derived.store_covered,
                )
                observed_range = self._chart_observed_range(
                    derived.observed_start, derived.observed_end
                )
                missing = derived.missing_facts
                families = {}
            elif data is not None and data.scope is not None:
                summary = data.scope
                census = _ScopeCensus(
                    facts=summary.facts,
                    covered_facts=summary.covered_facts,
                    store_covered=summary.store_covered,
                )
                observed_range = self._chart_observed_range(
                    summary.observed_start, summary.observed_end
                )
                missing = census.facts
                families = {}
            else:
                store_covered = await self._graph_covered_state(
                    graph_covered, graph_id, dashboard_id, db
                )
                census = _ScopeCensus(
                    facts=0,
                    covered_facts=0,
                    store_covered=store_covered,
                    observed=0,
                )
                observed_range = self._chart_observed_range(None, None)
                missing = 0
                families = {}
            result, consumed = await self._profile_result(
                definition,
                chart,
                selected_measure,
                scope,
                remaining,
                count=count,
                segments=segments,
                families=families,
                census=census,
                missing=missing,
                market_rank=rank_by_year.get(year, {}),
                rank_segments=rank_segments,
                observed_range=observed_range,
            )
            if result.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
                output_limit = True
            else:
                remaining -= consumed
            results.append(result)
        return results, remaining, output_limit

    async def _all_profile_scatter_years(
        self,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        base_scope: RowScope,
        per_year_scopes: dict[int, RowScope],
        rank_by_year: dict[int, dict[str, int]],
        available_years: list[int],
        remaining_budget: int,
        db: AsyncSession,
        graph_covered: dict[UUID, bool],
    ) -> tuple[list[ChartResult], int, bool]:
        """One scatter execution for all years, then per-year assembly."""
        if base_scope.entity_scope is None:
            raise AppException(
                ErrorCode.INTERNAL_ERROR,
                detail="Profile scatter requires an entity scope",
            )
        scatter_by_year = await self.repo.profile_scatter_by_year(
            graph_id,
            dashboard_id,
            base_scope,
            self.max_rows_per_graph,
            db,
        )
        census_by_year = await self.repo.scope_census_by_year(
            graph_id, dashboard_id, base_scope, db
        )
        results: list[ChartResult] = []
        remaining = remaining_budget
        output_limit = False
        for year in available_years:
            await _assembly_checkpoint()
            scope = per_year_scopes[year]
            if scope.profile_year is None:
                result, consumed = self._finalize(
                    chart,
                    [],
                    [],
                    [],
                    [],
                    [],
                    scope,
                    remaining,
                    observed_range=self._chart_observed_range(None, None),
                )
                if result.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
                    output_limit = True
                else:
                    remaining -= consumed
                results.append(result)
                continue
            entry = scatter_by_year.get(year)
            if entry is None:
                count = 0
                market = (0, 0.0, 0, 0, 0, 0)
                entities: list[tuple[str, float, int, int, int, int]] = []
            else:
                count, market, entities = entry
            census_entry = census_by_year.get(year)
            if census_entry is None:
                store_covered = await self._graph_covered_state(
                    graph_covered, graph_id, dashboard_id, db
                )
                census = _ScopeCensus(
                    facts=0,
                    covered_facts=0,
                    store_covered=store_covered,
                    observed=0,
                )
            else:
                (
                    facts_y,
                    covered_facts_y,
                    store_covered_y,
                    observed_y,
                    bounds_y,
                ) = census_entry
                census = _ScopeCensus(
                    facts=facts_y,
                    covered_facts=covered_facts_y,
                    store_covered=store_covered_y,
                    observed=observed_y,
                    observed_start=bounds_y.start,
                    observed_end=bounds_y.end,
                )
            result, consumed = await self._scatter_result(
                chart,
                scope,
                remaining,
                count=count,
                market=market,
                entities=entities,
                census=census,
                market_rank=rank_by_year.get(year, {}),
            )
            if result.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
                output_limit = True
            else:
                remaining -= consumed
            results.append(result)
        return results, remaining, output_limit

    # --- Scatter (G11) ------------------------------------------------------

    async def _profile_scatter_chart(
        self,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        remaining_budget: int,
        db: AsyncSession,
        *,
        structure_rank: dict[str, int] | None,
    ) -> tuple[ChartResult, int]:
        """Build the shipped entity scatter from one execution of its reduction.

        The repository returns the exact drawable count, the whole-scope market
        tuple and the page from a single statement, so the branches below are
        unchanged: an empty year returns the empty chart, a missing entity scope
        is an internal error, a count over the budget is refused with the same
        coverage pair the execution already carried, and a complete chart builds
        the same points in the same order with the same centres. Only how the
        repository obtained those values moved; the ``ChartResult`` payload did
        not.
        """
        year = scope.profile_year
        if year is None:
            # No profile year resolved under the rank graph means the chart
            # performs no row calculation; it carries an explicit observed-state
            # empty range without a second population read.
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                observed_range=self._chart_observed_range(None, None),
            )
        if scope.entity_scope is None:
            raise AppException(
                ErrorCode.INTERNAL_ERROR,
                detail="Profile scatter requires an entity scope",
            )

        budget = min(self.max_rows_per_graph, remaining_budget)
        count = 0
        market = (0, 0.0, 0, 0, 0, 0)
        entities: list[tuple[str, float, int, int, int, int]] = []
        if scope.date_start is not None:
            count, market, entities = await self.repo.profile_scatter(
                graph_id, dashboard_id, scope, budget, db
            )
        census = await _census(self.repo, graph_id, dashboard_id, scope, db)
        return await self._scatter_result(
            chart,
            scope,
            remaining_budget,
            count=count,
            market=market,
            entities=entities,
            census=census,
            market_rank=structure_rank,
        )

    async def _scatter_result(
        self,
        chart: PackageChartDefinition,
        scope: RowScope,
        remaining_budget: int,
        *,
        count: int,
        market: tuple[int, float, int, int, int, int],
        entities: Sequence[tuple[str, float, int, int, int, int]],
        census: _ScopeCensus,
        market_rank: dict[str, int] | None,
    ) -> tuple[ChartResult, int]:
        """Assemble one entity scatter result from already-fetched year data."""
        (
            market_size,
            market_rating,
            market_weeks,
            market_rating_weeks,
            scoped_facts,
            scoped_observed,
        ) = market
        budget = min(self.max_rows_per_graph, remaining_budget)
        observed_range = self._chart_observed_range(
            census.observed_start, census.observed_end
        )
        # Coverage states the census, never the outcome: an ``output_limit``
        # chart is never complete though ``measured_facts == applicable_facts``,
        # so guard on ``status`` before stating or exporting completeness.
        if count > budget:
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                scope,
                remaining_budget,
                count_override=count,
                metric_coverage=_measure_coverage(
                    scope.measure,
                    _ChartFacts(
                        (),
                        census,
                        observed_total=scoped_observed,
                        scoped_population=scoped_facts,
                    ),
                ),
                observed_range=observed_range,
            )
        if scope.entity_scope is None:
            raise AppException(
                ErrorCode.INTERNAL_ERROR,
                detail="Profile scatter requires an entity scope",
            )
        year = scope.profile_year
        if year is None:
            raise AppException(
                ErrorCode.INTERNAL_ERROR,
                detail="Profile scatter requires a structure year",
            )
        kind = DashboardQueryGroupKind(scope.entity_scope.dimension_mode.value)
        points: list[ProfileScatterPoint] = []
        for index, (
            entity,
            rating,
            weeks,
            rating_weeks,
            _rating_facts,
            _entity_facts,
        ) in enumerate(entities):
            await _assembly_checkpoint(index)
            points.append(
                ProfileScatterPoint(
                    group=GroupIdentity(
                        kind=kind,
                        value=entity,
                        id=self._group_id(kind, entity),
                        label=entity,
                    ),
                    total_rating=rating,
                    observed_weeks=weeks,
                    # The average uses only the observed weeks that carried the
                    # selected rating; every returned entity has at least one, so the
                    # denominator is always the rated weeks, never a fallback. An
                    # observed week without the rating is still counted on the X axis
                    # and is never read as a zero rating.
                    aww=rating / rating_weeks,
                )
            )
        metadata = ProfileScatter(
            year=year,
            points=points,
            x_center=TypedValue.of(market_weeks / market_size if market_size else None),
            # The Y centre averages the market's rating over the weeks that
            # actually carried it: an airing week without the selected rating
            # must not move the centre. No rated week means an unavailable centre.
            y_center=TypedValue.of(
                market_rating / market_rating_weeks if market_rating_weeks else None
            ),
        )
        return self._finalize(
            chart,
            [],
            [],
            [],
            [],
            [],
            scope,
            remaining_budget,
            count_override=count,
            market_rank=market_rank,
            profile_scatter=metadata,
            metric_coverage=_scatter_coverage(
                scope.measure,
                entities,
                census,
                scoped_facts=scoped_facts,
            ),
            observed_range=observed_range,
        )

    async def _scatter_chart(
        self,
        chart: PackageChartDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        selected_measure: str,
        active_week_threshold: float,
        reference_date: date,
        remaining_budget: int,
        db: AsyncSession,
    ) -> tuple[ChartResult, int]:
        scope = self._chart_scope(chart, scope_base, selected_measure, None)
        display_brands = scope.display_brands
        current_year, current_week, _ = reference_date.isocalendar()
        prior_year = current_year - 1
        current_start = date.fromisocalendar(current_year, 1, 1)
        missing_prior = current_week == 53 and self._iso_year_lacks_week53(prior_year)
        prior_start = None if missing_prior else date.fromisocalendar(prior_year, 1, 1)
        prior_end = (
            None if missing_prior else date.fromisocalendar(prior_year, current_week, 7)
        )
        prior_reason = (
            DashboardQueryValueReason.MISSING_ISO_WEEK if missing_prior else None
        )

        chart_scope = QueryScope(
            audience=scope.audience,
            category=scope.category,
            advertisers=list(scope.advertisers),
            date_start=current_start,
            date_end=reference_date,
            iso_year=current_year,
            iso_week_start=1,
            iso_week_end=current_week,
            current_partial_week=reference_date.isoweekday() < 7,
            prior_date_start=prior_start,
            prior_date_end=prior_end,
            prior_reason=prior_reason,
            active_week_threshold=active_week_threshold,
        )
        windows = [(current_year, current_start, reference_date)]
        if prior_start is not None and prior_end is not None:
            windows.append((prior_year, prior_start, prior_end))
        group_count, bounds = await self.repo.scatter_group_count(
            graph_id,
            dashboard_id,
            scope,
            tuple(windows),
            db,
        )
        observed_range = self._chart_observed_range(bounds.start, bounds.end)
        count = 2 * group_count
        budget = min(self.max_rows_per_graph, remaining_budget)
        if count == 0 or count > budget:
            return self._finalize(
                chart,
                [],
                [],
                [],
                [],
                [],
                chart_scope,
                remaining_budget,
                count_override=count,
                observed_range=observed_range,
            )
        weekly_budget = 53 * group_count
        current_weekly, current_counts = await self.repo.scatter_weekly(
            graph_id,
            dashboard_id,
            scope,
            current_start,
            reference_date,
            current_year,
            weekly_budget,
            db,
        )
        prior_weekly, prior_counts = (
            await self.repo.scatter_weekly(
                graph_id,
                dashboard_id,
                scope,
                prior_start,
                prior_end,
                prior_year,
                weekly_budget,
                db,
            )
            if prior_start is not None and prior_end is not None
            else ([], [])
        )
        facts, observed_facts, store_covered = await self.repo.scatter_window_census(
            graph_id,
            dashboard_id,
            scope,
            tuple(windows),
            db,
        )
        points, summaries = await self._scatter_math(
            current_weekly,
            prior_weekly,
            current_year,
            prior_year,
            active_week_threshold,
            display_brands,
            prior_reason,
        )
        return self._finalize(
            chart,
            [],
            [],
            [],
            points,
            summaries,
            chart_scope,
            remaining_budget,
            scope_override=chart_scope,
            count_override=count,
            metric_coverage=_weekly_scatter_coverage(
                scope.measure,
                current_counts + prior_counts,
                _ScopeCensus(
                    facts=facts, covered_facts=facts, store_covered=store_covered
                ),
                observed_facts,
            ),
            observed_range=observed_range,
        )

    async def _scatter_math(
        self,
        current_weekly: list[tuple[str, str | None, int, float | None]],
        prior_weekly: list[tuple[str, str | None, int, float | None]],
        current_year: int,
        prior_year: int,
        threshold: float,
        display_brands: tuple[str, ...],
        prior_reason: DashboardQueryValueReason | None = None,
    ) -> tuple[list[ScatterPoint], list[ScatterSummary]]:
        current_groups = await self._pool_weeks(current_weekly, threshold)
        prior_groups = await self._pool_weeks(prior_weekly, threshold)
        present = set(current_groups) | set(prior_groups)
        groups = [
            GroupIdentity.brand(brand)
            for brand in sorted(set(display_brands))
            if f"brand:{brand}" in present
        ]
        if "others" in present:
            groups.append(GroupIdentity.others("OTHERS"))
        points: list[ScatterPoint] = []
        for year, pooled, missing_reason in (
            (current_year, current_groups, DashboardQueryValueReason.NO_CURRENT_DATA),
            (
                prior_year,
                prior_groups,
                prior_reason or DashboardQueryValueReason.NO_PRIOR_DATA,
            ),
        ):
            for index, group in enumerate(groups):
                await _assembly_checkpoint(index)
                stats = pooled.get(group.id)
                if stats is None:
                    missing_aww = (
                        prior_reason
                        if year == prior_year and prior_reason
                        else DashboardQueryValueReason.NO_DEFINED_AWW
                    )
                    points.append(
                        ScatterPoint(
                            group=group,
                            iso_year=year,
                            x=TypedValue.unavailable(missing_reason),
                            y=TypedValue.unavailable(missing_aww),
                            active_weeks=TypedValue.unavailable(missing_reason),
                        )
                    )
                    continue
                numerator, active_count = stats
                points.append(
                    ScatterPoint(
                        group=group,
                        iso_year=year,
                        x=TypedValue.of(float(active_count)),
                        y=(
                            TypedValue.of(numerator / active_count)
                            if active_count
                            else TypedValue.unavailable(
                                DashboardQueryValueReason.NO_QUALIFYING_WEEKS
                            )
                        ),
                        active_weeks=TypedValue.of(float(active_count)),
                    )
                )
        summaries: list[ScatterSummary] = []
        for year in (current_year, prior_year):
            year_points = [p for p in points if p.iso_year == year]
            unavailable = prior_reason if year == prior_year else None
            summaries.append(
                ScatterSummary(
                    iso_year=year,
                    mean_aww=TypedValue.unavailable(unavailable)
                    if unavailable
                    else self._mean_aww(year_points),
                    mean_active_weeks=TypedValue.unavailable(unavailable)
                    if unavailable
                    else self._mean_active(year_points),
                )
            )
        return points, summaries

    async def _pool_weeks(
        self, weekly: list[tuple[str, str | None, int, float | None]], threshold: float
    ) -> dict[str, tuple[float, int]]:
        """Pool per display group: (all-period numerator, count of weeks > threshold).

        A week whose selected rating was never observed contributes to no
        pooled numerator and no active week, so the average is never diluted by
        a week that merely has no data.
        """
        pooled: dict[str, tuple[float, int]] = {}
        for index, (kind, value, _week, total) in enumerate(weekly):
            await _assembly_checkpoint(index)
            if total is None:
                continue
            gid = self._group_id(kind, value)
            numerator, active = pooled.get(gid, (0.0, 0))
            pooled[gid] = (numerator + total, active + (1 if total > threshold else 0))
        return pooled

    @staticmethod
    def _mean_aww(points: list[ScatterPoint]) -> TypedValue:
        defined = [p.y.value for p in points if p.y.value is not None]
        if not defined:
            return TypedValue.unavailable(DashboardQueryValueReason.NO_DEFINED_AWW)
        return TypedValue.of(sum(defined) / len(defined))

    @staticmethod
    def _mean_active(points: list[ScatterPoint]) -> TypedValue:
        known = [
            p.active_weeks.value for p in points if p.active_weeks.value is not None
        ]
        if not known:
            return TypedValue.unavailable(DashboardQueryValueReason.NO_DATA)
        return TypedValue.of(sum(known) / len(known))

    # --- Bounds -------------------------------------------------------------

    @staticmethod
    def _chart_observed_range(
        start: date | None,
        end: date | None,
    ) -> ChartObservedRange:
        """Wrap one chart's computed inclusive observed bounds."""
        return ChartObservedRange(
            coverage=DashboardQueryCoverage.OBSERVED_ONLY,
            observed_start=start,
            observed_end=end,
        )

    async def _scope_chart_observed_range(
        self,
        graph_id: UUID,
        dashboard_id: UUID,
        scope: RowScope,
        db: AsyncSession,
    ) -> ChartObservedRange:
        """Chart-level bounds from the index-supported row-scope aggregate.

        Used only for the unbounded profile structure scope that resolves no
        year or date interval (including the no-available-years entry), which
        has no grouped reduction row to state the scope's dates.
        """
        start, end = await self.repo.chart_observed_bounds(
            graph_id, dashboard_id, scope, db
        )
        return self._chart_observed_range(start, end)

    def _finalize(
        self,
        chart: PackageChartDefinition,
        rows: list[TypedRow],
        comparisons: list[ComparisonLine],
        annotations: list[ChartAnnotation],
        scatter_points: list[ScatterPoint],
        scatter_summaries: list[ScatterSummary],
        scope: RowScope | QueryScope,
        remaining_budget: int,
        *,
        scope_override: QueryScope | None = None,
        count_override: int | None = None,
        market_rank: dict[str, int] | None = None,
        comparable_ytd: ComparableYTD | None = None,
        segment_order: list[str] | None = None,
        profile_scatter: ProfileScatter | None = None,
        metric_coverage: MeasureCoverage | None = None,
        observed_range: ChartObservedRange | None = None,
    ) -> tuple[ChartResult, int]:
        """Refuse OUTPUT_LIMIT before any partial payload, stating the exact count.

        ``count_override`` is the exact total of the chart's reduced relation
        when that reduction states it itself: the window total its single
        statement carries, obtained without a second execution. The same value
        that bounded the page therefore states the refusal, so the payload can
        never claim a count the statement did not produce.

        ``metric_coverage`` is the per-measure evidence of the reduction that fed
        the chart; it is optional because a legacy store has none and keeps its
        exact legacy payload. Every reachable family attaches one on the refusal
        path by running its census there - the profile family fuses that census
        with its missing-dimension counts, and the entity scatter states
        ``measured_facts == 0`` because it emits no point - so a refusal never
        fetches the bounded page. The applied ``budget`` is stated as
        ``output_limit`` so the refusal message needs no literal.

        ``observed_range`` is the chart-level inclusive observed date evidence
        under this chart's graph and full applied row scope. Every COMPLETE,
        EMPTY and OUTPUT_LIMIT path attaches it so a refusal or an empty chart
        states explicit coverage facts rather than an absent or zero date.
        """
        true_count = count_override if count_override is not None else len(rows)
        chart_scope = scope_override or (
            scope if isinstance(scope, QueryScope) else self._query_scope(scope)
        )
        budget = min(self.max_rows_per_graph, remaining_budget)
        if true_count == 0:
            return (
                ChartResult(
                    chart_id=chart.id,
                    status=DashboardQueryRowStatus.EMPTY,
                    scope=chart_scope,
                    true_row_count=0,
                    returned_row_count=0,
                    profile_scatter=profile_scatter,
                    metric_coverage=metric_coverage,
                    observed_range=observed_range,
                ),
                0,
            )
        if true_count > budget:
            # OUTPUT_LIMIT carries its true count, the effective limit that
            # refused it, and no partial payload; it consumes no returned-row
            # allocation, so later complete charts fit.
            return (
                ChartResult(
                    chart_id=chart.id,
                    status=DashboardQueryRowStatus.OUTPUT_LIMIT,
                    scope=chart_scope,
                    true_row_count=true_count,
                    returned_row_count=0,
                    unavailable_reason=DashboardQueryValueReason.OUTPUT_LIMIT,
                    output_limit=budget,
                    metric_coverage=metric_coverage,
                    observed_range=observed_range,
                ),
                0,
            )
        group_ids = {str(row.key["group"]) for row in rows if "group" in row.key}
        group_ids.update(point.group.id for point in scatter_points)
        profile_points = (
            {point.group.id: point for point in profile_scatter.points}
            if profile_scatter is not None
            else {}
        )
        group_ids.update(profile_points)
        named_ids = group_ids - {"others"}
        if market_rank is None:
            named_order = sorted(named_ids)
        else:
            if not named_ids.issubset(market_rank):
                raise AppException(
                    ErrorCode.INTERNAL_ERROR,
                    detail="Market rank is missing a displayed entity",
                )
            named_order = sorted(named_ids, key=market_rank.__getitem__)
        groups: list[GroupIdentity] = []
        for group_id in named_order:
            kind, _, value = group_id.partition(":")
            groups.append(
                GroupIdentity(
                    kind=DashboardQueryGroupKind(kind),
                    value=value,
                    id=group_id,
                    label=value,
                )
            )
        if "others" in group_ids:
            groups.append(GroupIdentity.others("OTHERS"))
        if profile_scatter is not None:
            profile_scatter = profile_scatter.model_copy(
                update={
                    "points": [
                        profile_points[group_id]
                        for group_id in named_order
                        if group_id in profile_points
                    ],
                }
            )
        return (
            ChartResult(
                chart_id=chart.id,
                status=DashboardQueryRowStatus.COMPLETE,
                scope=chart_scope,
                groups=groups,
                rows=rows,
                comparisons=comparisons,
                annotations=annotations,
                scatter_points=scatter_points,
                scatter_summaries=scatter_summaries,
                true_row_count=true_count,
                returned_row_count=true_count,
                comparable_ytd=comparable_ytd,
                segment_order=segment_order,
                profile_scatter=profile_scatter,
                metric_coverage=metric_coverage,
                observed_range=observed_range,
            ),
            true_count,
        )

    def _query_scope(self, scope: RowScope) -> QueryScope:
        return QueryScope(
            audience=scope.audience,
            category=scope.category,
            advertisers=list(scope.advertisers),
            date_start=scope.date_start,
            date_end=scope.date_end,
            profile_year=scope.profile_year,
        )

    # --- Options ------------------------------------------------------------

    async def _option_pages(
        self,
        definition: DashboardPackageDefinition,
        dashboard_id: UUID,
        request: DashboardPackageQueryRequest,
        scope_base: RowScope,
        graphs: dict[str, UUID],
        db: AsyncSession,
    ) -> list[OptionPage]:
        if not request.options:
            return []
        controls = {control.id: control for control in definition.filters}
        common_graph_id = graphs[definition.layout.sections[0].chart_ids[0]]
        resolved: list[
            tuple[PackageFilterDefinition, QueryOptionControl, str | None]
        ] = []
        for page_request in request.options:
            await _assembly_checkpoint()
            control = controls.get(page_request.control_id)
            if control is None:
                raise AppException(
                    ErrorCode.VALIDATION_ERROR, detail="Unknown option control"
                )
            resolved.append((
                control,
                page_request,
                self._data_vocabulary_key(control, request.entity_scope),
            ))
        # One statement serves every control whose rendered row predicate is
        # equal: a control that clears its own predicate gets its own group, and
        # a control whose slots are not predicates at all (the entity selection,
        # the dimension mode) shares the group its predicate belongs to.
        group_contexts: dict[tuple[object, ...], tuple[RowScope, bool]] = {}
        grouped: dict[tuple[object, ...], list[int]] = {}
        for index, (control, _, dim_key) in enumerate(resolved):
            if dim_key is None or dim_key == "date":
                continue
            context = self._option_context(control, scope_base)
            finite = (
                dim_key == "year"
                and context.entity_scope is not None
                and (
                    context.date_start in (date.min, date.max)
                    or context.date_end in (date.min, date.max)
                )
            )
            key = self._option_context_key(context, finite)
            group_contexts.setdefault(key, (context, finite))
            grouped.setdefault(key, []).append(index)
        batched: dict[int, tuple[int, list[str], list[str]]] = {}
        for key, indexes in grouped.items():
            context, finite = group_contexts[key]
            specs: list[OptionVocabularyRequest] = []
            for index in indexes:
                control, page_request, dim_key = resolved[index]
                assert dim_key is not None
                specs.append(
                    self._option_vocabulary_request(
                        control, page_request, dim_key, request
                    )
                )
            results = await self.repo.option_vocabularies(
                common_graph_id,
                dashboard_id,
                context,
                specs,
                db,
                finite_date_bounds=finite,
            )
            batched.update(zip(indexes, results, strict=True))
        pages: list[OptionPage] = []
        for index, (control, page_request, _) in enumerate(resolved):
            values = batched.get(index)
            if values is not None:
                count, page, complete = values
                pages.append(
                    self._assemble_option_page(
                        control,
                        page_request,
                        count,
                        page,
                        complete,
                        self._own_selections(control, request),
                    )
                )
                continue
            pages.append(
                await self._option_page(
                    control,
                    common_graph_id,
                    dashboard_id,
                    scope_base,
                    request,
                    page_request,
                    db,
                )
            )
        return pages

    async def _option_page(
        self,
        control: PackageFilterDefinition,
        graph_id: UUID,
        dashboard_id: UUID,
        scope_base: RowScope,
        request: DashboardPackageQueryRequest,
        page_request: QueryOptionControl,
        db: AsyncSession,
    ) -> OptionPage:
        """Page alternative candidates and validate selections against the full context."""
        selected = self._own_selections(control, request)
        dim_key = self._data_vocabulary_key(control, request.entity_scope)
        if dim_key is None:
            if (
                request.entity_scope is not None
                and control.parameter == "dimension_mode"
            ):
                values = [mode.value for mode in DashboardQueryDimensionMode]
                complete = values
            else:
                values = self._static_option_values(control)
                complete = self._static_complete_values(control)
            count = len(values)
            page = values[
                page_request.offset : page_request.offset + page_request.limit
            ]
        else:
            context = self._option_context(control, scope_base)
            excluded = (
                ()
                if request.entity_scope is not None and dim_key == "year"
                else selected
            )
            count, page, complete = await self.repo.option_page(
                graph_id,
                dashboard_id,
                dim_key,
                context,
                excluded,
                selected,
                page_request.offset,
                page_request.limit,
                db,
                search=page_request.search,
            )
        return self._assemble_option_page(
            control, page_request, count, page, complete, selected
        )

    def _option_vocabulary_request(
        self,
        control: PackageFilterDefinition,
        page_request: QueryOptionControl,
        dim_key: str,
        request: DashboardPackageQueryRequest,
    ) -> OptionVocabularyRequest:
        """One data-derived vocabulary spec for its context group's statement."""
        selected = self._own_selections(control, request)
        excluded = (
            () if request.entity_scope is not None and dim_key == "year" else selected
        )
        return OptionVocabularyRequest(
            dim_key=dim_key,
            offset=page_request.offset,
            limit=page_request.limit,
            exclude_values=excluded,
            selected_values=selected,
            search=page_request.search,
        )

    @staticmethod
    def _option_context_key(
        context: RowScope, finite_date_bounds: bool
    ) -> tuple[object, ...]:
        """The identity of the row predicate ``row_conditions`` renders.

        Two controls share one statement exactly when the predicate rendered for
        them is equal, so the key carries every slot that predicate reads:
        audience, the legacy ``category`` and ``advertisers`` selections, the
        ``entity_scope.category_ids`` selection, the date interval
        (``date_start``/``date_end``) and ``profile_year``.

        It deliberately leaves out ``entity_scope.entity_ids`` and
        ``entity_scope.dimension_mode``: ``row_conditions`` never reads them —
        they only shape a chart's grouping and the entity control's own value
        expression — so a brand toggle cannot change any option vocabulary and
        must not re-key a context. ``display_brands`` is omitted for the same
        reason, and because ``_option_context`` clears it for every control
        anyway. ``profile_year`` is likewise ``None`` for every option context,
        but it stays in the key because the predicate does read it, so a context
        that ever carried a year cannot silently merge with one that does not.

        ``finite_date_bounds`` is part of the identity only when it changes the
        rendered statement: at an infinite endpoint the year control binds a
        typed literal instead of relying on the driver's infinity mapping, which
        still matches the same rows as the other controls, so the caller
        normalizes the flag before keying.

        An absent ``entity_scope`` and a present one with no ``category_ids``
        render the same predicate — no category condition — and so do share one
        context.
        """
        entity_scope = context.entity_scope
        return (
            context.audience,
            context.category,
            tuple(context.advertisers),
            context.date_start,
            context.date_end,
            context.profile_year,
            () if entity_scope is None else tuple(entity_scope.category_ids),
            finite_date_bounds,
        )

    @staticmethod
    def _assemble_option_page(
        control: PackageFilterDefinition,
        page_request: QueryOptionControl,
        count: int,
        page: Sequence[str],
        complete: Sequence[str],
        selected: Sequence[str],
    ) -> OptionPage:
        """One bounded page with validity computed against the complete relation."""
        valid_values = set(complete)
        return OptionPage(
            control_id=control.id,
            total_count=count,
            offset=page_request.offset,
            limit=page_request.limit,
            values=[OptionValue(value=value, label=value) for value in page],
            validity=SelectedValueValidity(
                control_id=control.id,
                valid=[value for value in selected if value in valid_values],
                invalid=[value for value in selected if value not in valid_values],
            ),
        )

    @staticmethod
    def _data_vocabulary_key(
        control: PackageFilterDefinition,
        entity_scope: QueryEntityScope | None,
    ) -> str | None:
        """The data-derived option key of a control, or ``None`` for a static one.

        ``rating``/measure controls enumerate frozen resource values, and the
        dimension-mode control enumerates its enum under a marked scope; neither
        runs SQL. Every other control selects an observed data vocabulary.
        """
        if entity_scope is not None and control.parameter == "dimension_mode":
            return None
        if control.parameter == "measure" or control.options_from_data is False:
            return None
        return DashboardQueryService._option_dim_key(control, entity_scope)

    @staticmethod
    def _static_option_values(control: PackageFilterDefinition) -> list[str]:
        """Static controls enumerate no data values; their labels are resource-fixed."""
        return []

    @staticmethod
    def _static_complete_values(control: PackageFilterDefinition) -> list[str]:
        """A measure control's valid values are its frozen resource defaults."""
        if control.parameter == "measure" and isinstance(control.default, str):
            return [control.default]
        return []

    @staticmethod
    def _option_dim_key(
        control: PackageFilterDefinition, entity_scope: QueryEntityScope | None
    ) -> str:
        """The allowlisted JSONB/derived key for a data-derived control."""
        if entity_scope is not None and control.parameter == "entity_ids":
            return str(entity_scope.dimension_mode.value)
        if control.field == "year":
            return "year"
        if control.field == "date":
            return "date"
        return str(control.field or control.id)

    def _own_selections(
        self, control: PackageFilterDefinition, request: DashboardPackageQueryRequest
    ) -> tuple[str, ...]:
        """The values a control's own selection excludes from discovery."""
        if request.entity_scope is not None:
            if control.field == "category":
                return tuple(request.entity_scope.category_ids)
            if control.parameter == "entity_ids":
                return tuple(request.entity_scope.entity_ids)
            if control.parameter == "dimension_mode":
                return (request.entity_scope.dimension_mode.value,)
            if control.field == "year" and request.profile_year is not None:
                return (str(request.profile_year),)
        if control.field == "audience":
            return (request.audience,) if request.audience else ()
        if control.field == "category":
            return (request.category,) if request.category else ()
        if control.field == "advertiser":
            return tuple(request.advertisers)
        if control.field == "brand":
            return tuple(request.display_brands)
        return ()

    @staticmethod
    def _option_context(
        control: PackageFilterDefinition, scope_base: RowScope
    ) -> RowScope:
        """Applicable row context with the control's own field excluded.

        The global option context excludes profile year (a profile-only choice
        must not narrow annual/weekly controls); profile-year candidates derive
        the calendar year from ``dims.date`` under the general row context,
        excluding the year itself so its own selection cannot hide alternatives.
        Measure/display-brand selection never restricts eligibility, so display
        brands are cleared here.

        Task 374 derives each control's ``context_slots`` by evaluating this
        function one slot at a time, so this is the only place that decides what
        a control's own option context reads.
        """
        entity_scope = scope_base.entity_scope
        if entity_scope is not None and control.field == "category":
            entity_scope = entity_scope.model_copy(update={"category_ids": []})
        return RowScope(
            audience=None if control.field == "audience" else scope_base.audience,
            measure=scope_base.measure,
            category=None if control.field == "category" else scope_base.category,
            advertisers=() if control.field == "advertiser" else scope_base.advertisers,
            date_start=None if control.field == "date" else scope_base.date_start,
            date_end=None if control.field == "date" else scope_base.date_end,
            profile_year=None,
            display_brands=(),
            entity_scope=entity_scope,
            allowed_measures=scope_base.allowed_measures,
        )

    @classmethod
    def _option_context_slots(
        cls,
        control: PackageFilterDefinition,
        *,
        entity_scope_mode: bool,
        measure: str,
        allowed_measures: frozenset[str],
    ) -> tuple[OptionContextSlot, ...]:
        """The request slots this control's own option read actually varies with.

        Derived, never transcribed: the two functions the option read executes —
        the row context :meth:`_option_context` (compared through
        :meth:`_option_context_key`) and the value-expression key
        :meth:`_option_dim_key` — are evaluated once per candidate slot with a
        sentinel value, and a slot is declared exactly when changing it moves one
        of those answers. The control's own slot is excluded by construction:
        ``_option_context`` clears it, so its probe yields the base answer.
        ``entity_scope_mode`` selects the V2 candidate vocabulary (the legacy
        ``category``/``advertisers``/``display_brands`` request fields are
        refused for such a package, so they cannot vary).
        """
        candidates = (
            _OPTION_CONTEXT_SLOTS_V2 if entity_scope_mode else _OPTION_CONTEXT_SLOTS_V1
        )

        def read(vary: OptionContextSlot | None) -> tuple[object, ...]:
            entity_scope = cls._probe_entity_scope(entity_scope_mode, vary)
            dim_key = cls._data_vocabulary_key(control, entity_scope)
            if dim_key is None:
                # A static vocabulary (rating, dimension mode) runs no SQL and
                # never consults the row context, so no slot can move it.
                return ("static",)
            scope = cls._probe_row_scope(
                measure, entity_scope_mode, vary, allowed_measures
            )
            return (
                cls._option_context_key(cls._option_context(control, scope), False),
                dim_key,
            )

        base = read(None)
        return tuple(slot for slot in candidates if read(slot) != base)

    @staticmethod
    def _probe_entity_scope(
        entity_scope_mode: bool, vary: OptionContextSlot | None
    ) -> QueryEntityScope | None:
        if not entity_scope_mode:
            return None
        return QueryEntityScope(
            dimension_mode=(
                DashboardQueryDimensionMode.ADVERTISER
                if vary is OptionContextSlot.DIMENSION_MODE
                else DashboardQueryDimensionMode.BRAND
            ),
            category_ids=(
                ["probe-category-b"]
                if vary is OptionContextSlot.CATEGORY_IDS
                else ["probe-category-a"]
            ),
            entity_ids=(
                ["probe-entity-b"]
                if vary is OptionContextSlot.ENTITY_IDS
                else ["probe-entity-a"]
            ),
        )

    @staticmethod
    def _probe_row_scope(
        measure: str,
        entity_scope_mode: bool,
        vary: OptionContextSlot | None,
        allowed_measures: frozenset[str],
    ) -> RowScope:
        """One sentinel scope; ``vary`` moves exactly one slot off its base value."""

        def pick(slot: OptionContextSlot, base: str, moved: str) -> str:
            return moved if vary is slot else base

        # A V2 request cannot carry the legacy entity fields, so its probe keeps
        # them constant; a V1 request has no entity scope at all.
        advertisers = (
            ()
            if entity_scope_mode
            else (pick(OptionContextSlot.ADVERTISERS, "probe-adv-a", "probe-adv-b"),)
        )
        return RowScope(
            audience=pick(
                OptionContextSlot.AUDIENCE, "probe-audience-a", "probe-audience-b"
            ),
            measure=measure,
            category=(
                None
                if entity_scope_mode
                else pick(OptionContextSlot.CATEGORY, "probe-cat-a", "probe-cat-b")
            ),
            advertisers=advertisers,
            date_start=(
                _PROBE_DATE_B
                if vary is OptionContextSlot.DATE_INTERVAL
                else _PROBE_DATE_A
            ),
            date_end=(
                _PROBE_DATE_D
                if vary is OptionContextSlot.DATE_INTERVAL
                else _PROBE_DATE_C
            ),
            profile_year=(
                _PROBE_YEAR_B
                if vary is OptionContextSlot.PROFILE_YEAR
                else _PROBE_YEAR_A
            ),
            display_brands=(
                ()
                if entity_scope_mode
                else (
                    pick(
                        OptionContextSlot.DISPLAY_BRANDS,
                        "probe-brand-a",
                        "probe-brand-b",
                    ),
                )
            ),
            entity_scope=DashboardQueryService._probe_entity_scope(
                entity_scope_mode, vary
            ),
            allowed_measures=allowed_measures,
        )

    # --- Coverage -----------------------------------------------------------

    async def _coverage(
        self,
        definition: DashboardPackageDefinition,
        dashboard_id: UUID,
        request: DashboardPackageQueryRequest,
        graphs: dict[str, UUID],
        db: AsyncSession,
    ) -> CoverageMetadata:
        """The computed coverage of a chart read: exact counters, observed-only.

        Only a request that asks for chart ids reaches this (task 372); an
        options-only read states ``UNCOMPUTED`` instead and performs no
        full-relation aggregate.
        """
        common_graph_id = graphs[definition.layout.sections[0].chart_ids[0]]
        start, end, count = await self.repo.observed_range(
            common_graph_id, dashboard_id, request.audience, db
        )
        gaps = start is not None and end is not None and count < (end - start).days + 1
        return CoverageMetadata(
            coverage=DashboardQueryCoverage.OBSERVED_ONLY,
            observed_start=start,
            observed_end=end,
            observed_date_count=count,
            observed_gaps=gaps,
        )

    # --- Helpers ------------------------------------------------------------

    @staticmethod
    async def _stack_annotations(
        rows: list[TypedRow], *, weekly: bool
    ) -> list[ChartAnnotation]:
        """Sum each complete displayed bucket once, preserving known zero."""
        totals: dict[tuple[int, ...], float] = {}
        bucket: tuple[int, ...]
        for index, row in enumerate(rows):
            await _assembly_checkpoint(index)
            if weekly:
                year, week = row.key["iso_year"], row.key["iso_week"]
                assert isinstance(year, int) and isinstance(week, int)
                bucket = (year, week)
            else:
                year = row.key["year"]
                assert isinstance(year, int)
                bucket = (year,)
            value = row.values["value"].value
            if value is None:
                # An unobserved series contributes nothing to its stack total;
                # the total itself stays a real sum of the series it has.
                continue
            totals[bucket] = totals.get(bucket, 0.0) + value
        return [
            ChartAnnotation(
                key=f"stack:iso:{bucket[0]}:{bucket[1]}"
                if weekly
                else f"stack:year:{bucket[0]}",
                kind=DashboardQueryAnnotationKind.STACK_TOTAL,
                dimensions={"iso_year": bucket[0], "iso_week": bucket[1]}
                if weekly
                else {"year": bucket[0]},
                value=TypedValue.of(total),
            )
            for bucket, total in sorted(totals.items())
        ]

    @staticmethod
    def _group_id(kind: str, value: str | None) -> str:
        if kind == DashboardQueryGroupKind.OTHERS.value or value is None:
            return "others"
        return f"{kind}:{value}"


def _is_statement_timeout(exc: DBAPIError) -> bool:
    """Whether a DBAPI error is a PostgreSQL statement-timeout cancellation.

    Detection is by SQLSTATE, never by message text. SQLAlchemy's asyncpg
    dialect raises ``sqlalchemy.exc.DBAPIError`` (typically ``OperationalError``)
    wrapping the asyncpg exception whose ``sqlstate`` is ``57014``; the code is
    mirrored onto ``exc.orig.sqlstate`` and, when present, ``exc.orig.pgcode``.
    A ``DBAPIError`` whose ``is_disconnect`` is set is a broken connection, not
    a timeout, and is deliberately excluded.
    """
    if getattr(exc, "is_disconnect", False):
        return False
    original = exc.orig
    sqlstate = (
        getattr(original, "sqlstate", None)
        or getattr(original, "pgcode", None)
        or getattr(original, "code", None)
    )
    return sqlstate == _QUERY_CANCELED_SQLSTATE


def _numeric_key(value: str | int | None) -> float:
    if value is None:
        return float("inf")
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("inf")


def _is_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
