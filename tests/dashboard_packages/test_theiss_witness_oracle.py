"""The committed Theiss witness oracle: pinned scope, expected coverage, hashes.

Two layers, deliberately separated by cost:

* the **cheap** layer runs everywhere and needs no archive. It loads the
  committed ``theiss_witness.json`` and asserts its internal arithmetic — the
  per-chart denominator/numerator pair, the source-side per-year sums, and the
  G03 counter-case that breaks "an equal gap means one shared row set";
* the **archive** layer re-derives the same eligible-fact count from the real
  11-archive fixture listed in ``theiss_archive_sha256.json``. It verifies every
  committed SHA-256 and byte size before counting, so a substituted archive
  fails as loudly as a truncated one, and it skips cleanly on any host that does
  not carry the fixture (the default test stack does not).

The expected numbers are the real publication's captured payload (task 342
§2.1), not a reconstruction: G01 ``17196 / 17050``, G07 ``5652 / 5506``,
G03 ``16856 / 16778``, ``missing_dimension_facts = 0`` on both witnesses, and
G11's ``ratio_observed_weeks = 129``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).with_name("fixtures")
WITNESS = FIXTURES / "theiss_witness.json"
MANIFEST = FIXTURES / "theiss_archive_sha256.json"

#: The real archive the oracle re-derives from; absent on the default stack.
ARCHIVE_DIR = Path(r"C:\py_dev\mkobi\data\tmp_uploads\theiss\data")

#: The pinned audience.
AUDIENCE = "W 50+"

#: The two categories the pinned request selects (dental paste and children's).
CATEGORIES = ("ЗУБНАЯ ПАСТА", "ЗУБНАЯ ПАСТА ДЛЯ ДЕТЕЙ")


def witness() -> dict[str, Any]:
    """The committed witness document."""
    return json.loads(WITNESS.read_text(encoding="utf-8"))


def manifest() -> dict[str, Any]:
    """The committed archive hash manifest."""
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def gap(expected: dict[str, Any]) -> int:
    """The facts a chart's selected measure never observed."""
    return expected["observed_facts"] - expected["measures"]["RtgPerSum"]["observed"]


# --- Cheap layer: the committed JSON is internally consistent ----------------


def test_the_pinned_request_selects_the_witness_scope() -> None:
    """The scope is pinned, not implied: audience, categories and year only."""
    body = witness()["request"]["body"]
    assert body["audience"] == AUDIENCE
    assert tuple(body["entity_scope"]["category_ids"]) == CATEGORIES
    assert body["entity_scope"]["dimension_mode"] == "brand"
    assert body["entity_scope"]["entity_ids"] == []
    assert body["profile_year"] == 2024
    # No date filter and no chart selection: the whole store, all eleven charts.
    assert "date_interval" not in body
    assert witness()["request"]["chart_ids"].startswith("omitted")
    assert witness()["request"]["measure"].startswith("omitted")


def test_g01_and_g07_pin_the_real_witness_numbers() -> None:
    """The two witnesses state their captured coverage objects exactly."""
    expected = witness()["expected"]
    g01 = expected["annual-brand-volume"]
    g07 = expected["distribution-mix"]

    assert (g01["observed_facts"], g01["applicable_facts"], g01["measured_facts"]) == (
        17196,
        17196,
        17196,
    )
    assert g01["measures"]["RtgPerSum"] == {"observed": 17050, "available": True}
    assert gap(g01) == 146

    assert (g07["observed_facts"], g07["applicable_facts"], g07["measured_facts"]) == (
        5652,
        5652,
        5652,
    )
    assert g07["measures"]["RtgPerSum"] == {"observed": 5506, "available": True}
    assert gap(g07) == 146

    # Both witnesses are fully placeable, so neither gap is a dimension loss.
    assert g01["missing_dimension_facts"] == 0
    assert g07["missing_dimension_facts"] == 0


def test_every_witness_satisfies_the_coverage_invariant() -> None:
    """Each chart's numerator is its denominator minus its own recorded gap."""
    for chart_id, expected in witness()["expected"].items():
        assert (
            expected["measures"]["RtgPerSum"]["observed"] <= expected["observed_facts"]
        )
        if "applicable_facts" in expected:
            assert expected["observed_facts"] == expected["applicable_facts"], chart_id
        if "gap" in expected:
            assert gap(expected) == expected["gap"], chart_id


def test_the_scatter_states_rated_weeks_as_its_own_unit() -> None:
    """G11 pins its fact coverage and the separate rated-week count."""
    g11 = witness()["expected"]["weekly-weight-scatter"]
    assert (g11["observed_facts"], g11["measures"]["RtgPerSum"]["observed"]) == (
        5652,
        5506,
    )
    assert g11["ratio_observed_weeks"] == 129
    assert gap(g11) == 146


def test_the_g03_counter_case_breaks_the_equal_gap_assumption() -> None:
    """G03's narrower window disproves "the equal 146 is one shared row set".

    G03 reads 01-01..12-05 per year while G01 reads the whole store, so the
    340 facts of the excluded 6-31 December tail are outside G03's population,
    not lost: 68 of them are blank, and 78 inside the window plus 68 outside is
    the same 146. The equal 146 therefore describes where the blanks sit inside
    two different windows, not a shared minimal row set.
    """
    expected = witness()["expected"]
    g01 = expected["annual-brand-volume"]
    g03 = expected["brand-year-comparison"]

    assert (g03["observed_facts"], g03["measures"]["RtgPerSum"]["observed"]) == (
        16856,
        16778,
    )
    assert gap(g03) == 78
    assert "December" in g03["note"]

    tail_facts = g01["observed_facts"] - g03["observed_facts"]
    tail_gap = gap(g01) - gap(g03)
    tail_observed = tail_facts - tail_gap
    assert (tail_facts, tail_gap) == (340, 68)
    # The tail's own arithmetic closes both ways: the in-window and excluded
    # observations sum to the whole-store observation, and both gaps to 146.
    assert (
        g03["measures"]["RtgPerSum"]["observed"] + tail_observed
        == (g01["measures"]["RtgPerSum"]["observed"])
    )
    assert gap(g03) + tail_gap == gap(g01) == 146
    assert gap(g03) != gap(g01)


def test_source_side_sums_agree_with_the_api_denominator() -> None:
    """The archive-side per-year counts add up to the charts' denominator."""
    source = witness()["source_side"]
    years = source["per_year"]
    assert [row["year"] for row in years] == [2024, 2025, 2026]
    assert sum(row["eligible_rows"] for row in years) == source["scope_eligible_rows"]
    assert (
        sum(row["blank_rtg_rows"] for row in years)
        == source["scope_blank_measure_rows"]
    )
    assert source["scope_eligible_rows"] == 17196
    assert source["scope_blank_measure_rows"] == 146
    # Every blank cell is in 2024 — the single year G07 reads.
    assert [row["blank_rtg_rows"] for row in years] == [146, 0, 0]
    assert (
        source["scope_eligible_rows"]
        == witness()["expected"]["annual-brand-volume"]["observed_facts"]
    )
    assert (
        source["per_year"][0]["eligible_rows"]
        == witness()["expected"]["distribution-mix"]["observed_facts"]
    )


def test_the_manifest_describes_the_witness_source() -> None:
    """The hash manifest and the witness's source descriptor cannot drift apart."""
    document = manifest()
    source = witness()["source"]
    assert document["fixture_dir"] == source["dir"]
    assert len(document["files"]) == source["files"]
    assert document["total_bytes"] == source["total_bytes"]
    assert sum(entry["bytes"] for entry in document["files"]) == document["total_bytes"]
    for entry in document["files"]:
        assert entry["filename"].endswith(".csv.gz")
        assert len(entry["sha256"]) == 64
        assert entry["bytes"] > 0


# --- Archive layer: re-derive, refuse drift ----------------------------------


def sha256_of(path: Path) -> str:
    """The file's SHA-256, streamed so a large archive never loads at once."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


@pytest.mark.skipif(
    not ARCHIVE_DIR.is_dir(),
    reason=f"the real Theiss archive is absent: {ARCHIVE_DIR}",
)
def test_the_real_archive_matches_the_committed_manifest() -> None:
    """Every committed hash and byte size still describes the file on disk."""
    document = manifest()
    expected_names = {entry["filename"] for entry in document["files"]}
    actual_names = {path.name for path in ARCHIVE_DIR.glob("*.csv.gz")}
    assert actual_names == expected_names, "the archive member set drifted"

    for entry in document["files"]:
        path = ARCHIVE_DIR / entry["filename"]
        assert path.stat().st_size == entry["bytes"], entry["filename"]
        assert sha256_of(path) == entry["sha256"], entry["filename"]


@pytest.mark.skipif(
    not ARCHIVE_DIR.is_dir(),
    reason=f"the real Theiss archive is absent: {ARCHIVE_DIR}",
)
def test_the_real_archive_reproduces_the_pinned_witness_counts() -> None:
    """The pinned scope still selects 17,196 eligible facts with 146 blanks.

    Counted with the production reader's own shape (``;`` separator, all columns
    text, blank as null) over exactly the hashed members, so the oracle fails on
    any substitution, truncation or source drift rather than trusting the store.
    """
    import polars as pl

    expected_scope = witness()["source_side"]
    expected_years = {
        row["year"]: (row["eligible_rows"], row["blank_rtg_rows"])
        for row in expected_scope["per_year"]
    }
    files = sorted(str(path) for path in ARCHIVE_DIR.glob("*.csv.gz"))
    assert len(files) == len(manifest()["files"])

    frame = (
        pl
        .scan_csv(
            files,
            separator=";",
            encoding="utf8-lossy",
            infer_schema_length=0,
            null_values=[""],
        )
        .select(
            "Competitor",
            "researchDate",
            "targetAudience",
            "articleLevel4Name_clean",
            "RtgPerSum",
        )
        .with_columns(
            pl.col("Competitor").str.strip_chars().str.to_lowercase().alias("eligible"),
            pl.col("researchDate").str.slice(0, 4).cast(pl.Int32).alias("year"),
        )
        .filter(
            (pl.col("eligible") == "yes")
            & (pl.col("targetAudience") == AUDIENCE)
            & pl.col("articleLevel4Name_clean").is_in(list(CATEGORIES))
        )
        .group_by("year")
        .agg(
            pl.len().alias("eligible_rows"),
            (
                pl.col("RtgPerSum").is_null()
                | (pl.col("RtgPerSum").str.strip_chars() == "")
            )
            .sum()
            .alias("blank_rtg_rows"),
        )
        .sort("year")
        .collect()
    )

    observed = {
        int(row["year"]): (int(row["eligible_rows"]), int(row["blank_rtg_rows"]))
        for row in frame.to_dicts()
    }
    assert observed == expected_years
    assert (
        sum(row[0] for row in observed.values())
        == (expected_scope["scope_eligible_rows"])
    )
    assert (
        sum(row[1] for row in observed.values())
        == (expected_scope["scope_blank_measure_rows"])
    )
