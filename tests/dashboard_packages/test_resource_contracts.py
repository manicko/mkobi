"""Resource relationships and the agreed Theiss definition contract."""

import hashlib
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from mkobi.dashboard_packages.__main__ import main
from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
    PackageLayoutSection,
)
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.models.dashboard_package import definition_fingerprints
from mkobi.models.enums import (
    PackageBindingKind,
    PackageChartKind,
    PackageDenominator,
    PackagePeriodPolicy,
    PackageScope,
)

V1_THEISS_FINGERPRINTS = (
    "dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57",
    "51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0",
)
# The frozen V1 fixture is the rollback baseline; these are its committed bytes.
V1_FIXTURE_SHA256 = {
    "manifest.json": "46c82b804141781695ef1cb63e2961dc662c3de224307b15d88a88dcc5d9ff66",
    "charts.json": "da4d571b71025d26778408c40157778192a22110c4c4233716aa972b279bf83e",
    "filters.json": "10234b4b4ec4a114d17ba10824fa6101f824cfcb6715bb3322d08bfc6994d0e0",
    "layout.json": "43fc7f1a0da85a2762a41b46ab5789af747bfbe63f602eb9a3bfe2ebe3564048",
    "metrics.json": "aba2e725ab74da56cd80a5876aeccb2d39faf02a64342d13abc20d0264cd946d",
    "processing.json": "1a899983b79daa3d6db98e0dda6b481cb3663268644279223869cc8656c8f348",
}


def _v1_presentation() -> dict:
    """The V1 chart and control presentation reconstructed over V2 retained data.

    Only the presentation grain moves between V1 and V2, so this rebuilds the
    V1 period, denominator, scatter and control set to prove the overlay is a
    byte-level presentation change.
    """
    document = load_dashboard_package("theiss").model_dump(mode="json")
    charts = {chart["id"]: chart for chart in document["charts"]}
    charts["brand-year-comparison"]["period"] = "calendar_year"
    charts["weekly-weight-scatter"].update(
        period="current_iso_ytd",
        denominator="qualifying_weeks",
        prior_to_current_arrows=True,
        scatter={
            "threshold_filter": "active-week-threshold",
            "threshold_comparison": "strictly_greater",
            "numerator": "all_period_ratings",
            "pool_before_threshold": True,
            "zero_qualifying_weeks": "undefined",
            "summaries": ["mean_aww", "mean_active_weeks"],
            "summary_population": "display_groups",
            "others_counted_once": True,
            "exclude_undefined_aww": True,
            "include_zero_week_counts": True,
            "focal_highlight": False,
            "business_timezone": "Europe/Podgorica",
            "include_current_partial_week": True,
            "current_rows_through_reference_date": True,
            "previous_year_through_matching_iso_week": True,
            "missing_period": "unavailable",
        },
    )
    return document


def load_theiss_design_v2() -> DashboardPackageDefinition:
    """Load the trusted design-v2 fixture over the packaged processor and metrics.

    The fixture carries the accepted manifest, processing, charts, filters and
    layout documents; metrics stay with the packaged resource. The equality
    assertion below therefore compares the fixture and the shipped package
    document-for-document, including the processing grain.
    """
    fixture = Path(__file__).parent / "fixtures" / "theiss_design_v2"
    document = load_dashboard_package("theiss").model_dump(mode="json")
    for role in ("manifest", "processing", "charts", "filters", "layout"):
        document[role] = json.loads(
            (fixture / f"{role}.json").read_text(encoding="utf-8")
        )
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


# The accepted DV2 fingerprints are derived from the trusted fixture, never
# restated: a literal here could drift from the fixture while both stay green.
# The fixture-equality assertion below proves the shipped package agrees.
THEISS_FINGERPRINTS: tuple[str, str] = definition_fingerprints(load_theiss_design_v2())


def test_presentation_definition_preserves_v1_and_binds_all_structure_rows() -> None:
    packaged = load_dashboard_package("theiss")
    v2 = load_theiss_design_v2()
    assert definition_fingerprints(packaged) == THEISS_FINGERPRINTS
    assert definition_fingerprints(v2) == THEISS_FINGERPRINTS
    assert packaged.model_dump(mode="json") == v2.model_dump(mode="json")
    # `stored_graph` is runtime identity, stripped from both fingerprints; assert
    # the declaration chart-by-chart on both sides so a drift that a fingerprint
    # comparison or a serialized document alone would miss cannot slip through.
    shared_codes = {"G01", "G02", "G03", "G04"}
    for shipped, fixture in zip(packaged.charts, v2.charts, strict=True):
        expected_owner = (
            "annual-brand-volume" if shipped.code in shared_codes else shipped.id
        )
        assert shipped.stored_graph_key == expected_owner, shipped.code
        assert fixture.stored_graph_key == expected_owner, fixture.code
        assert shipped.stored_graph == fixture.stored_graph, shipped.code
    assert next(c for c in packaged.charts if c.code == "G01").stored_graph is None
    assert {
        chart.stored_graph
        for chart in packaged.charts
        if chart.code in {"G02", "G03", "G04"}
    } == {"annual-brand-volume"}
    # The base charts collapse to one stored row while G11 keeps its own SCATTER row.
    assert len({chart.stored_graph_key for chart in packaged.charts}) == 8
    scatter = next(chart for chart in packaged.charts if chart.code == "G11")
    assert scatter.stored_graph is None and scatter.stored_graph_key == scatter.id
    # Only the accepted presentation grain moved; the section skeleton is unchanged.
    v1 = _v1_presentation()
    assert [section.id for section in packaged.layout.sections] == [
        section["id"] for section in v1["layout"]["sections"]
    ]
    charts = {chart.id: chart.code for chart in v2.charts}
    assert [
        [charts[chart_id] for chart_id in row.chart_ids] for row in v2.layout.sections
    ] == [
        ["G01", "G02"],
        ["G03"],
        ["G04"],
        ["G05", "G06"],
        ["G07", "G08"],
        ["G09"],
        ["G10"],
        ["G11"],
    ]
    assert [i for i, row in enumerate(v2.layout.sections) if row.heading] == [0, 3]
    assert v2.layout.sections[3].filter_ids == ["profile-year"]
    assert v2.layout.stack_on_narrow_screens
    assert v2.layout.top_filter_ids == [
        "dimension_mode",
        "category",
        "period",
        "audience",
        "rating",
        "entity_ids",
    ]
    controls = {control.id: control for control in v2.filters}
    assert controls["period"].chart_ids == list(charts)
    assert [charts[chart_id] for chart_id in controls["profile-year"].chart_ids] == [
        "G05",
        "G06",
        "G07",
        "G08",
        "G09",
        "G10",
        "G11",
    ]
    assert len({chart.title for chart in v2.charts}) == 11
    assert sum(chart.segment_field == "duration_seconds" for chart in v2.charts) == 1


def _frozen_v1_definition() -> DashboardPackageDefinition:
    """Load the committed frozen V1 fixture exactly as the registry loads a package."""
    root = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"
    manifest = DashboardPackageManifest.model_validate_json(
        (root / "manifest.json").read_text(encoding="utf-8")
    )
    document: dict[str, object] = {"manifest": manifest.model_dump(mode="json")}
    for role in ("processing", "metrics", "charts", "filters", "layout"):
        document[role] = json.loads((root / f"{role}.json").read_text(encoding="utf-8"))
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def test_frozen_v1_fixture_bytes_and_fingerprints_are_unchanged() -> None:
    """The rollback baseline stays byte-identical and keeps its recorded hashes."""
    root = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"
    for name, digest in V1_FIXTURE_SHA256.items():
        committed = (root / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(committed).hexdigest() == digest, name
    assert definition_fingerprints(_frozen_v1_definition()) == V1_THEISS_FINGERPRINTS
    # The amended packaged grain must not leak into the frozen V1 evidence.
    assert "source_channel" in _frozen_v1_definition().processing.base_grain


def test_stored_graph_declaration_does_not_enter_either_fingerprint() -> None:
    """The runtime graph declaration is excluded from both definition hashes."""
    definition = load_theiss_design_v2()
    declared = definition.model_copy(
        update={
            "charts": [
                definition.charts[0],
                definition.charts[1].model_copy(
                    update={"stored_graph": definition.charts[0].id}
                ),
                *definition.charts[2:],
            ]
        }
    )
    assert (
        declared.model_dump(mode="json")["charts"][1]["stored_graph"]
        == definition.charts[0].id
    )
    assert definition_fingerprints(declared) == THEISS_FINGERPRINTS
    assert definition_fingerprints(declared) == definition_fingerprints(definition)


def test_layout_heading_validates_and_round_trips_in_both_dump_modes() -> None:
    fields = {"id": "market", "chart_ids": ["volume"], "filter_ids": []}
    absent = PackageLayoutSection.model_validate(fields)
    present = PackageLayoutSection.model_validate({**fields, "heading": "Market"})
    for mode in ("python", "json"):
        assert absent.model_dump(mode=mode) == fields
        assert present.model_dump(mode=mode) == {**fields, "heading": "Market"}
    with pytest.raises(ValidationError, match="at least 1 character"):
        PackageLayoutSection.model_validate({**fields, "heading": ""})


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
    assert {
        measure.id: (measure.field, measure.label)
        for measure in definition.metrics.measures
    } == {
        "RtgPerSum": ("RtgPerSum", "TVR"),
        "StandRtgPerSum": ("StandRtgPerSum", "TVR 20 seconds"),
        "SalesRtgPerSum": ("SalesRtgPerSum", "Sales TVR"),
        "StandSalesRtgPerSum": ("StandSalesRtgPerSum", "Sales TVR 20 seconds"),
    }
    expected_measures = {measure.id for measure in definition.metrics.measures}
    assert all(
        set(chart.measure_ids) == expected_measures for chart in definition.charts
    )
    # The amended grain stores the common daily base plus one segment dimension;
    # the raw channel is only a preprocessing input for the derived channel.
    base_grain = set(definition.processing.base_grain)
    assert base_grain == {"date", "audience", "category", "advertiser", "brand"}
    for chart in definition.charts:
        assert "source_channel" not in chart.dimensions, chart.id
        assert base_grain <= set(chart.dimensions), chart.id
    channel = next(chart for chart in definition.charts if chart.code == "G10")
    assert "channel" in channel.dimensions
    assert get_preprocessor(definition.manifest.processor).__name__ == "prepare_source"


def test_controls_preserve_universe_and_share_one_profile_year() -> None:
    definition = load_dashboard_package("theiss")
    controls = {item.id: item for item in definition.filters}
    profiles = {
        item.id
        for item in definition.charts
        if item.period == PackagePeriodPolicy.PROFILE_YEAR
    }
    assert set(controls["profile-year"].chart_ids) == profiles
    assert len(profiles) == 7
    assert sum(item.scope == PackageScope.PROFILE for item in definition.filters) == 1
    assert len(definition.layout.top_filter_ids) == 6
    assert controls["dimension_mode"].binding == PackageBindingKind.PARAMETER
    assert controls["dimension_mode"].parameter == "dimension_mode"
    assert controls["dimension_mode"].default == "brand"
    assert controls["entity_ids"].binding == PackageBindingKind.PARAMETER
    assert controls["entity_ids"].parameter == "entity_ids"
    assert controls["entity_ids"].default == []
    assert controls["entity_ids"].empty_means_all
    assert controls["entity_ids"].multiple is not False
    assert (
        controls["category"].kind.value == "multiselect"
        and controls["category"].multiple
    )
    assert controls["audience"].required and not controls["audience"].multiple
    # The legacy threshold control was replaced by the observed-week denominator.
    assert "active-week-threshold" not in controls
    assert controls["period"].chart_ids[-1] == "weekly-weight-scatter"
    assert "weekly-weight-scatter" in controls["profile-year"].chart_ids
    assert all(item.field != "competitor" for item in definition.filters)


def test_duration_and_scatter_encode_approved_calculation_order() -> None:
    definition = load_dashboard_package("theiss")
    charts = {item.id: item for item in definition.charts}
    duration = charts["duration-mix"]
    assert duration.kind == PackageChartKind.STACKED_BAR
    assert duration.show_duration_average
    assert duration.denominator == PackageDenominator.DISPLAY_GROUP
    assert (
        sum(item.segment_field == "duration_seconds" for item in definition.charts) == 1
    )
    assert definition.metrics.duration_scale_seconds == 20.0
    assert {
        (pair.raw_measure, pair.standard_measure)
        for pair in definition.metrics.duration_families
    } == {
        ("RtgPerSum", "StandRtgPerSum"),
        ("SalesRtgPerSum", "StandSalesRtgPerSum"),
    }
    assert any(
        section.chart_ids == ["duration-mix", "ad-type-mix"]
        for section in definition.layout.sections
    )
    # The accepted observed-week scatter has no legacy threshold calculation block.
    scatter = charts["weekly-weight-scatter"]
    assert scatter.scatter is None
    assert not scatter.prior_to_current_arrows
    assert scatter.period == PackagePeriodPolicy.PROFILE_YEAR
    assert scatter.denominator == PackageDenominator.OBSERVED_WEEKS
    assert charts["brand-year-comparison"].period == PackagePeriodPolicy.COMPARABLE_YTD


@pytest.mark.parametrize(
    "key",
    [
        "unknown",
        "../theiss",
        "theiss/manifest.json",
        "os.system",
        "__import__('os')",
        "",
    ],
)
def test_unknown_package_and_processor_keys_never_access_resources(
    monkeypatch, key
) -> None:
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
        (
            lambda data: data["processing"]["fields"].append(
                data["processing"]["fields"][0]
            ),
            "Duplicate source",
        ),
        (
            lambda data: data["charts"][0]["measure_ids"].append("Missing"),
            "Unknown chart measures",
        ),
        (
            lambda data: data["filters"][0]["chart_ids"].append("missing"),
            "Unknown filter charts",
        ),
        (
            lambda data: data["layout"]["sections"][0]["chart_ids"].append("missing"),
            "at most 2",
        ),
        (
            lambda data: data["filters"][0].update(field="missing"),
            "Unknown filter fields",
        ),
        (
            lambda data: data["filters"][6]["chart_ids"].append("annual-brand-volume"),
            "outside the profile",
        ),
        (
            lambda data: data["metrics"]["duration_families"][0].update(
                standard_measure="StandSalesRtgPerSum"
            ),
            "one family",
        ),
        (
            lambda data: data["metrics"]["measures"][0].update(field="category"),
            "required decimal",
        ),
        (
            lambda data: data["manifest"]["files"].update(
                processing="../processing.json"
            ),
            "String should match",
        ),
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
    assert "11 charts, 7 controls, 4 measures" in capsys.readouterr().out
    assert main(["validate", "../theiss"]) == 1
    assert "Unknown dashboard package" in capsys.readouterr().err


@pytest.mark.parametrize(
    "control_index, default", [(2, []), (5, float("nan")), (5, float("inf"))]
)
def test_invalid_control_defaults_raise_validation_errors(
    control_index, default
) -> None:
    data = load_dashboard_package("theiss").model_dump(mode="json")
    data["filters"][control_index]["default"] = default
    with pytest.raises(ValidationError):
        DashboardPackageDefinition.model_validate_json(json.dumps(data))


def test_processor_lookup_pins_exact_version_and_preserves_default(monkeypatch):
    from mkobi.dashboard_packages import registry

    default = registry.get_preprocessor("theiss_v1")
    assert registry.get_preprocessor("theiss_v1", 1) is default
    assert registry.get_preprocessor("theiss_v1", 1) is not registry.get_preprocessor(
        "theiss_v1", 2
    )
    with pytest.raises(ValueError, match="version"):
        registry.get_preprocessor("theiss_v1", 99)
    seen = []
    lookup = registry.get_preprocessor

    def recorded(key, version=None):
        seen.append((key, version))
        return lookup(key, version)

    monkeypatch.setattr(registry, "get_preprocessor", recorded)
    registry.load_dashboard_package("theiss")
    assert seen == [("theiss_v1", 2)]
