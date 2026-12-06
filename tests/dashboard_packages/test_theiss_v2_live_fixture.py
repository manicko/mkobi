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
from typing import Any, cast
from uuid import UUID

import polars as pl
import pytest

from mkobi.config import DataSettings
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.models.dashboard_package import definition_fingerprints
from mkobi.models.enums import DashboardQueryGroupKind
from tests.dashboard_packages import (
    theiss_v2_live_checks as probe,
    theiss_v2_live_fixture as fixture,
)
from tests.dashboard_packages.test_resource_contracts import (
    THEISS_FINGERPRINTS,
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
        live.csv_path,
        separator=live.delimiter,
        encoding=live.encoding,
        infer_schema=False,
        null_values=[],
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


def test_source_is_semicolon_utf8_with_the_actual_theiss_headers(
    tmp_path: Path,
) -> None:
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


def test_currency_decimal_comma_is_used_and_reads_back_as_integer_units(
    tmp_path: Path,
) -> None:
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
    rows = [
        row
        for row in _read_rows(live)
        if row["articleLevel4Name_clean"] == GEOMETRY_CATEGORY
    ]
    eligible = [row for row in rows if row["Competitor"] == "yes"]
    assert {row["targetAudience"] for row in eligible} == {"A20-54"}
    assert {
        fixture.parse_source_date(str(row["researchDate"])).year for row in eligible
    } == {2025}
    assert {row["brandName_clean"] for row in eligible} == {"Pilot", "Second"}
    assert not any(row["articleLevel4Name_clean"] == PAGING_CATEGORY for row in rows)
    # No paging or second-year label may appear under the geometry category.
    all_rows = _read_rows(live)
    assert not {
        row["brandName_clean"]
        for row in all_rows
        if row["articleLevel4Name_clean"] == GEOMETRY_CATEGORY
    } & {"Year Brand", "Paging Advertiser"}


def test_wide_category_holds_the_geo_cross_section_and_isolated_geometry_alias(
    tmp_path: Path,
) -> None:
    """The wide market category carries A, B, the observed zero and the OTHERS alias."""
    live = _generated(tmp_path)
    rows = [
        row
        for row in _read_rows(live)
        if row["articleLevel4Name_clean"] == WIDE_CATEGORY
    ]
    eligible = [row for row in rows if row["Competitor"] == "yes"]
    brands = {row["brandName_clean"] for row in eligible}
    # "OTHERS" and "OTHERS Alias" are both real wide-category labels; neither is
    # the synthetic pool, which the service adds per request.
    assert brands == {
        "Wide A",
        "Wide B",
        "Wide Zero",
        "OTHERS",
        "OTHERS Alias",
        "Wide Alias",
    }
    zero_rows = [row for row in eligible if row["brandName_clean"] == "Wide Zero"]
    assert zero_rows
    assert all(
        float(str(row["RtgPerSum"]).replace(",", ".")) == 0.0 for row in zero_rows
    )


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


def test_second_year_is_observed_and_does_not_leak_into_the_geometry_year(
    tmp_path: Path,
) -> None:
    """A separate year provides real prior-year facts without touching the geometry."""
    live = _generated(tmp_path)
    all_rows = _read_rows(live)
    second = [
        row
        for row in all_rows
        if row["articleLevel4Name_clean"] == SECOND_YEAR_CATEGORY
    ]
    eligible = [row for row in second if row["Competitor"] == "yes"]
    assert {
        fixture.parse_source_date(str(row["researchDate"])).year for row in eligible
    } == {2024}
    assert live.manifest["expected"]["second_year"]["observed_year"] == 2024
    geometry_years = {
        fixture.parse_source_date(str(row["researchDate"])).year
        for row in all_rows
        if row["articleLevel4Name_clean"] == GEOMETRY_CATEGORY
    }
    assert geometry_years == {2025}
    assert {row["brandName_clean"] for row in eligible}.isdisjoint({"Pilot", "Second"})


def test_wide_market_entities_keep_others_last_and_the_observed_zero(
    tmp_path: Path,
) -> None:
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
        1430.0,
        700.0,
        700.0,
        600.0,
        330.0,
        0.0,
        0.0,
    ]
    named = entities[:-1]
    assert [entity["id"] for entity in named] == [
        "brand:Wide A",
        "brand:OTHERS",
        "brand:OTHERS Alias",
        "brand:Wide B",
        "brand:Wide Alias",
        "brand:Wide Zero",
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


def test_wide_market_observes_year_boundaries_and_an_observed_zero(
    tmp_path: Path,
) -> None:
    """G03 comparable YTD becomes defined only once two calendar years exist."""
    live = _generated(tmp_path)
    market = live.manifest["expected"]["market"]
    calendars = {year["year"] for year in market["calendar_years"]}
    assert calendars == {2024, 2025}
    assert [year["role"] for year in market["calendar_years"]] == ["prior", "current"]
    assert market["synthetic_others_present"] is True
    rows = [
        row
        for row in _read_rows(live)
        if row["articleLevel4Name_clean"] == WIDE_CATEGORY
    ]
    years = {fixture.parse_source_date(str(row["researchDate"])).year for row in rows}
    assert years == calendars


# --- Paging and search ------------------------------------------------------


def test_paging_category_has_more_labels_than_one_option_page(tmp_path: Path) -> None:
    """201+ eligible labels force a second page at the 200-row option cap."""
    live = _generated(tmp_path)
    rows = [
        row
        for row in _read_rows(live)
        if row["articleLevel4Name_clean"] == PAGING_CATEGORY
    ]
    labels = {row["brandName_clean"] for row in rows if row["Competitor"] == "yes"}
    assert live.manifest["expected"]["paging"]["total_count"] == len(labels)
    assert live.manifest["expected"]["paging"]["total_count"] >= (
        fixture.MAX_OPTION_PAGE_LIMIT + 1
    )
    assert live.manifest["expected"]["paging"]["pages_required"] == 2


def test_paging_literal_others_and_alias_have_distinct_identities(
    tmp_path: Path,
) -> None:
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
    rows = [
        row
        for row in _read_rows(live)
        if row["articleLevel4Name_clean"] == PAGING_CATEGORY
    ]
    candidates = sorted({
        row["brandName_clean"] for row in rows if row["Competitor"] == "yes"
    })
    assert fixture.literal_search(candidates, search) == expected


def test_paging_category_does_not_disturb_market_or_geometry_counts(
    tmp_path: Path,
) -> None:
    """Each scenario category is isolated; adding labels cannot move the centres."""
    live = _generated(tmp_path)
    counts = live.manifest["counts"]
    assert counts["paging_eligible_rows"] == PAGING_LABEL_COUNT
    assert counts["geometry_eligible_rows"] == counts["geometry_facts"] == 15
    assert (
        counts["wide_eligible_rows"] == counts["market_facts"] + 2
    )  # + 2 prior-year rows
    by_category = live.manifest["expected"]["rating_units_by_category"]
    assert set(by_category) == {
        WIDE_CATEGORY,
        GEOMETRY_CATEGORY,
        PAGING_CATEGORY,
        SECOND_YEAR_CATEGORY,
    }
    assert by_category[GEOMETRY_CATEGORY] == 1300
    assert live.manifest["expected"]["geometry"]["centres"]["market_rating"] == 1300.0
    assert counts["eligible_source_rows"] == sum(
        counts[key]
        for key in (
            "geometry_eligible_rows",
            "wide_eligible_rows",
            "paging_eligible_rows",
            "second_year_eligible_rows",
        )
    )
    assert (
        counts["source_rows"]
        == counts["eligible_source_rows"] + counts["ineligible_source_rows"]
    )


# --- Overrides and the V1 data contract -------------------------------------


def _four_overrides(live: fixture.LiveFixture) -> DashboardPackageDefinition:
    """Load V1 and overlay exactly the four owned override files."""
    document = load_dashboard_package("theiss").model_dump(mode="json")
    for role in fixture.OVERRIDE_ROLES:
        document[role] = json.loads(
            (live.overrides_dir / f"{role}.json").read_text("utf-8")
        )
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def test_overrides_are_exactly_the_four_named_files(tmp_path: Path) -> None:
    """The "four overrides" ruling: manifest, charts, filters and layout only."""
    live = _generated(tmp_path)
    assert fixture.OVERRIDE_ROLES == ("manifest", "charts", "filters", "layout")
    written = sorted(path.name for path in live.overrides_dir.glob("*.json"))
    assert written == sorted(f"{role}.json" for role in fixture.OVERRIDE_ROLES)
    assert live.manifest["overrides"] == [
        f"{role}.json" for role in live.override_roles
    ]


def test_four_overrides_change_presentation_and_carry_the_versioned_data_contract(
    tmp_path: Path,
) -> None:
    """The definition hash moves and the retained-data hash follows processor version 2."""
    live = _generated(tmp_path)
    definition = _four_overrides(live)
    definition_hash, data_hash = definition_fingerprints(definition)
    assert definition_hash != V1_THEISS_FINGERPRINTS[0]
    assert data_hash == THEISS_FINGERPRINTS[1]
    assert data_hash != V1_THEISS_FINGERPRINTS[1]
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


def test_generator_writes_only_inside_the_explicit_owned_directory(
    tmp_path: Path,
) -> None:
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


def test_manifest_records_the_fixed_dates_and_deterministic_seed(
    tmp_path: Path,
) -> None:
    """The manifest fixes dates and a seed so 003 can reproduce the same target."""
    live = _generated(tmp_path)
    manifest = live.manifest
    assert manifest["schema"] == fixture.MANIFEST_SCHEMA
    for key in ("date_from", "date_to", "seed"):
        assert manifest[key]
    assert manifest["date_from"] < manifest["date_to"]
    assert all(field in manifest for field in ("audiences", "categories", "measures"))


# --- Presentation handoff (task 074) ----------------------------------------

# A synthetic generation an operator would record from a target it owns. None of
# these values is a guess about production: the handoff only binds and echoes
# them, and the probe refuses a stale one.
SYNTHETIC_GENERATION: dict[str, object] = {
    "published_revision": 1,
    "reset_epoch": 0,
    "definition_revision": 1,
    "fingerprint": "0f" * 32,
}


def _host_git_archive(destination: Path) -> Path:
    """The committed frozen V1 resource, copied to ``destination`` as a zip.

    ``tests/dashboard_packages/fixtures/theiss_frozen_v1`` is a byte-exact export
    of ``src/mkobi/dashboard_packages/theiss`` at
    :data:`fixture.FROZEN_V1_REVISION` (verified by git blob hash when authored),
    so the handoff test needs neither git nor the network.
    """
    import zipfile

    resource = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"
    with zipfile.ZipFile(destination, "w") as archive:
        for name in fixture.RESOURCE_FILENAMES:
            archive.writestr(
                f"{fixture.V1_RESOURCE_DIR}/{name}", (resource / name).read_bytes()
            )
    return destination


@pytest.fixture(scope="module")
def frozen_v1_zip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The operator-supplied frozen V1 artifact, staged once per module."""
    destination = tmp_path_factory.mktemp("frozen-v1") / "frozen-v1.zip"
    return _host_git_archive(destination)


def test_the_committed_frozen_v1_fixture_is_v1_and_moves_the_retained_data() -> None:
    """The committed export is the V1 definition, not a copy of the shipped V2 one."""
    resource = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"
    definition = fixture._resource_definition(resource)
    assert definition_fingerprints(definition) == V1_THEISS_FINGERPRINTS
    packaged = definition_fingerprints(load_dashboard_package("theiss"))
    assert definition_fingerprints(definition)[1] != packaged[1]
    assert definition_fingerprints(definition)[0] != packaged[0]


def _budget_inputs() -> fixture.BudgetInputs:
    """The default synthetic capture every handoff test calibrates from."""
    results, client, manifest = _capture(generation=SYNTHETIC_GENERATION)
    return fixture.BudgetInputs(
        target=_capture_target(),
        client=client,
        clock=_FrozenClock(),
        manifest=manifest,
        results=results,
    )


def _handoff(tmp_path: Path, frozen_v1: Path) -> fixture.PresentationHandoff:
    """A prepared handoff whose row budget is derived from a synthetic capture."""
    return fixture.prepare_presentation_fixture(
        tmp_path / "workspace",
        frozen_v1,
        generation=dict(SYNTHETIC_GENERATION),
        budget_inputs=_budget_inputs(),
    )


def test_handoff_binds_two_distinct_origins_and_the_three_dashboard_roles(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """The handoff names both origins and exactly the three probe roles."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    binding = handoff.binding
    assert binding.origin_env != binding.low_budget_origin_env
    assert set(binding.dashboards) == {"primary", "v1_retained", "low_budget"}
    primary = binding.dashboards[fixture.ROLE_PRIMARY]
    v1 = binding.dashboards[fixture.ROLE_V1]
    low = binding.dashboards[fixture.ROLE_LOW_BUDGET]
    # The primary and the retained V1 binding live on the primary origin; the
    # low-budget target lives on its own, separately configured origin.
    assert primary.base_url_env == v1.base_url_env == binding.origin_env
    assert low.base_url_env == binding.low_budget_origin_env != binding.origin_env
    # The secondary publishes before the probe; the primary stays empty.
    assert low.publishes_fixture is True
    assert low.generation == SYNTHETIC_GENERATION
    assert primary.publishes_fixture is False
    assert primary.generation is not None
    assert primary.generation["published_revision"] is None
    # Credentials never cross origins: each role names its own variables.
    assert (primary.username_env, primary.password_env) == (
        "MKOBI_DV2_USERNAME",
        "MKOBI_DV2_PASSWORD",
    )
    assert (low.username_env, low.password_env) == (
        "MKOBI_DV2_LOW_BUDGET_USERNAME",
        "MKOBI_DV2_LOW_BUDGET_PASSWORD",
    )
    assert primary.dashboard_id_env == "MKOBI_DV2_DASHBOARD_ID"
    assert v1.dashboard_id_env == "MKOBI_DV2_V1_DASHBOARD_ID"
    assert low.dashboard_id_env == "MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID"


def test_probe_preconditions_are_verifiable_before_any_write(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """The declared handoff passes every pre-write check and records the identities."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    manifest = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    assert fixture._preconditions_problems(document, manifest) == []
    assert document["distinct_origins"] is True
    assert (
        document["definition_revision"] == SYNTHETIC_GENERATION["definition_revision"]
    )
    assert document["dashboards"]["primary"]["expect_empty"] is True
    assert document["dashboards"]["low_budget"]["expect_publishes_fixture"] is True
    assert document["retained_data"]["agree"] is False
    assert document["retained_data"]["differ_from_v1"] is True
    assert document["retained_data"]["differ"] is True
    assert not list(tmp_path.glob("**/*.password"))
    # No credential value reaches any staged text document.
    for path in handoff.root.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".md"}:
            text = path.read_text(encoding="utf-8")
            assert "MKOBI_DV2_PASSWORD:" not in text
            assert "test-password" not in text


def test_preconditions_refuse_an_aliased_origin(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """A single-origin handoff is refused before the probe could write."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    manifest = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    document["distinct_origins"] = False
    problems = fixture._preconditions_problems(document, manifest)
    assert any("distinct" in problem for problem in problems)
    del document["dashboards"]["v1_retained"]
    assert any(
        "three dashboard roles" in problem
        for problem in fixture._preconditions_problems(document, manifest)
    )


def test_preconditions_refuse_a_guessed_budget_and_a_swapped_contract(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """A budget not read from the fixture and a wrong fingerprint contract fail."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    manifest = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    document["budget"]["max_rows_total"] = 99
    document["retained_data"]["agree"] = True
    document["retained_data"]["differ_from_v1"] = False
    document["retained_data"]["differ"] = False
    problems = fixture._preconditions_problems(document, manifest)
    assert any(
        "max_rows_total must come from the fixture manifest" in p for p in problems
    )
    assert any("retained-data contract must move" in p for p in problems)
    assert any("definition fingerprints must differ" in p for p in problems)


def test_preconditions_refuse_a_per_graph_cap_wider_than_the_observed_charts(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The attested per-graph bound is bounded by the widest observed chart.

    The block is self-consistent (all three attested caps carry the inflated
    value), so only the observed per-chart rows can refuse it. The configured pin
    still bounds it as well, but a value under the pin yet over the observed
    chart is impossible: the scoped reads returned charts that large.
    """
    handoff = _handoff(tmp_path, frozen_v1_zip)
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    manifest = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    widest = max(document["budget"]["chart_rows"].values())
    inflated = widest + 1
    assert inflated < document["budget"]["max_rows_total"]
    for block in ("scoped", "effective", "configured"):
        document["budget"][block]["max_rows_per_graph"] = inflated
    problems = fixture._preconditions_problems(document, manifest)
    # The observed chart rows — not the attested value — are the bound, so the
    # inflation is refused even though every block agrees on it.
    assert any("max_rows_per_graph" in problem for problem in problems)
    assert max(document["budget"]["chart_rows"].values()) == widest


LIVE_ROWS_MARKET: dict[str, int] = {
    "annual-brand-volume": 8,
    "annual-brand-share": 8,
    "brand-year-comparison": 8,
    "weekly-brand-comparison": 15,
}
LIVE_ROWS_STRUCTURE: dict[str, int] = {
    "duration-mix": 6,
    "ad-type-mix": 6,
    "distribution-mix": 6,
    "prime-mix": 6,
    "position-mix": 6,
    "channel-mix": 6,
    "weekly-weight-scatter": 6,
}


def _live_handoff(tmp_path: Path, frozen_v1: Path) -> fixture.PresentationHandoff:
    """A handoff from a capture the shape of the 081 live run (widest chart 15).

    The default synthetic capture is deliberately wide (21000-row charts); a real
    capture observes narrow charts, which is what the packaged per-graph default
    dwarfs -- the condition that exposed the regression.
    """
    rows = {"market": dict(LIVE_ROWS_MARKET), "structure": dict(LIVE_ROWS_STRUCTURE)}
    results, client, manifest = _capture(rows=rows)
    return fixture.prepare_presentation_fixture(
        tmp_path / "workspace",
        frozen_v1,
        generation=dict(results["generation"]),
        budget_inputs=fixture.BudgetInputs(
            target=_capture_target(),
            client=client,
            clock=_FrozenClock(),
            manifest=manifest,
            results=results,
        ),
    )


def test_preconditions_bound_attested_caps_but_never_the_recommended_default(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The packaged ``recommended`` block is provenance, not an attestation.

    A live capture always observes charts far narrower than the packaged
    ``DataSettings`` per-graph default (2000), so reconciling *that* block against
    observed data would refuse every real capture (081 live regression). Only the
    attested ``effective``/``configured``/``scoped`` caps are bounded; the
    packaged value passes untouched while an inflated attestation is still
    refused (W-1 stays closed).
    """
    handoff = _live_handoff(tmp_path, frozen_v1_zip)
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    manifest = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    widest = max(document["budget"]["chart_rows"].values())
    packaged = DataSettings().max_rows_per_graph
    # The regression's exact shape: a packaged default far above the observed
    # chart, over otherwise passing attestations.
    document["budget"]["recommended"] = {
        "max_rows_total": DataSettings().max_rows_total,
        "max_rows_per_graph": packaged,
    }
    assert widest == 15
    assert packaged > widest
    assert fixture._preconditions_problems(document, manifest) == []
    # W-1 remains closed: the same inflation on an *attested* block is refused.
    inflated = document | {
        "budget": document["budget"]
        | {
            "effective": {
                "max_rows_total": document["budget"]["effective"]["max_rows_total"],
                "max_rows_per_graph": 90000,
            },
        }
    }
    problems = fixture._preconditions_problems(inflated, manifest)
    assert any(
        "effective max_rows_per_graph must not exceed the widest observed chart"
        in problem
        for problem in problems
    )
    assert not any("recommended" in problem for problem in problems)


def test_versioned_data_fingerprints_differ_from_v1_and_definition_fingerprints_differ(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """V1 and V2 differ in both the definition and the versioned data contract."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    assert handoff.fingerprints_agree is False
    assert handoff.definition_fingerprints_differ is True
    assert handoff.v1.data_fingerprint == V1_THEISS_FINGERPRINTS[1]
    assert handoff.v2.data_fingerprint == THEISS_FINGERPRINTS[1]
    assert handoff.v2.data_fingerprint != V1_THEISS_FINGERPRINTS[1]
    assert handoff.v1.definition_fingerprint == V1_THEISS_FINGERPRINTS[0]
    assert (
        handoff.v2.definition_fingerprint
        == definition_fingerprints(load_theiss_design_v2())[0]
    )
    assert handoff.v2.definition_fingerprint != V1_THEISS_FINGERPRINTS[0]


def test_fixture_row_budget_is_read_from_the_manifest_not_guessed(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """The manifest records the probe-test budget; the handoff records the derived one."""
    live = _generated(tmp_path)
    budget = live.manifest["budget"]
    assert budget["source"] == fixture.PROBE_DEFAULT_BUDGET.source
    assert budget["max_rows_total"] == fixture.PROBE_DEFAULT_BUDGET.max_rows_total
    assert (
        budget["max_rows_per_graph"] == fixture.PROBE_DEFAULT_BUDGET.max_rows_per_graph
    )
    assert budget["bulk_chart_count"] == 11
    assert budget["bulk_read_exceeds_total"] is True
    handoff = _handoff(tmp_path, frozen_v1_zip)
    handoff_budget = json.loads(handoff.handoff_path.read_text(encoding="utf-8"))[
        "budget"
    ]
    assert handoff.budget.max_rows_total == handoff_budget["max_rows_total"]
    assert handoff_budget["source"] == fixture.BUDGET_SOURCE
    assert "DATA__MAX_ROWS_TOTAL" in handoff.runbook_path.read_text(encoding="utf-8")


# --- Row-budget calibration (task 077) --------------------------------------
#
# The probe reads three public API results from the secondary origin: the market
# scope, the structure scope and the combined scope. The interval is derived from
# that captured answer, never from the packaged defaults. ``_capture`` below
# synthesizes the real responses (same chart vocabulary, multi-row totals,
# complete scopes, and a provider-limited combined read) and then *drives the real
# probe* through them as a recheck, so the capture cannot pass a request the probe
# would not send.

CAPTURE_GENERATION: dict[str, object] = {
    "published_revision": 7,
    "reset_epoch": 2,
    "definition_revision": 3,
    "fingerprint": "ab" * 32,
}
# The captured returned-row totals. They are deliberately uneven and larger than
# either packaged default (20 000 total, 2 000 per graph) so the derived interval
# cannot coincide with the defaults and a per-graph minimum is meaningful.
CAPTURE_ROWS_MARKET: dict[str, int] = {
    "annual-brand-volume": 21_000,
    "annual-brand-share": 21_000,
    "brand-year-comparison": 21_000,
    "weekly-brand-comparison": 21_000,
}
CAPTURE_ROWS_STRUCTURE: dict[str, int] = {
    "duration-mix": 2_500,
    "ad-type-mix": 2_400,
    "distribution-mix": 2_300,
    "prime-mix": 2_200,
    "position-mix": 2_100,
    "channel-mix": 2_600,
    "weekly-weight-scatter": 3_100,
}
CAPTURE_DASHBOARD_ID = UUID("11111111-1111-4111-8111-111111111111")
CAPTURE_ORIGIN = "http://127.0.0.1:8002"


class _CaptureClient:
    """Answer the probe's own market/structure/combined requests from a fixture.

    The three budget bodies are built by the probe module itself (it receives the
    recorded body, not a test-side copy), so the capture and the live recheck agree
    on chart sets, filter context and generation. A wrong chart set, a repeated
    chart or a negative total raises, which drives the probe to a refusal verdict.
    """

    def __init__(self, rows: dict[str, dict[str, int]]) -> None:
        self.rows = rows
        self.bodies: list[dict[str, Any]] = []
        self.last_combined: dict[str, Any] = {}
        # The finite cap this client serves under, from the same evidence the
        # manifest attests (task 081); every chart consumes from one budget.
        self.max_rows_total = _capture_row_evidence(rows)["configured"][
            "max_rows_total"
        ]

    def fetch(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: Any = None,
        files: Any = None,
        timeout: float,
        operation: str = "unknown",
    ) -> tuple[int, Any]:
        if str(url).endswith("/api/v1/auth/login"):
            return 200, {
                "access_token": "capture.token",
                "token_type": "bearer",
                "user": {},
            }
        body = dict(json_body or {})
        self.bodies.append(body)
        chart_ids = list(body.get("chart_ids") or ())
        if chart_ids == list(probe.MARKET_CHART_IDS):
            return 200, self._complete(chart_ids, self.rows["market"])
        if chart_ids == list(probe.STRUCTURE_CHART_IDS):
            return 200, self._complete(chart_ids, self.rows["structure"])
        if chart_ids == list(probe.MARKETS_PLUS_STRUCTURE):
            self.last_combined = self._limited(chart_ids)
            return 200, self.last_combined
        raise AssertionError(f"unexpected capture request for {chart_ids}")

    @staticmethod
    def _envelope(body: dict[str, Any]) -> dict[str, Any]:
        return {
            "generation": dict(body.get("expected_generation") or {}),
            "context": {},
            "options": [],
            "coverage": {},
            "entity_scope": body.get("entity_scope"),
        }

    def _complete(self, chart_ids: list[str], rows: dict[str, int]) -> dict[str, Any]:
        """One read under the finite cap: a chart that does not fit returns nothing."""
        charts: list[dict[str, Any]] = []
        remaining = self.max_rows_total
        for chart_id in chart_ids:
            wanted = rows[chart_id]
            if wanted <= remaining:
                remaining -= wanted
                charts.append({
                    "chart_id": chart_id,
                    "status": "complete",
                    "returned_row_count": wanted,
                    "true_row_count": wanted,
                })
                continue
            charts.append({
                "chart_id": chart_id,
                "status": "output_limit",
                "returned_row_count": 0,
                "true_row_count": wanted,
                "unavailable_reason": "output_limit",
            })
        return {
            **self._envelope(self.bodies[-1]),
            "charts": charts,
            "total_returned_rows": sum(item["returned_row_count"] for item in charts),
            "output_limit_reached": any(
                item["status"] == "output_limit" for item in charts
            ),
        }

    def _limited(self, chart_ids: list[str]) -> dict[str, Any]:
        """A combined read the current service can return: one running budget.

        Since ``40017a69`` each chart consumes its rows from one running budget
        and a chart that does not fit is refused with no rows *and no payload*,
        so the charts that fit stay complete, the first that does not fit is
        limited, and every later chart is limited too with zero rows.
        """
        rows_by_id = {
            chart_id: count
            for counts in self.rows.values()
            for chart_id, count in counts.items()
        }
        charts: list[dict[str, Any]] = []
        remaining = self.max_rows_total
        exhausted = False
        for chart_id in chart_ids:
            wanted = rows_by_id[chart_id]
            if not exhausted and wanted <= remaining:
                remaining -= wanted
                charts.append({
                    "chart_id": chart_id,
                    "status": "complete",
                    "returned_row_count": wanted,
                    "true_row_count": wanted,
                })
                continue
            exhausted = True
            charts.append({
                "chart_id": chart_id,
                "status": "output_limit",
                "returned_row_count": 0,
                "true_row_count": wanted,
                "unavailable_reason": "output_limit",
            })
        return {
            **self._envelope(self.bodies[-1]),
            "charts": charts,
            "total_returned_rows": sum(item["returned_row_count"] for item in charts),
            "output_limit_reached": True,
        }


def _capture_manifest(generation: dict[str, object]) -> probe.ProbeManifest:
    """The one filter context the capture and the recheck share (no live server)."""
    return probe.ProbeManifest(
        generation=probe.ExpectedGeneration(
            published_revision=cast(int, generation["published_revision"]),
            reset_epoch=cast(int, generation["reset_epoch"]),
            definition_revision=cast(int, generation["definition_revision"]),
            fingerprint=str(generation["fingerprint"]),
        ),
        audience=fixture.WIDE_AUDIENCE,
        measure=probe.MEASURE_ID,
        category=fixture.WIDE_CATEGORY,
        geometry_category=fixture.GEOMETRY_CATEGORY,
        geometry_year=fixture.GEOMETRY_YEAR,
        paging_category=fixture.PAGING_CATEGORY,
        paging_total_count=fixture.PAGING_LABEL_COUNT,
        paging_page_limit=fixture.MAX_OPTION_PAGE_LIMIT,
        expected_option_values=(),
        search_cases={},
        expected_centres={"x_center": 7.5, "y_center": 1300 / 15},
        csv_sha256="",
        # The API exposes no cap, so the synthetic capture is bound to the cap
        # the operator would have configured (task 081).
        row_evidence=_capture_row_evidence(),
    )


def _capture_row_evidence(
    rows: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    """The attested cap of the synthetic capture, derived like the real handoff.

    The capture rows are the *observed* scoped rows. They are turned into the
    interval the shipped derivation would produce (larger scoped total as the
    scoped cap, the observed largest chart as the per-graph bound) and projected
    through :func:`fixture.dashboard_row_evidence`, so the synthetic capture is
    bound to exactly what preparation would write.
    """
    captured = rows or {
        "market": dict(CAPTURE_ROWS_MARKET),
        "structure": dict(CAPTURE_ROWS_STRUCTURE),
    }
    chart_counts = {
        chart_id: count
        for counts in captured.values()
        for chart_id, count in counts.items()
    }
    totals = {name: sum(counts.values()) for name, counts in captured.items()}
    interval = fixture.RowBudget(
        max_rows_total=max(totals.values()),
        max_rows_per_graph=fixture._per_graph_minimum(list(chart_counts.values())),
        chart_counts=chart_counts,
        source=fixture.BUDGET_SOURCE,
        observed_scoped_totals=totals,
    )
    evidence = fixture.dashboard_row_evidence(interval)
    # The synthetic client serves every budget body under one finite cap, which
    # is the effective cap this capture was read under: those two must agree or
    # the capture is bound to a configuration it was not read under.
    effective = evidence["configured"]
    evidence["effective"] = dict(effective)
    evidence["scoped"] = {
        "max_rows_total": effective["max_rows_total"] + 1,
        "max_rows_per_graph": effective["max_rows_per_graph"],
    }
    return evidence


def _capture(
    *,
    generation: dict[str, object] = CAPTURE_GENERATION,
    rows: dict[str, dict[str, int]] | None = None,
) -> tuple[dict[str, Any], _CaptureClient, probe.ProbeManifest]:
    """Capture the three secondary results and recheck them with the real probe."""
    captured_rows = rows or {
        "market": dict(CAPTURE_ROWS_MARKET),
        "structure": dict(CAPTURE_ROWS_STRUCTURE),
    }
    manifest = _capture_manifest(generation)
    target = probe.ProbeTarget(
        base_url=CAPTURE_ORIGIN,
        username="probe",
        password="probe",
        dashboard_id=CAPTURE_DASHBOARD_ID,
        low_budget_base_url="http://127.0.0.1:8003",
        low_budget_username="low",
        low_budget_password="low",
        low_budget_dashboard_id=CAPTURE_DASHBOARD_ID,
        v1_dashboard_id=CAPTURE_DASHBOARD_ID,
    )
    client = _CaptureClient(captured_rows)
    recheck = probe.recheck_independent_budgets(
        target=target,
        client=client,
        clock=_FrozenClock(),
        manifest=manifest,
    )
    assert recheck.verdict == "completed"
    results = {
        "generation": manifest.generation.request_payload(),
        "market": [
            captured_rows["market"][chart_id] for chart_id in probe.MARKET_CHART_IDS
        ],
        "structure": [
            captured_rows["structure"][chart_id]
            for chart_id in probe.STRUCTURE_CHART_IDS
        ],
        "combined": client.last_combined,
    }
    return results, client, manifest


class _FrozenClock:
    def monotonic(self) -> float:
        return 0.0

    def sleep(self, seconds: float) -> None:  # pragma: no cover - never waits
        raise AssertionError("calibration must not wait")


def test_a_captured_multi_row_answer_derives_the_interval_from_observed_totals() -> (
    None
):
    """The interval is derived, not the packaged default (audit-075-080 §1.2)."""
    results, _client, _manifest = _capture()
    interval = fixture.derive_row_budget(results)
    scoped = (sum(CAPTURE_ROWS_MARKET.values()), sum(CAPTURE_ROWS_STRUCTURE.values()))
    larger = max(scoped)
    combined = sum(scoped)
    assert larger == 84_000 and combined == 101_200
    assert interval.max_rows_total >= larger
    assert interval.max_rows_total < combined
    # A finite integer strictly between the larger scope and the combined read.
    assert isinstance(interval.max_rows_total, int)
    by_chart = {**CAPTURE_ROWS_MARKET, **CAPTURE_ROWS_STRUCTURE}
    assert interval.chart_counts == by_chart
    assert interval.max_rows_per_graph == max(by_chart.values()) == 21_000
    assert interval.max_rows_total != DataSettings().max_rows_total
    assert interval.max_rows_per_graph != DataSettings().max_rows_per_graph
    assert interval.bounds()["per_graph_upper_bound"] == interval.max_rows_per_graph


def test_the_interval_derivation_is_independent_of_the_packaged_defaults() -> None:
    """A small capture derives a small interval: no packaged default leaks in."""
    rows = {
        "market": {chart_id: 5 for chart_id in probe.MARKET_CHART_IDS},
        "structure": {chart_id: 4 for chart_id in probe.STRUCTURE_CHART_IDS},
    }
    results, _client, _manifest = _capture(rows=rows)
    interval = fixture.derive_row_budget(results)
    assert interval.max_rows_per_graph == 5
    # Structure (7 x 4 = 28) is the larger scope and stays below the combined 48 rows.
    assert interval.max_rows_total == 28
    assert interval.combined_total == 48
    assert interval.max_rows_total < interval.combined_total
    # The packaged default would be "genuinely" below the combined total too, so
    # the proof is that the interval tracks the capture.
    smaller_results, _client2, _manifest2 = _capture(
        rows={
            "market": {chart_id: 3 for chart_id in probe.MARKET_CHART_IDS},
            "structure": {chart_id: 2 for chart_id in probe.STRUCTURE_CHART_IDS},
        }
    )
    smaller = fixture.derive_row_budget(smaller_results)
    assert smaller.max_rows_per_graph == 3
    assert smaller.max_rows_total == 14
    assert smaller.max_rows_total < interval.max_rows_total


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        ("missing_scope", "market"),
        ("missing_scope", "structure"),
        ("extra_scope", None),
        ("partial_scope", "structure"),
        ("missing_chart", "market"),
        ("empty_scope", "structure"),
        ("non_integer_rows", "market"),
        ("zero_rows", "structure"),
        ("negative_rows", "market"),
        ("bool_rows", "market"),
        ("wrong_generation", "market"),
        ("missing_generation", None),
        ("missing_combined", None),
        ("combined_not_ours", None),
        ("combined_not_limited", None),
    ],
)
def test_a_bad_capture_cannot_certify_a_budget(
    mutation: str, reason: str | None
) -> None:
    """A partial, stale, duplicate or wrong-context capture is a typed refusal."""
    results, _client, _manifest = _capture()
    market = results["market"]
    structure = results["structure"]
    if mutation == "missing_scope":
        assert reason is not None
        results.pop(reason)
    elif mutation == "extra_scope":
        results["paging_json"] = [1]
    elif mutation == "partial_scope":
        structure[-1] = 0
    elif mutation == "missing_chart":
        market.pop()
    elif mutation == "empty_scope":
        results["structure"] = []
    elif mutation == "non_integer_rows":
        market[0] = "21000"
    elif mutation == "zero_rows":
        structure[0] = 0
    elif mutation == "negative_rows":
        market[2] = -1
    elif mutation == "bool_rows":
        market[0] = True
    elif mutation == "wrong_generation":
        results["generation"] = {**CAPTURE_GENERATION, "reset_epoch": 9}
    elif mutation == "missing_generation":
        results.pop("generation")
    elif mutation == "missing_combined":
        results["combined"] = {}
    elif mutation == "combined_not_ours":
        results["combined"] = {"output_limit_reached": False}
    elif mutation == "combined_not_limited":
        # A read that returns the complete set never tripped the row budget.
        results["combined"] = {
            "output_limit_reached": True,
            "generation": dict(CAPTURE_GENERATION),
            "total_returned_rows": sum(results["market"]) + sum(results["structure"]),
        }
    with pytest.raises(fixture.RowBudgetRefused):
        fixture.derive_row_budget(results, expected_generation=CAPTURE_GENERATION)


def test_a_running_total_combined_read_is_refused() -> None:
    """A limited combined read that returns accumulated rows cannot certify (task 081).

    ``40017a69`` made a chart that does not fit the remaining budget return zero
    rows *and* consume nothing, so a limited chart never carries rows. The
    running-total prefix (``8, 8, 8, 15, 6, 0, ...`` — 45) is the semantics of the
    build before that commit; accepting it would certify a capture the current
    service cannot produce and would pass the exact 45-under-42 shape 079 recorded.
    """
    results, _client, manifest = _capture()
    running_total = [8, 8, 8, 15, 6, 0, 0, 0, 0, 0, 0]
    results["combined"] = {
        "output_limit_reached": True,
        "generation": dict(CAPTURE_GENERATION),
        "total_returned_rows": sum(running_total),
        "charts": [
            {"chart_id": chart_id, "status": "output_limit", "returned_row_count": rows}
            for chart_id, rows in zip(
                probe.MARKETS_PLUS_STRUCTURE, running_total, strict=True
            )
        ],
    }
    complete = sum(CAPTURE_ROWS_MARKET.values()) + sum(CAPTURE_ROWS_STRUCTURE.values())
    assert sum(running_total) == 45 < complete
    with pytest.raises(fixture.RowBudgetRefused, match="limited chart"):
        fixture.derive_row_budget(results, expected_generation=CAPTURE_GENERATION)
    # The probe's own recheck refuses the same shape before any interval is derived.
    refused = probe.recheck_independent_budgets(
        target=_capture_target(),
        client=_RunningTotalCombined({
            "market": dict(CAPTURE_ROWS_MARKET),
            "structure": dict(CAPTURE_ROWS_STRUCTURE),
        }),
        clock=_FrozenClock(),
        manifest=manifest,
    )
    assert refused.verdict == probe.ROW_BUDGET_VERDICT
    assert "limited chart" in refused.detail
    with pytest.raises(fixture.RowBudgetRefused, match="recheck"):
        fixture.calibrate_row_budget(
            target=_capture_target(),
            client=_RunningTotalCombined({
                "market": dict(CAPTURE_ROWS_MARKET),
                "structure": dict(CAPTURE_ROWS_STRUCTURE),
            }),
            clock=_FrozenClock(),
            manifest=manifest,
            results=results,
        )


class _RunningTotalCombined(_CaptureClient):
    """A capture client whose combined read keeps the rows of limited charts."""

    def _limited(
        self, chart_ids: list[str], returned_total: int | None = None
    ) -> dict[str, Any]:
        if returned_total is None:
            returned_total = 45
        remaining = returned_total
        charts: list[dict[str, Any]] = []
        for chart_id in chart_ids:
            rows = min(remaining, 15)
            remaining -= rows
            charts.append({
                "chart_id": chart_id,
                "status": "output_limit",
                "returned_row_count": rows,
                "true_row_count": 40_000,
            })
        return {
            **self._envelope(self.bodies[-1]),
            "charts": charts,
            "total_returned_rows": returned_total,
            "output_limit_reached": True,
        }


def test_a_combined_read_that_returns_the_full_set_is_refused() -> None:
    """A combined read reporting the complete set never tripped the limit."""
    results, _client, _manifest = _capture()
    results["combined"] = {
        "output_limit_reached": True,
        "generation": dict(CAPTURE_GENERATION),
        "total_returned_rows": sum(results["market"]) + sum(results["structure"]),
    }
    with pytest.raises(fixture.RowBudgetRefused, match="not limited"):
        fixture.derive_row_budget(results, expected_generation=CAPTURE_GENERATION)


def test_no_interval_exists_when_a_scope_covers_the_combined_total() -> None:
    """The derivation refuses when one scoped total cannot sit below the combined."""
    with pytest.raises(fixture.RowBudgetRefused, match="no finite interval"):
        fixture._fitted_total(500, 500)
    with pytest.raises(fixture.RowBudgetRefused, match="no finite interval"):
        fixture._fitted_total(600, 500)
    # Any larger scoped total strictly below the combined total is a valid bound.
    assert fixture._fitted_total(400, 407) == 400


def test_a_stale_recheck_cannot_certify_a_budget() -> None:
    """The probe itself must refuse: a scoped answer at another generation is stale."""
    rows = {
        "market": dict(CAPTURE_ROWS_MARKET),
        "structure": dict(CAPTURE_ROWS_STRUCTURE),
    }
    manifest = _capture_manifest(CAPTURE_GENERATION)
    target = probe.ProbeTarget(
        base_url=CAPTURE_ORIGIN,
        username="p",
        password="p",
        dashboard_id=CAPTURE_DASHBOARD_ID,
        low_budget_base_url="http://127.0.0.1:8003",
        low_budget_username="l",
        low_budget_password="l",
        low_budget_dashboard_id=CAPTURE_DASHBOARD_ID,
        v1_dashboard_id=CAPTURE_DASHBOARD_ID,
    )

    class _Stale(_CaptureClient):
        def _complete(
            self, chart_ids: list[str], counts: dict[str, int]
        ) -> dict[str, Any]:
            payload = super()._complete(chart_ids, counts)
            payload["generation"] = {**payload["generation"], "reset_epoch": 99}
            return payload

    recheck = probe.recheck_independent_budgets(
        target=target,
        client=_Stale(rows),
        clock=_FrozenClock(),
        manifest=manifest,
    )
    assert recheck.verdict == "generation_mismatch"
    assert recheck.budget is None


def test_the_capture_recheck_sends_every_constant_context_with_structure_year() -> None:
    """The probe's requests carry their real bodies; the structure one names its year."""
    results, client, manifest = _capture()
    market_body, structure_body, combined_body = client.bodies
    shared = {key: value for key, value in market_body.items() if key != "chart_ids"}
    assert probe._filter_context_from(manifest, fixture.WIDE_CATEGORY) == shared
    assert structure_body["chart_ids"] == list(probe.STRUCTURE_CHART_IDS)
    assert structure_body["profile_year"] == fixture.GEOMETRY_YEAR
    assert combined_body["chart_ids"] == list(probe.MARKETS_PLUS_STRUCTURE)
    assert combined_body["profile_year"] == fixture.GEOMETRY_YEAR
    assert combined_body == {"chart_ids": list(probe.MARKETS_PLUS_STRUCTURE), **shared}


def test_a_market_body_without_its_scope_is_refused_before_deriving() -> None:
    """The exact probe chart sets are required; a substituted body is refused."""
    results, _client, _manifest = _capture()
    results["market"] = results["market"][:3]
    with pytest.raises(fixture.RowBudgetRefused):
        fixture.derive_row_budget(results, expected_generation=CAPTURE_GENERATION)


def test_calibration_calls_every_scoped_request_and_the_combined_read() -> None:
    """The calibration drives the three public API results and records both outcomes."""
    results, client, manifest = _capture()
    calibrated = fixture.calibrate_row_budget(
        target=_capture_target(),
        client=client,
        clock=_FrozenClock(),
        manifest=manifest,
        results=results,
    )
    assert calibrated.interval.max_rows_total >= 84_000
    assert calibrated.recheck.verdict == "completed"
    assert calibrated.bounds["scoped_scopes_complete"] is True
    assert calibrated.bounds["combined_output_limit"] is True
    assert calibrated.bounds["scoped_totals"] == {"market": 84_000, "structure": 17_200}


def test_calibration_refuses_a_capture_the_probe_does_not_confirm() -> None:
    """A capture the probe's own recheck refuses cannot calibrate."""
    results, _, manifest = _capture()

    class _Unlimited(_CaptureClient):
        def _limited(self, chart_ids: list[str]) -> dict[str, Any]:
            payload = super()._complete(chart_ids, {cid: 1 for cid in chart_ids})
            payload["output_limit_reached"] = False
            return payload

    with pytest.raises(fixture.RowBudgetRefused, match="recheck"):
        fixture.calibrate_row_budget(
            target=_capture_target(),
            client=_Unlimited({
                "market": dict(CAPTURE_ROWS_MARKET),
                "structure": dict(CAPTURE_ROWS_STRUCTURE),
            }),
            clock=_FrozenClock(),
            manifest=manifest,
            results=results,
        )


def test_a_duplicate_scoped_chart_cannot_certify_a_budget() -> None:
    """A scoped answer that repeats a chart is not the scope the probe asked for."""
    results, _, manifest = _capture()

    class _Duplicate(_CaptureClient):
        def _complete(
            self, chart_ids: list[str], counts: dict[str, int]
        ) -> dict[str, Any]:
            payload = super()._complete(chart_ids, counts)
            if chart_ids == list(probe.MARKET_CHART_IDS):
                payload["charts"][1] = dict(payload["charts"][0])
            return payload

    with pytest.raises(fixture.RowBudgetRefused):
        fixture.calibrate_row_budget(
            target=_capture_target(),
            client=_Duplicate({
                "market": dict(CAPTURE_ROWS_MARKET),
                "structure": dict(CAPTURE_ROWS_STRUCTURE),
            }),
            clock=_FrozenClock(),
            manifest=manifest,
            results=results,
        )


def test_a_synthetic_live_recheck_with_the_derived_budget_trips_the_combined_read() -> (
    None
):
    """The derived interval admits both scopes and limits the combined read."""
    results, _client, manifest = _capture()
    interval = fixture.derive_row_budget(
        results, expected_generation=CAPTURE_GENERATION
    )
    per_graph = interval.max_rows_per_graph
    market = sum(CAPTURE_ROWS_MARKET.values())
    structure = sum(CAPTURE_ROWS_STRUCTURE.values())

    class _Budgeted(_CaptureClient):
        """One target configured with the derived interval; the limit is enforced."""

        def _complete(
            self, chart_ids: list[str], counts: dict[str, int]
        ) -> dict[str, Any]:
            payload = super()._complete(chart_ids, counts)
            if payload["total_returned_rows"] > interval.max_rows_total:
                return self._limited(chart_ids)
            assert all(count <= per_graph for count in counts.values())
            return payload

    recheck = probe.recheck_independent_budgets(
        target=_capture_target(),
        client=_Budgeted({
            "market": dict(CAPTURE_ROWS_MARKET),
            "structure": dict(CAPTURE_ROWS_STRUCTURE),
        }),
        clock=_FrozenClock(),
        manifest=manifest,
    )
    assert recheck.verdict == "completed"
    assert market <= interval.max_rows_total
    assert structure <= interval.max_rows_total


def _capture_target() -> probe.ProbeTarget:
    return probe.ProbeTarget(
        base_url=CAPTURE_ORIGIN,
        username="p",
        password="p",
        dashboard_id=CAPTURE_DASHBOARD_ID,
        low_budget_base_url="http://127.0.0.1:8003",
        low_budget_username="l",
        low_budget_password="l",
        low_budget_dashboard_id=CAPTURE_DASHBOARD_ID,
        v1_dashboard_id=CAPTURE_DASHBOARD_ID,
    )


def _calibrated_handoff(
    tmp_path: Path,
    frozen_v1: Path,
    *,
    rows: dict[str, dict[str, int]] | None = None,
    budget_inputs: fixture.BudgetInputs | None = None,
) -> fixture.PresentationHandoff:
    """Prepare the handoff from a synthetic capture instead of a live target."""
    results, client, manifest = _capture(generation=SYNTHETIC_GENERATION, rows=rows)
    return fixture.prepare_presentation_fixture(
        tmp_path / "workspace",
        frozen_v1,
        generation=dict(SYNTHETIC_GENERATION),
        budget_inputs=budget_inputs
        or fixture.BudgetInputs(
            target=_capture_target(),
            client=client,
            clock=_FrozenClock(),
            manifest=manifest,
            results=results,
        ),
    )


def test_the_handoff_publishes_the_measured_interval_not_the_packaged_default(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The handoff, its manifest and the runbook carry the derived bounds."""
    handoff = _calibrated_handoff(tmp_path, frozen_v1_zip)
    handoff_doc = json.loads(handoff.handoff_path.read_text(encoding="utf-8"))
    manifest_doc = json.loads(
        handoff.published_manifest_path.read_text(encoding="utf-8")
    )
    conditions = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    for document in (
        handoff_doc["budget"],
        manifest_doc["budget"],
        conditions["budget"],
    ):
        assert document["max_rows_total"] == handoff.budget.max_rows_total
        assert document["max_rows_per_graph"] == handoff.budget.max_rows_per_graph
        assert 84_000 <= document["max_rows_total"] < 101_200
        assert document["max_rows_per_graph"] == 21_000
        assert document["bulk_read_exceeds_total"] is True
        assert document["source"] == fixture.BUDGET_SOURCE
        assert document["observed_scoped_totals"] == {
            "market": 84_000,
            "structure": 17_200,
        }
        assert document["low_budget_max_rows_total"] < document["max_rows_total"]
        assert document["low_budget_max_rows_total"] >= document["max_rows_per_graph"]
    assert handoff.budget.max_rows_total != DataSettings().max_rows_total
    runbook = handoff.runbook_path.read_text(encoding="utf-8")
    assert str(handoff.budget.max_rows_total) in runbook
    assert "restart" in runbook.lower()
    assert "DATA__MAX_ROWS_TOTAL" in runbook


def test_a_capture_the_probe_cannot_confirm_refuses_preparation(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """Preparation fails closed when the capture is not a certifying one."""
    results, client, manifest = _capture(generation=SYNTHETIC_GENERATION)
    results["market"] = results["market"][:-1]
    with pytest.raises(fixture.RowBudgetRefused):
        fixture.prepare_presentation_fixture(
            tmp_path / "workspace",
            frozen_v1_zip,
            generation=dict(SYNTHETIC_GENERATION),
            budget_inputs=fixture.BudgetInputs(
                target=_capture_target(),
                client=client,
                clock=_FrozenClock(),
                manifest=manifest,
                results=results,
            ),
        )
    assert not (tmp_path / "workspace" / "handoff.json").exists()


def test_preparation_without_a_calibration_needs_an_observed_interval(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """Without a capture the packaged default cannot stand in for the interval."""
    with pytest.raises(fixture.RowBudgetRefused):
        fixture.prepare_presentation_fixture(
            tmp_path / "workspace",
            frozen_v1_zip,
            generation=dict(SYNTHETIC_GENERATION),
            budget_inputs=fixture.BudgetInputs(
                target=None,
                client=None,
                clock=None,
                manifest=None,
                results=None,
            ),
        )


def test_handoff_writes_only_inside_the_owned_workspace(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """Every staged artifact lives under the workspace; the source archive is untouched."""
    workspace = tmp_path / "owned-workspace"
    source = frozen_v1_zip
    before = source.read_bytes()
    handoff = fixture.prepare_presentation_fixture(
        workspace,
        source,
        generation=dict(SYNTHETIC_GENERATION),
        budget_inputs=_budget_inputs(),
    )
    produced = {path.resolve() for path in workspace.rglob("*") if path.is_file()}
    for path in (
        handoff.handoff_path,
        handoff.probe_preconditions,
        handoff.runbook_path,
        handoff.manifest_path,
        handoff.csv_path,
        handoff.published_manifest_path,
    ):
        assert path.resolve() in produced
        assert path.resolve().is_relative_to(workspace.resolve())
    staged = {path for stage in (handoff.v1, handoff.v2) for path in stage.files}
    assert staged <= produced
    assert source.read_bytes() == before
    assert not list(tmp_path.glob("*.json"))


def test_handoff_refuses_the_shipped_resource_as_the_frozen_source(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """The packaged V2 tree can never stand in for the frozen V1 resource."""
    shipped = Path(fixture.__file__).resolve().parents[2] / fixture.V1_RESOURCE_DIR
    with pytest.raises(ValueError, match="must not be the shipped packaged resource"):
        fixture.prepare_presentation_fixture(
            tmp_path / "workspace",
            shipped,
            generation=dict(SYNTHETIC_GENERATION),
        )


def test_a_frozen_source_that_is_not_v1_is_refused(tmp_path: Path) -> None:
    """A source that carries the V2 files as its V1 half fails closed."""
    source = tmp_path / "wrong-v1"
    source.mkdir()
    shipped = Path(fixture.__file__).resolve().parents[2] / fixture.V1_RESOURCE_DIR
    for name in fixture.RESOURCE_FILENAMES:
        (source / name).write_bytes((shipped / name).read_bytes())
    with pytest.raises(ValueError, match="share a retained-data fingerprint"):
        fixture.prepare_presentation_fixture(
            tmp_path / "workspace",
            source,
            generation=dict(SYNTHETIC_GENERATION),
        )
    empty = tmp_path / "empty-v1"
    empty.mkdir()
    with pytest.raises(ValueError, match="does not carry the frozen V1 resource"):
        fixture.read_frozen_v1(empty)


def test_generation_binding_is_required_and_validated(
    tmp_path: Path, frozen_v1_zip: Path, monkeypatch
) -> None:
    """An unbound, stale or malformed generation is refused before staging."""
    source = frozen_v1_zip
    monkeypatch.delenv(fixture.GENERATION_ENV, raising=False)
    with pytest.raises(ValueError, match=fixture.GENERATION_ENV):
        fixture.prepare_presentation_fixture(tmp_path / "w0", source)
    with pytest.raises(ValueError, match="published revision"):
        fixture.prepare_presentation_fixture(
            tmp_path / "w1",
            source,
            generation={**SYNTHETIC_GENERATION, "published_revision": 0},
        )
    with pytest.raises(ValueError, match="64-character hex"):
        fixture.prepare_presentation_fixture(
            tmp_path / "w2",
            source,
            generation={**SYNTHETIC_GENERATION, "fingerprint": "nope"},
        )
    monkeypatch.setenv(fixture.GENERATION_ENV, json.dumps(SYNTHETIC_GENERATION))
    handoff = fixture.prepare_presentation_fixture(
        tmp_path / "w3", source, budget_inputs=_budget_inputs()
    )
    assert handoff.binding.generation == SYNTHETIC_GENERATION


def test_probe_manifest_is_bound_and_the_published_copy_stays_the_002_manifest(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The probe runs the constrained copy; the published copy keeps its fingerprints."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    published = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    probe = json.loads(handoff.manifest_path.read_text(encoding="utf-8"))
    assert "generation" not in published
    assert published["fingerprints"]["data_preserved"] is True
    assert probe["generation"] == SYNTHETIC_GENERATION
    assert probe["secondary_generation"] == SYNTHETIC_GENERATION
    assert probe["v1_generation"]["fingerprint"] == V1_THEISS_FINGERPRINTS[0]
    assert probe["fingerprints"] == published["fingerprints"]
    # The probe manifest also attests the effective row cap (task 081); the
    # published copy stays the 002 manifest and carries no such block.
    assert "dashboard_row_evidence" in probe
    assert "dashboard_row_evidence" not in published
    assert (
        fixture.bind_generation(
            handoff.published_manifest_path.read_bytes(),
            SYNTHETIC_GENERATION,
            secondary_generation=handoff.binding.roles.secondary.as_payload(),
            v1_generation=handoff.binding.roles.v1.as_payload(),
        )
        == json.dumps(
            {
                key: value
                for key, value in probe.items()
                if key != "dashboard_row_evidence"
            },
            indent=2,
            sort_keys=True,
        ).encode("utf-8")
        + b"\n"
    )
    # Nothing that is not the fixture and the role generations differs.
    published.pop("generation", None)
    for key in ("generation", "secondary_generation", "v1_generation"):
        probe.pop(key)
    probe.pop("dashboard_row_evidence", None)
    assert probe == published


def test_dashboard_row_evidence_separates_recommended_from_effective() -> None:
    """The recommended defaults never stand in for the effective cap (task 081).

    The effective cap is not observable over the API, so the fixture records it
    and the manifest attests it, kept apart from the packaged defaults:

    * ``recommended`` -- the packaged ``DataSettings`` defaults, never a proof;
    * ``effective`` -- the cap every probe budget request is read under, which is
      the cap the observed scoped totals certify (``configured_max_rows_total``);
    * ``scoped`` -- the same cap one row higher, as the primary origin would be
      configured; and ``configured`` -- the same certified cap, derived again.
    """
    budget = fixture.derive_row_budget(_capture()[0])
    evidence = fixture.dashboard_row_evidence(budget)
    certified = fixture.configured_max_rows_total(budget)
    assert evidence["recommended"] == {
        "max_rows_total": DataSettings().max_rows_total,
        "max_rows_per_graph": DataSettings().max_rows_per_graph,
    }
    assert evidence["effective"] == {
        "max_rows_total": certified,
        "max_rows_per_graph": budget.max_rows_per_graph,
    }
    assert evidence["configured"] == evidence["effective"]
    assert evidence["scoped"] == {
        "max_rows_total": certified + 1,
        "max_rows_per_graph": budget.max_rows_per_graph,
    }
    assert budget.max_rows_total <= certified < budget.combined_total
    assert evidence["effective"] != evidence["recommended"]
    # The observed per-chart rows are recorded so the per-graph attestation can
    # be bounded independently of the value it attests (task 081 W-1).
    assert evidence["observed_chart_rows"] == dict(budget.chart_counts)
    assert max(evidence["observed_chart_rows"].values()) == budget.max_rows_per_graph


def test_the_effective_cap_derives_from_the_recorded_079_calibration() -> None:
    """The 079 ``calibrated_budget`` block yields the recorded effective 42/15 pair.

    Recorded figures only: this is a synthetic input to the task-081
    reconciliation, not a live capture.
    """
    evidence = fixture.dashboard_row_evidence_from_record(
        {
            "max_rows_total": 42,
            "max_rows_per_graph": 15,
            "observed_scoped_totals": {"market": 39, "structure": 42},
        },
    )
    assert evidence["scoped"] == {"max_rows_total": 42, "max_rows_per_graph": 15}
    assert evidence["configured"] == {"max_rows_total": 42, "max_rows_per_graph": 15}
    assert evidence["effective"] == {"max_rows_total": 42, "max_rows_per_graph": 15}


def test_the_effective_cap_projection_refuses_a_broken_calibration() -> None:
    """A record without a bounded interval cannot attest an effective cap."""
    for broken in (
        {},
        {"max_rows_total": 0, "max_rows_per_graph": 15},
        {"max_rows_total": 15, "max_rows_per_graph": 15},
        {"max_rows_total": 42},
        {
            "max_rows_total": 42,
            "max_rows_per_graph": 15,
            "observed_scoped_totals": {"market": 50},
        },
        {"max_rows_total": "42", "max_rows_per_graph": 15},
    ):
        with pytest.raises(fixture.RowBudgetRefused):
            fixture.dashboard_row_evidence_from_record(broken)


def test_the_probe_manifest_attests_the_effective_cap(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """The probe manifest carries the separation; the published copy stays the 002 one."""
    handoff = _calibrated_handoff(tmp_path, frozen_v1_zip)
    probe = json.loads(handoff.manifest_path.read_text(encoding="utf-8"))
    published = json.loads(handoff.published_manifest_path.read_text(encoding="utf-8"))
    evidence = probe["dashboard_row_evidence"]
    certified = fixture.configured_max_rows_total(handoff.budget)
    assert evidence["effective"]["max_rows_total"] == certified
    assert evidence["configured"]["max_rows_total"] == certified
    assert evidence["scoped"]["max_rows_total"] == certified + 1
    assert evidence["recommended"] == {
        "max_rows_total": DataSettings().max_rows_total,
        "max_rows_per_graph": DataSettings().max_rows_per_graph,
    }
    assert "dashboard_row_evidence" not in published
    # The separated limits are also recorded on the handoff and its preconditions.
    for path in (handoff.handoff_path, handoff.probe_preconditions):
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["budget"]["effective"] == evidence["effective"]
        assert document["budget"]["recommended"] == evidence["recommended"]
    # Running preparation twice still produces identical evidence.
    again = _calibrated_handoff(tmp_path / "second", frozen_v1_zip)
    assert (
        json.loads(again.manifest_path.read_text(encoding="utf-8"))[
            "dashboard_row_evidence"
        ]
        == evidence
    )


def test_the_handoff_is_repeatable(tmp_path: Path, frozen_v1_zip: Path) -> None:
    """Two preparations from the same inputs produce identical identities and bytes."""
    source = frozen_v1_zip
    first = fixture.prepare_presentation_fixture(
        tmp_path / "first",
        source,
        generation=dict(SYNTHETIC_GENERATION),
        budget_inputs=_budget_inputs(),
    )
    second = fixture.prepare_presentation_fixture(
        tmp_path / "second",
        source,
        generation=dict(SYNTHETIC_GENERATION),
        budget_inputs=_budget_inputs(),
    )
    assert first.csv_sha256 == second.csv_sha256
    assert first.manifest_path.read_bytes() == second.manifest_path.read_bytes()
    assert first.published_manifest_path.read_bytes() == (
        second.published_manifest_path.read_bytes()
    )
    assert first.runbook_path.read_text(encoding="utf-8").replace(
        str(tmp_path / "first"), "<root>"
    ) == second.runbook_path.read_text(encoding="utf-8").replace(
        str(tmp_path / "second"), "<root>"
    )

    def identities(handoff: fixture.PresentationHandoff) -> dict[str, object]:
        return {
            "resources": {
                "v1": (
                    handoff.v1.definition_fingerprint,
                    handoff.v1.data_fingerprint,
                    [path.name for path in handoff.v1.files],
                ),
                "v2": (
                    handoff.v2.definition_fingerprint,
                    handoff.v2.data_fingerprint,
                    [path.name for path in handoff.v2.files],
                ),
            },
            "generation": handoff.binding.generation,
            "budget": (
                handoff.budget.max_rows_total,
                handoff.budget.max_rows_per_graph,
                handoff.budget.chart_counts,
            ),
            "roles": sorted(handoff.binding.dashboards),
        }

    assert identities(first) == identities(second)
    # The workspace path is the only thing that may differ between the manifests.
    first_doc = json.loads(first.handoff_path.read_text(encoding="utf-8"))
    second_doc = json.loads(second.handoff_path.read_text(encoding="utf-8"))
    assert first_doc != second_doc
    for document, root, other in (
        (first_doc, str(tmp_path / "first"), str(tmp_path / "second")),
        (second_doc, str(tmp_path / "second"), str(tmp_path / "first")),
    ):
        document["workspace"] = document["workspace"].replace(root, "<root>")
        document["fixture"]["manifest"] = document["fixture"]["manifest"].replace(
            root, "<root>"
        )
        document["fixture"]["csv"] = document["fixture"]["csv"].replace(root, "<root>")
        for stage in ("v1", "v2"):
            document["resources"][stage]["directory"] = document["resources"][stage][
                "directory"
            ].replace(root, "<root>")
        assert other not in json.dumps(document)
    assert first_doc == second_doc


# --- Disposable synthetic Compose verification ------------------------------


def _disposable_compose_project(tmp_path: Path, frozen_v1: Path) -> Path:
    """A two-origin Compose project in an isolated project name.

    Both services are rendered from the identical app image and configured from
    the staged preconditions, so ``docker compose -p <disposable> config`` proves
    the handoff binds two origins and two different row budgets before any
    container is run. The project name is derived from ``tmp_path`` so it never
    collides with ``mkobi`` or ``mkobi-test``.
    """
    handoff = _handoff(tmp_path, frozen_v1)
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    budget = document["budget"]
    primary_port, secondary_port = 18081, 18082
    compose = {
        "name": f"mkobi-handoff-{abs(hash(str(tmp_path))) & 0xFFFFFF:06x}",
        "services": {
            "primary": {
                "image": "mkobi/app:local",
                "ports": [f"127.0.0.1:{primary_port}:8000"],
                "environment": {
                    "ENV": "test",
                    "DATA__MAX_ROWS_TOTAL": str(budget["max_rows_total"]),
                    "DATA__MAX_ROWS_PER_GRAPH": str(budget["max_rows_per_graph"]),
                },
            },
            "low-budget": {
                "image": "mkobi/app:local",
                "ports": [f"127.0.0.1:{secondary_port}:8000"],
                "environment": {
                    "ENV": "test",
                    "DATA__MAX_ROWS_TOTAL": str(
                        budget["max_rows_total"] - max(budget["chart_rows"].values())
                    ),
                    "DATA__MAX_ROWS_PER_GRAPH": str(budget["max_rows_per_graph"]),
                },
            },
        },
    }
    path = tmp_path / "docker-compose.handoff.yml"
    path.write_text(json.dumps(compose, indent=2), encoding="utf-8")
    return path


def _compose_config(project: Path) -> dict[str, Any] | None:
    """Render the disposable project; ``None`` when this environment has no docker CLI."""
    import shutil
    import subprocess

    executable = shutil.which("docker")
    if (
        executable is None
    ):  # pragma: no cover - the container image has no docker binary
        return None
    completed = subprocess.run(
        [executable, "compose", "-f", str(project), "config", "--format", "json"],
        check=False,
        capture_output=True,
    )
    if completed.returncode != 0:
        pytest.fail(
            f"docker compose config failed: {completed.stderr.decode(errors='replace')}"
        )
    return cast(dict[str, Any], json.loads(completed.stdout))


def test_disposable_compose_project_binds_two_origins_and_two_budgets(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The disposable project declares two isolated origins and two row budgets."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    project = _disposable_compose_project(tmp_path, frozen_v1_zip)
    rendered = json.loads(project.read_text(encoding="utf-8"))
    budget = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))[
        "budget"
    ]
    assert rendered["name"].startswith("mkobi-handoff-")
    assert rendered["name"] not in {"mkobi", "mkobi-test"}
    services = rendered["services"]
    assert set(services) == {"primary", "low-budget"}
    origins = {service["ports"][0].split(":")[0] for service in services.values()}
    ports = {service["ports"][0].split(":")[1] for service in services.values()}
    assert origins == {"127.0.0.1"}
    assert len(ports) == 2
    primary_total = int(services["primary"]["environment"]["DATA__MAX_ROWS_TOTAL"])
    low_total = int(services["low-budget"]["environment"]["DATA__MAX_ROWS_TOTAL"])
    assert primary_total == budget["max_rows_total"] == handoff.budget.max_rows_total
    assert low_total < primary_total
    assert low_total >= max(budget["chart_rows"].values())
    assert services["primary"]["environment"]["DATA__MAX_ROWS_PER_GRAPH"] == (
        str(budget["max_rows_per_graph"])
    )


def test_docker_compose_config_accepts_the_disposable_project(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """Where a docker CLI exists, `docker compose -p <disposable> config` resolves it."""
    handoff = _handoff(tmp_path, frozen_v1_zip)
    project = _disposable_compose_project(tmp_path, frozen_v1_zip)
    config = _compose_config(project)
    if config is None:  # pragma: no cover - exercised on the operator host
        pytest.skip(
            "docker CLI is unavailable; the rendered project is asserted separately"
        )
    assert config is not None
    assert config["name"] == json.loads(project.read_text(encoding="utf-8"))["name"]
    services = config["services"]
    published = {
        name: service["ports"][0]["published"] for name, service in services.items()
    }
    assert len(set(published.values())) == 2
    primary_total = int(services["primary"]["environment"]["DATA__MAX_ROWS_TOTAL"])
    low_total = int(services["low-budget"]["environment"]["DATA__MAX_ROWS_TOTAL"])
    assert primary_total == handoff.budget.max_rows_total
    assert low_total < primary_total


# --- Role generation binding (task 078) --------------------------------------


def _role_generations(**overrides: dict[str, object]) -> fixture.RoleGenerations:
    """Three role generations: primary first publication, retained V1, secondary V2."""
    primary = {
        "published_revision": 1,
        "reset_epoch": 0,
        "definition_revision": 1,
        "fingerprint": "0f" * 32,
    }
    secondary = {
        "published_revision": 7,
        "reset_epoch": 2,
        "definition_revision": 1,
        "fingerprint": "0f" * 32,
    }
    v1 = {
        "published_revision": 4,
        "reset_epoch": 1,
        "definition_revision": 1,
        "fingerprint": V1_THEISS_FINGERPRINTS[0],
    }
    return fixture.RoleGenerations.model_validate({
        "primary": {**primary, **overrides.get("primary", {})},
        "secondary": {**secondary, **overrides.get("secondary", {})},
        "v1": {**v1, **overrides.get("v1", {})},
    })


def _role_handoff(
    tmp_path: Path,
    frozen_v1: Path,
    *,
    role_generations: fixture.RoleGenerations,
) -> fixture.PresentationHandoff:
    # The captured rows are read from the secondary origin, so the capture must
    # be bound to the secondary's own generation.
    results, client, manifest = _capture(
        generation=role_generations.secondary.as_payload()
    )
    budget_inputs = fixture.BudgetInputs(
        target=_capture_target(),
        client=client,
        clock=_FrozenClock(),
        manifest=manifest,
        results=results,
    )
    return fixture.prepare_presentation_fixture(
        tmp_path / "workspace",
        frozen_v1,
        role_generations=role_generations,
        budget_inputs=budget_inputs,
    )


def test_handoff_records_separate_v1_primary_and_secondary_generations(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """Each role records its own generation: V1 fingerprint, empty primary, V2 secondary."""
    handoff = _role_handoff(
        tmp_path, frozen_v1_zip, role_generations=_role_generations()
    )
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    roles = document["role_generations"]
    assert roles["primary"]["published_revision"] == 1
    assert roles["primary"]["expect_first_publication"] == 1
    assert roles["v1"]["published_revision"] == 4
    assert roles["v1"]["fingerprint"] == V1_THEISS_FINGERPRINTS[0]
    assert roles["v1"]["fingerprint"] != roles["secondary"]["fingerprint"]
    assert roles["secondary"]["published_revision"] == 7
    # The primary's observed (empty) precondition is not a publication.
    assert document["dashboards"]["primary"]["expect_empty"] is True
    assert (
        document["dashboards"]["primary"]["expect_generation"]["published_revision"]
        is None
    )
    binding = handoff.binding
    assert (
        binding.dashboards[fixture.ROLE_LOW_BUDGET].generation["published_revision"]
        == 7
    )
    assert (
        binding.dashboards[fixture.ROLE_V1].generation["fingerprint"]
        == (V1_THEISS_FINGERPRINTS[0])
    )
    assert binding.generation["published_revision"] == 1


def test_handoff_refuses_a_v2_fingerprint_in_the_v1_role(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The V1 role must carry the pinned V1 fingerprint, never the V2 one."""
    with pytest.raises(ValueError, match="V1"):
        _role_handoff(
            tmp_path,
            frozen_v1_zip,
            role_generations=_role_generations(v1={"fingerprint": "ab" * 32}),
        )
    assert not (tmp_path / "workspace" / "handoff.json").exists()


def test_handoff_refuses_an_empty_v1_dashboard(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """A retained V1 dashboard that has published nothing cannot bind the V1 role."""
    with pytest.raises(ValueError, match="V1"):
        _role_handoff(
            tmp_path,
            frozen_v1_zip,
            role_generations=_role_generations(v1={"published_revision": None}),
        )


def test_handoff_refuses_a_republished_v1_binding(
    tmp_path: Path, frozen_v1_zip: Path
) -> None:
    """The retained V1 binding keeps the fixture's definition revision; a change is refused."""
    with pytest.raises(ValueError, match="V1"):
        _role_handoff(
            tmp_path,
            frozen_v1_zip,
            role_generations=_role_generations(v1={"definition_revision": 2}),
        )


def test_handoff_handles_distinct_primary_and_secondary_revisions(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """A secondary at its own revision never aliases the primary's first publication."""
    handoff = _role_handoff(
        tmp_path, frozen_v1_zip, role_generations=_role_generations()
    )
    document = json.loads(handoff.probe_preconditions.read_text(encoding="utf-8"))
    roles = document["role_generations"]
    assert (
        roles["secondary"]["published_revision"]
        != roles["primary"]["expect_first_publication"]
    )
    manifest = json.loads(handoff.manifest_path.read_text(encoding="utf-8"))
    assert manifest["secondary_generation"] == roles["secondary"]
    assert manifest["v1_generation"]["fingerprint"] == roles["v1"]["fingerprint"]
    assert manifest["generation"]["published_revision"] == 1


def test_the_rendered_probe_invocation_is_executable_and_shell_quoted(
    tmp_path: Path,
    frozen_v1_zip: Path,
) -> None:
    """The runbook's probe command is one shell-quoted argv that names the probe."""
    import shlex

    handoff = _role_handoff(
        tmp_path, frozen_v1_zip, role_generations=_role_generations()
    )
    command = fixture.probe_invocation(handoff)
    argv = shlex.split(command)
    assert argv[1:3] == ["-m", "tests.dashboard_packages.theiss_v2_live_checks"]
    assert "--base-url" in argv and "--dashboard-id" in argv
    assert argv[argv.index("--manifest") + 1] == str(handoff.manifest_path)
    assert argv[argv.index("--csv") + 1] == str(handoff.csv_path)
    assert command in handoff.runbook_path.read_text(encoding="utf-8")
