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
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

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
