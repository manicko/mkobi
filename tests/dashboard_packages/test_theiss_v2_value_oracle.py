"""Focused synthetic tests for the independent Theiss V2 chart value oracle.

Every expected number below is derived by hand from the literal rows in this
module and from the arithmetic written in the comments. Nothing here is
compared against the production query service, its reducers, or the authoritative
expectations in ``test_dashboard_query_calculations.py``: reproducibility from
the raw rows is the whole point.
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from mkobi.models.dashboard_query import DashboardPackageQueryResponse
from mkobi.models.enums import DashboardQueryValueReason, PackagePeriodPolicy
from tests.dashboard_packages import theiss_v2_value_oracle as oracle

AUDIENCE = "Adults"


def row(**changes: object) -> dict[str, object]:
    """One raw Theiss export row; the four supplied measures stay distinguishable."""
    base: dict[str, object] = {
        "Competitor": "YES",
        "researchDate": "2024-03-05",
        "targetAudience": AUDIENCE,
        "articleLevel4Name_clean": "Clean",
        "advertiserName_clean": "Adv",
        "brandName_clean": "Brand",
        "RtgPerSum": "1,5",
        "StandRtgPerSum": "2,25",
        "SalesRtgPerSum": "3,0",
        "StandSalesRtgPerSum": "4,5",
        "adStandardDuration": "20,0",
        "adTypeName": "Spot",
        "adDistributionTypeName": "Network",
        "adPrimeTimeStatusName": "Prime",
        "adPositionTypeName": "First",
        "tvCompanyName": "Alpha (Cable)",
    }
    return base | changes


def source_of(*rows: dict[str, object]) -> pl.DataFrame:
    """Project raw rows through the oracle's own slice builder."""
    return oracle.raw_to_source(pl.DataFrame(list(rows)))


def context(
    *,
    audience: str = AUDIENCE,
    display_brands: tuple[str, ...] = ("Brand",),
    entity_mode: str = oracle.ENTITY_MODE_BRAND,
    entity_selection: tuple[str, ...] = ("Brand",),
    measure: str = "RtgPerSum",
    active_week_threshold: float = 0.5,
    reference_date: date = date(2024, 6, 5),
    date_start: date | None = None,
    date_end: date | None = None,
    duration_scale_seconds: float = 20.0,
) -> oracle.OracleContext:
    """Theiss V2 market defaults: one audience, Brand display, brand dimension."""
    return oracle.OracleContext(
        audience=audience,
        display_brands=display_brands,
        entity_mode=entity_mode,
        entity_selection=entity_selection,
        measure=measure,
        active_week_threshold=active_week_threshold,
        reference_date=reference_date,
        date_start=date_start,
        date_end=date_end,
        duration_scale_seconds=duration_scale_seconds,
    )


def week_date(iso_year: int, iso_week: int) -> str:
    return date.fromisocalendar(iso_year, iso_week, 1).isoformat()


def find(rows, **search):
    """The single expectation whose key matches every search term."""
    matches = [
        item
        for key, item in rows
        if all(key.get(name) == value for name, value in search.items())
    ]
    assert len(matches) == 1, (search, rows)
    return matches[0]


def _share(item: oracle.RowExpectation) -> float | None:
    """The numeric share of one row expectation, if it publishes one."""
    assert item.share is not None
    return item.share.value


def chart(code: str) -> dict[str, object]:
    return dict(oracle.STANDARD_CHARTS[code])


# --- Independence (binding) ---------------------------------------------------


def test_oracle_imports_no_service_reducer_data_layer_or_pandas() -> None:
    """The oracle source cannot reach services, repositories, data or the API."""
    tree = ast.parse(Path(oracle.__file__).read_text(encoding="utf-8"))
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
    assert modules
    allowed = {name for name in oracle.ALLOWED_IMPORT_ROOTS if "." not in name}
    allowed_prefixes = {name for name in oracle.ALLOWED_IMPORT_ROOTS if "." in name}
    for module in modules:
        if any(
            module == prefix or module.startswith(prefix + ".")
            for prefix in allowed_prefixes
        ):
            continue
        assert module.split(".")[0] in allowed, module
    for forbidden in ("mkobi.services", "mkobi.db", "mkobi.data", "mkobi.api"):
        assert not [name for name in modules if name.startswith(forbidden)], forbidden


def test_importing_the_oracle_loads_no_service_module_in_a_clean_interpreter() -> None:
    """The import graph is proven in a fresh process, not a shared pytest session."""
    script = (
        "import json, sys\n"
        "from tests.dashboard_packages import theiss_v2_value_oracle\n"
        "forbidden = sorted(name for name in sys.modules\n"
        "                   if name.startswith(('mkobi.services', 'mkobi.db', 'mkobi.data', 'mkobi.api')))\n"
        "assert 'pandas' not in sys.modules\n"
        "print(json.dumps(forbidden))\n"
    )
    completed = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        check=False,
        cwd=str(Path(__file__).resolve().parents[2]),
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout.strip().splitlines()[-1]) == []


def imported_names(source: str, module: str) -> set[str]:
    """The names a module imports from ``module``, read structurally from its AST."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.module == module:
            names.update(alias.name for alias in node.names)
    return names


def test_oracle_takes_only_pure_vocabulary_besides_polars() -> None:
    """The production imports are vocabulary only; the arithmetic is plain Python."""
    import sys

    assert (
        oracle.Expectation.__module__
        == "tests.dashboard_packages.theiss_v2_value_oracle"
    )
    source = Path(oracle.__file__).read_text(encoding="utf-8")
    assert imported_names(source, "mkobi.models.dashboard_query") == {
        "ChartResult",
        "DashboardPackageQueryResponse",
        "TypedValue",
    }
    assert imported_names(source, "mkobi.models.enums") == {
        "DashboardQueryValueReason",
        "PackageMeasureFamily",
        "PackagePeriodPolicy",
    }
    assert (
        sys.modules["mkobi.models.dashboard_query"].TypedValue.__module__
        == "mkobi.models.dashboard_query"
    )


def test_a_wrong_duration_scale_moves_the_number_the_oracle_defends() -> None:
    """Mutation sanity: a deliberate arithmetic fault must change the result."""
    source = source_of(row(), row())
    honest = oracle.expected_chart(chart("G05"), source, context())[1]
    faulty = oracle.expected_chart(
        chart("G05"), source, context(duration_scale_seconds=10.0)
    )[1]
    # 20 * (2.25 + 2.25) / (1.5 + 1.5) = 30.0 for raw RtgPerSum vs standard StandRtgPerSum.
    assert honest.annotations[0].value.value == pytest.approx(30.0)
    assert faulty.annotations[0].value.value == pytest.approx(15.0)
    assert faulty.annotations[0].value.value != honest.annotations[0].value.value


# --- Projection: eligibility, audience, measures, channel folding -------------


def test_projection_keeps_eligible_rows_and_derives_iso_and_channel() -> None:
    source = source_of(
        row(),
        row(Competitor=" no ", RtgPerSum="999"),
        row(targetAudience="Kids", RtgPerSum="999"),
        row(tvCompanyName="Alpha (Internet) (Extra)"),
    )
    assert (
        source.height == 3
    )  # eligibility only; the audience cohort is applied per chart
    assert source["RtgPerSum"].to_list() == [1.5, 999.0, 1.5]
    assert source["channel"].to_list() == ["Alpha", "Alpha", "Alpha"]
    assert source["iso_year"].to_list() == [2024, 2024, 2024]
    assert source["iso_week"].to_list() == [10, 10, 10]
    charted = oracle.expected_chart(chart("G01"), source, context())[1]
    assert [item.value.value for item in charted.rows] == [pytest.approx(3.0)]


@pytest.mark.parametrize(
    ("measure", "expected"),
    [
        ("RtgPerSum", 1.5),
        ("StandRtgPerSum", 2.25),
        ("SalesRtgPerSum", 3.0),
        ("StandSalesRtgPerSum", 4.5),
    ],
)
def test_each_supplied_measure_is_independently_summed(
    measure: str, expected: float
) -> None:
    source = source_of(row())
    result = oracle.expected_chart(chart("G01"), source, context(measure=measure))[1]
    assert result.measure == measure
    assert result.rows[0].value.value == pytest.approx(expected)


def test_display_channel_folds_at_the_first_parenthesis_only() -> None:
    assert oracle.display_channel("Alpha (Cable) (Extra)") == "Alpha"
    assert oracle.display_channel("Literal(Channel)") == "Literal(Channel)"


# --- Full market denominator and the pooled group ----------------------------


def test_annual_share_divides_by_the_full_eligible_year_total_and_pools_others() -> (
    None
):
    source = source_of(
        row(brandName_clean="Brand", RtgPerSum="2,0"),
        row(brandName_clean="Other", RtgPerSum="6,0"),
        row(brandName_clean="Delta", RtgPerSum="2,0"),
    )
    result = oracle.expected_chart(chart("G02"), source, context())[1]
    # Year total 10.0 over two display groups; selected Brand 2.0, pooled 8.0.
    assert [(item.key["group"], _share(item)) for item in result.rows] == [
        ("brand:Brand", pytest.approx(0.2)),
        ("others", pytest.approx(0.8)),
    ]
    assert result.groups == ("brand:Brand", "others")


def test_profile_share_denominator_is_the_complete_display_group_total() -> None:
    source = source_of(
        row(tvCompanyName="Alpha (Cable)", RtgPerSum="1,0"),
        row(tvCompanyName="Beta (Satellite)", RtgPerSum="3,0"),
    )
    result = oracle.expected_chart(chart("G10"), source, context())[1]
    assert {item.key["segment"]: _share(item) for item in result.rows} == {
        "Alpha": pytest.approx(0.25),
        "Beta": pytest.approx(0.75),
    }


# --- G03 comparable YTD and the leap cutoff ----------------------------------


def test_comparable_ytd_cutoff_is_the_trade_date_and_leap_day_rows_are_included() -> (
    None
):
    """G03 cutoff = trade (reference) date; windows clip to its month/day in every year."""
    source = source_of(
        row(researchDate="2023-02-28", RtgPerSum="1,0"),
        row(researchDate="2023-03-01", RtgPerSum="100,0"),
        row(researchDate="2024-01-31", RtgPerSum="2,0"),
        row(researchDate="2024-02-29", RtgPerSum="4,0"),
        row(researchDate="2024-03-01", RtgPerSum="100,0"),
        row(researchDate="2024-12-31", RtgPerSum="100,0"),
    )
    result = oracle.expected_chart(
        chart("G03"), source, context(reference_date=date(2024, 2, 29))
    )[1]
    assert result.scope.period == PackagePeriodPolicy.COMPARABLE_YTD
    assert result.scope.cutoff == date(2024, 2, 29)
    assert [(w.year, w.start, w.end) for w in result.scope.windows] == [
        (2023, date(2023, 1, 1), date(2023, 2, 28)),
        (2024, date(2024, 1, 1), date(2024, 2, 29)),
    ]
    # 2023 keeps 02-28 only; 2024 keeps 01-31 and the leap day 02-29.
    assert [item.value.value for item in result.rows] == [
        pytest.approx(1.0),
        pytest.approx(6.0),
    ]


def test_comparable_ytd_honours_a_caller_interval_end_before_the_leap_day() -> None:
    source = source_of(
        row(researchDate="2024-01-31", RtgPerSum="2,0"),
        row(researchDate="2024-02-29", RtgPerSum="4,0"),
    )
    result = oracle.expected_chart(
        chart("G03"),
        source,
        context(date_start=date(2024, 1, 1), date_end=date(2024, 2, 15)),
    )[1]
    # Month/day cutoff, so 01-31 is kept and the 02-29 row falls after it.
    assert [item.value.value for item in result.rows] == [pytest.approx(2.0)]


# --- Absent vs zero, and zero denominators -----------------------------------


def test_a_real_zero_is_a_value_while_an_absent_chart_is_a_reason() -> None:
    source = source_of(
        row(brandName_clean="Other", RtgPerSum="0,0"),
        row(brandName_clean="Brand", RtgPerSum="5,0"),
    )
    present = oracle.expected_chart(chart("G02"), source, context())[1]
    pooled = next(item for item in present.rows if item.key["group"] == "others")
    assert pooled.value.value == pytest.approx(0.0)
    assert pooled.value.reason is None
    empty = oracle.expected_chart(chart("G02"), source.head(0), context())[1]
    assert empty.status == "empty"
    assert empty.rows == ()
    assert empty.reason == DashboardQueryValueReason.NO_DATA


def test_zero_denominator_share_and_duration_ratio_are_reasons_not_numbers() -> None:
    source = source_of(row(RtgPerSum="0,0", StandRtgPerSum="0,0"))
    shared = oracle.expected_chart(chart("G10"), source, context())[1]
    zero_share = shared.rows[0].share
    assert zero_share is not None
    assert zero_share.value is None
    assert zero_share.reason == DashboardQueryValueReason.ZERO_DENOMINATOR
    assert shared.rows[0].value.value == pytest.approx(0.0)
    duration = oracle.expected_chart(chart("G05"), source, context())[1]
    assert duration.annotations[0].value.value is None
    assert (
        duration.annotations[0].value.reason
        == DashboardQueryValueReason.ZERO_DENOMINATOR
    )


# --- Duration family ratio ----------------------------------------------------


def test_duration_ratio_uses_the_family_pair_and_the_scale() -> None:
    source = source_of(
        row(RtgPerSum="2,0", StandRtgPerSum="3,0"),
        row(RtgPerSum="4,0", StandRtgPerSum="5,0"),
    )
    result = oracle.expected_chart(chart("G05"), source, context())[1]
    assert len(result.annotations) == 1
    assert result.annotations[0].value.value == pytest.approx(20.0 * 8.0 / 6.0)


def test_sales_measure_selects_the_sales_family_pair() -> None:
    source = source_of(row(SalesRtgPerSum="2,0", StandSalesRtgPerSum="7,0"))
    result = oracle.expected_chart(
        chart("G05"), source, context(measure="SalesRtgPerSum")
    )[1]
    assert result.annotations[0].value.value == pytest.approx(20.0 * 7.0 / 2.0)


# --- G04 weekly and the missing ISO week 53 -----------------------------------


def test_week_53_has_no_prior_in_2019_and_week_one_does() -> None:
    assert oracle.iso_week_53_year(2019) is False
    assert (
        oracle.iso_week_53_year(2020) is True
    )  # 1 January 2020 is a leap-year Wednesday
    assert oracle.iso_week_53_year(2015) is True  # 1 January 2015 is a Thursday
    source = source_of(
        row(researchDate="2020-12-31", RtgPerSum="1,5"),
        row(researchDate="2024-01-03", RtgPerSum="2,0"),
        row(researchDate="2024-01-10", RtgPerSum="4,0"),
        row(researchDate="2023-01-04", RtgPerSum="3,0"),
    )
    result = oracle.expected_chart(chart("G04"), source, context())[1]
    weeks = {
        item.key["iso_week"]: item.prior
        for item in result.comparisons
        if item.key["iso_year"] == 2024
    }
    assert weeks[1].value == pytest.approx(3.0)  # 2023 week 1 baseline
    assert weeks[2].value is None
    assert weeks[2].reason == DashboardQueryValueReason.NO_PRIOR_DATA
    # ISO 2020 has week 53 and its own prior year 2019 does not.
    week_53 = next(item for item in result.comparisons if item.key["iso_week"] == 53)
    week_53 = next(item for item in result.comparisons if item.key["iso_week"] == 53)
    assert week_53.prior.value is None
    assert week_53.prior.reason == DashboardQueryValueReason.MISSING_ISO_WEEK


# --- G11 observed ISO weeks: centres for five and ten weeks ------------------


def weekly_rows(current_weeks: int) -> list[dict[str, object]]:
    rows = [
        row(researchDate=week_date(2024, index), RtgPerSum="1,0")
        for index in range(1, current_weeks + 1)
    ]
    rows += [
        row(
            brandName_clean="Delta",
            researchDate=week_date(2023, index),
            RtgPerSum="3,0",
        )
        for index in (1, 2, 3)
    ]
    return rows


@pytest.mark.parametrize("weeks", [5, 10])
def test_scatter_centres_are_full_market_means_of_observed_weeks(weeks: int) -> None:
    """x = market_weeks / market_size, y = market_rating / market_weeks over all entities."""
    source = source_of(*weekly_rows(weeks))
    result = oracle.expected_chart(
        chart("G11"), source, context(reference_date=date(2024, weeks, 7))
    )[1]
    market_weeks = weeks + 3  # Brand weeks 1..N of 2024 and Delta weeks 1..3 of 2023
    market_rating = float(weeks) + 9.0
    assert result.centres is not None
    assert result.centres.x_center.value == pytest.approx(market_weeks / 2.0)
    assert result.centres.y_center.value == pytest.approx(market_rating / market_weeks)


@pytest.mark.parametrize("weeks", [5, 10])
def test_scatter_centres_do_not_move_with_the_selected_marks(weeks: int) -> None:
    source = source_of(*weekly_rows(weeks))
    reference = date(2024, weeks, 7)
    one_mark = oracle.expected_chart(
        chart("G11"), source, context(reference_date=reference)
    )[1]
    both_marks = oracle.expected_chart(
        chart("G11"),
        source,
        context(reference_date=reference, entity_selection=("Brand", "Delta")),
    )[1]
    assert one_mark.centres is not None
    assert both_marks.centres is not None
    assert one_mark.centres.x_center.value == pytest.approx(
        both_marks.centres.x_center.value
    )
    assert one_mark.centres.y_center.value == pytest.approx(
        both_marks.centres.y_center.value
    )


def test_scatter_counts_only_weeks_strictly_above_the_threshold() -> None:
    source = source_of(
        row(researchDate=week_date(2024, 1), RtgPerSum="0,5"),
        row(researchDate=week_date(2024, 2), RtgPerSum="0,4"),
        row(researchDate=week_date(2024, 3), RtgPerSum="2,0"),
    )
    result = oracle.expected_chart(
        chart("G11"), source, context(reference_date=date(2024, 3, 7))
    )[1]
    point = next(item for item in result.scatter if item.iso_year == 2024)
    # Only week 3 (2.0) exceeds 0.5; 0.5 itself is not active.
    assert point.active_weeks == pytest.approx(1.0)
    assert point.value.value == pytest.approx(2.9)


# --- Response comparison ------------------------------------------------------


def _capture(source: pl.DataFrame, codes: tuple[str, ...]):
    expectations = oracle.compose({
        code: oracle.expected_chart(chart(code), source, context())[1] for code in codes
    })
    published = oracle.publish(expectations, reference_date=date(2024, 6, 5))
    return expectations, published


def _g11_capture(source: pl.DataFrame):
    """One G11 capture: expectations plus the published wire payload."""
    return _capture(source, ("G11",))


def _compare(expectations, published) -> oracle.ComparisonReport:
    response = DashboardPackageQueryResponse.model_validate(published)
    return oracle.compare_response(response, expectations)


def test_a_validated_capture_that_agrees_with_the_oracle_reports_ok() -> None:
    source = source_of(row(), row(brandName_clean="Other", RtgPerSum="1,0"))
    expectations, published = _capture(source, ("G01", "G02"))
    report = oracle.compare_response(
        DashboardPackageQueryResponse.model_validate(published), expectations
    )
    assert report.ok is True
    assert report.compared_charts == 2
    assert report.mismatches == ()


def test_a_different_number_in_the_capture_is_reported() -> None:
    source = source_of(row())
    expectations, published = _capture(source, ("G01",))
    published["charts"][0]["rows"][0]["values"]["value"]["value"] = 9.75
    report = oracle.compare_response(
        DashboardPackageQueryResponse.model_validate(published), expectations
    )
    assert report.ok is False
    assert report.mismatches == ("G01 rows[0].value: published 9.75, oracle 1.5",)


def test_absent_and_zero_never_compare_equal() -> None:
    source = source_of(row())
    expectations, published = _capture(source, ("G01",))
    published["charts"][0]["rows"][0]["values"]["value"] = {"reason": "no_data"}
    report = oracle.compare_response(
        DashboardPackageQueryResponse.model_validate(published), expectations
    )
    assert report.ok is False
    assert report.mismatches == ("G01 rows[0].value: published no_data, oracle 1.5",)


# --- Report -------------------------------------------------------------------


def test_report_payload_is_numeric_and_free_of_host_paths(tmp_path: Path) -> None:
    source = source_of(row())
    expectations, published = _capture(source, ("G01",))
    payload = oracle.report_payload(
        oracle.compare_response(
            DashboardPackageQueryResponse.model_validate(published), expectations
        )
    )
    text = json.dumps(payload, sort_keys=True)
    assert json.loads(text) == payload
    assert str(tmp_path) not in text
    assert payload["ok"] is True
    assert payload["compared_charts"] == 1
    assert payload["mismatches"] == []


# --- Refusing unverified scatter results --------------------------------------


def test_g11_scatter_is_never_reported_as_a_verified_pass() -> None:
    """Reproduces the recorded false positive: one expected point, no captured points.

    Evidence ``.ai/tmp/codex-b07-ca2e8f4e/oracle-gap.json`` records
    ``expected_scatter_points=1``, ``captured_scatter_points=0``,
    ``reported_ok=true`` and ``compared_rows=0`` at HEAD. The reproduction below
    replays that exact payload shape (status ``complete``, no rows, no scatter
    points) against the fixed comparator. Pre-fix it returned
    ``ComparisonReport(ok=True, compared_charts=1, compared_rows=0, mismatches=())``;
    it must now be refused explicitly.
    """
    source = source_of(row(researchDate=week_date(2024, 1), RtgPerSum="1,0"))
    expectations, published = _g11_capture(source)
    expected = expectations.charts["G11"]
    assert len(expected.scatter) == 1, "the recorded case expects one scatter point"
    capture = published["charts"][0]
    capture["status"] = "complete"
    capture["rows"] = []
    capture["scatter_points"] = []
    capture["scatter_summaries"] = []
    capture.pop("profile_scatter", None)
    report = _compare(expectations, published)
    assert report.ok is False
    assert report.compared_rows == 0
    assert report.unsupported_comparisons == 1
    assert (
        "G11 scatter: published no point; the scatter payload is not verified"
        in report.mismatches
    )


def test_missing_scatter_payload_is_refused_even_when_the_chart_id_matches() -> None:
    """The oracle's own chart id is not enough: no published scatter point is a failure."""
    source = source_of(row(researchDate=week_date(2024, 1), RtgPerSum="1,0"))
    expectations, published = _g11_capture(source)
    published["charts"][0]["scatter_points"] = []
    published["charts"][0]["scatter_summaries"] = []
    report = _compare(expectations, published)
    assert report.ok is False
    assert any(
        "G11 scatter: published no point" in message for message in report.mismatches
    )


def test_a_changed_scatter_payload_is_still_refused_as_unverified() -> None:
    """A populated scatter payload does not launder the comparison into a pass."""
    source = source_of(row(researchDate=week_date(2024, 1), RtgPerSum="1,0"))
    expectations, published = _g11_capture(source)
    published["charts"][0]["scatter_points"] = [
        {
            "group": {
                "kind": "brand",
                "value": "Brand",
                "id": "brand:Brand",
                "label": "Brand",
            },
            "iso_year": 2024,
            "x": {"value": 99.0},
            "y": {"value": 99.0},
            "active_weeks": {"value": 1.0},
        }
    ]
    report = _compare(expectations, published)
    assert report.ok is False
    assert report.unsupported_comparisons == 1
    assert any(
        "unsupported historical oracle contract" in message
        for message in report.mismatches
    )


def test_a_current_profile_scatter_capture_is_reported_as_unsupported() -> None:
    """A current UUID chart id with nested ``ProfileScatter`` cannot be translated or passed."""
    source = source_of(row(researchDate=week_date(2024, 1), RtgPerSum="1,0"))
    expectations, published = _g11_capture(source)
    chart_payload = published["charts"][0]
    chart_payload["chart_id"] = "6f0f2f2e-1f7f-4c40-9f5e-0f0f0f0f0f0f"
    chart_payload["profile_scatter"] = {
        "year": 2024,
        "points": [
            {
                "group": {
                    "kind": "brand",
                    "value": "Brand",
                    "id": "brand:Brand",
                    "label": "Brand",
                },
                "total_rating": 1.0,
                "observed_weeks": 1,
                "aww": 1.0,
            }
        ],
        "x_center": {"value": 1.0},
        "y_center": {"value": 1.0},
    }
    report = _compare(expectations, published)
    assert report.ok is False
    assert report.compared_charts == 0
    assert any(
        message.startswith("chart 6f0f2f2e-") and "nested profile_scatter" in message
        for message in report.mismatches
    ), report.mismatches
    assert "G11: missing from the capture" in report.mismatches
    # The current contract is refused and never counted as compared arithmetic.
    assert report.unsupported_comparisons == 1
    assert report.compared_rows == 0


def test_supported_legacy_rows_compare_and_catch_a_changed_value() -> None:
    """G01/G02 keep their row arithmetic; a changed number is still a hard failure."""
    source = source_of(row(), row(brandName_clean="Other", RtgPerSum="1,0"))
    expectations, published = _capture(source, ("G01", "G02"))
    agreeing = _compare(expectations, published)
    assert agreeing.ok is True
    assert agreeing.compared_rows == 4  # G01 two rows + G02 two rows
    assert agreeing.unsupported_comparisons == 0
    published["charts"][0]["rows"][0]["values"]["value"]["value"] = 9.75
    mutated = _compare(expectations, published)
    assert mutated.ok is False
    assert mutated.mismatches == ("G01 rows[0].value: published 9.75, oracle 1.5",)


# --- Historical fixture label -------------------------------------------------


def test_the_helper_labels_itself_as_a_historical_fixture_oracle() -> None:
    """The module and CLI must not claim to be the current G-REAL-DATA gate."""
    module_doc = oracle.__doc__ or ""
    cli_doc = oracle.main.__doc__ or ""
    for text in (module_doc, cli_doc):
        assert "historical fixture oracle" in text.lower()
        assert "G-REAL-DATA" in text
        assert "never the current" in text.lower() or "not the current" in text.lower()
    assert "HISTORICAL FIXTURE ORACLE" in Path(oracle.__file__).read_text(
        encoding="utf-8"
    )
