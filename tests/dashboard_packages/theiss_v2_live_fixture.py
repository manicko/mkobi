"""Deterministic DV2 live fixture: a real Theiss source plus its expected values.

Plan 26 DV2-3-VERIFY publishes a marked synthetic fixture so the isolated browser
gates can exercise real requests and real Plotly without a production export. This
module owns that fixture. It writes three kinds of artifact into one explicit,
caller-supplied directory and writes nothing anywhere else:

* ``theiss-v2-live.csv`` -- a semicolon-delimited UTF-8 Theiss source with the
  actual ``processing.json`` headers, an eligibility column and a comma decimal
  separator, exactly as the deployed preprocessor expects to read it.
* ``expected.json`` -- the independently derived expected chart inputs and counts
  the run must reproduce: the G11 centres (x = 7.5 entity-weeks, y = 1300/15
  rating per entity-week), market totals and order, paging and literal-search
  results, and the V1/override definition fingerprints.
* ``overrides/{manifest,charts,filters,layout}.json`` -- the trusted DV2 design
  fixture copied byte for byte. Those are the four read-only overrides the run
  mounts; ``processing.json`` and ``metrics.json`` are inherited from V1 so the
  retained-data fingerprint cannot move.

The generator never touches a database, a service or the network. It is a pure
function of the constants below, so two runs produce identical bytes, and it is
callable without a browser (the parity anchor for the HTTP checks).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import string
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from mkobi.config import DataSettings
from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import load_dashboard_package
from mkobi.models.dashboard_package import definition_fingerprints
from mkobi.models.enums import DashboardQueryGroupKind

logger = logging.getLogger(__name__)

# --- Published scenario constants (hand-derived, never regenerated) ----------

MANIFEST_SCHEMA = "mkobi.theiss.v2.live-fixture/v1"
DATASET_SEED = 20260105
DELIMITER = ";"
ENCODING = "utf-8"
DECIMAL_SEPARATOR = ","
CSV_NAME = "theiss-v2-live.csv"
MANIFEST_NAME = "expected.json"
OVERRIDES_DIRNAME = "overrides"

# The four read-only overrides the run mounts (Tech Lead ruling: "four overrides"
# = manifest+charts+filters+layout). Processing and metrics stay inherited from
# V1 so the retained-data contract is preserved.
OVERRIDE_ROLES: tuple[str, ...] = ("manifest", "charts", "filters", "layout")
INHERITED_ROLES: tuple[str, ...] = ("processing", "metrics")

# The actual Theiss source headers, in source order. Mandatory fields come from
# the trusted preprocessing projection; ``QuantitySum`` is the optional one.
REQUIRED_HEADERS: tuple[str, ...] = (
    "Competitor",
    "researchDate",
    "targetAudience",
    "articleLevel4Name_clean",
    "advertiserName_clean",
    "brandName_clean",
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
    "adStandardDuration",
    "adTypeName",
    "adDistributionTypeName",
    "adPrimeTimeStatusName",
    "adPositionTypeName",
    "tvCompanyName",
)
OPTIONAL_HEADER = "QuantitySum"
THEISS_HEADERS: tuple[str, ...] = (*REQUIRED_HEADERS, OPTIONAL_HEADER)

# Option pages are capped server-side at 200 rows, so the paging category needs
# 201+ eligible labels to force a genuine second page.
MAX_OPTION_PAGE_LIMIT = 200
PAGING_LABEL_COUNT = MAX_OPTION_PAGE_LIMIT + 1

# Calendar years. 2025 is the structure year the geometry category and the market
# run on; 2024 is the observed second year and the market's prior year.
CURRENT_YEAR = 2025
PRIOR_YEAR = 2024
# Named aliases so the scenario vocabulary stays readable at every call site.
GEOMETRY_YEAR = CURRENT_YEAR
SECOND_YEAR = PRIOR_YEAR

# ISO weeks: Monday of ISO week 1 2025 is 2024-12-30 in the Gregorian calendar,
# so weeks 2..11 (2025-01-06 .. 2025-03-10) sit wholly inside 2025. Using
# ``date.fromisocalendar`` keeps the mapping explicit rather than guessing.
ISO_WEEK_DAYS: dict[int, date] = {
    week: date.fromisocalendar(CURRENT_YEAR, week, 1)
    for week in range(2, 12)
}
PRIOR_YEAR_WEEK_DAY: date = date.fromisocalendar(PRIOR_YEAR, 2, 1)

# The geometry points the design spec fixes: A=500 over 5 weeks, B=800 over 10.
GEOMETRY_POINTS: tuple[dict[str, Any], ...] = (
    {"entity": "Pilot", "rating": 500.0, "observed_weeks": 5},
    {"entity": "Second", "rating": 800.0, "observed_weeks": 10},
)

WIDE_CATEGORY = "Cat Wide"
GEOMETRY_CATEGORY = "Cat Geometry"
PAGING_CATEGORY = "Cat Paging"
SECOND_YEAR_CATEGORY = "Cat Second Year"

WIDE_AUDIENCE = "A20-54"
WIDE_ADVERTISER = "Demo Advertiser"
WIDE_CHANNEL = "Demo Channel (HD)"
GEOMETRY_AUDIENCE = "A20-54"
PAGING_AUDIENCE = "A20-54"
SECOND_YEAR_AUDIENCE = "A20-54"

# The literal search characters. ``%``, ``_`` and ``\`` are SQL LIKE wildcards or
# the escape character, so only an autoescaped ``icontains`` matches them as text.
ESCAPED_LABELS: tuple[str, ...] = ("Paging Tag%_\\A", "Paging Tag%_\\B")
SEARCH_QUERIES: tuple[str, ...] = (
    "tAG%_\\",
    "tag%_\\a",
    "%",
    "_",
    "\\",
    "literally no match",
)

PUBLIC_AUDIENCE = {WIDE_AUDIENCE, GEOMETRY_AUDIENCE, PAGING_AUDIENCE, SECOND_YEAR_AUDIENCE}
FIXED_MEASURES: tuple[str, ...] = (
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
)


@dataclass(frozen=True)
class LiveFixture:
    """One generated fixture, addressed by the exact paths written."""

    root: Path
    csv_path: Path
    manifest_path: Path
    overrides_dir: Path
    override_roles: tuple[str, ...]
    delimiter: str
    encoding: str
    csv_bytes: bytes
    manifest_bytes: bytes
    manifest: dict[str, Any]
    csv_sha256: str
    manifest_sha256: str


# --- Source rows ------------------------------------------------------------


@dataclass(frozen=True)
class _Row:
    """One independently specified Theiss source row before formatting."""

    competitor: str
    day: date
    audience: str
    category: str
    advertiser: str
    brand: str
    rating: float
    duration: float = 20.0
    ad_type: str = "T1"
    distribution: str = "D1"
    prime_status: str = "Prime"
    position: str = "20"
    channel: str = WIDE_CHANNEL
    quantity: float = 1.0


def _wide_rows() -> list[_Row]:
    """The market cross-section: A, the OTHERS aliases, B, an alias, the zero and 2024.

    Hand-derived current-year totals in the wide category: A = 500+300+600+30 = 1430,
    OTHERS = 250+450 = 700, OTHERS Alias = 700, B = 400+200 = 600,
    Wide Alias = 300+30 = 330, Wide Zero = 0. The two ``competitor=no`` rows use
    their own brands, so counting an exclusion would visibly move a named total,
    and the prior-year rows are scoped out of the calendar-year market totals.
    """
    return [
        # Current year; A's eligible total is exactly 1430.
        _Row("yes", ISO_WEEK_DAYS[2], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide A", 500.0),
        _Row("yes", ISO_WEEK_DAYS[3], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide A", 300.0),
        _Row("yes", ISO_WEEK_DAYS[4], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide A", 600.0),
        _Row("yes", ISO_WEEK_DAYS[5], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide A", 30.0),
        # "OTHERS" is a real source label; the service's synthetic pool has id
        # "others" and exists only when some selection leaves entities out.
        _Row("yes", ISO_WEEK_DAYS[2], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "OTHERS", 250.0),
        _Row("yes", ISO_WEEK_DAYS[6], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "OTHERS", 450.0),
        # The distinct alias, so "OTHERS" cannot silently stand for it.
        _Row("yes", ISO_WEEK_DAYS[7], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "OTHERS Alias", 700.0),
        # B totals 600.
        _Row("yes", ISO_WEEK_DAYS[8], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide B", 400.0),
        _Row("yes", ISO_WEEK_DAYS[9], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide B", 200.0),
        # A same-label/different-entity aliasing probe.
        _Row("yes", ISO_WEEK_DAYS[10], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide Alias", 300.0),
        _Row("yes", ISO_WEEK_DAYS[11], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide Alias", 30.0),
        # The observed zero: eligible rows whose selected rating is zero.
        _Row("yes", ISO_WEEK_DAYS[2], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide Zero", 0.0),
        _Row("yes", ISO_WEEK_DAYS[3], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide Zero", 0.0),
        # Documented exclusions that must never be counted. They use their own
        # brands so a counted exclusion would visibly move a named total.
        _Row("no", ISO_WEEK_DAYS[4], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide Excluded", 900.0),
        _Row("no", ISO_WEEK_DAYS[5], WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide Excluded Zero", 5.0),
        # The observed prior year, so G03 comparable YTD is defined.
        _Row("yes", PRIOR_YEAR_WEEK_DAY, WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide A", 100.0),
        _Row("yes", PRIOR_YEAR_WEEK_DAY, WIDE_AUDIENCE, WIDE_CATEGORY, WIDE_ADVERTISER, "Wide B", 50.0),
    ]


def _geometry_rows() -> list[_Row]:
    """A=500 over 5 ISO weeks, B=800 over 10, one audience and one year only."""
    rows: list[_Row] = []
    first, second = GEOMETRY_POINTS
    for week, share in zip((2, 3, 4, 5, 6), (100.0, 100.0, 100.0, 100.0, 100.0), strict=True):
        rows.append(_Row(
            "yes", ISO_WEEK_DAYS[week], GEOMETRY_AUDIENCE, GEOMETRY_CATEGORY,
            "Geometry Advertiser", first["entity"], share,
        ))
    for week in range(2, 12):
        rows.append(_Row(
            "yes", ISO_WEEK_DAYS[week], GEOMETRY_AUDIENCE, GEOMETRY_CATEGORY,
            "Geometry Advertiser", second["entity"], 80.0,
        ))
    # An ineligible geometry row would break the "500 over 5" identity if counted.
    rows.append(_Row(
        "no", ISO_WEEK_DAYS[2], GEOMETRY_AUDIENCE, GEOMETRY_CATEGORY,
        "Geometry Advertiser", first["entity"], 25.0,
    ))
    return rows


def _paging_labels() -> list[str]:
    """201 eligible labels, always containing the literal ``OTHERS`` and the escapes."""
    fixed = ["OTHERS", *ESCAPED_LABELS]
    generated = [
        f"Paging Label {index:03d}"
        for index in range(1, PAGING_LABEL_COUNT - len(fixed) + 1)
    ]
    labels = [*generated, *fixed]
    assert len(labels) == PAGING_LABEL_COUNT
    assert len(set(labels)) == len(labels)
    return labels


def _paging_rows() -> list[_Row]:
    rows: list[_Row] = []
    for index, label in enumerate(_paging_labels(), start=1):
        rows.append(_Row(
            "yes", ISO_WEEK_DAYS[2], PAGING_AUDIENCE, PAGING_CATEGORY,
            "Paging Advertiser", label, float(index),
        ))
    rows.append(_Row(
        "no", ISO_WEEK_DAYS[2], PAGING_AUDIENCE, PAGING_CATEGORY,
        "Paging Advertiser", "Paging Ineligible", 1_000_000.0,
    ))
    return rows


def _second_year_rows() -> list[_Row]:
    """A second observed year that must not leak into the geometry window."""
    return [
        _Row("yes", PRIOR_YEAR_WEEK_DAY, SECOND_YEAR_AUDIENCE, SECOND_YEAR_CATEGORY,
             "Year Advertiser", "Year Brand", 120.0),
        _Row("yes", date.fromisocalendar(PRIOR_YEAR, 3, 1), SECOND_YEAR_AUDIENCE,
             SECOND_YEAR_CATEGORY, "Year Advertiser", "Year Brand", 80.0),
    ]


def all_rows() -> list[_Row]:
    """All source rows in stable declaration order."""
    return [*_geometry_rows(), *_wide_rows(), *_paging_rows(), *_second_year_rows()]


# --- Formatting -------------------------------------------------------------


def parse_source_date(text: str) -> date:
    """Parse a ``YYYY-MM-DD`` source date exactly as the processor does."""
    return date.fromisoformat(text)


def _decimal(value: float) -> str:
    """Render an integral rating/quantity with the resource's comma decimal separator.

    The processor accepts either form, but a zero rendered as ``0.0`` would keep a
    dot and defeat the "decimal comma" check, so every value is written as
    ``<integer>,0``.
    """
    if value != int(value):
        raise ValueError(f"Ratings must be integral rating units, got {value!r}")
    return f"{int(value)}{DECIMAL_SEPARATOR}{0}"


def _render_row(row: _Row) -> str:
    """Format one row with the exact header order and no quoting ambiguities."""
    if DELIMITER in "".join((row.category, row.advertiser, row.brand, row.channel)):
        raise ValueError("Scenario values may not contain the delimiter")
    values = [
        row.competitor,
        row.day.isoformat(),
        row.audience,
        row.category,
        row.advertiser,
        row.brand,
        _decimal(row.rating),
        _decimal(row.rating),
        _decimal(row.rating),
        _decimal(row.rating),
        _decimal(row.duration),
        row.ad_type,
        row.distribution,
        row.prime_status,
        row.position,
        row.channel,
        _decimal(row.quantity),
    ]
    return DELIMITER.join(values)


def render_csv(rows: list[_Row]) -> bytes:
    """Deterministic UTF-8 CSV body: a header line then LF-terminated records."""
    lines = [DELIMITER.join(THEISS_HEADERS)]
    lines.extend(_render_row(row) for row in rows)
    return ("\n".join(lines) + "\n").encode(ENCODING)


def literal_search(candidates: list[str], search: str) -> list[str]:
    """The expected option page for a literal case-insensitive substring search.

    Mirrors PostgreSQL ``icontains`` with ``autoescape``: ``%``, ``_`` and ``\\``
    in the search text match themselves, never a pattern.
    """
    needle = search.lower()
    return [label for label in sorted(candidates) if needle in label.lower()]


# --- Expected values --------------------------------------------------------


def _eligible_rating_by_category(rows: list[_Row]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for row in rows:
        if row.competitor == "yes":
            totals[row.category] = totals.get(row.category, 0.0) + row.rating
    return dict(sorted(totals.items()))


def _geometry_expected(rows: list[_Row]) -> dict[str, Any]:
    by_entity: dict[str, dict[int, float]] = {}
    for row in rows:
        if row.competitor == "yes" and row.category == GEOMETRY_CATEGORY:
            weeks = by_entity.setdefault(row.brand, {})
            weeks[row.day.isocalendar()[1]] = weeks.get(row.day.isocalendar()[1], 0.0) + row.rating
    points: list[dict[str, Any]] = []
    for entity in sorted(by_entity):
        weekly = by_entity[entity]
        total = sum(weekly.values())
        observed = len(weekly)
        points.append({
            "entity": entity,
            "total_rating": float(total),
            "observed_weeks": observed,
            "aww": total / observed,
        })
    entity_weeks = sum(point["observed_weeks"] for point in points)
    total_rating = sum(point["total_rating"] for point in points)
    return {
        "points": points,
        "centres": {
            "x_center": entity_weeks / len(points),
            "y_center": total_rating / entity_weeks,
            "entity_count": len(points),
            "market_weeks": entity_weeks,
            "market_rating": total_rating,
        },
        "window": {"year": GEOMETRY_YEAR, "category": GEOMETRY_CATEGORY},
    }


def _market_expected(rows: list[_Row]) -> dict[str, Any]:
    """Market entities in the service's rank order: rating desc, ties by C collation.

    G01/G02 are calendar-year charts, so the expected totals are scoped to
    :data:`CURRENT_YEAR`; the prior-year rows exist only so G03 comparable YTD is
    defined and must not be folded in here. ``market_entity_rank`` orders by
    ``sum(measure) DESC, value COLLATE "C"``, so ties break on UTF-8 byte order
    (``OTHERS`` sorts before ``OTHERS Alias``). The synthetic ``others`` row is
    appended last by ``_finalize`` and carries no rating because every named
    entity is selected.
    """
    totals: dict[str, float] = {}
    for row in rows:
        if (
            row.competitor == "yes"
            and row.category == WIDE_CATEGORY
            and row.day.year == CURRENT_YEAR
        ):
            totals[row.brand] = totals.get(row.brand, 0.0) + row.rating
    ordered = sorted(totals.items(), key=lambda item: (-item[1], item[0].encode("utf-8")))
    entities = [
        {
            "id": f"{DashboardQueryGroupKind.BRAND.value}:{label}",
            "kind": DashboardQueryGroupKind.BRAND.value,
            "label": label,
            # A real known zero is a present value, never an unavailable reason.
            "value": total,
            "reason": None,
            "observed_zero": total == 0,
        }
        for label, total in ordered
    ]
    entities.append({
        "id": "others",
        "kind": DashboardQueryGroupKind.OTHERS.value,
        "label": "OTHERS",
        "value": 0.0,
        "reason": None,
        "observed_zero": False,
    })
    years = sorted({row.day.year for row in rows if row.category == WIDE_CATEGORY})
    return {
        "category": WIDE_CATEGORY,
        "entities": entities,
        "visible_row_count": len(ordered),
        "others_rating": 0.0,
        "synthetic_others_present": True,
        "rank_tiebreak": "c_collation",
        "calendar_years": [
            {"year": year, "role": "current" if year == CURRENT_YEAR else "prior"}
            for year in years
        ],
    }


def _paging_expected(rows: list[_Row]) -> dict[str, Any]:
    labels = sorted({
        row.brand for row in rows
        if row.competitor == "yes" and row.category == PAGING_CATEGORY
    })
    return {
        "category": PAGING_CATEGORY,
        "total_count": len(labels),
        "labels": labels,
        "pages_required": -(-len(labels) // MAX_OPTION_PAGE_LIMIT),
        "page_limit": MAX_OPTION_PAGE_LIMIT,
    }


def _search_expected(rows: list[_Row]) -> dict[str, list[str]]:
    labels = sorted({
        row.brand for row in rows
        if row.competitor == "yes" and row.category == PAGING_CATEGORY
    })
    return {query: literal_search(labels, query) for query in SEARCH_QUERIES}


def _counts(rows: list[_Row]) -> dict[str, int]:
    """Eligible/ineligible row counts and the per-scenario fact counts."""
    eligible = [row for row in rows if row.competitor == "yes"]
    by_category = {
        category: sum(1 for row in eligible if row.category == category)
        for category in (WIDE_CATEGORY, GEOMETRY_CATEGORY, PAGING_CATEGORY, SECOND_YEAR_CATEGORY)
    }
    return {
        "source_rows": len(rows),
        "eligible_source_rows": len(eligible),
        "ineligible_source_rows": len(rows) - len(eligible),
        "geometry_eligible_rows": by_category[GEOMETRY_CATEGORY],
        "wide_eligible_rows": by_category[WIDE_CATEGORY],
        "paging_eligible_rows": by_category[PAGING_CATEGORY],
        "second_year_eligible_rows": by_category[SECOND_YEAR_CATEGORY],
        # The geometry scatter counts one fact per eligible geometry row.
        "geometry_facts": by_category[GEOMETRY_CATEGORY],
        # The wide market counts one fact per eligible wide row in the current year.
        "market_facts": sum(
            1 for row in eligible
            if row.category == WIDE_CATEGORY and row.day.year == CURRENT_YEAR
        ),
    }


# --- Fingerprints and overrides --------------------------------------------


def _overridden_definition(overrides_dir: Path) -> DashboardPackageDefinition:
    """Overlay exactly the four owned files over the packaged trusted definition."""
    document = load_dashboard_package("theiss").model_dump(mode="json")
    for role in OVERRIDE_ROLES:
        document[role] = json.loads((overrides_dir / f"{role}.json").read_text(ENCODING))
    return DashboardPackageDefinition.model_validate_json(json.dumps(document))


def _fingerprints(overrides_dir: Path) -> dict[str, Any]:
    packaged = definition_fingerprints(load_dashboard_package("theiss"))
    overridden = definition_fingerprints(_overridden_definition(overrides_dir))
    return {
        "packaged": list(packaged),
        "overridden": list(overridden),
        "data_preserved": packaged[1] == overridden[1],
    }


def _trusted_fixture_dir() -> Path:
    """The trusted DV2 design fixture, resolved beside this module."""
    return Path(__file__).parent / "fixtures" / "theiss_design_v2"


def _copy_overrides(target: Path) -> None:
    """Copy the trusted fixture byte for byte; never re-derive it."""
    target.mkdir(parents=True, exist_ok=True)
    for role in OVERRIDE_ROLES:
        shutil.copyfile(_trusted_fixture_dir() / f"{role}.json", target / f"{role}.json")


# --- Public entry point -----------------------------------------------------


def _validate_destination(root: Path) -> Path:
    """Require an explicit absolute directory that is not the repository or a parent.

    The contract forbids writing anywhere but an owned output directory, so a
    destination that contains (or is contained by) the repository root is refused
    before anything is created.
    """
    if not root.is_absolute():
        raise ValueError(
            "generate_live_fixture requires an explicit absolute owned directory"
        )
    resolved = root.resolve()
    if resolved == Path(resolved.anchor):
        raise ValueError("Refusing to write the fixture at the filesystem root")
    repository = Path(__file__).resolve().parents[2]
    if resolved == repository or resolved in repository.parents:
        raise ValueError(
            "Refusing to write the fixture into the repository or one of its parents"
        )
    return resolved


def _serialize_manifest(manifest: dict[str, Any]) -> bytes:
    """Stable JSON bytes: sorted keys, fixed indentation, UTF-8, trailing newline."""
    text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode(ENCODING)


def bind_generation(manifest_bytes: bytes, generation: dict[str, Any]) -> bytes:
    """Return manifest bytes bound to ``generation`` (used before the first probe).

    The 002 manifest describes the data; the generation is a property of the
    target that published it, so it is bound by the operator and never guessed.
    The probe imports this helper, so the fixture owns the one binding format.
    """
    document = json.loads(manifest_bytes)
    document["generation"] = dict(generation)
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode(ENCODING)


def generate_live_fixture(root: Path) -> LiveFixture:
    """Write the CSV, the expected-value manifest and the four overrides.

    ``root`` must be an absolute directory the caller owns; it is created when
    missing and is the only location this function writes to.
    """
    owned = _validate_destination(Path(root))
    owned.mkdir(parents=True, exist_ok=True)

    rows = all_rows()
    csv_bytes = render_csv(rows)
    csv_path = owned / CSV_NAME
    csv_path.write_bytes(csv_bytes)

    overrides_dir = owned / OVERRIDES_DIRNAME
    _copy_overrides(overrides_dir)

    dates = sorted(row.day for row in rows)
    manifest: dict[str, Any] = {
        "schema": MANIFEST_SCHEMA,
        "seed": DATASET_SEED,
        "date_from": dates[0].isoformat(),
        "date_to": dates[-1].isoformat(),
        "csv": {
            "path": CSV_NAME,
            "delimiter": DELIMITER,
            "encoding": ENCODING,
            "decimal_separator": DECIMAL_SEPARATOR,
            "headers": list(THEISS_HEADERS),
            "sha256": hashlib.sha256(csv_bytes).hexdigest(),
        },
        "audiences": sorted(PUBLIC_AUDIENCE),
        "categories": sorted({row.category for row in rows}),
        "measures": list(FIXED_MEASURES),
        "eligibility": {"field": "Competitor", "accepted": "yes", "rejected": "no"},
        "years": {"current": CURRENT_YEAR, "prior": PRIOR_YEAR, "geometry": GEOMETRY_YEAR},
        "counts": _counts(rows),
        "expected": {
            "rating_units_by_category": _eligible_rating_by_category(rows),
            "geometry": _geometry_expected(rows),
            "market": _market_expected(rows),
            "paging": _paging_expected(rows),
            "search": _search_expected(rows),
            "second_year": {"observed_year": SECOND_YEAR, "category": SECOND_YEAR_CATEGORY},
        },
        "overrides": [f"{role}.json" for role in OVERRIDE_ROLES],
        "inherited_roles": list(INHERITED_ROLES),
        "fingerprints": _fingerprints(overrides_dir),
        "budget": _budget_contract(),
    }
    manifest_bytes = _serialize_manifest(manifest)
    manifest_path = owned / MANIFEST_NAME
    manifest_path.write_bytes(manifest_bytes)

    logger.info(
        "Generated DV2 live fixture at %s: %d source rows, csv sha256 %s",
        owned,
        len(rows),
        manifest["csv"]["sha256"],
    )
    return LiveFixture(
        root=owned,
        csv_path=csv_path,
        manifest_path=manifest_path,
        overrides_dir=overrides_dir,
        override_roles=OVERRIDE_ROLES,
        delimiter=DELIMITER,
        encoding=ENCODING,
        csv_bytes=csv_bytes,
        manifest_bytes=manifest_bytes,
        manifest=manifest,
        csv_sha256=manifest["csv"]["sha256"],
        manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
    )


# --- Presentation-handoff staging (task 074) --------------------------------
# ``theiss_v2_live_fixture`` first landed in this commit; the packaged resource
# it loaded there (V1 presentation over retained data) is the frozen V1 half of
# the handoff. The current worktree and the installed package both carry the
# shipped V2 presentation, so the operator supplies the frozen V1 tree explicitly
# from that revision (a git worktree of it, or a directory/zip exported from it).
FROZEN_V1_REVISION = "95a1152d25fef2819058d146630e1d0f428d959e"
V1_RESOURCE_DIR = "src/mkobi/dashboard_packages/theiss"
RESOURCE_FILENAMES: tuple[str, ...] = (
    "manifest.json",
    "charts.json",
    "filters.json",
    "layout.json",
    "processing.json",
    "metrics.json",
)
V1_STAGE_DIRNAME = "v1_resource"
V2_STAGE_DIRNAME = "v2_resource"
SUPPORTED_V1_SOURCE_SUFFIXES: tuple[str, ...] = (".zip",)

# The probe consumes a manifest bound to one generation and refuses one that is
# not; the published fixture copy stays the 002 manifest byte for byte.
PROBE_MANIFEST_NAME = "probe.manifest.json"
PUBLISHED_MANIFEST_NAME = MANIFEST_NAME

# The three dashboards the probe binds. The primary names the dashboard the run
# provisions and publishes; the V1 binding is the retained resource; the
# low-budget target already publishes the fixture on the second origin.
ROLE_PRIMARY = "primary"
ROLE_V1 = "v1_retained"
ROLE_LOW_BUDGET = "low_budget"
DASHBOARD_ROLES: tuple[str, ...] = (ROLE_PRIMARY, ROLE_V1, ROLE_LOW_BUDGET)

# The chart sets the independent-budget check reads: the market scope and the
# structure scope, then both together. They are the packaged V2 definition's own
# charts; the aggregate read of all eleven is what must trip the total budget.
MARKET_CHART_IDS: tuple[str, ...] = (
    "annual-brand-volume",
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
)
STRUCTURE_CHART_IDS: tuple[str, ...] = (
    "duration-mix",
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "position-mix",
    "channel-mix",
    "weekly-weight-scatter",
)

GENERATION_ENV = "MKOBI_GENERATION"
HANDOFF_SCHEMA = "mkobi.theiss.v2.presentation-handoff/v1"


@dataclass(frozen=True)
class ResourceStage:
    """One staged resource tree, its origin and its definition/data identity."""

    name: str
    source: str
    files: tuple[Path, ...]
    definition_fingerprint: str
    data_fingerprint: str


@dataclass(frozen=True)
class RowBudget:
    """The row-budget interval the fixture's own charts occupy.

    ``max_rows_total`` bounds a whole response, ``max_rows_per_graph`` one chart.
    ``chart_counts`` records the rows each expected chart contributes on
    ``max_rows_total``; the handoff's bulk read exceeds the total and no single
    chart exceeds the per-graph bound.
    """

    max_rows_total: int
    max_rows_per_graph: int
    chart_counts: dict[str, int]

    @property
    def chart_upper_bound(self) -> int:
        """No single expected chart can occupy more rows than the total budget."""
        return self.max_rows_total

    def exceeds_total(self, chart_count: int) -> bool:
        """Whether one read of ``chart_count`` charts must trip ``output_limit_reached``."""
        return (
            chart_count * self.max_rows_per_graph > self.max_rows_total
            and all(self.chart_counts.values())
        )


@dataclass(frozen=True)
class LocalDashboard:
    """One staged dashboard, described by values a live operator supplies."""

    role: str
    base_url_env: str
    dashboard_id_env: str
    username_env: str
    password_env: str
    package_applied: bool
    publishes_fixture: bool
    generation: dict[str, Any] | None


@dataclass(frozen=True)
class DashboardBinding:
    """The three dashboard roles, their independent origins and generations."""

    origin_env: str
    low_budget_origin_env: str
    dashboards: dict[str, LocalDashboard]
    generation: dict[str, Any]


@dataclass(frozen=True)
class PresentationHandoff:
    """A staged presentation fixture the probe invocation can be repeated from."""

    root: Path
    manifest_path: Path
    csv_path: Path
    published_manifest_path: Path
    v1: ResourceStage
    v2: ResourceStage
    probe_preconditions: Path
    runbook_path: Path
    handoff_path: Path
    binding: DashboardBinding
    budget: RowBudget
    csv_sha256: str
    handoff_bytes: bytes

    @property
    def fingerprints_agree(self) -> bool:
        """The presentation change preserves the retained-data contract."""
        return self.v1.data_fingerprint == self.v2.data_fingerprint

    @property
    def definition_fingerprints_differ(self) -> bool:
        """The V1 and V2 presentations are one distinct definition each."""
        return self.v1.definition_fingerprint != self.v2.definition_fingerprint


def _budget_contract() -> dict[str, Any]:
    """The row-budget interval the fixture's own charts occupy.

    The bounds are the packaged ``DataSettings`` defaults the API and the
    low-budget origin both read (``DATA__MAX_ROWS_TOTAL`` /
    ``DATA__MAX_ROWS_PER_GRAPH``); the chart rows are the fixture's own, so the
    interval is derived here instead of being guessed by an operator. The
    low-budget origin is configured with a total strictly below
    ``max_rows_total``, and no single expected chart may exceed one per-graph
    budget, or a scoped read would trip the limit the combined read proves.
    """
    contract = RowBudget(
        max_rows_total=DataSettings().max_rows_total,
        max_rows_per_graph=DataSettings().max_rows_per_graph,
        chart_counts={
            "market": len(_market_expected(all_rows())["entities"]),
            "paging": PAGING_LABEL_COUNT,
            "geometry_points": len(GEOMETRY_POINTS),
        },
    )
    if any(count > contract.max_rows_per_graph for count in contract.chart_counts.values()):
        raise ValueError(
            "A fixture chart needs more rows than one per-graph budget; the "
            "independent-budget check could not distinguish the two scopes"
        )
    return {
        "max_rows_total": contract.max_rows_total,
        "max_rows_per_graph": contract.max_rows_per_graph,
        "chart_rows": dict(contract.chart_counts),
        "per_graph_upper_bound": contract.chart_upper_bound,
        "bulk_chart_count": len((*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS)),
        "bulk_read_exceeds_total": contract.exceeds_total(
            len((*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS))
        ),
        "env": {
            "max_rows_total": "DATA__MAX_ROWS_TOTAL",
            "max_rows_per_graph": "DATA__MAX_ROWS_PER_GRAPH",
        },
    }



def read_frozen_v1(source: Path) -> dict[str, bytes]:
    """Read the six frozen V1 resource files from an operator-supplied tree.

    ``source`` is either a directory exported from
    :data:`FROZEN_V1_REVISION` (the resource files directly, or the
    ``src/mkobi/dashboard_packages/theiss`` layout) or a zip of one. The reader
    never falls back to the current worktree: a missing file is a configuration
    error, so a V2 file can never stand in for the frozen V1 one.
    """
    source = Path(source).resolve()
    if source.is_dir():
        for candidate in (source, source / V1_RESOURCE_DIR):
            if all((candidate / name).is_file() for name in RESOURCE_FILENAMES):
                return {name: (candidate / name).read_bytes() for name in RESOURCE_FILENAMES}
        raise ValueError(
            f"{source} does not carry the frozen V1 resource "
            f"({', '.join(RESOURCE_FILENAMES)})"
        )
    if source.suffix.lower() in SUPPORTED_V1_SOURCE_SUFFIXES and source.is_file():
        import zipfile

        with zipfile.ZipFile(source) as archive:
            names = {Path(info.filename).name: info for info in archive.infolist()
                     if not info.is_dir()}
            missing = [name for name in RESOURCE_FILENAMES if name not in names]
            if missing:
                raise ValueError(
                    f"{source} does not carry the frozen V1 resource: missing "
                    + ", ".join(missing)
                )
            return {name: archive.read(names[name]) for name in RESOURCE_FILENAMES}
    raise ValueError(
        f"{source} is not a directory or a supported archive "
        f"({', '.join(SUPPORTED_V1_SOURCE_SUFFIXES)}) of the frozen V1 resource"
    )


def _resource_definition(root: Path) -> DashboardPackageDefinition:
    """Validate one staged resource tree exactly as the trusted registry does.

    The definition model is strict and the trusted registry loads from JSON
    text, so this mirrors :func:`mkobi.dashboard_packages.registry.load_dashboard_package`
    against the staged directory instead of re-implementing validation.
    """
    from mkobi.dashboard_packages.models import DashboardPackageManifest

    manifest = DashboardPackageManifest.model_validate_json(
        (root / "manifest.json").read_text(ENCODING)
    )
    documents: dict[str, object] = {"manifest": manifest.model_dump(mode="json")}
    for role in ("processing", "metrics", "charts", "filters", "layout"):
        documents[role] = json.loads((root / f"{role}.json").read_text(ENCODING))
    return DashboardPackageDefinition.model_validate_json(json.dumps(documents))


def _stage_resource(target: Path, name: str, source: str,
                    files: dict[str, bytes]) -> ResourceStage:
    """Write the six resource files under ``target`` and fingerprint them."""
    target.mkdir(parents=True, exist_ok=True)
    for filename, payload in files.items():
        (target / filename).write_bytes(payload)
    written = tuple(target / filename for filename in RESOURCE_FILENAMES)
    fingerprints = definition_fingerprints(_resource_definition(target))
    return ResourceStage(
        name=name,
        source=source,
        files=written,
        definition_fingerprint=fingerprints[0],
        data_fingerprint=fingerprints[1],
    )


def _handoff_document(
    *, workspace: Path, live: LiveFixture, v1: ResourceStage, v2: ResourceStage,
    binding: DashboardBinding, budget: RowBudget,
) -> dict[str, Any]:
    """The repeatable manifest: exact candidates, roles, generations and budget."""
    return {
        "schema": HANDOFF_SCHEMA,
        "workspace": str(workspace),
        "fixture": {
            "manifest": str(live.manifest_path),
            "csv": str(live.csv_path),
            "csv_sha256": live.csv_sha256,
            "manifest_sha256": live.manifest_sha256,
        },
        "resources": {
            "v1": {
                "revision": FROZEN_V1_REVISION,
                "source": v1.source,
                "directory": str(workspace / V1_STAGE_DIRNAME),
                "definition_fingerprint": v1.definition_fingerprint,
                "data_fingerprint": v1.data_fingerprint,
                "files": [path.name for path in v1.files],
            },
            "v2": {
                "source": v2.source,
                "directory": str(workspace / V2_STAGE_DIRNAME),
                "definition_fingerprint": v2.definition_fingerprint,
                "data_fingerprint": v2.data_fingerprint,
                "files": [path.name for path in v2.files],
            },
            "retained_data_fingerprints_agree": v1.data_fingerprint == v2.data_fingerprint,
            "definition_fingerprints_differ": (
                v1.definition_fingerprint != v2.definition_fingerprint
            ),
        },
        "dashboards": [
            {
                "role": dashboard.role,
                "origin_env": dashboard.base_url_env,
                "dashboard_id_env": dashboard.dashboard_id_env,
                "username_env": dashboard.username_env,
                "password_env": dashboard.password_env,
                "package_applied": dashboard.package_applied,
                "publishes_fixture": dashboard.publishes_fixture,
                "generation": dashboard.generation,
            }
            for dashboard in (binding.dashboards[role] for role in DASHBOARD_ROLES)
        ],
        "generation": binding.generation,
        "budget": _budget_document(budget),
    }


def _budget_document(budget: RowBudget) -> dict[str, Any]:
    return {
        "max_rows_total": budget.max_rows_total,
        "max_rows_per_graph": budget.max_rows_per_graph,
        "chart_rows": dict(budget.chart_counts),
        "per_graph_upper_bound": budget.chart_upper_bound,
        "bulk_read_exceeds_total": budget.exceeds_total(
            len((*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS))
        ),
        "env": {"max_rows_total": "DATA__MAX_ROWS_TOTAL",
                "max_rows_per_graph": "DATA__MAX_ROWS_PER_GRAPH"},
    }


def _preconditions_document(
    *, binding: DashboardBinding, budget: RowBudget, v1: ResourceStage, v2: ResourceStage,
) -> dict[str, Any]:
    """Before-write expectations: what each target must report and must not hold."""
    return {
        "schema": HANDOFF_SCHEMA,
        "origins": {
            "primary": binding.origin_env,
            "secondary": binding.low_budget_origin_env,
        },
        "distinct_origins": binding.origin_env != binding.low_budget_origin_env,
        "dashboards": {
            role: {
                "origin_env": dashboard.base_url_env,
                "dashboard_id_env": dashboard.dashboard_id_env,
                "expect_package_applied": dashboard.package_applied,
                "expect_publishes_fixture": dashboard.publishes_fixture,
                "expect_generation": dashboard.generation,
                "expect_empty": (
                    not dashboard.publishes_fixture
                    and (dashboard.generation or {}).get("published_revision") is None
                ),
            }
            for role, dashboard in binding.dashboards.items()
        },
        "generation": binding.generation,
        "definition_revision": binding.generation["definition_revision"],
        "retained_data": {
            "v1_data_fingerprint": v1.data_fingerprint,
            "v2_data_fingerprint": v2.data_fingerprint,
            "agree": v1.data_fingerprint == v2.data_fingerprint,
            "v1_definition_fingerprint": v1.definition_fingerprint,
            "v2_definition_fingerprint": v2.definition_fingerprint,
            "differ": v1.definition_fingerprint != v2.definition_fingerprint,
        },
        "budget": _budget_document(budget),
    }


def _base_url_env(role: str) -> str:
    return {
        ROLE_PRIMARY: "MKOBI_DV2_BASE_URL",
        ROLE_V1: "MKOBI_DV2_BASE_URL",
        ROLE_LOW_BUDGET: "MKOBI_DV2_LOW_BUDGET_BASE_URL",
    }[role]


def _dashboard_id_env(role: str) -> str:
    return {
        ROLE_PRIMARY: "MKOBI_DV2_DASHBOARD_ID",
        ROLE_V1: "MKOBI_DV2_V1_DASHBOARD_ID",
        ROLE_LOW_BUDGET: "MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID",
    }[role]


def _credential_env(role: str) -> tuple[str, str]:
    prefix = "MKOBI_DV2_LOW_BUDGET" if role == ROLE_LOW_BUDGET else "MKOBI_DV2"
    return f"{prefix}_USERNAME", f"{prefix}_PASSWORD"


def _dashboard_binding(generation: dict[str, Any]) -> DashboardBinding:
    """The three roles bound to their origins, with independent generations.

    The primary is an empty, already-provisioned target the probe fills with the
    fixture's one public revision. The V1 binding is the *retained* binding of a
    separate dashboard: the fixture generation is recorded for the V2 data, but
    ``published_revision`` stays ``None`` because that dashboard is never
    (re)published by this handoff — it reads under the V2 definition. The
    low-budget target already publishes the fixture generation and is read-only.
    """
    empty = {"published_revision": None,
             "reset_epoch": generation["reset_epoch"],
             "definition_revision": generation["definition_revision"],
             "fingerprint": generation["fingerprint"]}
    dashboards: dict[str, LocalDashboard] = {}
    for role, publishes in ((ROLE_PRIMARY, False), (ROLE_V1, False), (ROLE_LOW_BUDGET, True)):
        username_env, password_env = _credential_env(role)
        dashboards[role] = LocalDashboard(
            role=role,
            base_url_env=_base_url_env(role),
            dashboard_id_env=_dashboard_id_env(role),
            username_env=username_env,
            password_env=password_env,
            package_applied=True,
            publishes_fixture=publishes,
            generation=dict(generation) if publishes else dict(empty),
        )
    return DashboardBinding(
        origin_env=_base_url_env(ROLE_PRIMARY),
        low_budget_origin_env=_base_url_env(ROLE_LOW_BUDGET),
        dashboards=dashboards,
        generation=dict(generation),
    )


def _render_runbook(*, handoff: PresentationHandoff) -> str:
    """The handoff runbook an operator (or Codex) follows before the probe."""
    v1, v2, budget = handoff.v1, handoff.v2, handoff.budget
    packaged = definition_fingerprints(load_dashboard_package("theiss"))
    lines = [
        "# DV2 presentation handoff (task 074)",
        "",
        "Deterministic preparation of the V1/V2 presentation fixture. Live browser",
        "acceptance is Codex's; this runbook ends at the probe invocation.",
        "",
        "## What was staged",
        "",
        f"- frozen V1 resource: `{V1_RESOURCE_DIR}` at `{FROZEN_V1_REVISION}` "
        f"-> `{V1_STAGE_DIRNAME}/`",
        f"- shipped V2 resource: the packaged resource at the worktree top "
        f"-> `{V2_STAGE_DIRNAME}/`",
        f"- published fixture manifest: `{handoff.published_manifest_path.name}` "
        "(the 002 manifest byte for byte)",
        f"- probe manifest (generation-bound): `{handoff.manifest_path.name}`",
        f"- fixture CSV: `{handoff.csv_path.name}` (sha256 `{handoff.csv_sha256}`)",
        "",
        "## Verified identities (before any write)",
        "",
        f"- V1 definition fingerprint: `{v1.definition_fingerprint}`",
        f"- V2 definition fingerprint: `{v2.definition_fingerprint}` "
        f"(differ: {handoff.definition_fingerprints_differ})",
        f"- V1 retained-data fingerprint: `{v1.data_fingerprint}`",
        f"- V2 retained-data fingerprint: `{v2.data_fingerprint}` "
        f"(agree: {handoff.fingerprints_agree})",
        f"- packaged (V2) definition fingerprint: `{packaged[0]}`",
        f"- V1 differs from the packaged resource: "
        f"{v1.definition_fingerprint != packaged[0]}",
        "",
        "## Row budget (from the fixture manifest, never guessed)",
        "",
        f"- `DATA__MAX_ROWS_TOTAL` (primary default): {budget.max_rows_total}",
        f"- `DATA__MAX_ROWS_PER_GRAPH` (primary default): {budget.max_rows_per_graph}",
        f"- per-chart rows: {json.dumps(budget.chart_counts, sort_keys=True)}",
        f"- low-budget target: `DATA__MAX_ROWS_TOTAL` must be strictly below "
        f"{budget.max_rows_total} and above every single chart count; "
        f"`DATA__MAX_ROWS_PER_GRAPH` must admit the largest chart "
        f"({max(budget.chart_counts.values(), default=0)} rows).",
        "",
        "## Isolated setup and handoff",
        "",
        "1. Create two isolated, separately configured APIs. Both must serve loopback",
        "   or container hosts (`127.0.0.1`, `localhost`, `test-app`, `app`,",
        "   `mkobi-test`, `testserver`) — an alias is refused before any request.",
        "2. On the primary origin create the *primary* empty target (the package",
        "   applied, nothing published) and keep its UUID: the probe provisions it,",
        "   uploads the CSV and finalizes exactly one batch.",
        "3. On the primary origin create the *retained V1 binding* dashboard and serve",
        f"   it `{V1_STAGE_DIRNAME}/`. It is never published by this handoff: the",
        "   probe only reads it under the V2 definition, without V2 scope fields.",
        "4. On the low-budget origin create one dashboard already publishing the",
        f"   fixture, served with `{V2_STAGE_DIRNAME}/` and the small row budget, and",
        "   **publish the fixture to it before the probe** (the probe's second phase",
        "   is read-only).",
        "5. Export the `MKOBI_DV2_*` names listed in `probe_preconditions.json`; keep",
        "   every credential in the environment only. A credential is never written",
        "   to the workspace, the manifest, the runbook or the probe evidence.",
        "",
        "## Re-staging the frozen V1 resource",
        "",
        "The V1 resource is the one packaged at the fixture's own revision, not the",
        "current one. A byte-exact export of it is committed as",
        "`tests/dashboard_packages/fixtures/theiss_frozen_v1/`; alternatively export",
        "it yourself from a checkout and re-run preparation:",
        "",
        "```",
        f"git archive {FROZEN_V1_REVISION} {V1_RESOURCE_DIR} > frozen-v1.zip",
        "python -m tests.dashboard_packages.theiss_v2_live_fixture \\",
        "  --workspace /abs/owned/workspace \\",
        "  --frozen-v1 /abs/frozen-v1.zip",
        "```",
        "",
        "## Probe invocation",
        "",
        "```",
        "python -m tests.dashboard_packages.theiss_v2_live_checks",
        "  --base-url $MKOBI_DV2_BASE_URL",
        "  --dashboard-id $MKOBI_DV2_DASHBOARD_ID",
        f"  --manifest {handoff.manifest_path}",
        f"  --csv {handoff.csv_path}",
        "  --timeout 120",
        "```",
        "",
        "Before the first write the probe refuses a missing variable, an aliased",
        "low-budget origin, a manifest not bound to the recorded generation and CSV",
        "bytes that are not the manifest's. Before any handoff is staged,",
        "`probe_preconditions.json` is checked here: distinct origins, one generation,",
        "the empty primary, the published low-budget target, agreeing retained-data",
        "fingerprints, differing definition fingerprints and the fixture budget.",
        "",
    ]
    return "\n".join(lines)

def _normalize_generation(generation: dict[str, Any] | None) -> dict[str, Any]:
    """Validate the run's generation binding, reading ``MKOBI_GENERATION`` if omitted.

    The generation is a property of the targets that published the fixture, so it
    is recorded by the operator and never guessed. ``published_revision`` must be
    a real publication; the probe refuses a manifest without one.
    """
    raw = generation
    if raw is None:
        text = os.environ.get(GENERATION_ENV, "").strip()
        if not text:
            raise ValueError(
                f"Pass generation= or set {GENERATION_ENV} to a JSON object with "
                "published_revision, reset_epoch, definition_revision and fingerprint"
            )
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{GENERATION_ENV} is not valid JSON") from exc
    if not isinstance(raw, dict):
        raise ValueError("Generation must be a JSON object")
    missing = [
        key for key in ("published_revision", "reset_epoch", "definition_revision", "fingerprint")
        if key not in raw
    ]
    if missing:
        raise ValueError("Generation is missing: " + ", ".join(missing))
    published = raw["published_revision"]
    if not isinstance(published, int) or isinstance(published, bool) or published < 1:
        raise ValueError("Generation published_revision must be a published revision (>= 1)")
    for key in ("reset_epoch", "definition_revision"):
        if not isinstance(raw[key], int) or isinstance(raw[key], bool):
            raise ValueError(f"Generation {key} must be an integer")
    fingerprint = str(raw["fingerprint"]).strip().lower()
    if len(fingerprint) != 64 or any(char not in string.hexdigits for char in fingerprint):
        raise ValueError("Generation fingerprint must be a 64-character hex digest")
    return {
        "published_revision": published,
        "reset_epoch": raw["reset_epoch"],
        "definition_revision": raw["definition_revision"],
        "fingerprint": fingerprint,
    }


def _preconditions_problems(
    document: dict[str, Any], manifest: dict[str, Any],
) -> list[str]:
    """Every way the declared handoff fails before a single write.

    The check is pure: it compares the handoff against the fixture manifest (the
    agreeing retained-data fingerprint and the row-budget interval the manifest
    records) and against the probe's own two-origin contract, so an operator gets
    one typed list of problems instead of a probe that fails midway.
    """
    problems: list[str] = []
    if document.get("schema") != HANDOFF_SCHEMA:
        problems.append(f"schema must be {HANDOFF_SCHEMA}")
    if document.get("distinct_origins") is not True:
        problems.append("the primary and low-budget origins must be distinct")
    dashboards = document.get("dashboards")
    if not isinstance(dashboards, dict) or set(dashboards) != set(DASHBOARD_ROLES):
        problems.append("exactly the three dashboard roles must be declared")
        return problems
    if dashboards[ROLE_PRIMARY].get("expect_empty") is not True:
        problems.append("the primary target must be empty for the probe's publication")
    if dashboards[ROLE_LOW_BUDGET].get("expect_publishes_fixture") is not True:
        problems.append("the low-budget target must already publish the fixture")
    if not dashboards[ROLE_LOW_BUDGET].get("expect_generation"):
        problems.append("the low-budget target must record its published generation")
    retained = document.get("retained_data") or {}
    manifest_fingerprints = manifest.get("fingerprints") or {}
    overridden = (manifest_fingerprints.get("overridden") or [""])[0]
    if retained.get("agree") is not True:
        problems.append("the retained-data fingerprints must agree")
    if retained.get("differ") is not True:
        problems.append("the definition fingerprints must differ")
    if overridden and retained.get("v2_definition_fingerprint") != overridden:
        problems.append(
            "the V2 definition fingerprint must be the fixture's overridden definition"
        )
    declared_budget = document.get("budget") or {}
    fixture_budget = manifest.get("budget") or {}
    for key in ("max_rows_total", "max_rows_per_graph", "chart_rows",
                "bulk_read_exceeds_total"):
        if declared_budget.get(key) != fixture_budget.get(key):
            problems.append(f"row-budget {key} must come from the fixture manifest")
    max_total = fixture_budget.get("max_rows_total")
    per_graph = fixture_budget.get("max_rows_per_graph")
    chart_rows = fixture_budget.get("chart_rows") or {}
    if isinstance(max_total, int) and isinstance(per_graph, int):
        if max_total <= 0 or per_graph <= 0 or per_graph >= max_total:
            problems.append("the fixture's row-budget interval is not a bounded total")
        if chart_rows and max(chart_rows.values()) > per_graph:
            problems.append("a fixture chart exceeds one per-graph budget")
        if len((*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS)) * per_graph <= max_total:
            problems.append("the bulk read cannot exceed the fixture's total budget")
    return problems


def prepare_presentation_fixture(
    workspace: Path,
    frozen_v1: Path,
    *,
    generation: dict[str, Any] | None = None,
) -> PresentationHandoff:
    """Stage the frozen V1 resource, the shipped V2 resource and the fixture.

    ``workspace`` must be an absolute directory the operator owns; it is the only
    location this function writes to and no credential is accepted or recorded:
    the handoff names credential *variables*, never values. The handoff binds the
    secondary (published) origin and the primary (empty) role explicitly.

    ``frozen_v1`` is the operator-supplied frozen V1 resource: a directory or zip
    exported from :data:`FROZEN_V1_REVISION` (see :func:`read_frozen_v1`). The
    shipped V2 resource is the packaged ``theiss`` resource of this checkout.

    ``generation`` binds the run: ``published_revision`` (>= 1),
    ``reset_epoch``, ``definition_revision`` and ``fingerprint``. Omitted, the
    values of the ``MKOBI_GENERATION`` JSON object are used.
    """
    owned = _validate_destination(Path(workspace))
    owned.mkdir(parents=True, exist_ok=True)

    repository = Path(__file__).resolve().parents[2]
    v1_source = Path(frozen_v1).resolve()
    if v1_source == repository or v1_source.is_relative_to(repository / V1_RESOURCE_DIR):
        raise ValueError(
            "The frozen V1 resource must not be the shipped packaged resource; "
            f"export {FROZEN_V1_REVISION} into an operator-owned directory"
        )
    v1 = _stage_resource(
        owned / V1_STAGE_DIRNAME, "v1", str(v1_source), read_frozen_v1(v1_source),
    )
    v2_files = {
        filename: (repository / V1_RESOURCE_DIR / filename).read_bytes()
        for filename in RESOURCE_FILENAMES
    }
    v2 = _stage_resource(owned / V2_STAGE_DIRNAME, "v2", "packaged", v2_files)

    if v1.data_fingerprint != v2.data_fingerprint:
        raise ValueError(
            "The frozen V1 and shipped V2 resources do not share the retained-data "
            "fingerprint; the presentation change must not move retained data"
        )
    if v1.definition_fingerprint == v2.definition_fingerprint:
        raise ValueError("The V1 and V2 presentation definitions are identical")

    live = generate_live_fixture(owned / "fixture")
    if definition_fingerprints(_overridden_definition(live.overrides_dir))[0] != (
        v2.definition_fingerprint
    ):
        raise ValueError("The generated overrides do not reproduce the shipped V2 presentation")

    binding = _dashboard_binding(_normalize_generation(generation))
    budget = RowBudget(
        max_rows_total=live.manifest["budget"]["max_rows_total"],
        max_rows_per_graph=live.manifest["budget"]["max_rows_per_graph"],
        chart_counts=dict(live.manifest["budget"]["chart_rows"]),
    )

    # The probe's constrained manifest is the fixture's exact bytes with only its
    # ``expected_generation`` field bound; the published fixture copy keeps the
    # 002 manifest byte for byte (fingerprints and all), so both are written.
    published_manifest = owned / PUBLISHED_MANIFEST_NAME
    published_manifest.write_bytes(live.manifest_bytes)
    probe_manifest = owned / PROBE_MANIFEST_NAME
    probe_manifest.write_bytes(bind_generation(live.manifest_bytes, binding.generation))

    handoff_path = owned / "handoff.json"
    handoff_bytes = _serialize_manifest(_handoff_document(
        workspace=owned, live=live, v1=v1, v2=v2, binding=binding, budget=budget,
    ))
    handoff_path.write_bytes(handoff_bytes)
    conditions_path = owned / "probe_preconditions.json"
    conditions_path.write_bytes(_serialize_manifest(
        _preconditions_document(binding=binding, budget=budget, v1=v1, v2=v2)
    ))
    problems = _preconditions_problems(
        json.loads(conditions_path.read_text(ENCODING)), live.manifest,
    )
    if problems:
        raise ValueError("The staged handoff is not verifiable: " + "; ".join(problems))

    staging = PresentationHandoff(
        root=owned,
        manifest_path=probe_manifest,
        csv_path=live.csv_path,
        published_manifest_path=published_manifest,
        v1=v1,
        v2=v2,
        probe_preconditions=conditions_path,
        runbook_path=owned / "RUNBOOK.md",
        handoff_path=handoff_path,
        binding=binding,
        budget=budget,
        csv_sha256=live.csv_sha256,
        handoff_bytes=handoff_bytes,
    )
    staging.runbook_path.write_text(_render_runbook(handoff=staging), ENCODING)
    logger.info(
        "Staged the DV2 presentation handoff at %s: retained data %s, definitions %s",
        owned, v1.data_fingerprint[:12], v1.definition_fingerprint[:12],
    )
    return staging


def _main(argv: list[str] | None = None) -> int:
    """Prepare one handoff workspace from the command line.

    ``python -m tests.dashboard_packages.theiss_v2_live_fixture --workspace DIR``
    with ``MKOBI_GENERATION`` in the environment. The command prints only the
    staged paths.
    """
    import argparse

    parser = argparse.ArgumentParser(
        description="Stage the isolated DV2 presentation fixture handoff.",
    )
    parser.add_argument("--workspace", required=True, type=Path,
                        help="absolute operator-owned workspace directory")
    parser.add_argument("--frozen-v1", required=True, type=Path,
                        help=f"directory or zip exported from {FROZEN_V1_REVISION}")
    arguments = parser.parse_args(argv)
    handoff = prepare_presentation_fixture(arguments.workspace, arguments.frozen_v1)
    sys.stdout.write(
        f"handoff: {handoff.handoff_path}\n"
        f"preconditions: {handoff.probe_preconditions}\n"
        f"runbook: {handoff.runbook_path}\n"
        f"probe manifest: {handoff.manifest_path}\n"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - the operator's entry point
    raise SystemExit(_main())
