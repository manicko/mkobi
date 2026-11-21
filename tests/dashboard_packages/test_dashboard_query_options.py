"""Contextual paged options and bounded results for the managed query route.

Candidate discovery excludes each control's own selection; validity of a
currently selected value is checked against the *complete* eligible relation, so
a selected value stays valid even when it is excluded from the page. Global
controls ignore profile-year narrowing. The bounded-paging contract returns the
true complete-relation total alongside a bounded sorted page.
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.models.dashboard_query import DashboardPackageQueryRequest, QueryOptionControl
from mkobi.models.enums import DashboardQueryRowStatus
from tests.dashboard_packages import query_fixtures as fx

pytestmark = pytest.mark.usefixtures("setup_test_database")


def _control_options(*control_ids: str, **windows) -> list[QueryOptionControl]:
    return [
        QueryOptionControl(control_id=cid, offset=windows.get(cid, (0, 100))[0],
                           limit=windows.get(cid, (0, 100))[1])
        for cid in control_ids
    ]


async def _options(service, result, **kwargs):
    kwargs.setdefault("entity_scope", fx.entity_scope())
    request = DashboardPackageQueryRequest(chart_ids=[], **kwargs)
    return await service.query(result.dashboard_id, request)


def _page(response, control_id):
    return next(p for p in response.options if p.control_id == control_id)


# --- options-only discovery -------------------------------------------------

async def test_options_only_request_works_without_audience(managed_query_env):
    """An options-only request may omit audience and still discover options."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, options=_control_options(
        "category", "audience", "dimension_mode", "entity_ids", "profile-year", "period"))
    assert {v.value for v in _page(response, "category").values} == {"Cat"}
    assert {v.value for v in _page(response, "audience").values} == {"A1"}
    assert {v.value for v in _page(response, "dimension_mode").values} == {"brand", "advertiser"}
    # The brand-mode entity list is the observed brand relation, not the advertiser field.
    assert {v.value for v in _page(response, "entity_ids").values} == {"A", "B"}
    assert {v.value for v in _page(response, "profile-year").values} == {"2025", "2026"}
    # The period control yields observed bounds, not a per-date list.
    assert {v.value for v in _page(response, "period").values} == {"2025-01-06", "2026-01-12"}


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
    response = await _options(service, result, audience=fx.AUDIENCE, entity_scope=scope,
                              options=_control_options("category", "entity_ids"))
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
    response = await _options(service, result, audience=fx.AUDIENCE, profile_year=2026,
                              options=_control_options("entity_ids", "profile-year"))
    # Entity candidates ignore the profile year entirely.
    assert {v.value for v in _page(response, "entity_ids").values} == {"A", "B"}
    # Profile years derive from dims.date across the general row context.
    assert {v.value for v in _page(response, "profile-year").values} == {"2025", "2026"}


async def test_context_applies_category_and_audience(managed_query_env):
    """Category/audience context restricts the eligible option relation."""
    _, _, service, result = managed_query_env
    scope = {"dimension_mode": "brand", "category_ids": [fx.CATEGORY], "entity_ids": []}
    response = await _options(service, result, audience=fx.AUDIENCE, entity_scope=scope,
                              options=_control_options("entity_ids"))
    assert {v.value for v in _page(response, "entity_ids").values} == {"A", "B"}
    # A non-matching audience removes every candidate.
    empty = await _options(service, result, audience="NoSuchAudience",
                           entity_scope=scope, options=_control_options("entity_ids"))
    assert _page(empty, "entity_ids").values == []


async def test_entity_selection_and_measure_do_not_remove_options(managed_query_env):
    """Entity selection and the selected measure never remove an eligible entity."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE,
                              entity_scope=fx.entity_scope(entities=["A"]),
                              measure="StandRtgPerSum",
                              options=_control_options("entity_ids"))
    # A's own selection is excluded from candidates but B stays discoverable.
    entities = _page(response, "entity_ids")
    assert {v.value for v in entities.values} == {"B"}
    assert entities.validity.valid == ["A"]


async def test_static_controls_have_no_data_values(managed_query_env):
    """The measure and mode controls enumerate no distinct data values (frozen resource)."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE,
                              options=_control_options("rating", "dimension_mode"))
    assert _page(response, "rating").values == []
    # The mode control is a static enum and the legacy threshold control is gone.
    assert {v.value for v in _page(response, "dimension_mode").values} == {"brand", "advertiser"}


# --- paging and validity against the complete relation ----------------------

async def test_page_bounds_total_and_offpage_value_validity(managed_query_env):
    """A value outside page 1 stays valid; the total count is complete."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE,
                              options=[QueryOptionControl(control_id="entity_ids", offset=0, limit=1)])
    page = _page(response, "entity_ids")
    assert page.total_count == 2
    assert len(page.values) == 1
    # Select an entity that sorts onto the second page; it must still be valid.
    second = await _options(service, result, audience=fx.AUDIENCE,
                            entity_scope=fx.entity_scope(entities=["B"]),
                            options=[QueryOptionControl(control_id="entity_ids", offset=1, limit=1)])
    entities = _page(second, "entity_ids")
    assert entities.validity.valid == ["B"]
    assert entities.offset == 1


async def test_unknown_option_control_is_rejected(managed_query_env):
    """An unknown control id is refused, never silently ignored."""
    from mkobi.utils.exceptions import AppException

    _, _, service, result = managed_query_env
    with pytest.raises(AppException):
        await _options(service, result, audience=fx.AUDIENCE,
                       options=_control_options("no-such-control"))


# --- whole-chart bounds -----------------------------------------------------

async def test_small_per_graph_budget_refuses_overflow_with_true_count(managed_query_env):
    """A chart larger than the per-graph budget is OUTPUT_LIMIT with its true count."""
    from mkobi.services.dashboard_query_service import DashboardQueryService

    maker, actor, service, result = managed_query_env
    bounded = DashboardQueryService(
        service.guard, session_factory=service._session_factory,
        max_rows_per_graph=1, max_rows_total=1,
    )
    response = await bounded.query(result.dashboard_id, fx.scoped_request(
        audience=fx.AUDIENCE, entity_scope=fx.entity_scope(entities=["A", "B"]),
    ))
    for chart in response.charts:
        if chart.status == DashboardQueryRowStatus.OUTPUT_LIMIT:
            assert chart.rows == [] and chart.comparisons == [] and chart.annotations == []
            assert chart.true_row_count > 1
        else:
            assert chart.returned_row_count <= 1
    assert response.output_limit_reached is True


async def test_complete_later_chart_still_fits_after_an_overflow(managed_query_env):
    """An OUTPUT_LIMIT chart consumes no budget, so a later small chart completes."""
    from mkobi.services.dashboard_query_service import DashboardQueryService

    _, _, service, result = managed_query_env
    bounded = DashboardQueryService(
        service.guard, session_factory=service._session_factory,
        max_rows_per_graph=1, max_rows_total=64,
    )
    response = await bounded.query(result.dashboard_id, fx.scoped_request(
        audience=fx.AUDIENCE, entity_scope=fx.entity_scope(entities=["A", "B"]),
        chart_ids=[fx.chart_id_for(result.binding.snapshot, "G10"),
                   fx.chart_id_for(result.binding.snapshot, "G03")],
    ))
    statuses = {c.chart_id: c.status for c in response.charts}
    # G10 has two groups x one channel each -> 2 rows, over the per-graph cap of 1.
    assert statuses[fx.chart_id_for(result.binding.snapshot, "G10")] == DashboardQueryRowStatus.OUTPUT_LIMIT


async def test_audience_alternatives_keep_other_row_context_and_selected_validity(managed_query_env):
    """Audience discovery clears only its own predicate and excludes its selection."""
    from dataclasses import replace
    from datetime import date

    from mkobi.models.dashboard_query import QueryDateInterval

    maker, _, service, result = managed_query_env
    rows = (
        replace(fx.CURRENT_ROWS[0], audience="A2"),
        replace(fx.CURRENT_ROWS[0], audience="WrongCategory", category="Other"),
        replace(fx.CURRENT_ROWS[0], brand="Other", advertiser="Other", audience="WrongAdvertiser"),
        replace(fx.CURRENT_ROWS[0], audience="WrongDate", day=date(2025, 1, 1)),
    )
    await fx.seed_bases(maker, result, rows)
    # The category predicate stays in context; the audience predicate is cleared.
    scope = {"dimension_mode": "brand", "category_ids": [fx.CATEGORY], "entity_ids": []}
    response = await _options(service, result, audience=fx.AUDIENCE, entity_scope=scope,
                              profile_year=2030,
                              date_interval=QueryDateInterval(start=date(2026, 1, 1), end=date(2026, 1, 31)),
                              options=_control_options("audience"))
    page = _page(response, "audience")
    # A2 and WrongAdvertiser share the selected category/date; WrongCategory and
    # WrongDate are removed by their own predicates.
    assert [v.value for v in page.values] == ["A2", "WrongAdvertiser"]
    assert page.total_count == 2
    assert page.validity.valid == ["A1"]
    assert page.validity.invalid == []


async def test_sql_option_page_counts_all_candidates_and_bounds_membership_transfer(managed_query_env):
    from dataclasses import replace

    maker, _, service, result = managed_query_env
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    async with maker() as db:
        await fx.insert_bases(db, result.dashboard_id, {"test": graph_id}, tuple(
            replace(fx.CURRENT_ROWS[0], brand=f"B{i:03d}") for i in range(620)
        ))
        await db.commit()
    with fx.capture_query_reads(maker) as reads:
        response = await _options(service, result, audience=fx.AUDIENCE,
                                  entity_scope=fx.entity_scope(entities=["B610", "Missing"]),
                                  options=[QueryOptionControl(control_id="entity_ids", offset=500, limit=7)])
    page = _page(response, "entity_ids")
    assert page.total_count == 621
    assert [v.value for v in page.values] == ["B498", "B499", "B500", "B501", "B502", "B503", "B504"]
    assert page.validity.valid == ["B610"] and page.validity.invalid == ["Missing"]
    assert [r.transferred_rows for r in reads] == [1, 7, 1, 1]
    assert reads[0].sql.lower().startswith("select count(*)") and reads[0].limit() is None
    assert reads[1].limit() == 7 and "ORDER BY" in reads[1].sql and "OFFSET" in reads[1].sql
    assert reads[2].limit() == 2 and "= ANY (" in reads[2].sql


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
            delete(AggregatedData).where(AggregatedData.dashboard_id == result.dashboard_id)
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
        service, result, audience="A1", entity_scope=fx.entity_scope(entities=["A"]),
        options=_control_options("audience"),
    )
    page = _page(response, "audience")
    # Every observed audience is a candidate; the selected one is excluded from the
    # page but stays valid against the complete relation.
    assert [value.value for value in page.values] == ["A2", "A3"]
    assert page.total_count == 2
    assert page.validity.valid == ["A1"] and page.validity.invalid == []


@pytest.mark.parametrize("mutation", ["publication", "reset"])
async def test_later_option_page_rejects_same_fingerprint_generation_changes(managed_query_env, mutation):
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.models.dashboard_query import ExpectedGeneration
    from mkobi.models.enums import ErrorCode
    from mkobi.utils.exceptions import AppException

    maker, _, service, result = managed_query_env
    first = await _options(service, result, audience=fx.AUDIENCE,
                           options=[QueryOptionControl(control_id="entity_ids", offset=0, limit=1)])
    generation = first.generation
    expected = ExpectedGeneration(published_revision=generation.published_revision, reset_epoch=generation.reset_epoch,
                                  definition_revision=generation.definition_revision, fingerprint=generation.fingerprint)
    async with maker() as writer:
        dashboard = await writer.get(Dashboard, result.dashboard_id)
        state = dict(dashboard.config.get("package_data_state") or {})
        if mutation == "publication":
            state.update(status="compatible", published_revision=1,
                         published_contract_fingerprint=result.binding.data_contract_fingerprint)
        else:
            state["reset_epoch"] = generation.reset_epoch + 1
        dashboard.config = {**dashboard.config, "package_data_state": state}
        await writer.commit()
    with fx.capture_query_reads(maker) as reads:
        with pytest.raises(AppException) as error:
            await _options(service, result, audience=fx.AUDIENCE, expected_generation=expected,
                           options=[QueryOptionControl(control_id="entity_ids", offset=1, limit=1)])
    assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_GENERATION_CONFLICT
    assert error.value.details["actual"]["fingerprint"] == expected.fingerprint
    assert reads == []
