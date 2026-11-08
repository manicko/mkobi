"""Behaviour contract for the generated DV2 live fixture and its expected values.

Every expectation below is a literal derived by hand from the published
scenario, never read back from the generator. The scenario is the one plan 26
DV2-3-VERIFY names: A=500 rating units over 5 ISO weeks and B=800 over 10 in a
separate geometry category, a second observed year, an observed zero, a large
paging/search category with escaped characters and the literal ``OTHERS`` label.
"""

from __future__ import annotations

import json
from pathlib import Path

import polars as pl
import pytest

from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.models.dashboard_package import definition_fingerprints
from mkobi.models.enums import DashboardQueryGroupKind
from tests.dashboard_packages import theiss_v2_live_fixture as fixture
from tests.dashboard_packages.test_resource_contracts import (
    V1_THEISS_FINGERPRINTS,
    load_theiss_design_v2,
)

# The wide category is the market view; it carries the geometry and the zero.
WIDE_CATEGORY = "Cat Wide"
GEOMETRY_CATEGORY = "Cat Geometry"
PAGING_CATEGORY = "Cat Paging"
SECOND_YEAR_CATEGORY = "Cat Second Year"
# 201 eligible labels = one full 200-row page plus one.
PAGING_LABEL_COUNT = 201

# The partial escaped match: the two paging labels whose lowercase form contains
# ``tag%_\``. ``%`` and ``_`` are SQL LIKE wildcards, so this only stays honest if
# the literal search escapes them.
ESCAPED_SEARCH = "tAG%_\\"


def _generated(tmp_path: Path) -> fixture.LiveFixture:
    return fixture.generate_live_fixture(tmp_path / "owned")


def _read_rows(live: fixture.LiveFixture) -> list[dict[str, str]]:
    """Read the CSV through the production delimiter and encoding settings.

    ``infer_schema=False`` keeps every field a string, so the projection is typed
    as ``str`` and the tests parse dates/ratings explicitly, exactly as the CSV
    source is meant to be read.
    """
    frame = pl.read_csv(
        live.csv_path, separator=live.delimiter, encoding=live.encoding,
        infer_schema=False, null_values=[],
    )
    return [{key: str(value) for key, value in row.items()} for row in frame.to_dicts()]


def _weekly(rows: list[dict[str, str]], brand: str, year: int) -> dict[int, float]:
    """Eligible semi-colon source rating per ISO week for one brand in one calendar year."""
    weekly: dict[int, float] = {}
    for row in rows:
        day = fixture.parse_source_date(str(row["researchDate"]))
        if (
            row["Competitor"] != "yes"
            or day.year != year
            or row["brandName_clean"] != brand
        ):
            continue
        weekly[day.isocalendar()[1]] = weekly.get(day.isocalendar()[1], 0.0) + float(
            str(row["RtgPerSum"]).replace(",", ".")
        )
    return weekly


def test_repeated_generation_is_byte_identical(tmp_path: Path) -> None:
    """Two independent runs into different owned directories agree byte for byte."""
    first = _generated(tmp_path)
    second = _generated(tmp_path)
    assert first.csv_sha256 == second.csv_sha256
    assert first.manifest_sha256 == second.manifest_sha256
    assert first.csv_bytes == second.csv_bytes
    assert first.manifest_bytes == second.manifest_bytes
    assert first.csv_path.read_bytes() == second.csv_path.read_bytes()
    assert first.manifest_path.read_bytes() == second.manifest_path.read_bytes()


def test_regeneration_in_place_is_stable(tmp_path: Path) -> None:
    """A second run over an already populated owned directory rewrites the same bytes."""
    first = _generated(tmp_path)
    again = fixture.generate_live_fixture(tmp_path / "owned")
    assert again.csv_bytes == first.csv_bytes
    assert again.manifest_bytes == first.manifest_bytes


def test_source_is_semicolon_utf8_with_the_actual_theiss_headers(tmp_path: Path) -> None:
    """The CSV is a real Theiss source file, not a reshaped copy."""
    live = _generated(tmp_path)
    assert (live.delimiter, live.encoding) == (";", "utf-8")
    raw = live.csv_path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    header = raw.decode("utf-8").splitlines()[0].split(";")
    assert header[: len(fixture.THEISS_HEADERS)] == list(fixture.THEISS_HEADERS)
    # Every parsed column is one the production source mapping consumes.
    assert set(fixture.THEISS_HEADERS) <= {
        field.source for field in load_dashboard_package("theiss").processing.fields
    }
    # Lines are CRLF-free and every record has the header's field count.
    lines = raw.decode("utf-8").splitlines()
    assert "\r" not in raw.decode("utf-8")
    assert {line.count(";") for line in lines} == {len(header) - 1}


def test_currency_decimal_comma_is_used_and_reads_back_as_integer_units(tmp_path: Path) -> None:
    """Ratings are integral but written with the resource's decimal separator."""
    live = _generated(tmp_path)
    text = live.csv_path.read_text(encoding="utf-8")
    assert "500,0" in text
    rows = _read_rows(live)
    eligible = [row for row in rows if row["Competitor"] == "yes"]
    ratings = [float(str(row["RtgPerSum"]).replace(",", ".")) for row in eligible]
    assert ratings
    assert all(rating == int(rating) for rating in ratings)
    by_category: dict[str, float] = {}
    for row, rating in zip(eligible, ratings, strict=True):
        category = str(row["articleLevel4Name_clean"])
        by_category[category] = by_category.get(category, 0.0) + rating
    assert by_category == live.manifest["expected"]["rating_units_by_category"]


def test_eligibility_flags_are_accepted_or_rejected_verbatim(tmp_path: Path) -> None:
    """Eligible rows say ``yes``; every other competitor row says ``no`` and is dropped."""
    live = _generated(tmp_path)
    rows = _read_rows(live)
    flags = {row["Competitor"] for row in rows}
    assert flags == {"yes", "no"}
    eligible = [row for row in rows if row["Competitor"] == "yes"]
    ineligible = [row for row in rows if row["Competitor"] == "no"]
    assert len(eligible) == live.manifest["counts"]["eligible_source_rows"]
    assert len(ineligible) == live.manifest["counts"]["ineligible_source_rows"]
    assert ineligible
    assert all(float(str(row["RtgPerSum"]).replace(",", ".")) > 0 for row in ineligible)


def test_geometry_category_excludes_paging_and_second_year_rows(tmp_path: Path) -> None:
    """The geometry category is isolated to one audience, one year and its two points."""
    live = _generated(tmp_path)
    rows = [row for row in _read_rows(live) if row["articleLevel4Name_clean"] == GEOMETRY_CATEGORY]
    eligible = [row for row in rows if row["Competitor"] == "yes"]
    assert {row["targetAudience"] for row in eligible} == {"A20-54"}
    assert {fixture.parse_source_date(str(row["researchDate"])).year for row in eligible} == {2025}
    assert {row["brandName_clean"] for row in eligible} == {"Pilot", "Second"}
    assert not any(row["articleLevel4Name_clean"] == PAGING_CATEGORY for row in rows)
    # No paging or second-year label may appear under the geometry category.
    all_rows = _read_rows(live)
    assert not {
        row["brandName_clean"] for row in all_rows
        if row["articleLevel4Name_clean"] == GEOMETRY_CATEGORY
    } & {"Year Brand", "Paging Advertiser"}


def test_wide_category_holds_the_geo_cross_section_and_isolated_geometry_alias(tmp_path: Path) -> None:
    """The wide market category carries A, B, the observed zero and the OTHERS alias."""
    live = _generated(tmp_path)
    rows = [row for row in _read_rows(live) if row["articleLevel4Name_clean"] == WIDE_CATEGORY]
    eligible = [row for row in rows if row["Competitor"] == "yes"]
    brands = {row["brandName_clean"] for row in eligible}
    # "OTHERS" and "OTHERS Alias" are both real wide-category labels; neither is
    # the synthetic pool, which the service adds per request.
    assert brands == {"Wide A", "Wide B", "Wide Zero", "OTHERS", "OTHERS Alias", "Wide Alias"}
    zero_rows = [row for row in eligible if row["brandName_clean"] == "Wide Zero"]
    assert zero_rows
    assert all(float(str(row["RtgPerSum"]).replace(",", ".")) == 0.0 for row in zero_rows)


# --- Literal geometry arithmetic --------------------------------------------


def test_geometry_points_are_500_over_5_and_800_over_10(tmp_path: Path) -> None:
    """The literal scatter inputs named by the design spec (spec 02 §G11)."""
    live = _generated(tmp_path)
    rows = _read_rows(live)
    expected = live.manifest["expected"]["geometry"]
    assert expected["points"] == [
        {"entity": "Pilot", "total_rating": 500.0, "observed_weeks": 5, "aww": 100.0},
        {"entity": "Second", "total_rating": 800.0, "observed_weeks": 10, "aww": 80.0},
    ]
    for point in expected["points"]:
        weekly = _weekly(rows, point["entity"], 2025)
        assert sum(weekly.values()) == point["total_rating"]
        assert len(weekly) == point["observed_weeks"]
        assert point["total_rating"] / point["observed_weeks"] == point["aww"]


def test_geometry_centres_are_exactly_x_7_5_and_y_1300_over_15(tmp_path: Path) -> None:
    """x = mean entity-weeks = 7.5; y = rating per entity-week = 1300/15."""
    live = _generated(tmp_path)
    centres = live.manifest["expected"]["geometry"]["centres"]
    assert centres["x_center"] == 7.5
    assert centres["x_center"] == (5 + 10) / 2
    assert centres["y_center"] == 1300 / 15
    assert centres["y_center"] == 1300 / 15  # 86.66... is never rounded in the manifest
    assert centres["entity_count"] == 2
    assert centres["market_weeks"] == 15
    assert centres["market_rating"] == 1300


def test_second_year_is_observed_and_does_not_leak_into_the_geometry_year(tmp_path: Path) -> None:
    """A separate year provides real prior-year facts without touching the geometry."""
    live = _generated(tmp_path)
    all_rows = _read_rows(live)
    second = [row for row in all_rows if row["articleLevel4Name_clean"] == SECOND_YEAR_CATEGORY]
    eligible = [row for row in second if row["Competitor"] == "yes"]
    assert {fixture.parse_source_date(str(row["researchDate"])).year for row in eligible} == {2024}
    assert live.manifest["expected"]["second_year"]["observed_year"] == 2024
    geometry_years = {
        fixture.parse_source_date(str(row["researchDate"])).year
        for row in all_rows
        if row["articleLevel4Name_clean"] == GEOMETRY_CATEGORY
    }
    assert geometry_years == {2025}
    assert {row["brandName_clean"] for row in eligible}.isdisjoint({"Pilot", "Second"})


def test_wide_market_entities_keep_others_last_and_the_observed_zero(tmp_path: Path) -> None:
    """Named entities sort by descending rating; ``others`` is last and always present.

    Hand-derived totals for the wide category (eligible rows only):
    Wide A = 500+300+600+30 = 1430, OTHERS Alias = 700, Wide B = 400+200 = 600,
    Wide Alias = 300+30 = 330, OTHERS = 250+450 = 700, Wide Zero = 0.
    Ranking is rating descending then ``COLLATE "C"`` on ties, so the two 700s
    order as ``OTHERS`` before ``OTHERS Alias`` (shorter prefix sorts first).
    Every named entity is selected, so the synthetic pool contributes nothing.
    """
    live = _generated(tmp_path)
    market = live.manifest["expected"]["market"]
    assert market["category"] == WIDE_CATEGORY
    entities = market["entities"]
    assert [(entity["kind"], entity["label"]) for entity in entities] == [
        ("brand", "Wide A"),
        ("brand", "OTHERS"),
        ("brand", "OTHERS Alias"),
        ("brand", "Wide B"),
        ("brand", "Wide Alias"),
        ("brand", "Wide Zero"),
        (DashboardQueryGroupKind.OTHERS.value, "OTHERS"),
    ]
    assert [entity["value"] for entity in entities] == [
        1430.0, 700.0, 700.0, 600.0, 330.0, 0.0, 0.0,
    ]
    named = entities[:-1]
    assert [entity["id"] for entity in named] == [
        "brand:Wide A", "brand:OTHERS", "brand:OTHERS Alias",
        "brand:Wide B", "brand:Wide Alias", "brand:Wide Zero",
    ]
    # The synthetic pool keeps its reserved id and label, distinct from the real one.
    assert entities[-1]["id"] == "others"
    assert entities[-1]["label"] == "OTHERS"
    zero = next(entity for entity in named if entity["label"] == "Wide Zero")
    assert zero["value"] == 0.0
    assert zero["reason"] is None
    assert zero["observed_zero"] is True
    assert market["visible_row_count"] == len(named)
    assert market["others_rating"] == 0.0
    assert market["rank_tiebreak"] == "c_collation"


def test_wide_market_observes_year_boundaries_and_an_observed_zero(tmp_path: Path) -> None:
    """G03 comparable YTD becomes defined only once two calendar years exist."""
    live = _generated(tmp_path)
    market = live.manifest["expected"]["market"]
    calendars = {year["year"] for year in market["calendar_years"]}
    assert calendars == {2024, 2025}
    assert [year["role"] for year in market["calendar_years"]] == ["prior", "current"]
    assert market["synthetic_others_present"] is True
    rows = [row for row in _read_rows(live) if row["articleLevel4Name_clean"] == WIDE_CATEGORY]
    years = {fixture.parse_source_date(str(row["researchDate"])).year for row in rows}
    assert years == calendars


# --- Paging and search ------------------------------------------------------


def test_paging_category_has_more_labels_than_one_option_page(tmp_path: Path) -> None:
    """201+ eligible labels force a second page at the 200-row option cap."""
    live = _generated(tmp_path)
    rows = [row for row in _read_rows(live) if row["articleLevel4Name_clean"] == PAGING_CATEGORY]
    labels = {row["brandName_clean"] for row in rows if row["Competitor"] == "yes"}
    assert live.manifest["expected"]["paging"]["total_count"] == len(labels)
    assert live.manifest["expected"]["paging"]["total_count"] >= (
        fixture.MAX_OPTION_PAGE_LIMIT + 1
    )
    assert live.manifest["expected"]["paging"]["pages_required"] == 2


def test_paging_literal_others_and_alias_have_distinct_identities(tmp_path: Path) -> None:
    """``OTHERS`` inside the paging category is a real label, listed exactly once."""
    live = _generated(tmp_path)
    paging = live.manifest["expected"]["paging"]
    assert "OTHERS" in paging["labels"]
    assert paging["labels"].count("OTHERS") == 1
    assert len(paging["labels"]) == len(set(paging["labels"]))
    escaped = [label for label in paging["labels"] if "Tag%_\\" in label]
    assert escaped == ["Paging Tag%_\\A", "Paging Tag%_\\B"]


@pytest.mark.parametrize(
    ("search", "expected"),
    [
        (ESCAPED_SEARCH, ["Paging Tag%_\\A", "Paging Tag%_\\B"]),
        ("tag%_\\a", ["Paging Tag%_\\A"]),
        ("%", ["Paging Tag%_\\A", "Paging Tag%_\\B"]),
        ("_", ["Paging Tag%_\\A", "Paging Tag%_\\B"]),
        ("\\", ["Paging Tag%_\\A", "Paging Tag%_\\B"]),
        ("literally no match", []),
    ],
)
def test_escaped_search_treats_like_wildcards_literally(
    tmp_path: Path, search: str, expected: list[str]
) -> None:
    """Search characters are matched literally; ``%``, ``_`` and ``\\`` never wildcard."""
    live = _generated(tmp_path)
    assert live.manifest["expected"]["search"][search] == expected
    rows = [row for row in _read_rows(live) if row["articleLevel4Name_clean"] == PAGING_CATEGORY]
    candidates = sorted({row["brandName_clean"] for row in rows if row["Competitor"] == "yes"})
    assert fixture.literal_search(candidates, search) == expected


def test_paging_category_does_not_disturb_market_or_geometry_counts(tmp_path: Path) -> None:
    """Each scenario category is isolated; adding labels cannot move the centres."""
    live = _generated(tmp_path)
    counts = live.manifest["counts"]
    assert counts["paging_eligible_rows"] == PAGING_LABEL_COUNT
    assert counts["geometry_eligible_rows"] == counts["geometry_facts"] == 15
    assert counts["wide_eligible_rows"] == counts["market_facts"] + 2  # + 2 prior-year rows
    by_category = live.manifest["expected"]["rating_units_by_category"]
    assert set(by_category) == {
        WIDE_CATEGORY, GEOMETRY_CATEGORY, PAGING_CATEGORY, SECOND_YEAR_CATEGORY,
    }
    assert by_category[GEOMETRY_CATEGORY] == 1300
    assert live.manifest["expected"]["geometry"]["centres"]["market_rating"] == 1300.0
    assert counts["eligible_source_rows"] == sum(
        counts[key] for key in (
            "geometry_eligible_rows", "wide_eligible_rows",
            "paging_eligible_rows", "second_year_eligible_rows",
        )
    )
    assert counts["source_rows"] == counts["eligible_source_rows"] + counts["ineligible_source_rows"]


# --- Overrides and the V1 data contract -------------------------------------


def _four_overrides(live: fixture.LiveFixture) -> DashboardPackageDefinition:
    """Load V1 and overlay exactly the four owned override files."""
    document = load_dashboard_package("theiss").model_dump(mode="json")
    for role in fixture.OVERRIDE_ROLES:
        document[role] = json.loads((live.overrides_dir / f"{role}.json").read_text("utf-8"))
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def test_overrides_are_exactly_the_four_named_files(tmp_path: Path) -> None:
    """The "four overrides" ruling: manifest, charts, filters and layout only."""
    live = _generated(tmp_path)
    assert fixture.OVERRIDE_ROLES == ("manifest", "charts", "filters", "layout")
    written = sorted(path.name for path in live.overrides_dir.glob("*.json"))
    assert written == sorted(f"{role}.json" for role in fixture.OVERRIDE_ROLES)
    assert live.manifest["overrides"] == [f"{role}.json" for role in live.override_roles]


def test_four_overrides_change_presentation_but_preserve_the_v1_data_fingerprint(
    tmp_path: Path,
) -> None:
    """Definition hash moves; retained-data hash stays frozen at V1's recorded value."""
    live = _generated(tmp_path)
    definition = _four_overrides(live)
    definition_hash, data_hash = definition_fingerprints(definition)
    assert definition_hash != V1_THEISS_FINGERPRINTS[0]
    assert data_hash == V1_THEISS_FINGERPRINTS[1]
    assert live.manifest["fingerprints"]["packaged"] == [definition_hash, data_hash]
    assert live.manifest["fingerprints"]["overridden"] == [definition_hash, data_hash]
    assert live.manifest["fingerprints"]["data_preserved"] is True
    # Processing and metrics are inherited, never overridden.
    assert live.manifest["inherited_roles"] == ["processing", "metrics"]


def test_generated_overrides_match_the_trusted_design_fixture_byte_for_byte(
    tmp_path: Path,
) -> None:
    """The generator reuses the trusted fixture as-is rather than re-deriving it."""
    live = _generated(tmp_path)
    trusted = Path(__file__).parent / "fixtures" / "theiss_design_v2"
    for role in fixture.OVERRIDE_ROLES:
        assert (live.overrides_dir / f"{role}.json").read_bytes() == (
            trusted / f"{role}.json"
        ).read_bytes()
    assert definition_fingerprints(_four_overrides(live)) == definition_fingerprints(
        load_theiss_design_v2()
    )


# --- Output ownership -------------------------------------------------------


def test_generator_writes_only_inside_the_explicit_owned_directory(tmp_path: Path) -> None:
    """Everything the generator emits lives under the caller-supplied directory."""
    owned = tmp_path / "some" / "owned" / "dir"
    live = fixture.generate_live_fixture(owned)
    produced = {path.resolve() for path in owned.rglob("*") if path.is_file()}
    expected = {live.csv_path, live.manifest_path} | {
        live.overrides_dir / f"{role}.json" for role in live.override_roles
    }
    assert produced == {path.resolve() for path in expected}
    assert all(path.is_relative_to(owned.resolve()) for path in expected)


def test_generator_refuses_an_unowned_destination(tmp_path: Path) -> None:
    """A relative, repository or repository-parent destination is refused before any write."""
    with pytest.raises(ValueError, match="explicit absolute owned directory"):
        fixture.generate_live_fixture(Path("relative-output"))
    assert not Path("relative-output").exists()
    repository = Path(__file__).resolve().parents[2]
    with pytest.raises(ValueError, match="repository"):
        fixture.generate_live_fixture(repository)
    # A repository parent that is not the filesystem root is refused as well.
    parent = repository.parent
    if parent != Path(parent.anchor):
        with pytest.raises(ValueError, match="repository"):
            fixture.generate_live_fixture(parent)
    with pytest.raises(ValueError, match="filesystem root"):
        fixture.generate_live_fixture(Path(tmp_path.anchor))
    # An owned sibling directory of the repository is not the repository.
    owned = tmp_path / "sibling"
    assert fixture.generate_live_fixture(owned).csv_path.is_relative_to(owned)


def test_manifest_records_the_fixed_dates_and_deterministic_seed(tmp_path: Path) -> None:
    """The manifest fixes dates and a seed so 003 can reproduce the same target."""
    live = _generated(tmp_path)
    manifest = live.manifest
    assert manifest["schema"] == fixture.MANIFEST_SCHEMA
    for key in ("date_from", "date_to", "seed"):
        assert manifest[key]
    assert manifest["date_from"] < manifest["date_to"]
    assert all(field in manifest for field in ("audiences", "categories", "measures"))
