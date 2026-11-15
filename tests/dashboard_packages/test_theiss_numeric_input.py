"""Declared numeric cells: blank becomes null, a supplied zero stays an observation.

The packaged processor is a versioned contract. Version 1 refuses blank numeric
cells, version 2 records them as null while leaving text, date, eligibility,
required-header validation and the declared decimal separator untouched.
"""

import json

import polars as pl
import pytest

from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.dashboard_packages.theiss import numeric_input
from mkobi.models.dashboard_package import definition_fingerprints

DECLARED_DECIMALS = (
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
    "placements",
    "duration_seconds",
)
# Canonical decimal fields in the shipped processing.json declaration order.
DECLARATION_ORDER = (
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
    "duration_seconds",
    "placements",
)
# Canonical decimal field -> its shipped source header.
SOURCE_HEADERS = {"placements": "QuantitySum", "duration_seconds": "adStandardDuration"}


def source_row(**changes: str | None) -> dict[str, str | None]:
    """The observed Theiss source row, independent of production field mappings."""
    row = {
        "Competitor": " YES ", "researchDate": "2024-01-03",
        "targetAudience": "Adults", "articleLevel4Name_clean": "Clean category",
        "advertiserName_clean": "Clean advertiser", "brandName_clean": "Clean brand",
        "RtgPerSum": "100,5", "StandRtgPerSum": "50,25",
        "SalesRtgPerSum": "300,75", "StandSalesRtgPerSum": "125,125",
        "QuantitySum": "3,0", "adStandardDuration": "10,0", "adTypeName": "Spot",
        "adDistributionTypeName": "Network", "adPrimeTimeStatusName": "N/A",
        "adPositionTypeName": "First", "tvCompanyName": "Channel (Network)",
    }
    return row | changes


def numeric_row(field: str, value: str | None) -> dict[str, str | None]:
    """A source row with one declared decimal cell supplied verbatim."""
    return source_row(**{SOURCE_HEADERS.get(field, field): value})


def prepare(rows: list[dict[str, str | None]], version: int = 2) -> pl.LazyFrame:
    """Run the registered processor for a package version without collecting."""
    return get_preprocessor("theiss_v1", version)(pl.DataFrame(rows).lazy())


def prepared(rows: list[dict[str, str | None]], version: int = 2) -> pl.DataFrame:
    """Run the registered processor for a package version and materialize it."""
    return prepare(rows, version).collect()


def package_document() -> dict:
    """The shipped package as an editable JSON document."""
    return load_dashboard_package("theiss").model_dump(mode="json")


def run_with_processing(
    definition: DashboardPackageDefinition, rows: list[dict[str, str | None]]
) -> pl.DataFrame:
    """Prepare rows with an explicitly supplied validated processing contract."""
    from mkobi.dashboard_packages.theiss.preprocessing import prepare_source_v2

    return prepare_source_v2(pl.DataFrame(rows).lazy(), definition.processing).collect()


@pytest.mark.parametrize("field", DECLARED_DECIMALS)
@pytest.mark.parametrize("blank", ["", "   ", "\t"])
def test_blank_numeric_cells_become_null_for_every_declared_decimal_field(
    field: str, blank: str
) -> None:
    """Members 8-13 carry blank numeric cells; version 2 records them as missing."""
    result = prepared([numeric_row(field, blank)])
    assert result.height == 1
    assert result[field].to_list() == [None]
    assert result[field].is_null().all()


@pytest.mark.parametrize("field", DECLARED_DECIMALS)
def test_supplied_zero_stays_an_observation_and_blank_is_missing(field: str) -> None:
    """Zero and null must not collapse into one representation."""
    result = prepared([
        numeric_row(field, "0"),
        numeric_row(field, "0,0"),
        numeric_row(field, ""),
    ])
    assert result[field].to_list() == [0.0, 0.0, None]
    assert result[field].sum() == 0.0


@pytest.mark.parametrize("field", DECLARED_DECIMALS)
def test_invalid_nonblank_numeric_cells_are_still_refused(field: str) -> None:
    """Only blanks are tolerated; a malformed supplied token keeps failing."""
    with pytest.raises((ValueError, pl.exceptions.PolarsError)):
        prepare([numeric_row(field, "abc")]).collect()


@pytest.mark.parametrize(
    "changes",
    [
        {"articleLevel4Name_clean": " "},
        {"advertiserName_clean": ""},
        {"targetAudience": None},
        {"brandName_clean": None},
        {"tvCompanyName": ""},
    ],
)
def test_text_rules_are_unchanged(changes) -> None:
    """Version 2 tolerates blanks in declared numeric fields only."""
    with pytest.raises(ValueError, match="Invalid retained source rows"):
        prepare([source_row(**changes)]).collect()


@pytest.mark.parametrize("date", ["2024-02-31", "", None])
def test_date_rules_are_unchanged(date) -> None:
    """An impossible or blank date is still refused."""
    with pytest.raises((ValueError, pl.exceptions.PolarsError)):
        prepare([source_row(researchDate=date)]).collect()


@pytest.mark.parametrize("eligibility", [None, "", "maybe", "true"])
def test_eligibility_rules_are_unchanged(eligibility) -> None:
    """Unrecognized eligibility is still refused before any row is kept."""
    with pytest.raises(ValueError, match="Competitor"):
        prepare([source_row(Competitor=eligibility)]).collect()


@pytest.mark.parametrize("column", ["brandName_clean", "researchDate", "RtgPerSum", "Competitor"])
def test_missing_required_headers_are_still_refused_immediately(column: str) -> None:
    """The required-header barrier is shared by both versions."""
    frame = pl.DataFrame([source_row()]).drop(column).lazy()
    with pytest.raises(ValueError, match=column):
        get_preprocessor("theiss_v1", 2)(frame)


def test_eligibility_rejection_and_arbitrary_ad_types_keep_existing_rules() -> None:
    """Excluded rows keep their existing treatment, including blank numerics."""
    result = prepared([
        source_row(adTypeName="Sponsorship", RtgPerSum=""),
        source_row(Competitor="no", RtgPerSum=""),
        source_row(adTypeName="Product placement", RtgPerSum="7,5"),
    ])
    assert result.height == 2
    assert result["ad_type"].to_list() == ["Sponsorship", "Product placement"]
    assert result["RtgPerSum"].to_list() == [None, 7.5]


def test_optional_quantity_absent_and_unrelated_columns_are_dropped() -> None:
    """Undeclared columns keep their existing treatment."""
    source = pl.DataFrame([source_row(irrelevantCreativeText="x")]).drop("QuantitySum")
    result = get_preprocessor("theiss_v1", 2)(source.lazy()).collect()
    assert "placements" not in result.columns
    assert "irrelevantCreativeText" not in result.columns


def test_renaming_a_numeric_source_header_changes_only_the_mapping() -> None:
    """A source header rename must not move the canonical output."""
    renamed = source_row()
    renamed["Rtg_Total_renamed"] = renamed.pop("RtgPerSum")
    document = package_document()
    for field in document["processing"]["fields"]:
        if field["source"] == "RtgPerSum":
            field["source"] = "Rtg_Total_renamed"
    document["manifest"]["processor_version"] = 2
    definition = DashboardPackageDefinition.model_validate_json(json.dumps(document))
    assert "RtgPerSum" in numeric_input.numeric_fields(definition.processing)
    result = run_with_processing(definition, [renamed])
    assert result["RtgPerSum"].to_list() == [100.5]
    assert "Rtg_Total_renamed" not in result.columns


def test_declared_decimal_separator_drives_the_parse() -> None:
    """A token that does not use the declared separator is refused, not reinterpreted."""
    separator = load_dashboard_package("theiss").processing.decimal_separator
    assert separator == ","
    assert numeric_input.parse_decimal(" 12,75 ", separator) == 12.75
    assert numeric_input.parse_decimal("0", separator) == 0.0
    assert numeric_input.parse_decimal("   ", separator) is None
    with pytest.raises(ValueError):
        numeric_input.parse_decimal("12.75", separator)
    with pytest.raises(ValueError, match="invalid values"):
        prepared([source_row(RtgPerSum="10.5")])
    assert prepared([source_row(RtgPerSum="10,5")])["RtgPerSum"].to_list() == [10.5]


def test_registered_numeric_fields_follow_the_package_declaration() -> None:
    """Field resolution is schema-driven, never a hard-coded list."""
    definition = load_dashboard_package("theiss")
    assert numeric_input.numeric_fields(definition.processing) == DECLARATION_ORDER
    document = package_document()
    document["processing"]["fields"] = [
        field for field in document["processing"]["fields"]
        if field["field"] != "placements"
    ]
    without_placements = DashboardPackageDefinition.model_validate_json(json.dumps(document))
    assert "placements" not in numeric_input.numeric_fields(without_placements.processing)


def test_blank_predicate_is_the_single_shared_rule() -> None:
    """Diagnostics (task 125) reuse exactly this predicate."""
    separator = ","
    assert numeric_input.is_blank_numeric(None, separator)
    assert numeric_input.is_blank_numeric("", separator)
    assert numeric_input.is_blank_numeric("  \t ", separator)
    assert not numeric_input.is_blank_numeric("0", separator)
    assert not numeric_input.is_blank_numeric(" 0,0 ", separator)


def test_version_1_still_refuses_blank_numeric_cells() -> None:
    """Frozen v1 bindings keep their contract."""
    with pytest.raises((ValueError, pl.exceptions.PolarsError)):
        prepare([source_row(RtgPerSum="")], version=1).collect()
    assert prepare([source_row(RtgPerSum="100,5")], version=1).collect()["RtgPerSum"][0] == 100.5


def test_version_2_is_served_by_the_explicit_dispatch_and_refuses_unknown_versions() -> None:
    """The packaged manifest selects the new contract; an unknown version is refused."""
    assert get_preprocessor("theiss_v1", 2).__name__ == "prepare_source_v2"
    assert get_preprocessor("theiss_v1", 1).__name__ == "prepare_source"
    with pytest.raises(ValueError, match="version"):
        get_preprocessor("theiss_v1", 3)
    assert load_dashboard_package("theiss").manifest.processor_version == 2


def test_data_contract_change_prevents_mixing_representations() -> None:
    """A v1 binding and the v2 definition produce different retained fingerprints."""
    shipped = load_dashboard_package("theiss")
    document = shipped.model_dump(mode="json")
    document["manifest"]["processor_version"] = 1
    legacy = DashboardPackageDefinition.model_validate_json(json.dumps(document))
    _, legacy_data = definition_fingerprints(legacy)
    _, new_data = definition_fingerprints(shipped)
    assert legacy_data != new_data
    assert shipped.model_dump(mode="json") != legacy.model_dump(mode="json")

