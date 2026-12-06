"""Independent synthetic source fixtures for source eligibility and preservation."""

from datetime import date

import polars as pl
import pytest

from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.dashboard_packages.theiss.preprocessing import prepare_source


def source_row(**changes: str | None) -> dict[str, str | None]:
    """Construct source data independently of production field mappings."""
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
        "brandName": "Wrong raw brand",
        "BrandReport": "Wrong report brand",
        "articleLevel4Name": "Wrong raw category",
        "advertiserName": "Wrong raw advertiser",
        "irrelevantCreativeText": "Discard this text",
    }
    return row | changes


def test_eligibility_clean_projection_independent_ratings_and_quantity() -> None:
    source = pl.DataFrame([
        source_row(),
        source_row(Competitor="no", researchDate="broken", RtgPerSum="broken"),
        source_row(Competitor="yes", targetAudience="Other audience", RtgPerSum="1,25"),
    ]).lazy()
    prepared = prepare_source(source)
    assert isinstance(prepared, pl.LazyFrame)
    result = prepared.collect()
    assert result.height == 2
    assert result["brand"].to_list() == ["Clean brand", "Clean brand"]
    assert result["category"].to_list() == ["Clean category", "Clean category"]
    assert result["advertiser"].to_list() == ["Clean advertiser", "Clean advertiser"]
    assert result["audience"].to_list() == ["Adults", "Other audience"]
    assert result["RtgPerSum"].to_list() == [100.5, 1.25]
    assert result["StandRtgPerSum"].to_list() == [50.25, 50.25]
    assert result["SalesRtgPerSum"].to_list() == [300.75, 300.75]
    assert result["StandSalesRtgPerSum"].to_list() == [125.125, 125.125]
    assert result["placements"].to_list() == [3.0, 3.0]
    assert result["prime_status"].to_list() == ["Unknown", "Unknown"]
    assert result["date"].to_list() == [date(2024, 1, 3)] * 2
    assert "brandName" not in result.columns
    assert "irrelevantCreativeText" not in result.columns
    assert "competitor" not in result.columns
    assert prepared.select(pl.col("RtgPerSum").sum()).collect().item() == 101.75


def test_zero_duration_zero_standard_and_exact_channel_variants_are_preserved() -> None:
    result = prepare_source(
        pl.DataFrame([
            source_row(
                adStandardDuration="0", StandRtgPerSum="0", StandSalesRtgPerSum="0"
            ),
            source_row(
                tvCompanyName="Channel (Internet) (Extra)", researchDate="2021-01-01"
            ),
            source_row(tvCompanyName="Literal(Channel)", researchDate="2021-01-04"),
        ]).lazy()
    ).collect()
    assert result["duration_seconds"][0] == 0
    assert result["RtgPerSum"][0] == 100.5
    assert result["StandRtgPerSum"][0] == 0
    assert result["StandSalesRtgPerSum"][0] == 0
    assert result["source_channel"].to_list() == [
        "Channel (Network)",
        "Channel (Internet) (Extra)",
        "Literal(Channel)",
    ]
    assert result["channel"].to_list() == ["Channel", "Channel", "Literal(Channel)"]
    assert result["iso_year"].to_list() == [2024, 2020, 2021]
    assert result["iso_week"].to_list() == [1, 53, 1]
    assert result["week_start"].to_list() == [
        date(2024, 1, 1),
        date(2020, 12, 28),
        date(2021, 1, 4),
    ]


def test_optional_quantity_absent_and_empty_eligible_input() -> None:
    source = pl.DataFrame([source_row()]).drop("QuantitySum")
    assert "placements" not in prepare_source(source.lazy()).collect().columns
    empty = pl.DataFrame([
        source_row(Competitor=" no ", researchDate="bad", RtgPerSum="bad")
    ])
    assert prepare_source(empty.lazy()).collect().is_empty()
    assert prepare_source(source.head(0).lazy()).collect().is_empty()


@pytest.mark.parametrize(
    "column", ["brandName_clean", "researchDate", "RtgPerSum", "Competitor"]
)
def test_missing_required_columns_fail_immediately(column) -> None:
    with pytest.raises(ValueError, match=column):
        prepare_source(pl.DataFrame([source_row()]).drop(column).lazy())


@pytest.mark.parametrize(
    "changes",
    [
        {"researchDate": "2024-02-31"},
        {"researchDate": None},
        {"RtgPerSum": "invalid"},
        {"RtgPerSum": None},
        {"StandRtgPerSum": "NaN"},
        {"SalesRtgPerSum": "inf"},
        {"StandSalesRtgPerSum": ""},
        {"adStandardDuration": None},
        {"brandName_clean": None},
        {"articleLevel4Name_clean": " "},
        {"advertiserName_clean": ""},
        {"targetAudience": None},
        {"tvCompanyName": ""},
        {"QuantitySum": "invalid"},
    ],
)
def test_malformed_retained_values_cannot_be_hidden_by_downstream_reduction(
    changes,
) -> None:
    prepared = prepare_source(pl.DataFrame([source_row(**changes)]).lazy())
    with pytest.raises((ValueError, pl.exceptions.PolarsError)):
        prepared.select(pl.col("RtgPerSum").sum()).collect()


@pytest.mark.parametrize("value", [None, "", "maybe", "true"])
def test_invalid_eligibility_is_not_silently_accepted_or_discarded(value) -> None:
    prepared = prepare_source(pl.DataFrame([source_row(Competitor=value)]).lazy())
    with pytest.raises(ValueError, match="Competitor"):
        prepared.collect()


def test_resource_projection_and_preprocessor_canonical_contract_agree() -> None:
    definition = load_dashboard_package("theiss")
    assert len(definition.processing.fields) == 17
    assert sum(field.required for field in definition.processing.fields) == 16
    expected = {field.field for field in definition.processing.fields} - {"competitor"}
    expected.update(definition.processing.derived_fields)
    result = prepare_source(pl.DataFrame([source_row()]).lazy()).collect()
    assert set(result.columns) == expected
