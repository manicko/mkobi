"""Resource relationships and the agreed Theiss definition contract."""

import ast
import fnmatch
import hashlib
import io
import json
import tomllib
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl
import pytest
from pydantic import ValidationError

from mkobi.dashboard_packages import registry
from mkobi.dashboard_packages.__main__ import main
from mkobi.dashboard_packages.models import (
    DashboardPackageDefinition,
    DashboardPackageManifest,
    PackageLayoutSection,
    PackageProcessingDefinition,
)
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.models.dashboard_package import definition_fingerprints
from mkobi.models.enums import (
    EnvironmentEnum,
    PackageAppendPolicy,
    PackageBindingKind,
    PackageChartKind,
    PackageDenominator,
    PackageParser,
    PackagePeriodPolicy,
    PackageProcessorVersion,
    PackageScope,
    PackageSemanticTag,
)

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_PACKAGE_IMPORTS = (
    "mkobi.api",
    "mkobi.db",
    "mkobi.workers",
    "mkobi.core.task_queue",
    "mkobi.services",
    "mkobi.main",
    "mkobi.app",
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


# --- Typed admission, release identity and shared resource boundaries --------


def _demo_preprocessor(source: object) -> object:
    """Test-only reviewed processor: admission resolves it but never runs it."""
    return source


def _demo_documents() -> dict[str, Any]:
    """A minimal package with no Theiss-only fields, declarations or pairs."""
    return {
        "manifest": {
            "key": "demo_fixture",
            "schema_version": 1,
            "version": "1.0.0",
            "title": "Demo Fixture",
            "processor": "demo_fixture_v1",
            "processor_version": 2,
            "append_policy": "date_only",
            "required_capabilities": ["measure_selection"],
            "files": {
                "processing": "processing.json",
                "metrics": "metrics.json",
                "charts": "charts.json",
                "filters": "filters.json",
                "layout": "layout.json",
            },
        },
        "processing": {
            "delimiter": ",",
            "encoding": "utf-8",
            "decimal_separator": ".",
            "date_format": "%Y-%m-%d",
            "fields": [
                {"source": "Date", "field": "date", "parser": "date"},
                {"source": "Brand", "field": "brand", "parser": "text"},
                {"source": "Views", "field": "views", "parser": "decimal"},
            ],
            "derived_fields": [],
            "base_grain": ["date", "brand"],
        },
        "metrics": {
            "default": "Views",
            "measures": [
                {
                    "id": "Views",
                    "label": "Views",
                    "field": "views",
                    "family": "ordinary",
                    "standardized": False,
                    "reduction": "sum",
                }
            ],
        },
        "charts": [
            {
                "id": "views-by-brand",
                "code": "G01",
                "title": "Views by brand",
                "kind": "grouped_bar",
                "orientation": "v",
                "period": "calendar_year",
                "dimensions": ["date", "brand"],
                "measure_ids": ["Views"],
                "denominator": "none",
                "segment_labels": "absolute",
            },
            {
                "id": "views-share",
                "code": "G02",
                "title": "Views share",
                "kind": "share_bar",
                "orientation": "v",
                "period": "calendar_year",
                "dimensions": ["date", "brand"],
                "measure_ids": ["Views"],
                "denominator": "eligible_year",
                "segment_labels": "percent",
            },
        ],
        "filters": [
            {
                "id": "brand",
                "label": "Brand",
                "kind": "select",
                "binding": "row",
                "field": "brand",
                "scope": "global",
                "chart_ids": ["views-by-brand", "views-share"],
            }
        ],
        "layout": {
            "top_filter_ids": [],
            "sections": [
                {
                    "id": "main",
                    "chart_ids": ["views-by-brand", "views-share"],
                    "filter_ids": ["brand"],
                }
            ],
            "stack_on_narrow_screens": True,
        },
    }


def _payloads_from_documents(documents: dict[str, Any]) -> dict[str, bytes]:
    """Separate one definition document into the packaged file payloads."""
    manifest = documents["manifest"]
    payloads = {"manifest.json": json.dumps(manifest).encode("utf-8")}
    for role, filename in manifest["files"].items():
        payloads[filename] = json.dumps(documents[role]).encode("utf-8")
    return payloads


class _Entry:
    """Minimal installed-resource entry exposing ``read_text``."""

    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def read_text(self, encoding: str = "utf-8") -> str:
        return self._payload.decode(encoding)


class _ResourceDirectory:
    """An installed directory holding only the packaged resource files."""

    def __init__(
        self, payloads: dict[str, bytes], *, absent: frozenset[str] = frozenset()
    ) -> None:
        self._payloads = payloads
        self._absent = absent

    def joinpath(self, name: str) -> _Entry:
        if name in self._absent or name not in self._payloads:
            raise FileNotFoundError(name)
        return _Entry(self._payloads[name])


def _register_processor(monkeypatch, key: str = "demo_fixture_v1") -> None:
    """Register one test-only processor in the reviewed registry tables."""
    processors = dict(registry._PROCESSORS)
    processors[(key, PackageProcessorVersion.BLANK_NUMERIC_IS_NULL)] = (
        _demo_preprocessor
    )
    monkeypatch.setattr(registry, "_PROCESSORS", processors)
    monkeypatch.setattr(
        registry,
        "_PROCESSOR_KEYS",
        frozenset(processor_key for processor_key, _version in processors),
    )


def _register_fixture(
    monkeypatch,
    key: str,
    documents: dict[str, Any],
    *,
    processors: tuple[str, ...],
    validate: Callable[[DashboardPackageDefinition], None] | None = None,
) -> dict[str, bytes]:
    """Add one reviewed anchor and return its packaged resource payloads."""
    anchor = registry.TrustedPackageAnchor(
        key=key,
        anchor=f"test.{key}",
        processors=processors,
        validate=validate,
    )
    monkeypatch.setitem(registry.TRUSTED_PACKAGES, key, anchor)
    return _payloads_from_documents(documents)


def _install_payloads(monkeypatch, payloads: dict[str, bytes]) -> None:
    monkeypatch.setattr(registry, "files", lambda package: _ResourceDirectory(payloads))


def _theiss_documents() -> dict[str, Any]:
    return load_dashboard_package("theiss").model_dump(mode="json")


class _RecordingRoot:
    """Record every resource filename the loader joins under one package root."""

    def __init__(self, root: Any, reads: list[str]) -> None:
        self._root = root
        self._reads = reads

    def joinpath(self, name: str) -> Any:
        self._reads.append(name)
        return self._root.joinpath(name)


def test_registry_admits_minimal_non_theiss_package_without_theiss_declarations(
    monkeypatch,
) -> None:
    """A scaffolded minimal package needs no duration, eligibility or scope keys."""
    _register_processor(monkeypatch)
    documents = _demo_documents()
    payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        documents,
        processors=("demo_fixture_v1",),
    )
    _install_payloads(monkeypatch, payloads)

    release = registry.load_package_release("demo_fixture")

    assert release.key == "demo_fixture"
    assert release.definition.manifest.key == "demo_fixture"
    assert release.definition.processing.eligibility_field is None
    assert release.definition.processing.eligibility_value is None
    assert release.definition.processing.channel_suffix is None
    assert release.definition.processing.ratings_are_supplied_sums is None
    assert release.definition.metrics.duration_scale_seconds is None
    assert release.definition.metrics.duration_families == []
    assert release.processor_key == "demo_fixture_v1"
    assert release.processor_version == 2
    assert release.processor_semantics == PackageSemanticTag.BLANK_NUMERIC_IS_NULL
    assert release.preprocessor is _demo_preprocessor
    assert release.preprocessor_name == (
        f"{_demo_preprocessor.__module__}.{_demo_preprocessor.__qualname__}"
    )
    assert release.validation_hook_name is None
    assert len(release.digest) == 64
    assert set(release.digest) <= set("0123456789abcdef")
    assert load_dashboard_package("demo_fixture") == release.definition


def test_manifest_rejects_unknown_and_duplicate_required_capabilities() -> None:
    """Capabilities are a closed, typed vocabulary with no duplicate entries."""
    manifest = load_dashboard_package("theiss").manifest.model_dump(mode="json")
    unknown = {
        **manifest,
        "required_capabilities": ["entity_scope_v2", "unsupported_capability"],
    }
    with pytest.raises(ValidationError, match="unsupported_capability"):
        DashboardPackageManifest.model_validate(unknown)
    duplicate = {
        **manifest,
        "required_capabilities": ["entity_scope_v2", "entity_scope_v2"],
    }
    with pytest.raises(ValidationError, match="Duplicate required capabilities"):
        DashboardPackageManifest.model_validate(duplicate)


def test_date_only_reordered_base_grain_chart_resolves_as_period_source() -> None:
    """Reordered base-grain charts are admitted and resolve to the same chart."""
    from mkobi.dashboard_packages import models as package_models

    documents = _demo_documents()
    for chart in documents["charts"]:
        chart["dimensions"] = ["brand", "date"]
    definition = DashboardPackageDefinition.model_validate_json(json.dumps(documents))
    resolver = getattr(package_models, "resolve_period_source_chart", None)
    assert resolver is not None
    resolved = resolver(definition)
    assert resolved is not None
    assert resolved.id == "views-by-brand"
    assert resolved.dimensions == ["brand", "date"]


def test_date_only_superset_chart_beside_base_chart_is_not_period_source() -> None:
    """A strict-superset chart stays valid beside an exact base-grain chart."""
    from mkobi.dashboard_packages import models as package_models

    documents = _demo_documents()
    documents["charts"][0]["dimensions"] = ["brand", "date", "views"]
    definition = DashboardPackageDefinition.model_validate_json(json.dumps(documents))
    resolver = getattr(package_models, "resolve_period_source_chart", None)
    assert resolver is not None
    resolved = resolver(definition)
    assert resolved is not None
    assert resolved.id == "views-share"
    assert resolved.dimensions == ["date", "brand"]


def test_date_only_superset_only_charts_are_refused_with_diagnostic() -> None:
    """A date-only package without an exact base-grain chart is refused."""
    documents = _demo_documents()
    for chart in documents["charts"]:
        chart["dimensions"] = ["brand", "date", "views"]
    with pytest.raises(ValidationError) as raised:
        DashboardPackageDefinition.model_validate_json(json.dumps(documents))
    message = str(raised.value)
    assert "Date-only APPEND" in message
    assert "processing base grain" in message
    assert "'brand'" in message and "'date'" in message
    assert "views-by-brand" in message
    assert "views-share" in message


def test_date_only_requires_canonical_date_field_in_base_grain() -> None:
    """The canonical date field must be part of the declared base grain."""
    documents = _demo_documents()
    documents["processing"]["base_grain"] = ["brand"]
    for chart in documents["charts"]:
        chart["dimensions"] = ["brand"]
    with pytest.raises(ValidationError) as raised:
        DashboardPackageDefinition.model_validate_json(json.dumps(documents))
    message = str(raised.value)
    assert "Date-only APPEND" in message
    assert "canonical date field" in message
    assert "'date'" in message
    assert "base grain" in message


def test_date_only_requires_canonical_date_source_parser() -> None:
    """The canonical date field must map to a required date parser."""
    documents = _demo_documents()
    date_field = next(
        item for item in documents["processing"]["fields"] if item["field"] == "date"
    )
    date_field["parser"] = PackageParser.TEXT.value
    with pytest.raises(ValidationError, match="required date parser"):
        DashboardPackageDefinition.model_validate_json(json.dumps(documents))


def test_registered_theiss_and_demo_expose_one_resolvable_period_source() -> None:
    """Both shipped packages resolve one canonical base-grain period source."""
    from mkobi.dashboard_packages import models as package_models

    resolver = getattr(package_models, "resolve_period_source_chart", None)
    assert resolver is not None
    for key in ("theiss", "demo"):
        definition = load_dashboard_package(key)
        resolved = resolver(definition)
        assert resolved is not None, key
        assert frozenset(resolved.dimensions) == frozenset(
            definition.processing.base_grain
        )
        assert "date" in resolved.dimensions


def test_append_policy_overlap_manifest_requires_declaration_and_rejects_full_key(
    monkeypatch,
) -> None:
    """The typed APPEND policy is required for admission and full_key is reserved."""
    manifest = load_dashboard_package("theiss").manifest
    assert manifest.append_policy is PackageAppendPolicy.DATE_ONLY
    shipped = json.loads(
        (
            REPOSITORY_ROOT / "src/mkobi/dashboard_packages/theiss/manifest.json"
        ).read_text(encoding="utf-8")
    )
    assert shipped["append_policy"] == "date_only"

    dumped = manifest.model_dump(mode="json")
    assert dumped["append_policy"] == "date_only"
    absent_document = {
        key: value for key, value in dumped.items() if key != "append_policy"
    }
    absent = DashboardPackageManifest.model_validate(absent_document)
    assert absent.append_policy is None
    assert "append_policy" not in absent.model_dump(mode="json")
    assert "append_policy" not in absent.model_dump()

    with pytest.raises(
        ValidationError,
        match="APPEND policy 'full_key' is not supported in this release",
    ):
        DashboardPackageManifest.model_validate({**dumped, "append_policy": "full_key"})
    with pytest.raises(ValidationError):
        DashboardPackageManifest.model_validate({**dumped, "append_policy": "none"})
    with pytest.raises(ValidationError):
        DashboardPackageManifest.model_validate({**dumped, "append_policy": "unknown"})

    _register_processor(monkeypatch)
    missing_documents = _demo_documents()
    missing_documents["manifest"].pop("append_policy", None)
    payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        missing_documents,
        processors=("demo_fixture_v1",),
    )
    _install_payloads(monkeypatch, payloads)
    with pytest.raises(ValueError, match="must declare an APPEND policy"):
        registry.load_package_release("demo_fixture")

    reserved_documents = _demo_documents()
    reserved_documents["manifest"]["append_policy"] = "full_key"
    reserved_payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        reserved_documents,
        processors=("demo_fixture_v1",),
    )
    _install_payloads(monkeypatch, reserved_payloads)
    with pytest.raises(
        ValidationError,
        match="APPEND policy 'full_key' is not supported in this release",
    ):
        registry.load_package_release("demo_fixture")


def test_append_policy_overlap_enters_release_digest_and_keeps_theiss_version() -> None:
    """The policy is part of release identity; Theiss keeps version 2.0.0."""
    from mkobi.dashboard_packages.release import release_digest
    from mkobi.dashboard_packages.theiss.validation import validate_definition

    release = registry.load_package_release("theiss")
    assert release.manifest.version == "2.0.0"
    assert release.manifest.append_policy is PackageAppendPolicy.DATE_ONLY
    assert release.digest == registry.load_package_release("theiss").digest

    definition = release.definition
    without_policy = definition.model_copy(
        update={
            "manifest": definition.manifest.model_copy(update={"append_policy": None})
        }
    )
    digest_without_policy = release_digest(
        without_policy,
        processor_key=release.processor_key,
        processor_version=release.processor_version,
        processor_semantics=release.processor_semantics,
        preprocessor=release.preprocessor,
        validation_hook=validate_definition,
    )
    assert digest_without_policy != release.digest
    with_policy = definition_fingerprints(definition)
    without = definition_fingerprints(without_policy)
    # The policy is a definition change, never a retained-data reset fence.
    assert with_policy[0] != without[0]
    assert with_policy[1] == without[1]


def test_append_policy_overlap_declarations_for_demo_and_scaffold() -> None:
    """Demo and scaffolded packages declare the shared date_only APPEND policy."""
    from mkobi.dashboard_packages import scaffold

    demo = registry.load_package_release("demo")
    assert demo.manifest.append_policy is PackageAppendPolicy.DATE_ONLY
    assert demo.manifest.model_dump(mode="json")["append_policy"] == "date_only"

    payloads = scaffold.build_scaffold_payloads("stub_pkg")
    manifest = json.loads(payloads["manifest.json"])
    assert manifest["append_policy"] == "date_only"
    definition = _definition_from_payloads(payloads)
    assert definition.manifest.append_policy is PackageAppendPolicy.DATE_ONLY
    readme = payloads["README.md"].decode("utf-8")
    assert "date_only" in readme
    assert "full_key" in readme


def test_registry_wraps_reviewed_hook_failure_with_package_key(monkeypatch) -> None:
    """A reviewed validation hook rejection is attributable to its package."""
    _register_processor(monkeypatch)

    def rejecting(_definition: DashboardPackageDefinition) -> None:
        raise ValueError("rejected by reviewed hook")

    payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        _demo_documents(),
        processors=("demo_fixture_v1",),
        validate=rejecting,
    )
    _install_payloads(monkeypatch, payloads)
    with pytest.raises(
        ValueError,
        match="Package 'demo_fixture' validation failed: rejected by reviewed hook",
    ):
        registry.load_package_release("demo_fixture")


def test_registry_rejects_unowned_and_unknown_processor_registrations(
    monkeypatch,
) -> None:
    """A package admits only the processor keys its reviewed anchor owns."""
    _register_processor(monkeypatch)
    payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        _demo_documents(),
        processors=("another_processor_v1",),
    )
    _install_payloads(monkeypatch, payloads)
    with pytest.raises(
        ValueError,
        match="Processor 'demo_fixture_v1' is not registered for package 'demo_fixture'",
    ):
        registry.load_package_release("demo_fixture")

    unknown_documents = _demo_documents()
    unknown_documents["manifest"]["processor"] = "unregistered_processor_v1"
    payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        unknown_documents,
        processors=("demo_fixture_v1",),
    )
    _install_payloads(monkeypatch, payloads)
    with pytest.raises(ValueError, match="Unknown trusted preprocessor"):
        registry.load_package_release("demo_fixture")


def test_registry_release_digest_is_distinct_and_covers_stored_graph_and_hooks(
    monkeypatch,
) -> None:
    """The immutable release identity includes stored_graph and reviewed hooks."""
    from mkobi.dashboard_packages.release import release_digest
    from mkobi.dashboard_packages.theiss.preprocessing import prepare_source
    from mkobi.dashboard_packages.theiss.validation import validate_definition
    from mkobi.models.dashboard_package import canonical_fingerprint

    release = registry.load_package_release("theiss")
    again = registry.load_package_release("theiss")
    assert release.digest == again.digest
    definition = release.definition
    full, data = definition_fingerprints(definition)
    assert release.digest not in (full, data)
    assert release.digest != canonical_fingerprint(definition.model_dump(mode="json"))

    hook = registry.TRUSTED_PACKAGES["theiss"].validate
    assert hook is validate_definition
    identity = {
        "processor_key": release.processor_key,
        "processor_version": release.processor_version,
        "processor_semantics": release.processor_semantics,
        "preprocessor": release.preprocessor,
        "validation_hook": hook,
    }
    assert release_digest(definition, **identity) == release.digest

    document = definition.model_dump(mode="json")
    chart = next(item for item in document["charts"] if item.get("stored_graph"))
    chart["stored_graph"] = None
    mutated = DashboardPackageDefinition.model_validate_json(json.dumps(document))
    assert definition_fingerprints(mutated) == (full, data)
    assert release_digest(mutated, **identity) != release.digest

    variants = (
        {**identity, "processor_key": "other_v1"},
        {**identity, "processor_version": 1},
        {**identity, "processor_semantics": PackageSemanticTag.BLANK_NUMERIC_REJECTED},
        {**identity, "preprocessor": prepare_source},
        {**identity, "validation_hook": None},
    )
    digests = {release_digest(definition, **variant) for variant in variants}
    assert len(digests) == len(variants)
    assert release.digest not in digests

    payloads = _payloads_from_documents(_theiss_documents())
    _install_payloads(monkeypatch, payloads)
    assert registry.load_package_release("theiss").digest == release.digest


def _drop_theiss_eligibility(data: dict[str, Any]) -> None:
    data["processing"].pop("eligibility_field")
    data["processing"].pop("eligibility_value")


def _drop_theiss_channel_suffix(data: dict[str, Any]) -> None:
    data["processing"].pop("channel_suffix")


def _supplied_sums_false(data: dict[str, Any]) -> None:
    data["processing"]["ratings_are_supplied_sums"] = False


def _zero_duration_not_preserved(data: dict[str, Any]) -> None:
    data["processing"]["preserve_zero_duration"] = False


def _ratings_multiplied(data: dict[str, Any]) -> None:
    data["processing"]["multiply_ratings_by_quantity"] = True


def _drop_duration_families(data: dict[str, Any]) -> None:
    data["metrics"]["duration_families"] = []


def _drop_duration_scale(data: dict[str, Any]) -> None:
    data["metrics"].pop("duration_scale_seconds")


def _duration_annotation_wrong_segment(data: dict[str, Any]) -> None:
    chart = next(item for item in data["charts"] if item["code"] == "G05")
    chart["segment_field"] = "brand"
    chart["show_duration_average"] = True


def _entity_mode_unsupported(data: dict[str, Any]) -> None:
    control = next(item for item in data["filters"] if item["id"] == "dimension_mode")
    control["default"] = "unsupported"


def _duration_profile_missing_companion(data: dict[str, Any]) -> None:
    chart = next(item for item in data["charts"] if item["code"] == "G05")
    chart["measure_ids"] = [
        measure for measure in chart["measure_ids"] if measure != "StandRtgPerSum"
    ]


def _entity_scope_missing_grain(data: dict[str, Any]) -> None:
    data["processing"]["base_grain"] = [
        field for field in data["processing"]["base_grain"] if field != "brand"
    ]
    for chart in data["charts"]:
        chart["dimensions"] = [
            field for field in chart["dimensions"] if field != "brand"
        ]


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        pytest.param(_drop_theiss_eligibility, "eligibility", id="no-eligibility"),
        pytest.param(
            _drop_theiss_channel_suffix, "channel_suffix", id="no-channel-suffix"
        ),
        pytest.param(
            _supplied_sums_false, "supplied rating sums", id="supplied-sums-false"
        ),
        pytest.param(
            _zero_duration_not_preserved, "zero duration", id="zero-duration-false"
        ),
        pytest.param(
            _ratings_multiplied,
            "multiply ratings by quantity",
            id="ratings-multiplied",
        ),
        pytest.param(
            _drop_duration_families,
            "Every measure family requires duration bases",
            id="duration-families",
        ),
        pytest.param(_drop_duration_scale, "duration scale", id="duration-scale"),
        pytest.param(
            _duration_annotation_wrong_segment,
            "Duration annotation requires duration_seconds segments",
            id="duration-annotation",
        ),
        pytest.param(
            _entity_mode_unsupported, "supported static default", id="entity-mode"
        ),
        pytest.param(
            _duration_profile_missing_companion,
            "both measures in each rating family",
            id="duration-profile",
        ),
        pytest.param(
            _entity_scope_missing_grain,
            "category, brand and advertiser",
            id="entity-grain",
        ),
    ],
)
def test_theiss_validation_hook_enforces_every_moved_declaration(
    monkeypatch, mutation, message
) -> None:
    """Theiss-coupled rules stay enforced through trusted registry admission."""
    documents = _theiss_documents()
    mutation(documents)
    _install_payloads(monkeypatch, _payloads_from_documents(documents))
    with pytest.raises(ValueError) as raised:
        load_dashboard_package("theiss")
    assert "Package 'theiss' validation failed" in str(raised.value)
    assert message in str(raised.value)


def test_synthetic_wheel_resource_directory_names_every_missing_file(
    monkeypatch, tmp_path
) -> None:
    """Installed-artifact loading succeeds only with every declared resource."""
    monkeypatch.chdir(tmp_path)
    _register_processor(monkeypatch)
    payloads = _register_fixture(
        monkeypatch,
        "demo_fixture",
        _demo_documents(),
        processors=("demo_fixture_v1",),
    )
    _install_payloads(monkeypatch, payloads)
    assert registry.load_package_release("demo_fixture").key == "demo_fixture"
    for missing in sorted(payloads):
        monkeypatch.setattr(
            registry,
            "files",
            lambda package, missing=missing: _ResourceDirectory(
                payloads, absent=frozenset({missing})
            ),
        )
        with pytest.raises((OSError, ValueError), match=missing):
            registry.load_package_release("demo_fixture")


def test_every_registered_package_reads_every_manifest_declared_resource(
    monkeypatch, tmp_path
) -> None:
    """The exact resource set read is the manifest file plus every declared file."""
    monkeypatch.chdir(tmp_path)
    expected: dict[str, set[str]] = {}
    anchors = registry.trusted_packages()
    for key, anchor in anchors.items():
        manifest = registry.load_package_manifest(key)
        expected[key] = {anchor.manifest_file, *manifest.files.model_dump().values()}
    reads: list[str] = []
    original = registry.files
    monkeypatch.setattr(
        registry,
        "files",
        lambda package: _RecordingRoot(original(package), reads),
    )
    for key in anchors:
        reads.clear()
        release = registry.load_package_release(key)
        assert set(reads) == expected[key]
        assert release.definition.manifest.key == key


def test_pyproject_resource_inclusion_rule_covers_every_registered_manifest() -> None:
    """One shared package-data wildcard covers every registered package resource."""
    project = tomllib.loads(
        (REPOSITORY_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )
    package_data = project["tool"]["setuptools"]["package-data"]
    assert package_data.get("*") == ["*.json"]
    assert "mkobi.dashboard_packages.theiss" not in package_data
    patterns = package_data["*"]
    for key, anchor in registry.trusted_packages().items():
        manifest = registry.load_package_manifest(key)
        filenames = {anchor.manifest_file, *manifest.files.model_dump().values()}
        for filename in filenames:
            assert any(fnmatch.fnmatch(filename, pattern) for pattern in patterns), (
                key,
                filename,
            )


def test_catalog_rejects_an_invalid_registered_release_visibly(monkeypatch) -> None:
    """An invalid release fails catalog construction instead of being omitted."""
    from mkobi.dashboard_packages import catalog

    _register_processor(monkeypatch)

    def rejecting(_definition: DashboardPackageDefinition) -> None:
        raise ValueError("hook refused release")

    cases = {
        "missing-resource": (
            lambda payloads: payloads.pop("charts.json"),
            OSError,
            "charts.json",
        ),
        "malformed-json": (
            lambda payloads: payloads.__setitem__("charts.json", b"["),
            json.JSONDecodeError,
            None,
        ),
        "bad-processor-version": (
            lambda payloads: payloads.__setitem__(
                "manifest.json",
                json.dumps({
                    **json.loads(payloads["manifest.json"]),
                    "processor_version": 99,
                }).encode("utf-8"),
            ),
            ValueError,
            "version",
        ),
    }
    for mutate, error_type, match in cases.values():
        documents = _demo_documents()
        payloads = _payloads_from_documents(documents)
        mutate(payloads)
        anchor = registry.TrustedPackageAnchor(
            key="demo_fixture",
            anchor="test.demo_fixture",
            processors=("demo_fixture_v1",),
        )
        monkeypatch.setattr(registry, "TRUSTED_PACKAGES", {"demo_fixture": anchor})
        _install_payloads(monkeypatch, payloads)
        monkeypatch.setattr(catalog, "_CACHE", None)
        with pytest.raises(error_type, match=match):
            catalog.build_catalog(EnvironmentEnum.TEST)

    documents = _demo_documents()
    payloads = _payloads_from_documents(documents)
    anchor = registry.TrustedPackageAnchor(
        key="demo_fixture",
        anchor="test.demo_fixture",
        processors=("demo_fixture_v1",),
        validate=rejecting,
    )
    monkeypatch.setattr(registry, "TRUSTED_PACKAGES", {"demo_fixture": anchor})
    _install_payloads(monkeypatch, payloads)
    monkeypatch.setattr(catalog, "_CACHE", None)
    with pytest.raises(ValueError, match="hook refused release"):
        catalog.build_catalog(EnvironmentEnum.TEST)


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


def test_package_modules_never_import_application_layers() -> None:
    """Trusted package code cannot reach routes, ORM, queue, services or app."""
    root = REPOSITORY_ROOT / "src" / "mkobi" / "dashboard_packages"
    paths = sorted(root.rglob("*.py"))
    assert paths
    for path in paths:
        for module in _imported_modules(path):
            assert not any(
                module == forbidden or module.startswith(f"{forbidden}.")
                for forbidden in FORBIDDEN_PACKAGE_IMPORTS
            ), (path, module)


def test_shared_preparation_does_not_import_a_template_package() -> None:
    """The shared batch path imports only the shared package leaves."""
    path = (
        REPOSITORY_ROOT / "src" / "mkobi" / "data" / "processing" / "package_batch.py"
    )
    modules = _imported_modules(path)
    assert not any(
        module.startswith("mkobi.dashboard_packages.theiss") for module in modules
    ), modules
    package_imports = {
        module for module in modules if module.startswith("mkobi.dashboard_packages")
    }
    assert package_imports <= {
        "mkobi.dashboard_packages.declarations",
        "mkobi.dashboard_packages.models",
        "mkobi.dashboard_packages.registry",
    }, package_imports


# --- Task 489: deterministic scaffold, distinct Demo and environment scope ---

SCAFFOLD_FILE_SET = {
    "__init__.py",
    "README.md",
    "charts.json",
    "filters.json",
    "layout.json",
    "manifest.json",
    "metrics.json",
    "preprocessing.py",
    "processing.json",
    "sample.csv",
}

DEMO_EXPECTED_ROWS = (
    {
        "Date": "2025-01-06",
        "Audience": "Adults",
        "Brand": "Alpha",
        "Views": "59",
        "Reactions": "1",
    },
    {
        "Date": "2025-01-13",
        "Audience": "Adults",
        "Brand": "Beta",
        "Views": "83",
        "Reactions": "9",
    },
    {
        "Date": "2025-01-20",
        "Audience": "Adults",
        "Brand": "Alpha",
        "Views": "45",
        "Reactions": "2",
    },
    {
        "Date": "2025-02-03",
        "Audience": "Kids",
        "Brand": "Alpha",
        "Views": "46",
        "Reactions": "15",
    },
    {
        "Date": "2024-12-09",
        "Audience": "Adults",
        "Brand": "Alpha",
        "Views": "94",
        "Reactions": "15",
    },
    {
        "Date": "2024-12-16",
        "Audience": "Kids",
        "Brand": "Beta",
        "Views": "98",
        "Reactions": "5",
    },
)

DEMO_EXPECTED_CSV = (
    b"Date,Audience,Brand,Views,Reactions\n"
    b"2025-01-06,Adults,Alpha,59,1\n"
    b"2025-01-13,Adults,Beta,83,9\n"
    b"2025-01-20,Adults,Alpha,45,2\n"
    b"2025-02-03,Kids,Alpha,46,15\n"
    b"2024-12-09,Adults,Alpha,94,15\n"
    b"2024-12-16,Kids,Beta,98,5\n"
)


def _definition_from_payloads(payloads: dict[str, bytes]) -> DashboardPackageDefinition:
    document = {
        "manifest": json.loads(payloads["manifest.json"]),
        "processing": json.loads(payloads["processing.json"]),
        "metrics": json.loads(payloads["metrics.json"]),
        "charts": json.loads(payloads["charts.json"]),
        "filters": json.loads(payloads["filters.json"]),
        "layout": json.loads(payloads["layout.json"]),
    }
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def test_scaffold_cli_is_deterministic_from_absent_destination_and_clean_checkout(
    monkeypatch, tmp_path, capsys
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["scaffold", "stub_pkg"]) == 0
    default_root = tmp_path / "src" / "mkobi" / "dashboard_packages" / "stub_pkg"
    first = {
        path.name: path.read_bytes()
        for path in sorted(default_root.iterdir(), key=lambda item: item.name)
    }
    assert set(first) == SCAFFOLD_FILE_SET
    output = capsys.readouterr().out
    assert "stub_pkg" in output
    for name in first:
        assert name in output
    assert not (
        REPOSITORY_ROOT / "src" / "mkobi" / "dashboard_packages" / "stub_pkg"
    ).exists()

    second_destination = tmp_path / "nested" / "other"
    assert main(["scaffold", "stub_pkg", "--destination", str(second_destination)]) == 0
    capsys.readouterr()
    second = {
        path.name: path.read_bytes()
        for path in sorted(second_destination.iterdir(), key=lambda item: item.name)
    }
    assert second == first

    manifest = json.loads(first["manifest.json"])
    assert manifest == {
        "append_policy": "date_only",
        "files": {
            "charts": "charts.json",
            "filters": "filters.json",
            "layout": "layout.json",
            "metrics": "metrics.json",
            "processing": "processing.json",
        },
        "key": "stub_pkg",
        "processor": "stub_pkg_v1",
        "processor_version": 2,
        "required_capabilities": ["measure_selection"],
        "schema_version": 1,
        "title": "Stub Pkg",
        "version": "1.0.0",
    }
    definition = _definition_from_payloads(first)
    assert definition.manifest.key == "stub_pkg"
    assert [chart.id for chart in definition.charts] == [
        "value-by-brand",
        "value-share",
    ]
    assert [control.id for control in definition.filters] == ["audience"]
    assert definition.metrics.default == "value"
    assert [measure.id for measure in definition.metrics.measures] == ["value"]
    assert first["sample.csv"].decode("utf-8").startswith("Date,Audience,Brand,Value\n")
    assert b"\r\n" not in first["sample.csv"]
    assert b"\r\n" not in first["preprocessing.py"]
    readme = first["README.md"].decode("utf-8")
    for required in (
        "APPEND",
        "TRUSTED_PACKAGES",
        "_PROCESSORS",
        "validate stub_pkg",
        "processors",
    ):
        assert required in readme
    preprocessing = first["preprocessing.py"].decode("utf-8")
    assert "prepare_declared_source" in preprocessing
    assert "def prepare_source(" in preprocessing
    assert "def prepare_source_v2(" in preprocessing


def test_scaffold_refuses_existing_destination_before_writing(tmp_path, capsys) -> None:
    destination = tmp_path / "existing"
    destination.mkdir()
    sentinel = destination / "keep.txt"
    sentinel.write_bytes(b"keep")
    assert main(["scaffold", "stub_pkg", "--destination", str(destination)]) == 1
    error = capsys.readouterr().err
    assert "Dashboard package scaffold failed" in error
    assert str(destination) in error
    assert sorted(path.name for path in destination.iterdir()) == ["keep.txt"]
    assert sentinel.read_bytes() == b"keep"

    file_target = tmp_path / "file-target"
    file_target.write_bytes(b"content")
    assert main(["scaffold", "stub_pkg", "--destination", str(file_target)]) == 1
    assert "Dashboard package scaffold failed" in capsys.readouterr().err
    assert file_target.read_bytes() == b"content"

    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["scaffold", "stub_pkg", "--destination", str(empty)]) == 1
    assert "Dashboard package scaffold failed" in capsys.readouterr().err
    assert list(empty.iterdir()) == []


@pytest.mark.parametrize(
    "key",
    [
        "",
        "../stub",
        "stub/child",
        "1stub",
        "Stub",
        "stub-pkg",
        "stub.pkg",
        "class",
        "theiss",
        "demo",
    ],
)
def test_scaffold_refuses_invalid_and_reserved_keys_without_writes(
    tmp_path, capsys, key
) -> None:
    destination = tmp_path / "never-created"
    assert main(["scaffold", key, "--destination", str(destination)]) == 1
    assert "Dashboard package scaffold failed" in capsys.readouterr().err
    assert not destination.exists()


def test_scaffold_output_is_admitted_by_shared_registry_and_prepares_sample(
    monkeypatch, tmp_path
) -> None:
    from mkobi.dashboard_packages import declarative, scaffold

    payloads = scaffold.build_scaffold_payloads("stub_pkg")
    assert set(payloads) == SCAFFOLD_FILE_SET
    definition = _definition_from_payloads(payloads)
    processing = PackageProcessingDefinition.model_validate_json(
        payloads["processing.json"]
    )
    assert processing == definition.processing

    def stub_processor(source: pl.LazyFrame) -> pl.LazyFrame:
        return declarative.prepare_declared_source(
            source, processing, blank_numeric_is_null=True
        )

    processors = dict(registry._PROCESSORS)
    processors[("stub_pkg_v1", PackageProcessorVersion.BLANK_NUMERIC_IS_NULL)] = (
        stub_processor
    )
    monkeypatch.setattr(registry, "_PROCESSORS", processors)
    monkeypatch.setattr(
        registry,
        "_PROCESSOR_KEYS",
        frozenset(key for key, _version in processors),
    )
    monkeypatch.setitem(
        registry.TRUSTED_PACKAGES,
        "stub_pkg",
        registry.TrustedPackageAnchor(
            key="stub_pkg",
            anchor="test.stub_pkg",
            processors=("stub_pkg_v1",),
        ),
    )
    _install_payloads(monkeypatch, payloads)

    release = registry.load_package_release("stub_pkg")
    assert release.key == "stub_pkg"
    assert release.definition.manifest.title == "Stub Pkg"
    assert release.processor_key == "stub_pkg_v1"
    assert release.processor_version == 2
    assert release.processor_semantics == PackageSemanticTag.BLANK_NUMERIC_IS_NULL
    assert release.preprocessor is stub_processor
    assert release.validation_hook_name is None
    assert len(release.digest) == 64
    assert set(release.digest) <= set("0123456789abcdef")
    assert registry.load_dashboard_package("stub_pkg") == release.definition

    sample = pl.read_csv(
        io.BytesIO(payloads["sample.csv"]), separator=",", has_header=True
    ).lazy()
    prepared = declarative.prepare_declared_source(
        sample, processing, blank_numeric_is_null=True
    ).collect()
    assert prepared.columns == ["date", "audience", "brand", "value"]
    assert prepared.schema["date"] == pl.Date
    assert prepared.schema["value"] == pl.Float64
    assert prepared.height == 4
    assert all(value is not None for value in prepared["value"].to_list())
    assert prepared["audience"].to_list() == ["Adults", "Adults", "Kids", "Kids"]


def test_generic_declaration_preparation_handles_parsers_blanks_and_missing_headers() -> (
    None
):
    from mkobi.dashboard_packages import declarative

    processing = PackageProcessingDefinition.model_validate_json(
        json.dumps(_demo_documents()["processing"])
    )
    frame = pl.DataFrame({
        "Date": ["2025-01-02"],
        "Brand": [" Alpha "],
        "Views": [" 12.5 "],
        "Ignored": ["discard"],
    }).lazy()
    prepared = declarative.prepare_declared_source(
        frame, processing, blank_numeric_is_null=True
    ).collect()
    assert prepared.columns == ["date", "brand", "views"]
    assert prepared["date"].to_list() == [date(2025, 1, 2)]
    assert prepared["brand"].to_list() == ["Alpha"]
    assert prepared["views"].to_list() == [12.5]

    blank = pl.DataFrame({
        "Date": ["2025-01-02"],
        "Brand": ["Alpha"],
        "Views": [""],
    }).lazy()
    with pytest.raises(ValueError, match="views"):
        declarative.prepare_declared_source(
            blank, processing, blank_numeric_is_null=False
        ).collect()
    observed = pl.DataFrame({
        "Date": ["2025-01-02", "2025-01-03"],
        "Brand": ["Alpha", "Beta"],
        "Views": ["0", ""],
    }).lazy()
    result = declarative.prepare_declared_source(
        observed, processing, blank_numeric_is_null=True
    ).collect()
    assert result["views"].to_list() == [0.0, None]

    malformed = pl.DataFrame({
        "Date": ["2025-01-02"],
        "Brand": ["Alpha"],
        "Views": ["1,5"],
    }).lazy()
    with pytest.raises(ValueError, match="decimal"):
        declarative.prepare_declared_source(
            malformed, processing, blank_numeric_is_null=True
        ).collect()
    missing = pl.DataFrame({
        "Date": ["2025-01-02"],
        "Views": ["1"],
    }).lazy()
    with pytest.raises(ValueError, match="Brand"):
        declarative.prepare_declared_source(
            missing, processing, blank_numeric_is_null=True
        )


def test_registered_demo_package_has_distinct_identity_contract_and_fixture() -> None:
    from mkobi.dashboard_packages import registry as package_registry
    from mkobi.dashboard_packages.demo import fixture, preprocessing

    anchor = package_registry.trusted_packages()["demo"]
    assert anchor.key == "demo"
    assert anchor.anchor == "mkobi.dashboard_packages.demo"
    assert anchor.processors == ("demo_v1",)
    assert anchor.validate is None
    assert anchor.environments == (
        EnvironmentEnum.DEVELOPMENT,
        EnvironmentEnum.TEST,
    )

    release = package_registry.load_package_release("demo")
    definition = release.definition
    assert release.key == "demo"
    assert definition.manifest.key == "demo"
    assert definition.manifest.title == "Demo"
    assert definition.manifest.version == "1.0.0"
    assert definition.manifest.processor == "demo_v1"
    assert definition.manifest.processor_version == 2
    assert definition.manifest.required_capabilities == ["measure_selection"]
    assert [
        (item.source, item.field, item.parser.value)
        for item in definition.processing.fields
    ] == [
        ("Date", "date", "date"),
        ("Audience", "audience", "text"),
        ("Brand", "brand", "text"),
        ("Views", "views", "decimal"),
        ("Reactions", "reactions", "decimal"),
    ]
    assert definition.processing.base_grain == ["date", "audience", "brand"]
    assert definition.processing.derived_fields == []
    assert definition.processing.eligibility_field is None
    assert definition.processing.eligibility_value is None
    assert definition.processing.channel_suffix is None
    assert definition.metrics.default == "views"
    assert [measure.id for measure in definition.metrics.measures] == [
        "views",
        "reactions",
    ]
    assert [measure.field for measure in definition.metrics.measures] == [
        "views",
        "reactions",
    ]
    assert definition.metrics.duration_families == []
    assert definition.metrics.duration_scale_seconds is None
    charts = {chart.id: chart for chart in definition.charts}
    assert set(charts) == {"views-by-brand", "views-share"}
    assert charts["views-by-brand"].kind == PackageChartKind.GROUPED_BAR
    assert charts["views-by-brand"].denominator == PackageDenominator.NONE
    assert charts["views-by-brand"].segment_labels.value == "absolute"
    assert charts["views-share"].kind == PackageChartKind.SHARE_BAR
    assert charts["views-share"].denominator == PackageDenominator.ELIGIBLE_YEAR
    assert charts["views-share"].segment_labels.value == "percent"
    for chart in definition.charts:
        assert chart.period == PackagePeriodPolicy.CALENDAR_YEAR
        assert chart.dimensions == ["date", "audience", "brand"]
        assert chart.measure_ids == ["views", "reactions"]
        assert chart.stored_graph is None
    assert [control.id for control in definition.filters] == ["audience"]
    assert definition.filters[0].field == "audience"
    assert definition.filters[0].required is True
    assert definition.layout.top_filter_ids == ["audience"]
    assert [section.id for section in definition.layout.sections] == ["main"]
    assert definition.layout.sections[0].chart_ids == [
        "views-by-brand",
        "views-share",
    ]

    serialized = json.dumps(definition.model_dump(mode="json"))
    for theiss_only in (
        "RtgPerSum",
        "StandRtgPerSum",
        "competitor",
        "duration_seconds",
        "entity_scope_v2",
        "theiss",
    ):
        assert theiss_only not in serialized

    assert release.processor_key == "demo_v1"
    assert release.processor_version == 2
    assert release.processor_semantics == PackageSemanticTag.BLANK_NUMERIC_IS_NULL
    assert release.preprocessor is preprocessing.prepare_source_v2
    assert release.preprocessor_name == (
        "mkobi.dashboard_packages.demo.preprocessing.prepare_source_v2"
    )
    assert release.validation_hook_name is None
    assert release.digest == package_registry.load_package_release("demo").digest
    assert len(release.digest) == 64
    assert set(release.digest) <= set("0123456789abcdef")
    assert package_registry.get_preprocessor("demo_v1") is preprocessing.prepare_source
    assert (
        package_registry.get_preprocessor("demo_v1", 2)
        is preprocessing.prepare_source_v2
    )
    assert (
        package_registry.processor_contract(
            "demo_v1", PackageProcessorVersion.BLANK_NUMERIC_REJECTED
        ).semantics
        == PackageSemanticTag.BLANK_NUMERIC_REJECTED
    )
    assert (
        package_registry.processor_contract(
            "demo_v1", PackageProcessorVersion.BLANK_NUMERIC_IS_NULL
        ).semantics
        == PackageSemanticTag.BLANK_NUMERIC_IS_NULL
    )

    assert fixture.DEMO_SEED == 20261218
    assert fixture.fixture_rows() == DEMO_EXPECTED_ROWS
    assert fixture.fixture_csv() == DEMO_EXPECTED_CSV
    source = pl.read_csv(
        io.BytesIO(fixture.fixture_csv()), separator=",", has_header=True
    ).lazy()
    prepared_v2 = preprocessing.prepare_source_v2(source).collect()
    assert prepared_v2.columns == [
        "date",
        "audience",
        "brand",
        "views",
        "reactions",
    ]
    assert prepared_v2.schema["date"] == pl.Date
    assert prepared_v2.schema["views"] == pl.Float64
    assert prepared_v2.schema["reactions"] == pl.Float64
    assert prepared_v2.height == 6
    assert prepared_v2["date"].to_list() == [
        date.fromisoformat(row["Date"]) for row in DEMO_EXPECTED_ROWS
    ]
    assert prepared_v2["audience"].to_list() == [
        row["Audience"] for row in DEMO_EXPECTED_ROWS
    ]
    assert prepared_v2["brand"].to_list() == [
        row["Brand"] for row in DEMO_EXPECTED_ROWS
    ]
    assert prepared_v2["views"].to_list() == [
        float(row["Views"]) for row in DEMO_EXPECTED_ROWS
    ]
    assert prepared_v2["reactions"].to_list() == [
        float(row["Reactions"]) for row in DEMO_EXPECTED_ROWS
    ]
    prepared_v1 = preprocessing.prepare_source(source).collect()
    assert prepared_v1.equals(prepared_v2)
    assert release.preprocessor(source).collect().equals(prepared_v2)


@pytest.mark.parametrize(
    "environment", [EnvironmentEnum.TEST, EnvironmentEnum.DEVELOPMENT]
)
def test_environment_scope_allows_demo_in_development_and_test(
    environment: EnvironmentEnum,
) -> None:
    assert registry.package_available("demo", environment) is True
    assert registry.package_available("theiss", environment) is True
    available = registry.packages_available(environment)
    assert list(available) == ["theiss", "demo"]
    assert (
        registry.ensure_package_available("demo", environment)
        == registry.trusted_packages()["demo"]
    )


@pytest.mark.parametrize(
    "environment", [EnvironmentEnum.PRODUCTION, EnvironmentEnum.STAGING]
)
def test_environment_scope_excludes_demo_outside_declared_tiers(
    environment: EnvironmentEnum,
) -> None:
    assert registry.package_available("demo", environment) is False
    assert registry.package_available("theiss", environment) is True
    assert list(registry.packages_available(environment)) == ["theiss"]
    with pytest.raises(ValueError, match="not available in the"):
        registry.ensure_package_available("demo", environment)
    # Registry admission remains environment-independent for validation/CI.
    assert registry.load_package_release("demo").key == "demo"


def test_environment_scope_unknown_keys_fail_closed() -> None:
    with pytest.raises(ValueError, match="Unknown dashboard package"):
        registry.package_available("../demo", EnvironmentEnum.TEST)
    with pytest.raises(ValueError, match="Unknown dashboard package"):
        registry.ensure_package_available("missing", EnvironmentEnum.TEST)


def test_catalog_environment_scope_filters_releases_and_separates_cache(
    monkeypatch,
) -> None:
    from mkobi.dashboard_packages import catalog
    from mkobi.models.dashboard_package_catalog import DashboardPackageCatalogQuery

    monkeypatch.setattr(catalog, "_CACHE", None)
    monkeypatch.setattr(catalog, "_CACHE_KEY", None)
    query = DashboardPackageCatalogQuery()
    test_page = catalog.search_packages(query, EnvironmentEnum.TEST)
    assert [item.key for item in test_page.items] == ["demo", "theiss"]
    assert test_page.total_count == 2
    production_page = catalog.search_packages(query, EnvironmentEnum.PRODUCTION)
    assert [item.key for item in production_page.items] == ["theiss"]
    assert production_page.total_count == 1
    staging_page = catalog.search_packages(query, EnvironmentEnum.STAGING)
    assert [item.key for item in staging_page.items] == ["theiss"]
    development_page = catalog.search_packages(query, EnvironmentEnum.DEVELOPMENT)
    assert [item.key for item in development_page.items] == ["demo", "theiss"]
    built_production = catalog.build_catalog(EnvironmentEnum.PRODUCTION)
    assert [item.key for item in built_production.page(query).items] == ["theiss"]
    built_test = catalog.build_catalog(EnvironmentEnum.TEST)
    assert [item.key for item in built_test.page(query).items] == [
        "demo",
        "theiss",
    ]


def test_catalog_cache_rebuilds_when_declared_environment_scope_changes(
    monkeypatch,
) -> None:
    from mkobi.dashboard_packages import catalog
    from mkobi.models.dashboard_package_catalog import DashboardPackageCatalogQuery

    monkeypatch.setattr(catalog, "_CACHE", None)
    monkeypatch.setattr(catalog, "_CACHE_KEY", None)
    query = DashboardPackageCatalogQuery()
    assert [
        item.key
        for item in catalog.search_packages(query, EnvironmentEnum.PRODUCTION).items
    ] == ["theiss"]
    anchor = registry.trusted_packages()["demo"]
    monkeypatch.setitem(
        registry.TRUSTED_PACKAGES, "demo", replace(anchor, environments=None)
    )
    assert [
        item.key
        for item in catalog.search_packages(query, EnvironmentEnum.PRODUCTION).items
    ] == ["demo", "theiss"]


def test_synthetic_wheel_member_layout_covers_every_registered_package(
    monkeypatch, tmp_path
) -> None:
    """Installed-artifact resource completeness for every registered release."""
    monkeypatch.chdir(tmp_path)
    assert {"theiss", "demo"} <= set(registry.trusted_packages())
    for key, anchor in registry.trusted_packages().items():
        manifest = registry.load_package_manifest(key)
        filenames = {
            anchor.manifest_file,
            *manifest.files.model_dump().values(),
        }
        assert (
            REPOSITORY_ROOT
            / "src"
            / "mkobi"
            / "dashboard_packages"
            / key
            / "__init__.py"
        ).is_file()
        root = registry.files(anchor.anchor)
        payloads = {
            name: root.joinpath(name).read_text(encoding="utf-8").encode("utf-8")
            for name in filenames
        }
        with monkeypatch.context() as patch:
            patch.setattr(
                registry,
                "files",
                lambda _package, payloads=payloads: _ResourceDirectory(payloads),
            )
            release = registry.load_package_release(key)
            assert release.definition.manifest.key == key
            assert len(release.digest) == 64
            for missing in sorted(filenames):
                patch.setattr(
                    registry,
                    "files",
                    lambda _package, payloads=payloads, missing=missing: (
                        _ResourceDirectory(payloads, absent=frozenset({missing}))
                    ),
                )
                with pytest.raises((OSError, ValueError), match=missing):
                    registry.load_package_release(key)
