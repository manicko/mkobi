"""Resource relationships and the agreed Theiss definition contract."""

import json

import pytest
from pydantic import ValidationError

from mkobi.dashboard_packages.__main__ import main
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.models.enums import (
    PackageBindingKind,
    PackageChartKind,
    PackageDenominator,
    PackagePeriodPolicy,
    PackageScope,
    PackageSummaryKind,
)


def test_resource_loads_outside_repository_and_has_exact_chart_measure_contract(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.chdir(tmp_path)
    definition = load_dashboard_package("theiss")
    assert [chart.code for chart in definition.charts] == [
        f"G{index:02}" for index in range(1, 12)
    ]
    assert len({chart.id for chart in definition.charts}) == 11
    assert definition.metrics.default == "RtgPerSum"
    assert {measure.id: (measure.field, measure.label) for measure in definition.metrics.measures} == {
        "RtgPerSum": ("RtgPerSum", "TVR"),
        "StandRtgPerSum": ("StandRtgPerSum", "TVR 20 seconds"),
        "SalesRtgPerSum": ("SalesRtgPerSum", "Sales TVR"),
        "StandSalesRtgPerSum": ("StandSalesRtgPerSum", "Sales TVR 20 seconds"),
    }
    expected_measures = {measure.id for measure in definition.metrics.measures}
    assert all(set(chart.measure_ids) == expected_measures for chart in definition.charts)
    assert all("source_channel" in chart.dimensions for chart in definition.charts)
    assert get_preprocessor(definition.manifest.processor).__name__ == "prepare_source"


def test_controls_preserve_universe_and_share_one_profile_year() -> None:
    definition = load_dashboard_package("theiss")
    controls = {item.id: item for item in definition.filters}
    profiles = {item.id for item in definition.charts if item.period == PackagePeriodPolicy.PROFILE_YEAR}
    assert set(controls["profile-year"].chart_ids) == profiles
    assert len(profiles) == 6
    assert sum(item.scope == PackageScope.PROFILE for item in definition.filters) == 1
    assert len(definition.layout.top_filter_ids) == 6
    assert controls["brand"].binding == PackageBindingKind.DISPLAY_GROUP
    assert controls["brand"].default == []
    assert controls["brand"].unselected_label == "OTHERS"
    assert not controls["brand"].empty_means_all
    assert controls["audience"].required and not controls["audience"].multiple
    assert controls["active-week-threshold"].default == 0.0
    assert controls["active-week-threshold"].chart_ids == ["weekly-weight-scatter"]
    assert "weekly-weight-scatter" not in controls["period"].chart_ids
    assert "weekly-weight-scatter" not in controls["profile-year"].chart_ids
    assert all(item.field != "competitor" for item in definition.filters)


def test_duration_and_scatter_encode_approved_calculation_order() -> None:
    definition = load_dashboard_package("theiss")
    charts = {item.id: item for item in definition.charts}
    duration = charts["duration-mix"]
    assert duration.kind == PackageChartKind.STACKED_BAR
    assert duration.show_duration_average
    assert duration.denominator == PackageDenominator.DISPLAY_GROUP
    assert sum(item.segment_field == "duration_seconds" for item in definition.charts) == 1
    assert definition.metrics.duration_scale_seconds == 20.0
    assert {(pair.raw_measure, pair.standard_measure) for pair in definition.metrics.duration_families} == {
        ("RtgPerSum", "StandRtgPerSum"),
        ("SalesRtgPerSum", "StandSalesRtgPerSum"),
    }
    assert any(section.chart_ids == ["duration-mix", "ad-type-mix"] for section in definition.layout.sections)
    scatter = charts["weekly-weight-scatter"].scatter
    assert scatter is not None
    assert scatter.numerator == "all_period_ratings"
    assert scatter.threshold_comparison == "strictly_greater"
    assert scatter.pool_before_threshold and scatter.others_counted_once
    assert scatter.zero_qualifying_weeks == "undefined"
    assert scatter.summary_population == "display_groups"
    assert scatter.summaries == [PackageSummaryKind.MEAN_AWW, PackageSummaryKind.MEAN_ACTIVE_WEEKS]
    assert scatter.exclude_undefined_aww and scatter.include_zero_week_counts
    assert not scatter.focal_highlight
    assert scatter.current_rows_through_reference_date
    assert scatter.previous_year_through_matching_iso_week
    assert charts["weekly-weight-scatter"].period == PackagePeriodPolicy.CURRENT_ISO_YTD


@pytest.mark.parametrize("key", ["unknown", "../theiss", "theiss/manifest.json", "os.system", "__import__('os')", ""])
def test_unknown_package_and_processor_keys_never_access_resources(monkeypatch, key) -> None:
    def forbidden_access(*args, **kwargs):
        pytest.fail("Untrusted key reached resource access")

    monkeypatch.setattr("mkobi.dashboard_packages.registry.files", forbidden_access)
    with pytest.raises(ValueError, match="Unknown dashboard package"):
        load_dashboard_package(key)
    with pytest.raises(ValueError, match="Unknown trusted preprocessor"):
        get_preprocessor(key)


@pytest.mark.parametrize(
    "mutation, message",
    [
        (lambda data: data["charts"].append(data["charts"][0]), "Duplicate chart"),
        (lambda data: data["filters"].append(data["filters"][0]), "Duplicate filter"),
        (lambda data: data["processing"]["fields"].append(data["processing"]["fields"][0]), "Duplicate source"),
        (lambda data: data["charts"][0]["measure_ids"].append("Missing"), "Unknown chart measures"),
        (lambda data: data["filters"][0]["chart_ids"].append("missing"), "Unknown filter charts"),
        (lambda data: data["layout"]["sections"][0]["chart_ids"].append("missing"), "at most 2"),
        (lambda data: data["filters"][0].update(field="missing"), "Unknown filter fields"),
        (lambda data: data["filters"][6]["chart_ids"].append("annual-brand-volume"), "outside the profile"),
        (lambda data: data["metrics"]["duration_families"][0].update(standard_measure="StandSalesRtgPerSum"), "one family"),
        (lambda data: data["metrics"]["measures"][0].update(field="category"), "required decimal"),
        (lambda data: data["manifest"]["files"].update(processing="../processing.json"), "String should match"),
        (lambda data: data["manifest"].update(schema_version="1"), "valid integer"),
        (lambda data: data["charts"][0].update(executable="os.system"), "Extra inputs"),
        (lambda data: data["layout"]["sections"].pop(), "every chart and control"),
    ],
)
def test_invalid_definitions_fail_before_use(mutation, message) -> None:
    data = load_dashboard_package("theiss").model_dump(mode="json")
    mutation(data)
    with pytest.raises(ValidationError, match=message):
        DashboardPackageDefinition.model_validate_json(json.dumps(data))


def test_read_only_validation_cli_reports_success_and_unknown_package(capsys) -> None:
    assert main(["validate", "theiss"]) == 0
    assert "11 charts, 8 controls, 4 measures" in capsys.readouterr().out
    assert main(["validate", "../theiss"]) == 1
    assert "Unknown dashboard package" in capsys.readouterr().err


@pytest.mark.parametrize(
    "control_index, default", [(2, []), (7, float("nan")), (7, float("inf"))]
)
def test_invalid_control_defaults_raise_validation_errors(control_index, default) -> None:
    data = load_dashboard_package("theiss").model_dump(mode="json")
    data["filters"][control_index]["default"] = default
    with pytest.raises(ValidationError):
        DashboardPackageDefinition.model_validate_json(json.dumps(data))


def test_processor_lookup_pins_exact_version_and_preserves_default(monkeypatch):
    from mkobi.dashboard_packages import registry
    default = registry.get_preprocessor("theiss_v1")
    assert registry.get_preprocessor("theiss_v1", 1) is default
    with pytest.raises(ValueError, match="version"):
        registry.get_preprocessor("theiss_v1", 99)
    seen = []
    lookup = registry.get_preprocessor
    def recorded(key, version=None):
        seen.append((key, version))
        return lookup(key, version)
    monkeypatch.setattr(registry, "get_preprocessor", recorded)
    registry.load_dashboard_package("theiss")
    assert seen == [("theiss_v1", 1)]
