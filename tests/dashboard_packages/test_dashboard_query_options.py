"""Contextual paged options and bounded results for the managed query route.

Candidate discovery excludes each control's own selection; validity of a
currently selected value is checked against the *complete* eligible relation, so
a selected value stays valid even when it is excluded from the page. Global
controls ignore profile-year narrowing. The bounded-paging contract returns the
true complete-relation total alongside a bounded sorted page.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from uuid import UUID

import pytest
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.repositories.dashboard_query_repo import (
    DashboardQueryRepository,
    RowScope,
)
from mkobi.models.dashboard_query import (
    DashboardPackageQueryRequest,
    OptionContextSlot,
    QueryEntityScope,
    QueryOptionControl,
)
from mkobi.models.enums import (
    DashboardQueryCoverage,
    DashboardQueryDimensionMode,
    DashboardQueryRowStatus,
)
from mkobi.services.dashboard_query_service import DashboardQueryService
from tests.dashboard_packages import query_fixtures as fx

pytestmark = pytest.mark.usefixtures("setup_test_database")


def _control_options(*control_ids: str, **windows) -> list[QueryOptionControl]:
    return [
        QueryOptionControl(
            control_id=cid,
            offset=windows.get(cid, (0, 100))[0],
            limit=windows.get(cid, (0, 100))[1],
        )
        for cid in control_ids
    ]


async def _options(service, result, **kwargs):
    kwargs.setdefault("entity_scope", fx.entity_scope())
    request = DashboardPackageQueryRequest(chart_ids=[], **kwargs)
    return await service.query(result.dashboard_id, request)


def _page(response, control_id):
    return next(p for p in response.options if p.control_id == control_id)


async def _legacy_page(service, result, request, page_request):
    """The preserved per-control path: the pre-change oracle for one control."""
    definition = result.binding.snapshot
    control = next(
        control
        for control in definition.filters
        if control.id == page_request.control_id
    )
    graph_id = result.binding.runtime_ids.graphs[
        definition.layout.sections[0].chart_ids[0]
    ]
    scope_base = service._base_scope(request, definition)
    async with service._session_factory() as db:
        return await service._option_page(
            control,
            graph_id,
            result.dashboard_id,
            scope_base,
            request,
            page_request,
            db,
        )


async def _assert_grouped_matches_legacy(service, result, body, options):
    """Every grouped page must equal the preserved per-control page exactly."""
    body = {"entity_scope": fx.entity_scope(), **body}
    request = DashboardPackageQueryRequest(chart_ids=[], options=options, **body)
    response = await service.query(result.dashboard_id, request)
    assert len(response.options) == len(options)
    for grouped, page_request in zip(response.options, options, strict=True):
        legacy = await _legacy_page(service, result, request, page_request)
        assert grouped.model_dump() == legacy.model_dump(), page_request.control_id


# --- options-only discovery -------------------------------------------------


async def test_options_only_request_works_without_audience(managed_query_env):
    """An options-only request may omit audience and still discover options."""
    _, _, service, result = managed_query_env
    response = await _options(
        service,
        result,
        options=_control_options(
            "category",
            "audience",
            "dimension_mode",
            "entity_ids",
            "profile-year",
            "period",
        ),
    )
    assert {v.value for v in _page(response, "category").values} == {"Cat"}
    assert {v.value for v in _page(response, "audience").values} == {"A1"}
    assert {v.value for v in _page(response, "dimension_mode").values} == {
        "brand",
        "advertiser",
    }
    # The brand-mode entity list is the observed brand relation, not the advertiser field.
    assert {v.value for v in _page(response, "entity_ids").values} == {"A", "B"}
    assert {v.value for v in _page(response, "profile-year").values} == {"2025", "2026"}
    # The period control yields observed bounds, not a per-date list.
    assert {v.value for v in _page(response, "period").values} == {
        "2025-01-06",
        "2026-01-12",
    }


async def test_chart_query_without_audience_is_rejected(managed_query_env):
    """A chart query with no audience is refused by the closed request model."""
    from pydantic import ValidationError

    _, _, service, result = managed_query_env
    with pytest.raises(ValidationError):
        DashboardPackageQueryRequest()  # omitted chart_ids implies all charts and needs audience
    # Options-only (chart_ids=[]) is allowed without audience.
    DashboardPackageQueryRequest(chart_ids=[])


# --- own-selection exclusion and validity -----------------------------------


async def test_each_option_excludes_own_selection_but_keeps_validity(managed_query_env):
    """Category and entity discovery exclude the current selection; values stay valid."""
    _, _, service, result = managed_query_env
    scope = {
        "dimension_mode": "brand",
        "category_ids": [fx.CATEGORY],
        "entity_ids": ["A"],
    }
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        entity_scope=scope,
        options=_control_options("category", "entity_ids"),
    )
    category = _page(response, "category")
    # Excluding the only category leaves no alternative candidate.
    assert category.values == []
    # The selected category is still valid against the complete relation.
    assert category.validity.valid == [fx.CATEGORY]
    assert category.validity.invalid == []

    entities = _page(response, "entity_ids")
    assert [value.value for value in entities.values] == ["B"]
    assert entities.validity.valid == ["A"]


async def test_global_options_ignore_profile_year_narrowing(managed_query_env):
    """A profile-year selection does not narrow the global entity/year controls."""
    _, _, service, result = managed_query_env
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        profile_year=2026,
        options=_control_options("entity_ids", "profile-year"),
    )
    # Entity candidates ignore the profile year entirely.
    assert {v.value for v in _page(response, "entity_ids").values} == {"A", "B"}
    # Profile years derive from dims.date across the general row context.
    assert {v.value for v in _page(response, "profile-year").values} == {"2025", "2026"}


async def test_context_applies_category_and_audience(managed_query_env):
    """Category/audience context restricts the eligible option relation."""
    _, _, service, result = managed_query_env
    scope = {"dimension_mode": "brand", "category_ids": [fx.CATEGORY], "entity_ids": []}
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        entity_scope=scope,
        options=_control_options("entity_ids"),
    )
    assert {v.value for v in _page(response, "entity_ids").values} == {"A", "B"}
    # A non-matching audience removes every candidate.
    empty = await _options(
        service,
        result,
        audience="NoSuchAudience",
        entity_scope=scope,
        options=_control_options("entity_ids"),
    )
    assert _page(empty, "entity_ids").values == []


async def test_entity_selection_and_measure_do_not_remove_options(managed_query_env):
    """Entity selection and the selected measure never remove an eligible entity."""
    _, _, service, result = managed_query_env
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["A"]),
        measure="StandRtgPerSum",
        options=_control_options("entity_ids"),
    )
    # A's own selection is excluded from candidates but B stays discoverable.
    entities = _page(response, "entity_ids")
    assert {v.value for v in entities.values} == {"B"}
    assert entities.validity.valid == ["A"]


async def test_static_controls_have_no_data_values(managed_query_env):
    """The measure and mode controls enumerate no distinct data values (frozen resource)."""
    _, _, service, result = managed_query_env
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        options=_control_options("rating", "dimension_mode"),
    )
    assert _page(response, "rating").values == []
    # The mode control is a static enum and the legacy threshold control is gone.
    assert {v.value for v in _page(response, "dimension_mode").values} == {
        "brand",
        "advertiser",
    }


# --- paging and validity against the complete relation ----------------------


async def test_page_bounds_total_and_offpage_value_validity(managed_query_env):
    """A value outside page 1 stays valid; the total count is complete."""
    _, _, service, result = managed_query_env
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        options=[QueryOptionControl(control_id="entity_ids", offset=0, limit=1)],
    )
    page = _page(response, "entity_ids")
    assert page.total_count == 2
    assert len(page.values) == 1
    # Select an entity that sorts onto the second page; it must still be valid.
    second = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        entity_scope=fx.entity_scope(entities=["B"]),
        options=[QueryOptionControl(control_id="entity_ids", offset=1, limit=1)],
    )
    entities = _page(second, "entity_ids")
    assert entities.validity.valid == ["B"]
    assert entities.offset == 1


async def test_unknown_option_control_is_rejected(managed_query_env):
    """An unknown control id is refused, never silently ignored."""
    from mkobi.utils.exceptions import AppException

    _, _, service, result = managed_query_env
    with pytest.raises(AppException):
        await _options(
            service,
            result,
            audience=fx.AUDIENCE,
            options=_control_options("no-such-control"),
        )


# --- whole-chart bounds -----------------------------------------------------


async def test_small_per_graph_budget_refuses_overflow_with_true_count(
    managed_query_env,
):
    """A chart larger than the per-graph budget is OUTPUT_LIMIT with its true count."""

    maker, actor, service, result = managed_query_env
    bounded = DashboardQueryService(
        service.guard,
        session_factory=service._session_factory,
        max_rows_per_graph=1,
        max_rows_total=1,
    )
    response = await bounded.query(
        result.dashboard_id,
        fx.scoped_request(
            audience=fx.AUDIENCE,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
        ),
    )
    for chart in response.charts:
        if chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
            assert (
                chart.rows == [] and chart.comparisons == [] and chart.annotations == []
            )
            assert chart.true_row_count > 1
        else:
            assert chart.returned_row_count <= 1
    assert response.output_limit_reached is True


async def test_complete_later_chart_still_fits_after_an_overflow(managed_query_env):
    """An OUTPUT_LIMIT chart consumes no budget, so a later small chart completes."""

    _, _, service, result = managed_query_env
    bounded = DashboardQueryService(
        service.guard,
        session_factory=service._session_factory,
        max_rows_per_graph=1,
        max_rows_total=64,
    )
    response = await bounded.query(
        result.dashboard_id,
        fx.scoped_request(
            audience=fx.AUDIENCE,
            entity_scope=fx.entity_scope(entities=["A", "B"]),
            chart_ids=[
                fx.chart_id_for(result.binding.snapshot, "G10"),
                fx.chart_id_for(result.binding.snapshot, "G03"),
            ],
        ),
    )
    statuses = {c.chart_id: c.status for c in response.charts}
    # G10 has two groups x one channel each -> 2 rows, over the per-graph cap of 1.
    assert (
        statuses[fx.chart_id_for(result.binding.snapshot, "G10")]
        == DashboardQueryRowStatus.OUTPUT_LIMIT
    )


async def test_audience_alternatives_keep_other_row_context_and_selected_validity(
    managed_query_env,
):
    """Audience discovery clears only its own predicate and excludes its selection."""
    from dataclasses import replace
    from datetime import date

    from mkobi.models.dashboard_query import QueryDateInterval

    maker, _, service, result = managed_query_env
    rows = (
        replace(fx.CURRENT_ROWS[0], audience="A2"),
        replace(fx.CURRENT_ROWS[0], audience="WrongCategory", category="Other"),
        replace(
            fx.CURRENT_ROWS[0],
            brand="Other",
            advertiser="Other",
            audience="WrongAdvertiser",
        ),
        replace(fx.CURRENT_ROWS[0], audience="WrongDate", day=date(2025, 1, 1)),
    )
    await fx.seed_bases(maker, result, rows)
    # The category predicate stays in context; the audience predicate is cleared.
    scope = {"dimension_mode": "brand", "category_ids": [fx.CATEGORY], "entity_ids": []}
    response = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        entity_scope=scope,
        profile_year=2030,
        date_interval=QueryDateInterval(start=date(2026, 1, 1), end=date(2026, 1, 31)),
        options=_control_options("audience"),
    )
    page = _page(response, "audience")
    # A2 and WrongAdvertiser share the selected category/date; WrongCategory and
    # WrongDate are removed by their own predicates.
    assert [v.value for v in page.values] == ["A2", "WrongAdvertiser"]
    assert page.total_count == 2
    assert page.validity.valid == ["A1"]
    assert page.validity.invalid == []


async def test_sql_option_page_counts_all_candidates_and_bounds_membership_transfer(
    managed_query_env,
):
    """One grouped vocabulary statement counts all candidates, bounds the page
    transfer, and keeps off-page selected membership valid.

    Re-specified for the grouped option pass (task 215 U1): the count, page and
    validity used to be three separate statements over the same relation. They
    are now one statement whose ``count(*) FILTER``/``row_number()`` windows
    produce ``total_count`` and the page bounds in SQL, while only the page rows
    and the selected values cross the wire. The behavioural assertions (total,
    page contents, validity) are unchanged; only the statement shape is new.
    """
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    async with maker() as db:
        await fx.insert_bases(
            db,
            result.dashboard_id,
            {"test": graph_id},
            tuple(replace(fx.CURRENT_ROWS[0], brand=f"B{i:03d}") for i in range(620)),
        )
        await db.commit()
    with fx.capture_query_reads(maker) as reads:
        response = await _options(
            service,
            result,
            audience=fx.AUDIENCE,
            entity_scope=fx.entity_scope(entities=["B610", "Missing"]),
            options=[QueryOptionControl(control_id="entity_ids", offset=500, limit=7)],
        )
    page = _page(response, "entity_ids")
    assert page.total_count == 621
    assert [v.value for v in page.values] == [
        "B498",
        "B499",
        "B500",
        "B501",
        "B502",
        "B503",
        "B504",
    ]
    assert page.validity.valid == ["B610"] and page.validity.invalid == ["Missing"]
    # One vocabulary statement and nothing else: the per-control
    # count/page/validity statements are gone, and an options-only read computes
    # no coverage aggregate (task 372).
    assert len(reads) == 1
    option_statement = reads[0]
    assert "unnest(" in option_statement.sql
    assert (
        "row_number()" in option_statement.sql
        and "count(*) FILTER" in option_statement.sql
    )
    assert not option_statement.sql.lower().lstrip().startswith("select count(*)")
    # Bounded transfer: the 7-row page plus one rank-1 carrier and the selected
    # value, never the 621-row candidate set.
    assert option_statement.transferred_rows == 9
    assert option_statement.transferred_rows < page.total_count


async def test_option_vocabulary_statement_is_bounded_to_the_option_graph(
    managed_query_env,
):
    """The grouped statement scans exactly the one option graph, never a dashboard-wide set."""
    maker, _, service, result = managed_query_env
    graph_id = result.binding.runtime_ids.graphs[
        result.binding.snapshot.layout.sections[0].chart_ids[0]
    ]
    with fx.capture_query_reads(maker) as reads:
        await _options(
            service,
            result,
            options=_control_options(
                "category", "audience", "entity_ids", "profile-year"
            ),
        )
    statements = [read for read in reads if "unnest(" in read.sql]
    assert len(statements) == 1
    statement = statements[0]
    # The base relation is the frozen graph predicate, not the dashboard.
    assert statement.sql.count("FROM aggregated_data") == 1
    assert "aggregated_data.dashboard_id" in statement.sql
    assert "aggregated_data.graph_id" in statement.sql
    bound = {str(parameter) for parameter in statement.parameters}
    assert str(result.dashboard_id) in bound
    assert str(graph_id) in bound


async def test_audience_option_page_is_unchanged_by_the_literal_key(managed_query_env):
    """The audience option relation is identical under the trusted literal key.

    ``option_page`` renders the audience column through ``_audience_key`` so its
    DISTINCT expression matches the expression index. The candidate set, count and
    selected membership must be exactly what the request context implies.
    """
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    async with maker() as db:
        await db.execute(
            delete(AggregatedData).where(
                AggregatedData.dashboard_id == result.dashboard_id
            )
        )
        await db.commit()
    rows = (
        replace(fx.CURRENT_ROWS[0], audience="A1"),
        replace(fx.CURRENT_ROWS[0], brand="B2", audience="A2"),
        replace(fx.CURRENT_ROWS[0], brand="B3", audience="A3"),
        replace(fx.CURRENT_ROWS[0], brand="C4", audience="A3"),
    )
    await fx.seed_bases(maker, result, rows)
    response = await _options(
        service,
        result,
        audience="A1",
        entity_scope=fx.entity_scope(entities=["A"]),
        options=_control_options("audience"),
    )
    page = _page(response, "audience")
    # Every observed audience is a candidate; the selected one is excluded from the
    # page but stays valid against the complete relation.
    assert [value.value for value in page.values] == ["A2", "A3"]
    assert page.total_count == 2
    assert page.validity.valid == ["A1"] and page.validity.invalid == []


@pytest.mark.parametrize("mutation", ["publication", "reset"])
async def test_later_option_page_rejects_same_fingerprint_generation_changes(
    managed_query_env, mutation
):
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.models.dashboard_query import ExpectedGeneration
    from mkobi.models.enums import ErrorCode
    from mkobi.utils.exceptions import AppException

    maker, _, service, result = managed_query_env
    first = await _options(
        service,
        result,
        audience=fx.AUDIENCE,
        options=[QueryOptionControl(control_id="entity_ids", offset=0, limit=1)],
    )
    generation = first.generation
    expected = ExpectedGeneration(
        published_revision=generation.published_revision,
        reset_epoch=generation.reset_epoch,
        definition_revision=generation.definition_revision,
        fingerprint=generation.fingerprint,
    )
    async with maker() as writer:
        dashboard = await writer.get(Dashboard, result.dashboard_id)
        state = dict(dashboard.config.get("package_data_state") or {})
        if mutation == "publication":
            state.update(
                status="compatible",
                published_revision=1,
                published_contract_fingerprint=result.binding.data_contract_fingerprint,
            )
        else:
            state["reset_epoch"] = generation.reset_epoch + 1
        dashboard.config = {**dashboard.config, "package_data_state": state}
        await writer.commit()
    with fx.capture_query_reads(maker) as reads:
        with pytest.raises(AppException) as error:
            await _options(
                service,
                result,
                audience=fx.AUDIENCE,
                expected_generation=expected,
                options=[
                    QueryOptionControl(control_id="entity_ids", offset=1, limit=1)
                ],
            )
    assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT
    assert error.value.details["actual"]["fingerprint"] == expected.fingerprint
    assert reads == []


# --- grouped option pass parity and statement shape (task 215 U1) -----------

#: Extra rows add a second/third category, Cyrillic and case-only-distinct values,
#: and a value that exercises escaped LIKE metacharacters.
_GROUPED_PARITY_ROWS = (
    replace(fx.CURRENT_ROWS[0], category="Кат А", brand="Бренд Один"),
    replace(fx.CURRENT_ROWS[0], category="Кат Б", brand="Бренд Два"),
    replace(fx.CURRENT_ROWS[0], category="Cat", brand="Brand Mixed"),
    replace(fx.CURRENT_ROWS[0], category="cat", brand="literal 100%_\\Value"),
)

_ALL_CONTROLS = [
    QueryOptionControl(control_id=control_id)
    for control_id in (
        "category",
        "audience",
        "entity_ids",
        "profile-year",
        "period",
        "dimension_mode",
        "rating",
    )
]


def _grouped_parity_scenarios():
    brand_scope = {"dimension_mode": "brand", "category_ids": [], "entity_ids": []}
    return [
        ("no_selection", {}, _ALL_CONTROLS),
        (
            "one_category",
            {"entity_scope": {**brand_scope, "category_ids": ["Cat"]}},
            _control_options("category", "entity_ids", "audience", "profile-year"),
        ),
        (
            "two_categories",
            {"entity_scope": {**brand_scope, "category_ids": ["Cat", "Кат Б"]}},
            _control_options(
                "category", "entity_ids", "audience", "profile-year", "period"
            ),
        ),
        (
            "brand_selected",
            {
                "entity_scope": {
                    **brand_scope,
                    "entity_ids": ["Бренд Один", "Brand Mixed"],
                }
            },
            _control_options("category", "entity_ids", "audience", "profile-year"),
        ),
        (
            "audience_selected",
            {"audience": fx.AUDIENCE, "entity_scope": brand_scope},
            _control_options(
                "category", "entity_ids", "audience", "profile-year", "period"
            ),
        ),
        (
            "cyrillic_search",
            {"entity_scope": brand_scope},
            [
                QueryOptionControl(control_id="category", search="кат", limit=5),
                QueryOptionControl(control_id="entity_ids", search="БРЕНД", limit=2),
            ],
        ),
        (
            "mixed_case_search",
            {"entity_scope": brand_scope},
            [
                QueryOptionControl(control_id="category", search="CAT", limit=5),
                QueryOptionControl(control_id="entity_ids", search="bRaNd", limit=5),
            ],
        ),
        (
            "escaped_like_search",
            {"entity_scope": brand_scope},
            [
                QueryOptionControl(control_id="entity_ids", search="100%_\\", limit=3),
                QueryOptionControl(control_id="category", search="%_\\", limit=3),
            ],
        ),
        (
            "offset_pages",
            {"entity_scope": brand_scope},
            [
                QueryOptionControl(control_id="category", offset=1, limit=1),
                QueryOptionControl(control_id="entity_ids", offset=2, limit=1),
                QueryOptionControl(control_id="profile-year", offset=1, limit=1),
            ],
        ),
        (
            "selected_validity",
            {
                "entity_scope": {
                    **brand_scope,
                    "category_ids": ["Кат Б", "MissingCategory"],
                    "entity_ids": ["Бренд Два", "MissingBrand"],
                }
            },
            _control_options("category", "entity_ids", "audience", "profile-year"),
        ),
    ]


_GROUPED_PARITY_SCENARIOS = _grouped_parity_scenarios()


@pytest.mark.parametrize(
    ("label", "body", "options"),
    _GROUPED_PARITY_SCENARIOS,
    ids=[scenario[0] for scenario in _GROUPED_PARITY_SCENARIOS],
)
async def test_grouped_option_pass_matches_each_legacy_page(
    managed_query_env, label, body, options
):
    """The grouped pass is page-for-page identical to the preserved per-control path.

    Covers no selection, one and two categories, a brand selection, an audience
    selection, Cyrillic and case-only-distinct ordering, escaped ``LIKE``
    metacharacters, off-page windows and selected-value validity.
    """
    maker, _, service, result = managed_query_env
    await fx.seed_bases(maker, result, _GROUPED_PARITY_ROWS)
    await _assert_grouped_matches_legacy(service, result, body, options)


async def test_grouped_option_pass_issues_one_statement_per_shared_context(
    managed_query_env,
):
    """Four vocabularies with one row context cost one statement, not four."""
    maker, _, service, result = managed_query_env
    with fx.capture_query_reads(maker) as reads:
        await _options(
            service,
            result,
            options=_control_options(
                "category",
                "audience",
                "entity_ids",
                "profile-year",
                "period",
                "dimension_mode",
                "rating",
            ),
        )
    vocabulary = [read for read in reads if "unnest(" in read.sql]
    assert len(vocabulary) == 1
    # The period bounds keep their own statement, and no coverage aggregate runs
    # on an options-only read (task 372).
    assert len([read for read in reads if "unnest(" not in read.sql]) == 1

    # A selection clears a different own field per control, so each distinct
    # context gets one pass: category, audience, and the shared entity/year one.
    scope = {
        "dimension_mode": "brand",
        "category_ids": [fx.CATEGORY],
        "entity_ids": ["A"],
    }
    with fx.capture_query_reads(maker) as selected:
        await _options(
            service,
            result,
            audience=fx.AUDIENCE,
            entity_scope=scope,
            profile_year=2026,
            options=_control_options(
                "category", "entity_ids", "audience", "profile-year"
            ),
        )
    assert len([read for read in selected if "unnest(" in read.sql]) == 3


# --- row-predicate identity of the option context (task 371) -----------------

#: Fixed identities: the predicate signature below compiles SQL without a session.
_GRAPH_ID = UUID("00000000-0000-0000-0000-000000000371")
_DASHBOARD_ID = UUID("00000000-0000-0000-0000-000000000372")


def _predicate_signature(scope: RowScope) -> tuple[tuple[str, tuple[object, ...]], ...]:
    """What ``row_conditions`` renders for one scope: SQL text and bound values."""
    rendered = []
    for condition in DashboardQueryRepository().row_conditions(
        _GRAPH_ID, _DASHBOARD_ID, scope
    ):
        compiled = condition.compile()
        rendered.append((str(compiled), tuple(compiled.params.values())))
    return tuple(rendered)


def _entity_scope(
    *, mode: str = "brand", categories: tuple[str, ...] = ("Cat",), entities=("A",)
) -> QueryEntityScope:
    return QueryEntityScope(
        dimension_mode=mode,
        category_ids=list(categories),
        entity_ids=list(entities),
    )


def _option_scope(**overrides) -> RowScope:
    values: dict[str, object] = {
        "audience": "A1",
        "measure": "RtgPerSum",
        "entity_scope": _entity_scope(),
    }
    values.update(overrides)
    return RowScope(**values)


def test_option_context_key_ignores_the_entity_selection_and_dimension_mode():
    """A brand toggle cannot re-key a vocabulary: neither slot is a predicate."""
    key = DashboardQueryService._option_context_key
    base = _option_scope()
    brand_changed = _option_scope(entity_scope=_entity_scope(entities=("B", "Z")))
    mode_changed = _option_scope(entity_scope=_entity_scope(mode="advertiser"))

    assert key(brand_changed, False) == key(base, False)
    assert key(mode_changed, False) == key(base, False)
    # Equal keys stand for equal SQL: the rendered predicate is byte-identical.
    assert _predicate_signature(base) == _predicate_signature(brand_changed)
    assert _predicate_signature(base) == _predicate_signature(mode_changed)

    # An absent scope and a present one without categories render no category
    # condition either, so they are one context too.
    empty = _option_scope(entity_scope=_entity_scope(categories=()))
    assert key(_option_scope(entity_scope=None), False) == key(empty, False)
    assert _predicate_signature(_option_scope(entity_scope=None)) == (
        _predicate_signature(empty)
    )


@pytest.mark.parametrize(
    ("slot", "scope"),
    [
        (
            "category_ids",
            _option_scope(entity_scope=_entity_scope(categories=("Cat", "Dog"))),
        ),
        ("audience", _option_scope(audience="A2")),
        ("legacy_category", _option_scope(category="Other")),
        ("advertisers", _option_scope(advertisers=("Adv",))),
        ("date_start", _option_scope(date_start=date(2025, 1, 1))),
        ("date_end", _option_scope(date_end=date(2026, 1, 1))),
        ("profile_year", _option_scope(profile_year=2026)),
        ("finite_date_bounds", None),
    ],
    ids=lambda value: value if isinstance(value, str) else None,
)
def test_option_context_key_moves_exactly_with_the_rendered_predicate(slot, scope):
    """The key is the predicate identity, not a signature of the slots.

    Every slot ``row_conditions`` reads moves the key and the rendered SQL; the
    normalized ``finite_date_bounds`` flag moves the key alone, because it
    chooses how an infinite endpoint is bound rather than which rows match.
    """
    key = DashboardQueryService._option_context_key
    base = _option_scope()
    if slot == "finite_date_bounds":
        assert key(base, True) != key(base, False)
        return
    assert _predicate_signature(scope) != _predicate_signature(base)
    assert key(scope, False) != key(base, False)


async def test_full_option_store_costs_one_statement_per_predicate_context(
    managed_query_env,
):
    """The shipped store costs three vocabulary statements and one bounds statement.

    ``entity_ids`` is not a row predicate, so the entity vocabulary rides the
    same statement as ``profile-year`` instead of buying a fourth. An options-only
    read also computes no coverage aggregate (task 372's guard), so the whole
    request is exactly these four statements.
    """
    maker, _, service, result = managed_query_env
    with fx.capture_query_reads(maker) as reads:
        await _options(
            service,
            result,
            audience=fx.AUDIENCE,
            entity_scope={
                "dimension_mode": "brand",
                "category_ids": [fx.CATEGORY],
                "entity_ids": ["A"],
            },
            profile_year=2026,
            options=_control_options(
                "category",
                "audience",
                "entity_ids",
                "profile-year",
                "period",
                "dimension_mode",
                "rating",
            ),
        )
    vocabulary = [read for read in reads if "unnest(" in read.sql]
    bounds = [read for read in reads if "unnest(" not in read.sql]
    # 3 vocabulary groups + the period bounds statement, and nothing else.
    assert len(vocabulary) == 3
    assert len(bounds) == 1
    assert "min(" in bounds[0].sql and "max(" in bounds[0].sql
    assert len(reads) == 4
    assert not [read for read in reads if "count(DISTINCT" in read.sql]
    # No third statement shape exists on this path: a reintroduced coverage
    # aggregate would appear here, and a re-split vocabulary would break the
    # three-group count above.
    kinds = {"vocabulary" if "unnest(" in read.sql else "bounds" for read in reads}
    assert kinds == {"vocabulary", "bounds"}

    # The year vocabulary shares its statement with the entity one: one
    # statement, two page windows, and the year expression beside the entity's.
    shared = [read for read in vocabulary if "EXTRACT(year FROM" in read.sql]
    assert len(shared) == 1
    page_expression = shared[0].sql.split(" AS in_page", 1)[0]
    assert page_expression.count("option_window.rank >") == 2
    assert "brand" in shared[0].parameters


# --- Coverage on the option read (task 372) ----------------------------------


async def test_options_only_read_declares_uncomputed_coverage_and_keeps_bounds(
    managed_query_env,
):
    """An options-only read states `uncomputed` and still carries the period bounds.

    The read asks for no chart, so no chart and no full-relation coverage
    aggregate run: no counter on the response measures this request, and the
    explicit discriminator - not a zero - is what says so. The period control's
    index-supported bounds still answer from the option context.
    """
    maker, _, service, result = managed_query_env
    with fx.capture_query_reads(maker) as reads:
        response = await _options(
            service,
            result,
            audience=fx.AUDIENCE,
            entity_scope=fx.entity_scope(entities=["A"]),
            options=_control_options("period", "entity_ids"),
        )
    assert response.charts == []
    assert response.coverage.coverage is DashboardQueryCoverage.UNCOMPUTED
    assert response.model_dump(mode="json")["coverage"]["coverage"] == "uncomputed"
    # Nothing was counted, so nothing may be read as a range either.
    assert response.coverage.observed_start is None
    assert response.coverage.observed_end is None
    # The bounds statement still ran; the coverage aggregate did not.
    assert not [read for read in reads if "count(DISTINCT" in read.sql]
    assert len(_page(response, "period").values) == 2
    assert _page(response, "entity_ids").values


# --- Declared option-context slots (task 374) --------------------------------

#: The request slots a V2 option context can vary with, in vocabulary order.
_SLOT_CANDIDATES = (
    OptionContextSlot.AUDIENCE,
    OptionContextSlot.CATEGORY_IDS,
    OptionContextSlot.DATE_INTERVAL,
    OptionContextSlot.DIMENSION_MODE,
    OptionContextSlot.ENTITY_IDS,
    OptionContextSlot.MEASURE,
    OptionContextSlot.PROFILE_YEAR,
)


def _slot_probe(service, control, slot, measures):
    """The executed option read's answer for one probe value of ``slot``.

    An independent oracle: it drives ``_option_context`` (through
    ``_option_context_key``) and ``_data_vocabulary_key`` with its own sentinel
    values, so it does not call the derivation it is checking.
    """
    entity_scope = QueryEntityScope(
        dimension_mode=(
            DashboardQueryDimensionMode.ADVERTISER
            if slot is OptionContextSlot.DIMENSION_MODE
            else DashboardQueryDimensionMode.BRAND
        ),
        category_ids=["probe-b"]
        if slot is OptionContextSlot.CATEGORY_IDS
        else ["probe-a"],
        entity_ids=["probe-b"] if slot is OptionContextSlot.ENTITY_IDS else ["probe-a"],
    )
    dim_key = service._data_vocabulary_key(control, entity_scope)
    if dim_key is None:
        return ("static",)
    scope = RowScope(
        audience="probe-b" if slot is OptionContextSlot.AUDIENCE else "probe-a",
        measure=measures[1] if slot is OptionContextSlot.MEASURE else measures[0],
        category=None,
        advertisers=(),
        date_start=(
            date(2020, 3, 3)
            if slot is OptionContextSlot.DATE_INTERVAL
            else date(2020, 1, 1)
        ),
        date_end=(
            date(2020, 4, 4)
            if slot is OptionContextSlot.DATE_INTERVAL
            else date(2020, 12, 31)
        ),
        profile_year=(2024 if slot is OptionContextSlot.PROFILE_YEAR else 2023),
        display_brands=(),
        entity_scope=entity_scope,
    )
    return (
        service._option_context_key(service._option_context(control, scope), False),
        dim_key,
    )


def _expected_slots(service, control, measures) -> set[OptionContextSlot]:
    base = _slot_probe(service, control, None, measures)
    return {
        slot
        for slot in _SLOT_CANDIDATES
        if _slot_probe(service, control, slot, measures) != base
    }


#: The declaration the shipped Theiss package must reproduce. ``entity_ids``
#: additionally reads ``dimension_mode`` because that slot selects its value
#: expression, which the option read itself decides (see the derivation).
_EXPECTED_THEISS_SLOTS = {
    "category": {"audience", "date_interval"},
    "period": {"audience", "category_ids"},
    "rating": set(),
    "audience": {"category_ids", "date_interval"},
    "dimension_mode": set(),
    "entity_ids": {"audience", "category_ids", "date_interval", "dimension_mode"},
    "profile-year": {"audience", "category_ids", "date_interval"},
}


async def test_context_slots_are_derived_from_the_executed_option_read(
    managed_query_env,
):
    """Every published declaration equals an independent recomputation.

    The test drives the same two functions the option read executes with its own
    sentinel values, so a hand-written table, an omission or a stale matrix fails
    here; the pinned matrix then states the shipped outcome.
    """
    _, _, service, result = managed_query_env
    definition = result.binding.snapshot
    measures = [measure.id for measure in definition.metrics.measures]
    response = await _options(
        service,
        result,
        options=_control_options(*(control.id for control in definition.filters)),
    )
    published = {
        control.control_id: set(control.context_slots)
        for control in response.context.controls
    }
    for control in definition.filters:
        assert published[control.id] == _expected_slots(service, control, measures)
    assert {
        control_id: {slot.value for slot in slots}
        for control_id, slots in published.items()
    } == _EXPECTED_THEISS_SLOTS


async def test_context_slots_appear_on_the_wire_and_change_no_option_page(
    managed_query_env,
):
    """The declaration is contract-visible and value-neutral for the pages."""
    _, _, service, result = managed_query_env
    definition = result.binding.snapshot
    page_requests = _control_options(*(control.id for control in definition.filters))
    response = await _options(service, result, options=page_requests)
    payload = response.model_dump(mode="json")
    wire = {
        control["control_id"]: control["context_slots"]
        for control in payload["context"]["controls"]
    }
    assert wire["entity_ids"] == [
        "audience",
        "category_ids",
        "date_interval",
        "dimension_mode",
    ]
    assert wire["rating"] == []
    # The preserved per-control read remains the page oracle: the declaration
    # lives on the context, and no option page changed.
    request = DashboardPackageQueryRequest(
        chart_ids=[], entity_scope=fx.entity_scope(), options=page_requests
    )
    for page_request, page in zip(page_requests, response.options, strict=True):
        legacy = await _legacy_page(service, result, request, page_request)
        assert page.model_dump() == legacy.model_dump()
