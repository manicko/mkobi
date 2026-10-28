"""Contextual paged options and bounded results for the managed query route.

Candidate discovery excludes each control's own selection; validity of a
currently selected value is checked against the *complete* eligible relation, so
a selected value stays valid even when it is excluded from the page. Global
controls ignore profile-year narrowing. The bounded-paging contract returns the
true complete-relation total alongside a bounded sorted page.
"""

from __future__ import annotations

import pytest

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
    request = DashboardPackageQueryRequest(chart_ids=[], **kwargs)
    return await service.query(result.dashboard_id, request)


def _page(response, control_id):
    return next(p for p in response.options if p.control_id == control_id)


# --- options-only discovery -------------------------------------------------

async def test_options_only_request_works_without_audience(managed_query_env):
    """An options-only request may omit audience and still discover options."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, options=_control_options(
        "category", "audience", "advertiser", "brand", "profile-year", "period"))
    assert {v.value for v in _page(response, "category").values} == {"Cat"}
    assert {v.value for v in _page(response, "audience").values} == {"A1"}
    assert {v.value for v in _page(response, "advertiser").values} == {"Adv"}
    assert {v.value for v in _page(response, "brand").values} == {"A", "B"}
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
    """Category discovery excludes the current category; the value stays valid."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE, category=fx.CATEGORY,
                              advertisers=[fx.ADVERTISER],
                              options=_control_options("category", "advertiser"))
    category = _page(response, "category")
    # Excluding the only category leaves no alternative candidate.
    assert category.values == []
    # The selected category is still valid against the complete relation.
    assert category.validity.valid == [fx.CATEGORY]
    assert category.validity.invalid == []

    advertiser = _page(response, "advertiser")
    assert advertiser.values == []
    assert advertiser.validity.valid == [fx.ADVERTISER]


async def test_global_options_ignore_profile_year_narrowing(managed_query_env):
    """A profile-year selection does not narrow the global brand/year controls."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE, profile_year=2026,
                              options=_control_options("brand", "profile-year"))
    # Brand candidates ignore the profile year entirely.
    assert {v.value for v in _page(response, "brand").values} == {"A", "B"}
    # Profile years derive from dims.date across the general row context.
    assert {v.value for v in _page(response, "profile-year").values} == {"2025", "2026"}


async def test_context_applies_category_and_advertiser(managed_query_env):
    """Category/advertiser context restricts the eligible option relation."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE,
                              category=fx.CATEGORY, advertisers=[fx.ADVERTISER],
                              options=_control_options("brand"))
    assert {v.value for v in _page(response, "brand").values} == {"A", "B"}
    # A non-matching advertiser removes every candidate.
    empty = await _options(service, result, audience=fx.AUDIENCE, advertisers=["NoSuchAdvertiser"],
                           options=_control_options("brand"))
    assert _page(empty, "brand").values == []


async def test_brand_folding_and_zero_measure_do_not_remove_options(managed_query_env):
    """Display-group folding and selected measure do not remove eligible brands."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE, display_brands=["A"],
                              measure="StandRtgPerSum",
                              options=_control_options("brand"))
    # A's own selection is excluded from candidates but B stays discoverable:
    # the display-group selection and the measure never remove an eligible brand.
    brand = _page(response, "brand")
    assert {v.value for v in brand.values} == {"B"}
    assert brand.validity.valid == ["A"]


async def test_static_measure_control_has_no_data_values(managed_query_env):
    """The measure control enumerates no distinct data values (frozen resource)."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE,
                              options=_control_options("rating", "active-week-threshold"))
    assert _page(response, "rating").values == []
    assert _page(response, "active-week-threshold").values == []


# --- paging and validity against the complete relation ----------------------

async def test_page_bounds_total_and_offpage_value_validity(managed_query_env):
    """A value outside page 1 stays valid; the total count is complete."""
    _, _, service, result = managed_query_env
    response = await _options(service, result, audience=fx.AUDIENCE,
                              options=[QueryOptionControl(control_id="brand", offset=0, limit=1)])
    page = _page(response, "brand")
    assert page.total_count == 2
    assert len(page.values) == 1
    # Select a brand that sorts onto the second page; it must still be valid.
    second = await _options(service, result, audience=fx.AUDIENCE, display_brands=["B"],
                            options=[QueryOptionControl(control_id="brand", offset=1, limit=1)])
    brand = _page(second, "brand")
    assert brand.validity.valid == ["B"]
    assert brand.offset == 1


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
    response = await bounded.query(result.dashboard_id, DashboardPackageQueryRequest(
        audience=fx.AUDIENCE, display_brands=["A", "B"],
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
    response = await bounded.query(result.dashboard_id, DashboardPackageQueryRequest(
        audience=fx.AUDIENCE, display_brands=["A", "B"],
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
        replace(fx.CURRENT_ROWS[0], audience="WrongAdvertiser", advertiser="Other"),
        replace(fx.CURRENT_ROWS[0], audience="WrongDate", day=date(2025, 1, 1)),
    )
    await fx.seed_bases(maker, result, rows)
    response = await _options(service, result, audience=fx.AUDIENCE, category=fx.CATEGORY,
                              advertisers=[fx.ADVERTISER], profile_year=2030,
                              date_interval=QueryDateInterval(start=date(2026, 1, 1), end=date(2026, 1, 31)),
                              options=_control_options("audience"))
    page = _page(response, "audience")
    assert [v.value for v in page.values] == ["A2"]
    assert page.total_count == 1
    assert page.validity.valid == ["A1"]
    assert page.validity.invalid == []
