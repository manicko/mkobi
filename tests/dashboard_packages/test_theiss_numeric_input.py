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
        "Competitor": " YES ",
        "researchDate": "2024-01-03",
        "targetAudience": "Adults",
        "articleLevel4Name_clean": "Clean category",
        "advertiserName_clean": "Clean advertiser",
        "brandName_clean": "Clean brand",
        "RtgPerSum": "100,5",
        "StandRtgPerSum": "50,25",
        "SalesRtgPerSum": "300,75",
        "StandSalesRtgPerSum": "125,125",
        "QuantitySum": "3,0",
        "adStandardDuration": "10,0",
        "adTypeName": "Spot",
        "adDistributionTypeName": "Network",
        "adPrimeTimeStatusName": "N/A",
        "adPositionTypeName": "First",
        "tvCompanyName": "Channel (Network)",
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


@pytest.mark.parametrize(
    "column", ["brandName_clean", "researchDate", "RtgPerSum", "Competitor"]
)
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
        field
        for field in document["processing"]["fields"]
        if field["field"] != "placements"
    ]
    without_placements = DashboardPackageDefinition.model_validate_json(
        json.dumps(document)
    )
    assert "placements" not in numeric_input.numeric_fields(
        without_placements.processing
    )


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
    assert (
        prepare([source_row(RtgPerSum="100,5")], version=1).collect()["RtgPerSum"][0]
        == 100.5
    )


def test_version_2_is_served_by_the_explicit_dispatch_and_refuses_unknown_versions() -> (
    None
):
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


# --- The predicate's real surface (task 123/125 reconciliation) ---------------


def test_predicate_and_parse_decimal_accept_exactly_the_fields_its_annotation_names() -> (
    None
):
    """The predicate is ``str | None``; anything else is refused, never half-handled.

    A widened ``float`` branch was unreachable and left ``parse_decimal`` raising
    ``AttributeError`` for a float, so the annotation and the accepted inputs must
    now agree. Both callers pass only ``str | None`` (the processor's tokens and
    the diagnostics' ``bool`` results of this same predicate).
    """
    separator = ","
    for value in (3.5, float("nan"), 0, b""):
        with pytest.raises(TypeError):
            numeric_input.is_blank_numeric(value, separator)  # type: ignore[arg-type]
        with pytest.raises(TypeError):
            numeric_input.parse_decimal(value, separator)  # type: ignore[arg-type]


def test_the_v2_processor_is_the_real_caller_of_the_predicate_contract() -> None:
    """Every token the processor hands the shared rule is ``str | None``."""
    separators = {load_dashboard_package("theiss").processing.decimal_separator}
    assert separators == {","}
    # A blank and a supplied value through the real processor: the same predicate
    # outcomes the diagnostics rely on, end to end.
    blank, zero = prepared([source_row(RtgPerSum=""), source_row(RtgPerSum="0")])[
        "RtgPerSum"
    ]
    assert blank is None
    assert zero == 0.0


# --- One source resolution for both consumers (task 123/125) ------------------


def _diagnostics_raw_columns(frame: pl.DataFrame) -> dict[str, str]:
    """The diagnostics' own resolution, read through its public entry point."""
    from mkobi.data.processing.package_batch import _source_columns

    processing = load_dashboard_package("theiss").processing
    return _source_columns(frame.lazy(), processing)


def _processor_verdict(frame: pl.DataFrame) -> tuple[str, object]:
    """``("accepted", canonical)`` or ``("refused", message)`` from the v2 processor."""
    try:
        result = get_preprocessor("theiss_v1", 2)(frame.lazy()).collect()
    except (ValueError, pl.exceptions.PolarsError) as exc:
        return "refused", str(exc)
    return "accepted", result


@pytest.mark.parametrize("header", ["rtgpersum", "Rtgpersum", "RtGPerSum"])
def test_the_processor_and_the_diagnostics_agree_on_every_header_case(
    header: str,
) -> None:
    """One resolution, one verdict -- the diagnostics never out-diagnose the processor.

    Whatever the case policy is, both consumers reach it through the same function,
    so a header the processor refuses must be unresolved in the diagnostics too, and
    a header the processor parses must resolve to exactly that raw column.
    """
    frame = pl.DataFrame([source_row()]).rename({"RtgPerSum": header})
    resolved = _diagnostics_raw_columns(frame)["RtgPerSum"]
    verdict, detail = _processor_verdict(frame)
    assert verdict == "refused"
    assert "RtgPerSum" in str(detail)
    # A required declaration keeps its declared name, so the diagnostics read the
    # absent column and fail exactly as the processor's header barrier does -- they
    # never fall back to the case-folded header the processor refused.
    assert resolved == "RtgPerSum"
    assert resolved not in frame.columns


def test_the_processor_and_the_diagnostics_agree_on_an_exact_header() -> None:
    """Exact-case agreement: the processor parses and diagnostics resolve the same name."""
    frame = pl.DataFrame([source_row()])
    assert _diagnostics_raw_columns(frame)["RtgPerSum"] == "RtgPerSum"
    verdict, detail = _processor_verdict(frame)
    assert verdict == "accepted"
    assert detail["RtgPerSum"].to_list() == [100.5]


def test_the_processor_and_the_diagnostics_agree_on_a_missing_required_header() -> None:
    """A missing declaration is refused by the processor and unresolved by diagnostics."""
    frame = pl.DataFrame([source_row()]).drop("RtgPerSum")
    resolved = _diagnostics_raw_columns(frame)["RtgPerSum"]
    verdict, detail = _processor_verdict(frame)
    assert verdict == "refused"
    assert "RtgPerSum" in str(detail)
    # Diagnostics keep the declared source name so the read fails, never a guess.
    assert resolved == "RtgPerSum"
    assert resolved not in frame.columns


def test_an_absent_optional_decimal_is_omitted_from_the_shared_resolution() -> None:
    """An optional declaration the reader lacks is never addressed by either consumer."""
    frame = pl.DataFrame([source_row()]).drop("QuantitySum")
    assert "placements" not in _diagnostics_raw_columns(frame)
    verdict, detail = _processor_verdict(frame)
    assert verdict == "accepted"
    assert "placements" not in detail.columns


# --- CRLF and LF members are the same data (task 123 regression) -------------


def _member(path, newline: str) -> None:
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator=newline)
    writer.writerow(source_row().keys())
    writer.writerow(source_row().values())
    path.write_bytes(buffer.getvalue().encode("utf-8"))


@pytest.mark.parametrize(
    "field_header", ["RtgPerSum", "adStandardDuration", "QuantitySum"]
)
def test_a_trailing_carriage_return_on_the_last_field_is_not_a_number(
    field_header: str, tmp_path
) -> None:
    """A ``\\r`` the reader left on a token is whitespace, exactly as v1 treats it."""
    carriage = pl.DataFrame([source_row(**{field_header: "7,5\r"})]).lazy()
    plain = pl.DataFrame([source_row(**{field_header: "7,5"})]).lazy()
    from_v2 = get_preprocessor("theiss_v1", 2)(carriage).collect()
    from_lf = get_preprocessor("theiss_v1", 2)(plain).collect()
    assert from_v2.equals(from_lf)
    from_v1 = get_preprocessor("theiss_v1", 1)(carriage).collect()
    assert from_v1.equals(get_preprocessor("theiss_v1", 1)(plain).collect())


def test_a_crlf_member_through_the_real_loader_equals_its_lf_twin(tmp_path) -> None:
    """The regression that must never come back: CRLF and LF are one data set."""
    from mkobi.data.loaders.loader import CSVLoader
    from mkobi.models.data import LoaderConfig

    loader = CSVLoader(LoaderConfig(max_file_size=10_000_000, required_columns=[]))
    outputs = {}
    for newline, name in (("\n", "lf.csv"), ("\r\n", "crlf.csv")):
        path = tmp_path / name
        _member(path, newline)
        source, _ = loader.checked_scan(path, separator=",")
        outputs[name] = get_preprocessor("theiss_v1", 2)(source).collect()
    assert outputs["crlf.csv"].equals(outputs["lf.csv"])
    assert outputs["crlf.csv"].height == 1
    assert outputs["crlf.csv"]["RtgPerSum"].to_list() == [100.5]
