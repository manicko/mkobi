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
import shlex
import shutil
import string
import sys
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict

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
    week: date.fromisocalendar(CURRENT_YEAR, week, 1) for week in range(2, 12)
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

PUBLIC_AUDIENCE = {
    WIDE_AUDIENCE,
    GEOMETRY_AUDIENCE,
    PAGING_AUDIENCE,
    SECOND_YEAR_AUDIENCE,
}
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
        _Row(
            "yes",
            ISO_WEEK_DAYS[2],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide A",
            500.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[3],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide A",
            300.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[4],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide A",
            600.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[5],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide A",
            30.0,
        ),
        # "OTHERS" is a real source label; the service's synthetic pool has id
        # "others" and exists only when some selection leaves entities out.
        _Row(
            "yes",
            ISO_WEEK_DAYS[2],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "OTHERS",
            250.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[6],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "OTHERS",
            450.0,
        ),
        # The distinct alias, so "OTHERS" cannot silently stand for it.
        _Row(
            "yes",
            ISO_WEEK_DAYS[7],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "OTHERS Alias",
            700.0,
        ),
        # B totals 600.
        _Row(
            "yes",
            ISO_WEEK_DAYS[8],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide B",
            400.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[9],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide B",
            200.0,
        ),
        # A same-label/different-entity aliasing probe.
        _Row(
            "yes",
            ISO_WEEK_DAYS[10],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide Alias",
            300.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[11],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide Alias",
            30.0,
        ),
        # The observed zero: eligible rows whose selected rating is zero.
        _Row(
            "yes",
            ISO_WEEK_DAYS[2],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide Zero",
            0.0,
        ),
        _Row(
            "yes",
            ISO_WEEK_DAYS[3],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide Zero",
            0.0,
        ),
        # Documented exclusions that must never be counted. They use their own
        # brands so a counted exclusion would visibly move a named total.
        _Row(
            "no",
            ISO_WEEK_DAYS[4],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide Excluded",
            900.0,
        ),
        _Row(
            "no",
            ISO_WEEK_DAYS[5],
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide Excluded Zero",
            5.0,
        ),
        # The observed prior year, so G03 comparable YTD is defined.
        _Row(
            "yes",
            PRIOR_YEAR_WEEK_DAY,
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide A",
            100.0,
        ),
        _Row(
            "yes",
            PRIOR_YEAR_WEEK_DAY,
            WIDE_AUDIENCE,
            WIDE_CATEGORY,
            WIDE_ADVERTISER,
            "Wide B",
            50.0,
        ),
    ]


def _geometry_rows() -> list[_Row]:
    """A=500 over 5 ISO weeks, B=800 over 10, one audience and one year only."""
    rows: list[_Row] = []
    first, second = GEOMETRY_POINTS
    for week, share in zip(
        (2, 3, 4, 5, 6), (100.0, 100.0, 100.0, 100.0, 100.0), strict=True
    ):
        rows.append(
            _Row(
                "yes",
                ISO_WEEK_DAYS[week],
                GEOMETRY_AUDIENCE,
                GEOMETRY_CATEGORY,
                "Geometry Advertiser",
                first["entity"],
                share,
            )
        )
    for week in range(2, 12):
        rows.append(
            _Row(
                "yes",
                ISO_WEEK_DAYS[week],
                GEOMETRY_AUDIENCE,
                GEOMETRY_CATEGORY,
                "Geometry Advertiser",
                second["entity"],
                80.0,
            )
        )
    # An ineligible geometry row would break the "500 over 5" identity if counted.
    rows.append(
        _Row(
            "no",
            ISO_WEEK_DAYS[2],
            GEOMETRY_AUDIENCE,
            GEOMETRY_CATEGORY,
            "Geometry Advertiser",
            first["entity"],
            25.0,
        )
    )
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
        rows.append(
            _Row(
                "yes",
                ISO_WEEK_DAYS[2],
                PAGING_AUDIENCE,
                PAGING_CATEGORY,
                "Paging Advertiser",
                label,
                float(index),
            )
        )
    rows.append(
        _Row(
            "no",
            ISO_WEEK_DAYS[2],
            PAGING_AUDIENCE,
            PAGING_CATEGORY,
            "Paging Advertiser",
            "Paging Ineligible",
            1_000_000.0,
        )
    )
    return rows


def _second_year_rows() -> list[_Row]:
    """A second observed year that must not leak into the geometry window."""
    return [
        _Row(
            "yes",
            PRIOR_YEAR_WEEK_DAY,
            SECOND_YEAR_AUDIENCE,
            SECOND_YEAR_CATEGORY,
            "Year Advertiser",
            "Year Brand",
            120.0,
        ),
        _Row(
            "yes",
            date.fromisocalendar(PRIOR_YEAR, 3, 1),
            SECOND_YEAR_AUDIENCE,
            SECOND_YEAR_CATEGORY,
            "Year Advertiser",
            "Year Brand",
            80.0,
        ),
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
            weeks[row.day.isocalendar()[1]] = (
                weeks.get(row.day.isocalendar()[1], 0.0) + row.rating
            )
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
    ordered = sorted(
        totals.items(), key=lambda item: (-item[1], item[0].encode("utf-8"))
    )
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
        row.brand
        for row in rows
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
        row.brand
        for row in rows
        if row.competitor == "yes" and row.category == PAGING_CATEGORY
    })
    return {query: literal_search(labels, query) for query in SEARCH_QUERIES}


def _counts(rows: list[_Row]) -> dict[str, int]:
    """Eligible/ineligible row counts and the per-scenario fact counts."""
    eligible = [row for row in rows if row.competitor == "yes"]
    by_category = {
        category: sum(1 for row in eligible if row.category == category)
        for category in (
            WIDE_CATEGORY,
            GEOMETRY_CATEGORY,
            PAGING_CATEGORY,
            SECOND_YEAR_CATEGORY,
        )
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
            1
            for row in eligible
            if row.category == WIDE_CATEGORY and row.day.year == CURRENT_YEAR
        ),
    }


# --- Fingerprints and overrides --------------------------------------------


def _overridden_definition(overrides_dir: Path) -> DashboardPackageDefinition:
    """Overlay exactly the four owned files over the packaged trusted definition."""
    document = load_dashboard_package("theiss").model_dump(mode="json")
    for role in OVERRIDE_ROLES:
        document[role] = json.loads(
            (overrides_dir / f"{role}.json").read_text(ENCODING)
        )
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
        shutil.copyfile(
            _trusted_fixture_dir() / f"{role}.json", target / f"{role}.json"
        )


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


def bind_generation(
    manifest_bytes: bytes,
    generation: dict[str, Any],
    *,
    secondary_generation: dict[str, Any] | None = None,
    v1_generation: dict[str, Any] | None = None,
) -> bytes:
    """Return manifest bytes bound to the roles' generations (used before the probe).

    The 002 manifest describes the data; the generations are properties of the
    dashboards that published it, so they are bound by the operator and never
    guessed. ``generation`` is the primary target's expected first publication;
    ``secondary_generation`` and ``v1_generation`` record the low-budget V2 and the
    retained V1 roles separately (task 078). A role generation is written only when
    supplied, so a single-role manifest keeps its exact old bytes.
    """
    document = json.loads(manifest_bytes)
    document["generation"] = dict(generation)
    if secondary_generation is not None:
        document["secondary_generation"] = dict(secondary_generation)
    else:
        document.pop("secondary_generation", None)
    if v1_generation is not None:
        document["v1_generation"] = dict(v1_generation)
    else:
        document.pop("v1_generation", None)
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode(ENCODING)


def generate_live_fixture(
    root: Path,
    *,
    budget: RowBudget | None = None,
) -> LiveFixture:
    """Write the CSV, the expected-value manifest and the four overrides.

    ``root`` must be an absolute directory the caller owns; it is created when
    missing and is the only location this function writes to. ``budget`` is the
    calibrated interval (task 077). Omitted, the manifest records
    :data:`PROBE_DEFAULT_BUDGET`, a small non-certifying interval used only by the
    probe tests; preparation (:func:`prepare_presentation_fixture`) always passes
    an interval derived from a captured, rechecked answer and never falls back to
    the packaged default.
    """
    owned = _validate_destination(Path(root))
    owned.mkdir(parents=True, exist_ok=True)
    if budget is None:
        budget = PROBE_DEFAULT_BUDGET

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
        "years": {
            "current": CURRENT_YEAR,
            "prior": PRIOR_YEAR,
            "geometry": GEOMETRY_YEAR,
        },
        "counts": _counts(rows),
        "expected": {
            "rating_units_by_category": _eligible_rating_by_category(rows),
            "geometry": _geometry_expected(rows),
            "market": _market_expected(rows),
            "paging": _paging_expected(rows),
            "search": _search_expected(rows),
            "second_year": {
                "observed_year": SECOND_YEAR,
                "category": SECOND_YEAR_CATEGORY,
            },
        },
        "overrides": [f"{role}.json" for role in OVERRIDE_ROLES],
        "inherited_roles": list(INHERITED_ROLES),
        "fingerprints": _fingerprints(overrides_dir),
        "budget": _budget_contract(budget),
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
# The role-generation vocabulary (primary / retained V1 / secondary V2).
GENERATION_ROLES: tuple[str, ...] = ("primary", "v1", "secondary")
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


# --- Row-budget calibration (task 077) ---------------------------------------
# The probe sends three public API requests to the secondary origin: the market
# scope, the structure scope, and both together. The interval is derived from that
# captured answer, never from the packaged defaults. One page covers the derived
# bound, so one scope never trips the limit the combined read proves.


class BudgetScope(StrEnum):
    """The named scopes of one calibrated row-budget capture."""

    MARKET = "market"
    STRUCTURE = "structure"
    COMBINED = "combined"


# The generation fields every captured scoped result must carry (their values are
# compared through the probe's own recheck, which owns the generation contract).
GENERATION_FIELDS: tuple[str, ...] = (
    "published_revision",
    "reset_epoch",
    "definition_revision",
    "fingerprint",
)

# The two scopes the probe reads and the scope whose output limit proves the bound.
SCOPED_BUDGET_SCOPES: tuple[BudgetScope, ...] = (
    BudgetScope.MARKET,
    BudgetScope.STRUCTURE,
)
CALIBRATED_BUDGET_SCOPES: tuple[BudgetScope, ...] = (
    *SCOPED_BUDGET_SCOPES,
    BudgetScope.COMBINED,
)
# The provenance every measured interval records: never the packaged defaults.
BUDGET_SOURCE = "observed-secondary-scopes"


class RowBudgetRefused(ValueError):
    """The captured rows cannot certify a finite interval, so nothing is staged."""


@dataclass(frozen=True)
class RowBudget:
    """The row-budget interval the probe's scoped requests observe.

    ``max_rows_total`` bounds one response, ``max_rows_per_graph`` one chart.
    ``chart_counts`` records the observed rows of each probe chart,
    ``observed_scoped_totals`` the observed total of each scope the interval was
    derived from, and ``source`` names that provenance (never the packaged
    defaults): the bulk read exceeds the total and no single chart exceeds the
    per-graph bound.
    """

    max_rows_total: int
    max_rows_per_graph: int
    chart_counts: dict[str, int]
    source: str = BUDGET_SOURCE
    observed_scoped_totals: dict[str, int] = field(default_factory=dict)

    @classmethod
    def from_manifest(cls, document: dict[str, Any]) -> RowBudget:
        """Read back the interval a generated manifest recorded."""
        return cls(
            max_rows_total=int(document["max_rows_total"]),
            max_rows_per_graph=int(document["max_rows_per_graph"]),
            chart_counts={
                str(key): int(value) for key, value in document["chart_rows"].items()
            },
            source=str(document.get("source", BUDGET_SOURCE)),
            observed_scoped_totals={
                str(key): int(value)
                for key, value in (document.get("observed_scoped_totals") or {}).items()
            },
        )

    @property
    def chart_upper_bound(self) -> int:
        """No single observed chart can occupy more rows than the per-graph bound."""
        return self.max_rows_per_graph

    @property
    def combined_total(self) -> int:
        """The complete combined total the total budget must stay below."""
        return sum(self.observed_scoped_totals.values())

    def low_budget_max_rows_total(self) -> int:
        """The secondary total: strictly below the primary total and above every chart."""
        if self.max_rows_total <= self.chart_upper_bound:
            raise RowBudgetRefused(
                "the total budget leaves no room for a lower secondary total"
            )
        return self.max_rows_total - 1

    def exceeds_total(self, chart_count: int) -> bool:
        """Whether one read of ``chart_count`` charts must trip ``output_limit_reached``."""
        return chart_count * self.max_rows_per_graph > self.max_rows_total and all(
            self.chart_counts.values()
        )

    def bounds(self) -> dict[str, Any]:
        """The measured evidence the handoff and the runbook publish."""
        combined = self.combined_total
        return {
            "source": self.source,
            "observed_scoped_totals": dict(self.observed_scoped_totals),
            "larger_scoped_total": max(self.observed_scoped_totals.values(), default=0),
            "combined_total": combined,
            "low_budget_max_rows_total": self.low_budget_max_rows_total(),
            "per_graph_upper_bound": self.chart_upper_bound,
            "bulk_read_exceeds_total": self.exceeds_total(
                len((*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS))
            ),
            "bounded": 0 < self.max_rows_total < combined,
        }


# A small interval a *probe test* fixture records so a generated manifest carries
# a bounded budget. It is NOT a calibration: the production handoff requires the
# interval derived from a captured, rechecked answer (task 077) and never uses it.
PROBE_DEFAULT_BUDGET = RowBudget(
    max_rows_total=40,
    max_rows_per_graph=9,
    chart_counts={
        chart_id: 9 for chart_id in (*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS)
    },
    source="probe-test-fixture",
    observed_scoped_totals={
        BudgetScope.MARKET.value: 36,
        BudgetScope.STRUCTURE.value: 63,
    },
)


class BudgetCapture(BaseModel):
    """The three public API results read from the published secondary fixture.

    ``generation`` is the one generation every result belongs to; ``market`` and
    ``structure`` are the ordered ``returned_row_count`` of exactly the probe's
    chart sets (the probe's own chart order); ``combined`` is the combined read's
    result, which must be output-limited with no rows.
    """

    model_config = ConfigDict(frozen=True)

    generation: dict[str, Any]
    market: list[int]
    structure: list[int]
    combined: dict[str, Any] = field(default_factory=dict)


class BudgetInputs(BaseModel):
    """Everything a calibration reads: the probe client, target and captured answer."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    target: Any | None = None
    client: Any | None = None
    clock: Any | None = None
    manifest: Any | None = None
    results: dict[str, Any] | None = None


class CalibratedBudget(BaseModel):
    """A derived interval with the observed evidence it was derived from."""

    model_config = ConfigDict(frozen=True)

    interval: RowBudget
    scoped_totals: dict[str, int]
    combined_total: int
    recheck: Any = None

    @property
    def bounds(self) -> dict[str, Any]:
        """The measured evidence, including what the live recheck proved."""
        return {
            **self.interval.bounds(),
            "scoped_totals": dict(self.scoped_totals),
            "scoped_scopes_complete": bool(
                self.recheck is not None
                and self.recheck.budget is not None
                and self.recheck.budget.scoped_scopes_complete
            ),
            "combined_output_limit": bool(
                self.recheck is not None
                and self.recheck.budget is not None
                and self.recheck.budget.combined_output_limit
            ),
        }


def _row_count(scope: BudgetScope, raw: Any, position: int, chart_id: str) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        raise RowBudgetRefused(
            f"{scope.value} chart {chart_id!r} ({position}) returned {raw!r}; "
            "a scoped answer must carry a positive integer row count"
        )
    return raw


def _scoped_counts(
    scope: BudgetScope, raw: Any, chart_ids: tuple[str, ...]
) -> dict[str, int]:
    if not isinstance(raw, list) or not raw:
        raise RowBudgetRefused(
            f"{scope.value} must be a non-empty list of returned row counts"
        )
    if len(raw) != len(chart_ids):
        raise RowBudgetRefused(
            f"{scope.value} asked for {len(chart_ids)} charts and captured {len(raw)}; "
            "the capture is partial"
        )
    return {
        chart_id: _row_count(scope, value, position, chart_id)
        for position, (chart_id, value) in enumerate(zip(chart_ids, raw, strict=True))
    }


def _combined_result(raw: Any, complete_combined: int) -> None:
    """Require the combined read to be a real, properly-limited prefix.

    Since ``40017a69`` a chart that does not fit the remaining budget is refused
    with no rows and consumes nothing, so a limited chart never carries rows: the
    charts that fit stay complete and every later chart is limited with zero rows
    (``0 <= returned < complete``). A read that returns the complete set
    (``returned >= complete``) never tripped the limit and cannot certify it, and
    a limited chart that carries rows is the pre-``40017a69`` running-total shape
    the current service cannot emit.
    """
    if not isinstance(raw, dict):
        raise RowBudgetRefused(f"{BudgetScope.COMBINED.value} result is missing")
    if raw.get("output_limit_reached") is not True:
        raise RowBudgetRefused(
            f"{BudgetScope.COMBINED.value} did not hit its output limit"
        )
    returned = raw.get("total_returned_rows")
    if isinstance(returned, bool) or not isinstance(returned, int) or returned < 0:
        raise RowBudgetRefused(
            f"{BudgetScope.COMBINED.value} reports no usable returned-row total"
        )
    if returned >= complete_combined:
        raise RowBudgetRefused(
            f"{BudgetScope.COMBINED.value} returned {returned} rows of a complete "
            f"{complete_combined}-row set; the read was not limited"
        )
    charts = raw.get("charts")
    if isinstance(charts, list):
        for chart in charts:
            if not isinstance(chart, dict) or chart.get("status") != "output_limit":
                continue
            rows = chart.get("returned_row_count")
            if rows:
                raise RowBudgetRefused(
                    f"{BudgetScope.COMBINED.value} limited chart {chart.get('chart_id')} "
                    f"carries {rows} rows; a chart the service refuses with output_limit "
                    "returns no rows and consumes nothing"
                )


def _validated_capture(
    results: dict[str, Any],
    expected_generation: dict[str, Any] | None,
    chart_sets: dict[BudgetScope, tuple[str, ...]],
) -> BudgetCapture:
    """Require exactly the three results, one generation, complete scoped rows."""
    wanted = {scope.value for scope in CALIBRATED_BUDGET_SCOPES}
    unexpected = set(results) - wanted - {"generation"}
    if unexpected:
        raise RowBudgetRefused(
            "the capture carries unexpected results: " + ", ".join(sorted(unexpected))
        )
    present = wanted.intersection(results)
    if present != wanted:
        raise RowBudgetRefused(
            "the capture must hold exactly "
            + ", ".join(scope.value for scope in CALIBRATED_BUDGET_SCOPES)
        )
    generation = results.get("generation")
    if not isinstance(generation, dict) or set(generation) != set(GENERATION_FIELDS):
        raise RowBudgetRefused("the capture is not bound to exactly one generation")
    if expected_generation is not None and dict(generation) != dict(
        expected_generation
    ):
        raise RowBudgetRefused(
            "the capture is bound to a different generation than the probe"
        )
    scopes = {
        scope: _scoped_counts(scope, results[scope.value], chart_sets[scope])
        for scope in SCOPED_BUDGET_SCOPES
    }
    complete_combined = sum(sum(counts.values()) for counts in scopes.values())
    _combined_result(results[BudgetScope.COMBINED.value], complete_combined)
    return BudgetCapture(
        generation=dict(generation),
        market=list(scopes[BudgetScope.MARKET].values()),
        structure=list(scopes[BudgetScope.STRUCTURE].values()),
        combined=dict(results[BudgetScope.COMBINED.value]),
    )


def _probe_chart_sets() -> dict[BudgetScope, tuple[str, ...]]:
    from tests.dashboard_packages import theiss_v2_live_checks as probe

    return {
        BudgetScope.MARKET: probe.MARKET_CHART_IDS,
        BudgetScope.STRUCTURE: probe.STRUCTURE_CHART_IDS,
    }


# The manifest key that attests the cap the probe reconciles every budget
# response against (task 081). The response model exposes no cap, so the probe
# reads it here and refuses a manifest that does not carry it.
DASHBOARD_ROW_EVIDENCE = "dashboard_row_evidence"

# The probe budget requests are read on the low-budget origin, whose total is one
# below the primary origin's; the remaining headroom budget proves the limit is
# reached by the combined read, not by an unexpectedly wide scoped one.
BUDGET_CONFIGURED_SLACK = 20


def dashboard_row_evidence(budget: RowBudget) -> dict[str, Any]:
    """The recommended, scoped and effective caps of one calibrated interval.

    The API never reports its own cap, so preparation records it here:

    * ``recommended`` -- the packaged ``DataSettings`` defaults, never a proof;
    * ``scoped`` -- the primary origin's total (one row above the effective one)
      and the observed per-graph bound;
    * ``effective`` -- the cap the probe's own budget requests are read under,
      which is the certified cap of :func:`configured_max_rows_total`;
    * ``configured`` -- the same certified cap, derived independently from the
      observed scoped totals; it must equal ``effective`` or the capture and the
      configuration disagree and the probe refuses it.
    * ``observed_chart_rows`` -- the per-chart row counts the scoped reads
      actually returned, so the per-graph bound can be checked against what the
      evidence demonstrates rather than against the value it attests.
    * ``combined_complete_rows`` -- what every chart would return, so the
      combined read must stay below it to prove it was limited.
    """
    configured_total = configured_max_rows_total(budget)
    # The budget requests are read on the low-budget origin, so the certified cap
    # is that origin's effective cap; a scoped cap one row higher is what the
    # same primary would be configured with, measured only against the raw rows.
    effective_total = configured_total
    return {
        "source": budget.source,
        "recommended": {
            "max_rows_total": DataSettings().max_rows_total,
            "max_rows_per_graph": DataSettings().max_rows_per_graph,
        },
        "scoped": {
            "max_rows_total": effective_total + 1,
            "max_rows_per_graph": budget.max_rows_per_graph,
        },
        "effective": {
            "max_rows_total": effective_total,
            "max_rows_per_graph": budget.max_rows_per_graph,
        },
        "configured": {
            "max_rows_total": configured_total,
            "max_rows_per_graph": budget.max_rows_per_graph,
        },
        "observed_scoped_totals": dict(budget.observed_scoped_totals),
        "observed_chart_rows": dict(budget.chart_counts),
        "combined_complete_rows": budget.combined_total,
    }


def configured_max_rows_total(budget: RowBudget) -> int:
    """The cap a capture certifies: enough for every scoped read, below the combined one.

    The midpoint of the certified interval, so the cap sits above the larger
    scoped total and keeps the remaining headroom below the combined total. The
    first chart of the smaller scope must also fit into that headroom, or the
    combined read would never reach the smaller scope at all: a capture that
    cannot do both is refused rather than projected onto a cap it cannot prove.
    """
    totals = budget.observed_scoped_totals
    if not totals or max(totals.values()) <= 0:
        raise RowBudgetRefused("the interval records no observed scoped totals")
    larger = max(totals.values())
    combined = budget.combined_total
    cap = (larger + combined) // 2
    headroom = combined - cap
    # The headroom must fit at least one chart of the smaller scope, or the
    # combined read would never reach it and the limit would prove nothing.
    smallest_chart = min(budget.chart_counts.values() or [budget.max_rows_per_graph])
    if headroom < min(BUDGET_CONFIGURED_SLACK, smallest_chart):
        raise RowBudgetRefused(
            f"the larger scoped total ({larger}) leaves only {headroom} rows below the "
            f"complete combined total ({combined}); no cap can limit the combined read "
            "there"
        )
    return cap


def dashboard_row_evidence_from_record(record: dict[str, Any]) -> dict[str, Any]:
    """The same evidence read back from a recorded calibration (for reconciliation).

    ``record`` is the sanitized ``calibrated_budget`` block a capture recorded
    (``max_rows_total``, ``max_rows_per_graph`` and ``observed_scoped_totals``).
    It is read, validated and projected; it is never a live measurement here.
    """
    if not isinstance(record, dict):
        raise RowBudgetRefused("the recorded calibration is not an object")
    for key in ("max_rows_total", "max_rows_per_graph"):
        value = record.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise RowBudgetRefused(f"the recorded calibration carries no usable {key}")
    totals = record.get("observed_scoped_totals")
    if not isinstance(totals, dict) or not totals:
        raise RowBudgetRefused(
            "the recorded calibration carries no observed scoped totals"
        )
    observed = {}
    for name, value in totals.items():
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise RowBudgetRefused(
                f"the recorded scoped total {name!r} is not a positive row count"
            )
        observed[str(name)] = value
    interval = RowBudget(
        max_rows_total=record["max_rows_total"],
        max_rows_per_graph=record["max_rows_per_graph"],
        chart_counts={},
        source=BUDGET_SOURCE,
        observed_scoped_totals=observed,
    )
    evidence = dashboard_row_evidence(interval)
    # A record states what its origin was configured for, not what a new
    # derivation would certify: all three attested caps are the recorded one, so
    # the capture is reconciled against exactly the configuration it recorded
    # and a later derivation cannot silently widen or narrow it.
    recorded = {
        "max_rows_total": record["max_rows_total"],
        "max_rows_per_graph": record["max_rows_per_graph"],
    }
    evidence["scoped"] = dict(recorded)
    evidence["effective"] = dict(recorded)
    evidence["configured"] = dict(recorded)
    # The record's ``scoped_rows`` are the per-chart counts its scoped reads
    # returned; recording them lets the per-graph bound be checked against what
    # the capture demonstrates, not against the value it attests.
    scoped_rows = record.get("scoped_rows")
    if isinstance(scoped_rows, dict):
        chart_rows: dict[str, int] = {}
        for scope, counts in scoped_rows.items():
            if not isinstance(counts, list):
                raise RowBudgetRefused(
                    f"the recorded {scope} scoped rows are not a row-count list"
                )
            for position, value in enumerate(counts):
                if isinstance(value, bool) or not isinstance(value, int):
                    raise RowBudgetRefused(
                        f"the recorded {scope} scoped row {position} is not a row count"
                    )
                chart_rows[f"{scope}[{position}]"] = value
        evidence["observed_chart_rows"] = chart_rows
    return evidence


def _per_graph_minimum(counts: list[int]) -> int:
    """The observed largest chart, never below one row, so a chart can always render."""
    return max(*counts, 1)


def _fitted_total(larger: int, combined: int) -> int:
    """The smallest total at or above ``larger`` and strictly below ``combined``.

    Every scoped read must complete, so the total is at least the larger scoped
    total; the combined read must trip its output limit, so the total is below the
    complete combined total. When a single scoped read already covers the combined
    total, no interval can distinguish the two, so the derivation refuses.
    """
    if larger >= combined:
        raise RowBudgetRefused(
            f"no finite interval exists: the larger scoped total ({larger}) does not "
            f"sit below the complete combined total ({combined})"
        )
    return larger


def derive_row_budget(
    results: dict[str, Any],
    *,
    expected_generation: dict[str, Any] | None = None,
    chart_sets: dict[BudgetScope, tuple[str, ...]] | None = None,
) -> RowBudget:
    """Derive the finite interval from one captured secondary answer.

    The total satisfies ``larger scoped total <= total < complete combined total``
    and is a one-page bound: it must also exceed what the combined read returns in
    one page, because one page is how the production chart assembly enforces the
    cap. The per-graph minimum is the observed largest chart.
    """
    capture = _validated_capture(
        results,
        expected_generation,
        chart_sets if chart_sets is not None else _probe_chart_sets(),
    )
    chart_sets = _probe_chart_sets()
    market = _scoped_counts(
        BudgetScope.MARKET, capture.market, chart_sets[BudgetScope.MARKET]
    )
    structure = _scoped_counts(
        BudgetScope.STRUCTURE, capture.structure, chart_sets[BudgetScope.STRUCTURE]
    )
    scoped = {
        BudgetScope.MARKET.value: sum(market.values()),
        BudgetScope.STRUCTURE.value: sum(structure.values()),
    }
    larger = max(scoped.values())
    combined = sum(scoped.values())
    per_graph = _per_graph_minimum([*market.values(), *structure.values()])
    total = _fitted_total(larger, combined)
    return RowBudget(
        max_rows_total=total,
        max_rows_per_graph=per_graph,
        chart_counts={**market, **structure},
        source=BUDGET_SOURCE,
        observed_scoped_totals=scoped,
    )


def calibrate_row_budget(
    *,
    target: Any,
    client: Any,
    clock: Any,
    manifest: Any,
    results: dict[str, Any],
) -> CalibratedBudget:
    """Derive the interval from the captured answer after the probe rechecks it.

    ``results`` is the captured answer (``generation`` plus the ordered
    ``returned_row_count`` lists of the market and structure scopes and the
    combined result). The probe rechecks by driving its identical budget requests
    through ``client``: a capture the probe would refuse cannot certify.
    """
    from tests.dashboard_packages import theiss_v2_live_checks as probe

    recheck = probe.recheck_independent_budgets(
        target=target,
        client=client,
        clock=clock,
        manifest=manifest,
    )
    if recheck.verdict != "completed":
        raise RowBudgetRefused(
            "the captured scoped results do not pass the probe's recheck "
            f"({recheck.verdict}: {recheck.detail})"
        )
    # The captured rows are read from the secondary origin, so they belong to the
    # secondary's own generation, never the primary's (task 078).
    interval = derive_row_budget(
        results,
        expected_generation=manifest.secondary.request_payload(),
    )
    return CalibratedBudget(
        interval=interval,
        scoped_totals=dict(interval.observed_scoped_totals),
        combined_total=interval.combined_total,
        recheck=recheck,
    )


def _calibrated_interval(
    budget_inputs: BudgetInputs | None, generation: dict[str, Any]
) -> RowBudget:
    """The interval the handoff publishes: derived from a rechecked capture.

    Preparation never falls back to the packaged default. ``budget_inputs`` is
    the operator's captured answer and a client that rechecks it through the
    probe's own budget step; without it, or when the capture is not a certifying
    one, preparation refuses rather than staging a guessed cap.
    """
    if budget_inputs is None or any(
        value is None
        for value in (
            budget_inputs.target,
            budget_inputs.client,
            budget_inputs.clock,
            budget_inputs.manifest,
            budget_inputs.results,
        )
    ):
        raise RowBudgetRefused(
            "prepare_presentation_fixture requires budget_inputs captured on the "
            "published secondary fixture; the packaged default is not an interval"
        )
    results = budget_inputs.results or {}
    captured_generation = results.get("generation")
    if captured_generation is not None and dict(captured_generation) != generation:
        raise RowBudgetRefused("the captured rows are bound to a different generation")
    return calibrate_row_budget(
        target=budget_inputs.target,
        client=budget_inputs.client,
        clock=budget_inputs.clock,
        manifest=budget_inputs.manifest,
        results=results,
    ).interval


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
    """The three dashboard roles, their independent origins and generations.

    ``generation`` is the primary target's expected first publication; the
    per-role generations live in ``roles`` so the secondary and the retained V1
    are never replaced by the primary's (task 078).
    """

    origin_env: str
    low_budget_origin_env: str
    dashboards: dict[str, LocalDashboard]
    generation: dict[str, Any]
    roles: RoleGenerations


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

    def probe_arguments(self) -> tuple[str, ...]:
        """The probe argv, every path shell-quoted, ending at its timeout."""
        return (
            "python",
            "-m",
            "tests.dashboard_packages.theiss_v2_live_checks",
            "--base-url",
            "$MKOBI_DV2_BASE_URL",
            "--dashboard-id",
            "$MKOBI_DV2_DASHBOARD_ID",
            "--manifest",
            shlex.quote(str(self.manifest_path)),
            "--csv",
            shlex.quote(str(self.csv_path)),
            "--timeout",
            "120",
        )


class RoleGeneration(BaseModel):
    """One dashboard role's own generation, as recorded in the handoff."""

    model_config = ConfigDict(frozen=True)

    published_revision: int | None
    reset_epoch: int
    definition_revision: int
    fingerprint: str

    def as_payload(self) -> dict[str, Any]:
        """The closed ``expected_generation`` wire shape."""
        return {
            "published_revision": self.published_revision,
            "reset_epoch": self.reset_epoch,
            "definition_revision": self.definition_revision,
            "fingerprint": self.fingerprint,
        }


class RoleGenerations(BaseModel):
    """The three roles' generations: primary, retained V1 and secondary (V2).

    ``primary`` is the primary target's expected first publication (the producer
    then reads it back at that revision from an empty target). ``v1`` is the
    retained V1 dashboard's published generation under the V1 definition.
    ``secondary`` is the low-budget origin's own observed V2 generation. They are
    recorded and validated separately, so no role is ever verified against
    another role's generation (task 078).
    """

    model_config = ConfigDict(frozen=True)

    primary: RoleGeneration
    v1: RoleGeneration
    secondary: RoleGeneration

    def role(self, role: str) -> RoleGeneration:
        """The generation for one dashboard role."""
        return {
            ROLE_PRIMARY: self.primary,
            ROLE_V1: self.v1,
            ROLE_LOW_BUDGET: self.secondary,
        }[role]

    def payloads(self) -> dict[str, dict[str, Any]]:
        """The generation payload for each role, keyed by role."""
        return {
            ROLE_PRIMARY: self.primary.as_payload(),
            ROLE_V1: self.v1.as_payload(),
            ROLE_LOW_BUDGET: self.secondary.as_payload(),
        }


def _budget_bounds(interval: RowBudget) -> dict[str, Any]:
    """The measured bounds every handoff document publishes."""
    return {
        "max_rows_total": interval.max_rows_total,
        "max_rows_per_graph": interval.max_rows_per_graph,
        "chart_rows": dict(interval.chart_counts),
        **interval.bounds(),
    }


def _budget_contract(interval: RowBudget) -> dict[str, Any]:
    """The row-budget interval observed on the published secondary fixture.

    The bounds are derived from the returned-row totals of the exact market and
    structure request pair the probe sends (task 077), never from the packaged
    ``DataSettings`` defaults: a default proves nothing about the rows these
    charts actually return. The low-budget origin is configured with a total
    strictly below ``max_rows_total`` but above every observed chart, so no single
    scoped read trips the limit the combined read proves.
    """
    return {
        **_budget_bounds(interval),
        "bulk_chart_count": len((*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS)),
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
                return {
                    name: (candidate / name).read_bytes() for name in RESOURCE_FILENAMES
                }
        raise ValueError(
            f"{source} does not carry the frozen V1 resource "
            f"({', '.join(RESOURCE_FILENAMES)})"
        )
    if source.suffix.lower() in SUPPORTED_V1_SOURCE_SUFFIXES and source.is_file():
        import zipfile

        with zipfile.ZipFile(source) as archive:
            names = {
                Path(info.filename).name: info
                for info in archive.infolist()
                if not info.is_dir()
            }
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


def _stage_resource(
    target: Path, name: str, source: str, files: dict[str, bytes]
) -> ResourceStage:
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


def _role_generations_document(roles: RoleGenerations) -> dict[str, Any]:
    """The three role generations, each with its primary-first-publication note."""
    primary = roles.primary.as_payload()
    return {
        "primary": {
            **primary,
            "expect_first_publication": primary["published_revision"],
        },
        "v1": roles.v1.as_payload(),
        "secondary": roles.secondary.as_payload(),
    }


def _handoff_document(
    *,
    workspace: Path,
    live: LiveFixture,
    v1: ResourceStage,
    v2: ResourceStage,
    binding: DashboardBinding,
    budget: RowBudget,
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
            "retained_data_fingerprints_agree": v1.data_fingerprint
            == v2.data_fingerprint,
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
        "role_generations": _role_generations_document(binding.roles),
        "budget": _budget_document(budget),
    }


def _budget_document(budget: RowBudget) -> dict[str, Any]:
    """The measured interval and its provenance, as every handoff document records it.

    The recommended packaged defaults and the scoped/effective caps are recorded
    separately: only the effective pair is attested and reconciled, and the
    preconditions refuse the document when the two disagree (task 081).
    """
    evidence = dashboard_row_evidence(budget)
    return {
        **_budget_bounds(budget),
        "recommended": evidence["recommended"],
        "scoped": evidence["scoped"],
        "effective": evidence["effective"],
        "configured": evidence["configured"],
        "env": {
            "max_rows_total": "DATA__MAX_ROWS_TOTAL",
            "max_rows_per_graph": "DATA__MAX_ROWS_PER_GRAPH",
        },
    }


def _preconditions_document(
    *,
    binding: DashboardBinding,
    budget: RowBudget,
    v1: ResourceStage,
    v2: ResourceStage,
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
        "role_generations": _role_generations_document(binding.roles),
        "retained_data": {
            "v1_data_fingerprint": v1.data_fingerprint,
            "v2_data_fingerprint": v2.data_fingerprint,
            # Processor version 2 changes the retained-data contract, so the two
            # resources deliberately disagree and any switch needs an acknowledgement.
            "agree": v1.data_fingerprint == v2.data_fingerprint,
            "differ_from_v1": v1.data_fingerprint != v2.data_fingerprint,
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


class _RoleGenerationError(ValueError):
    """A role generation cannot be bound safely; raised before any fixture write."""


def _resolve_role_generations(
    generation: dict[str, Any] | None,
    supplied: RoleGenerations | None,
    *,
    v1_definition_fingerprint: str,
    explicit: bool,
) -> RoleGenerations:
    """Resolve the three role generations, refusing anything unsafe.

    Supplied roles are normalised like the single-generation path; otherwise the
    primary's expected first publication is derived from ``generation`` (or
    ``MKOBI_GENERATION``), the retained V1 keeps that revision under the pinned V1
    definition fingerprint, and the secondary inherits the primary's V2 payload.
    Every role is then validated before the fixture is generated (task 078).
    """
    if supplied is not None:
        # The primary and secondary are publications, so they are normalised like
        # the single-generation path. The V1 role is validated by
        # ``_require_role_generations`` so an empty V1 dashboard is refused with
        # its own message instead of a generic revision error.
        roles = RoleGenerations(
            primary=_role_generation(
                _normalize_generation(supplied.primary.as_payload())
            ),
            v1=_as_role_generation(supplied.v1),
            secondary=_role_generation(
                _normalize_generation(supplied.secondary.as_payload())
            ),
        )
    else:
        primary = _normalize_generation(generation)
        roles = RoleGenerations(
            primary=_role_generation(primary),
            v1=RoleGeneration(
                published_revision=primary["published_revision"],
                reset_epoch=primary["reset_epoch"],
                definition_revision=primary["definition_revision"],
                fingerprint=v1_definition_fingerprint,
            ),
            secondary=_role_generation(primary),
        )
    _require_role_generations(roles, v1_definition_fingerprint, explicit=explicit)
    return roles


def _as_role_generation(role: RoleGeneration) -> RoleGeneration:
    """Return a role generation unchanged (the model already validated its shape)."""
    return RoleGeneration(
        published_revision=role.published_revision,
        reset_epoch=role.reset_epoch,
        definition_revision=role.definition_revision,
        fingerprint=role.fingerprint,
    )


def _role_generation(payload: dict[str, Any]) -> RoleGeneration:
    return RoleGeneration(
        published_revision=payload["published_revision"],
        reset_epoch=payload["reset_epoch"],
        definition_revision=payload["definition_revision"],
        fingerprint=payload["fingerprint"],
    )


def _require_role_generations(
    roles: RoleGenerations,
    v1_definition_fingerprint: str,
    *,
    explicit: bool,
) -> None:
    """Refuse an empty V1, a V2 fingerprint in V1, a republished V1 or aliased roles."""
    if roles.v1.published_revision is None or roles.v1.published_revision < 1:
        raise _RoleGenerationError(
            "V1: the retained V1 dashboard must report a published revision; an empty "
            "V1 dashboard cannot bind the V1 role"
        )
    if roles.v1.fingerprint != v1_definition_fingerprint:
        raise _RoleGenerationError(
            "V1: the V1 role carries the V2 fingerprint; it must be the pinned V1 "
            f"definition ({v1_definition_fingerprint[:12]}...)"
        )
    if roles.v1.definition_revision != roles.primary.definition_revision:
        raise _RoleGenerationError(
            "V1: the V1 binding was republished under another definition revision; the "
            "retained V1 binding must keep the fixture's definition revision"
        )
    if explicit and roles.secondary == roles.primary:
        raise _RoleGenerationError(
            "the secondary (low-budget) role aliases the primary's generation; it must "
            "record its own published V2 generation"
        )


def _role_generation_problems(document: dict[str, Any]) -> list[str]:
    """Every way the declared role generations fail, without rejecting valid defaults."""
    roles = document.get("role_generations")
    if not isinstance(roles, dict) or set(roles) != set(GENERATION_ROLES):
        return ["exactly the three role generations must be declared"]
    problems: list[str] = []
    primary = roles["primary"]
    if not isinstance(primary.get("expect_first_publication"), int) or (
        primary["expect_first_publication"] < 1
    ):
        problems.append("the primary must record its expected first publication")
    v1 = roles["v1"]
    if (
        not isinstance(v1.get("published_revision"), int)
        or v1["published_revision"] < 1
    ):
        problems.append(
            "the V1 role must report a published revision (no empty V1 dashboard)"
        )
    retained = document.get("retained_data") or {}
    if v1.get("fingerprint") != retained.get("v1_definition_fingerprint"):
        problems.append("the V1 role must carry the pinned V1 definition fingerprint")
    if v1.get("definition_revision") != primary.get("definition_revision"):
        problems.append(
            "the retained V1 binding must keep the fixture's definition revision"
        )
    secondary = roles["secondary"]
    if not isinstance(secondary.get("published_revision"), int) or (
        secondary["published_revision"] < 1
    ):
        problems.append("the secondary role must report its published V2 generation")
    if secondary.get("fingerprint") == v1.get("fingerprint"):
        problems.append(
            "the secondary role must not carry the V1 definition fingerprint"
        )
    return problems


def probe_invocation(handoff: PresentationHandoff) -> str:
    """The runbook's executable, shell-quoted probe command for this handoff."""
    return shlex.join(handoff.probe_arguments())


def _dashboard_binding(roles: RoleGenerations) -> DashboardBinding:
    """The three roles bound to their origins, each with its own generation.

    The primary is an empty, already-provisioned target the probe fills with the
    fixture's one public revision, so its observed generation has no
    ``published_revision``; ``binding.generation`` is the revision the probe then
    reads back. The V1 binding is the *retained* published generation of a separate
    dashboard under the V1 definition; it is never republished by this handoff. The
    low-budget target already publishes the fixture under the secondary's own V2
    generation and is read-only.
    """
    primary_read = {**roles.primary.as_payload(), "published_revision": None}
    per_role = {
        ROLE_PRIMARY: primary_read,
        ROLE_V1: roles.v1.as_payload(),
        ROLE_LOW_BUDGET: roles.secondary.as_payload(),
    }
    publishes = {ROLE_PRIMARY: False, ROLE_V1: False, ROLE_LOW_BUDGET: True}
    dashboards: dict[str, LocalDashboard] = {}
    for role in DASHBOARD_ROLES:
        username_env, password_env = _credential_env(role)
        dashboards[role] = LocalDashboard(
            role=role,
            base_url_env=_base_url_env(role),
            dashboard_id_env=_dashboard_id_env(role),
            username_env=username_env,
            password_env=password_env,
            package_applied=True,
            publishes_fixture=publishes[role],
            generation=dict(per_role[role]),
        )
    return DashboardBinding(
        origin_env=_base_url_env(ROLE_PRIMARY),
        low_budget_origin_env=_base_url_env(ROLE_LOW_BUDGET),
        dashboards=dashboards,
        generation=roles.primary.as_payload(),
        roles=roles,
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
        "## Row budget (measured on the published secondary fixture, never guessed)",
        "",
        f"- observed scoped totals: {json.dumps(budget.observed_scoped_totals, sort_keys=True)} "
        f"(market + structure = combined {budget.combined_total})",
        f"- `DATA__MAX_ROWS_TOTAL` (both origins): {budget.max_rows_total} "
        f"(>= the larger scoped total and < the combined total)",
        f"- `DATA__MAX_ROWS_PER_GRAPH` (both origins): {budget.max_rows_per_graph} "
        f"(the observed largest chart)",
        f"- per-chart observed rows: {json.dumps(budget.chart_counts, sort_keys=True)}",
        f"- low-budget origin only: `DATA__MAX_ROWS_TOTAL={budget.low_budget_max_rows_total()}` "
        f"(strictly below {budget.max_rows_total}, above the largest chart); the combined "
        "read exceeds it while each scoped read fits.",
        "",
        "### Apply the measured budget (exact steps)",
        "",
        "```bash",
        "# On each isolated API's own configuration (never the primary for the low budget):",
        f"export DATA__MAX_ROWS_PER_GRAPH={budget.max_rows_per_graph}",
        f"export DATA__MAX_ROWS_TOTAL={budget.max_rows_total}",
        f"export DATA__MAX_ROWS_TOTAL={budget.low_budget_max_rows_total()}  # low-budget origin only",
        "# Restart the API process so the settings are re-read; a running process keeps",
        "# the previous caps:",
        "docker compose -p <owned-project> restart app",
        "```",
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
        "## Role generations (recorded separately, verified separately)",
        "",
        f"- primary expected first publication: `{handoff.binding.roles.primary.published_revision}` "
        "(the target starts empty; the probe reads this revision back)",
        f"- retained V1 published revision: `{handoff.binding.roles.v1.published_revision}` "
        f"under the V1 definition `{handoff.binding.roles.v1.fingerprint[:12]}…`",
        f"- secondary (low-budget) V2 published revision: "
        f"`{handoff.binding.roles.secondary.published_revision}` under "
        f"`{handoff.binding.roles.secondary.fingerprint[:12]}…`",
        "- the low-budget/calibration requests carry the secondary's own generation, never the",
        "  primary's; a V2 fingerprint in the V1 role, an empty V1 dashboard, a republished",
        "  V1 binding or an aliased role is refused before the fixture is generated.",
        "",
        "## Probe invocation",
        "",
        "```bash",
        probe_invocation(handoff),
        "```",
        "",
        "Before the first write the probe refuses a missing variable, an aliased",
        "low-budget origin, a manifest not bound to the recorded generations and CSV",
        "bytes that are not the manifest's. Before any handoff is staged,",
        "`probe_preconditions.json` is checked here: distinct origins, the three role",
        "generations, the empty primary, the published low-budget target, agreeing",
        "retained-data fingerprints, differing definition fingerprints and the budget.",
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
        key
        for key in (
            "published_revision",
            "reset_epoch",
            "definition_revision",
            "fingerprint",
        )
        if key not in raw
    ]
    if missing:
        raise ValueError("Generation is missing: " + ", ".join(missing))
    published = raw["published_revision"]
    if not isinstance(published, int) or isinstance(published, bool) or published < 1:
        raise ValueError(
            "Generation published_revision must be a published revision (>= 1)"
        )
    for key in ("reset_epoch", "definition_revision"):
        if not isinstance(raw[key], int) or isinstance(raw[key], bool):
            raise ValueError(f"Generation {key} must be an integer")
    fingerprint = str(raw["fingerprint"]).strip().lower()
    if len(fingerprint) != 64 or any(
        char not in string.hexdigits for char in fingerprint
    ):
        raise ValueError("Generation fingerprint must be a 64-character hex digest")
    return {
        "published_revision": published,
        "reset_epoch": raw["reset_epoch"],
        "definition_revision": raw["definition_revision"],
        "fingerprint": fingerprint,
    }


def _preconditions_problems(
    document: dict[str, Any],
    manifest: dict[str, Any],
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
    problems.extend(_role_generation_problems(document))
    retained = document.get("retained_data") or {}
    manifest_fingerprints = manifest.get("fingerprints") or {}
    overridden = (manifest_fingerprints.get("overridden") or [""])[0]
    if retained.get("agree") is not False:
        problems.append("the versioned retained-data fingerprints must differ")
    if retained.get("differ_from_v1") is not True:
        problems.append("the retained-data contract must move between versions")
    if retained.get("differ") is not True:
        problems.append("the definition fingerprints must differ")
    if overridden and retained.get("v2_definition_fingerprint") != overridden:
        problems.append(
            "the V2 definition fingerprint must be the fixture's overridden definition"
        )
    declared_budget = document.get("budget") or {}
    fixture_budget = manifest.get("budget") or {}
    for key in (
        "max_rows_total",
        "max_rows_per_graph",
        "chart_rows",
        "bulk_read_exceeds_total",
        "source",
        "observed_scoped_totals",
    ):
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
    scoped_totals = fixture_budget.get("observed_scoped_totals") or {}
    if not scoped_totals:
        problems.append("the fixture budget records no observed scoped totals")
    elif isinstance(max_total, int):
        if not max(scoped_totals.values()) <= max_total < sum(scoped_totals.values()):
            problems.append(
                "the fixture's total budget must be at least the larger scoped total "
                "and below the combined total"
            )
    if fixture_budget.get("source") != BUDGET_SOURCE:
        problems.append("the fixture budget must record its observed source")
    declared_effective = declared_budget.get("effective") or {}
    declared_scoped = declared_budget.get("scoped") or {}
    declared_configured = declared_budget.get("configured") or {}
    if declared_effective.get("max_rows_total") != (
        declared_configured.get("max_rows_total")
    ):
        problems.append(
            "the effective row cap must be the cap the observed scoped totals certify"
        )
    if declared_effective != {
        "max_rows_total": declared_effective.get("max_rows_total"),
        "max_rows_per_graph": declared_effective.get("max_rows_per_graph"),
    } or set(declared_effective) != {"max_rows_total", "max_rows_per_graph"}:
        problems.append(
            "the effective row cap must name exactly its total and per-graph bound"
        )
    if declared_scoped.get("max_rows_total") != (
        declared_effective.get("max_rows_total", 0) + 1
    ):
        problems.append("the scoped row cap must be one row above the effective one")
    if declared_configured != declared_effective:
        problems.append(
            "the capture is bound to a different effective row cap than the configuration; "
            "the probe would refuse every budget response"
        )
    # The per-graph bound is checked against *observed* data rather than against
    # itself: an attested bound that exceeds the widest chart the fixture actually
    # rendered would allow a chart to return more rows than the capture observed,
    # so the probe would refuse it (081 W-1). Only the attested blocks are
    # bounded -- the packaged ``recommended`` defaults are provenance, recorded
    # separately and never reconciled with observed data.
    widest_chart = max(chart_rows.values()) if chart_rows else 0
    if widest_chart:
        for label, block in (
            ("scoped", declared_scoped),
            ("effective", declared_effective),
            ("configured", declared_configured),
        ):
            attested = block.get("max_rows_per_graph")
            if isinstance(attested, int) and attested > widest_chart:
                problems.append(
                    f"the {label} max_rows_per_graph must not exceed the widest observed "
                    f"chart ({widest_chart} rows)"
                )
    if (declared_budget.get("recommended") or {}) == declared_effective:
        problems.append(
            "the recommended packaged defaults cannot stand in for the effective row cap"
        )
    return problems


def prepare_presentation_fixture(
    workspace: Path,
    frozen_v1: Path,
    *,
    generation: dict[str, Any] | None = None,
    role_generations: RoleGenerations | None = None,
    budget_inputs: BudgetInputs | None = None,
) -> PresentationHandoff:
    """Stage the frozen V1 resource, the shipped V2 resource and the fixture.

    ``workspace`` must be an absolute directory the operator owns; it is the only
    location this function writes to and no credential is accepted or recorded:
    the handoff names credential *variables*, never values. The handoff binds the
    secondary (published) origin and the primary (empty) role explicitly.

    ``frozen_v1`` is the operator-supplied frozen V1 resource: a directory or zip
    exported from :data:`FROZEN_V1_REVISION` (see :func:`read_frozen_v1`). The
    shipped V2 resource is the packaged ``theiss`` resource of this checkout.

    ``generation`` binds the primary's expected first publication:
    ``published_revision`` (>= 1), ``reset_epoch``, ``definition_revision`` and
    ``fingerprint``. Omitted, the values of the ``MKOBI_GENERATION`` JSON object
    are used. ``role_generations`` records the three roles separately (primary,
    retained V1, secondary); when supplied it replaces the derived roles. An empty
    V1 dashboard, a V2 fingerprint in the V1 role, a republished V1 binding or an
    aliased secondary is refused with :class:`ValueError` before the fixture is
    written (task 078).

    ``budget_inputs`` is the captured answer read from the published secondary
    fixture, together with a client that rechecks it through the probe's own
    budget step (task 077). The row-budget interval is derived from it; without a
    certifying capture preparation refuses instead of publishing the packaged
    default (:class:`RowBudgetRefused`).
    """
    owned = _validate_destination(Path(workspace))
    owned.mkdir(parents=True, exist_ok=True)

    repository = Path(__file__).resolve().parents[2]
    v1_source = Path(frozen_v1).resolve()
    if v1_source == repository or v1_source.is_relative_to(
        repository / V1_RESOURCE_DIR
    ):
        raise ValueError(
            "The frozen V1 resource must not be the shipped packaged resource; "
            f"export {FROZEN_V1_REVISION} into an operator-owned directory"
        )
    v1 = _stage_resource(
        owned / V1_STAGE_DIRNAME,
        "v1",
        str(v1_source),
        read_frozen_v1(v1_source),
    )
    v2_files = {
        filename: (repository / V1_RESOURCE_DIR / filename).read_bytes()
        for filename in RESOURCE_FILENAMES
    }
    v2 = _stage_resource(owned / V2_STAGE_DIRNAME, "v2", "packaged", v2_files)

    if v1.data_fingerprint == v2.data_fingerprint:
        raise ValueError(
            "The frozen V1 and shipped V2 resources share a retained-data fingerprint; "
            "processor version 2 must change the retained-data contract"
        )
    if v1.definition_fingerprint == v2.definition_fingerprint:
        raise ValueError("The V1 and V2 presentation definitions are identical")

    roles = _resolve_role_generations(
        generation,
        role_generations,
        v1_definition_fingerprint=v1.definition_fingerprint,
        explicit=role_generations is not None,
    )
    binding = _dashboard_binding(roles)
    budget = _calibrated_interval(budget_inputs, roles.secondary.as_payload())

    live = generate_live_fixture(owned / "fixture", budget=budget)
    if definition_fingerprints(_overridden_definition(live.overrides_dir))[0] != (
        v2.definition_fingerprint
    ):
        raise ValueError(
            "The generated overrides do not reproduce the shipped V2 presentation"
        )

    # The probe's constrained manifest is the fixture's exact bytes with only its
    # ``expected_generation`` field bound; the published fixture copy keeps the
    # 002 manifest byte for byte (fingerprints and all), so both are written.
    published_manifest = owned / PUBLISHED_MANIFEST_NAME
    published_manifest.write_bytes(live.manifest_bytes)
    probe_manifest = owned / PROBE_MANIFEST_NAME
    # The API exposes no row cap, so the probe manifest attests it: the probe
    # refuses to reconcile budget responses against a missing one (task 081).
    probe_document = json.loads(
        bind_generation(
            live.manifest_bytes,
            roles.primary.as_payload(),
            secondary_generation=roles.secondary.as_payload(),
            v1_generation=roles.v1.as_payload(),
        )
    )
    probe_document[DASHBOARD_ROW_EVIDENCE] = dashboard_row_evidence(budget)
    probe_manifest.write_bytes(_serialize_manifest(probe_document))

    handoff_path = owned / "handoff.json"
    handoff_bytes = _serialize_manifest(
        _handoff_document(
            workspace=owned,
            live=live,
            v1=v1,
            v2=v2,
            binding=binding,
            budget=budget,
        )
    )
    handoff_path.write_bytes(handoff_bytes)
    conditions_path = owned / "probe_preconditions.json"
    conditions_path.write_bytes(
        _serialize_manifest(
            _preconditions_document(binding=binding, budget=budget, v1=v1, v2=v2)
        )
    )
    problems = _preconditions_problems(
        json.loads(conditions_path.read_text(ENCODING)),
        live.manifest,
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
        owned,
        v1.data_fingerprint[:12],
        v1.definition_fingerprint[:12],
    )
    return staging


def _main(argv: list[str] | None = None) -> int:
    """Prepare one handoff workspace from the command line.

    ``python -m tests.dashboard_packages.theiss_v2_live_fixture --workspace DIR
    --frozen-v1 SRC --manifest PROBE_MANIFEST --capture captured.json`` with
    ``MKOBI_GENERATION`` in the environment. ``--manifest`` is the probe manifest
    bound to the run's generation and ``--capture`` the recorded three-result
    answer read from the published secondary fixture (see ``BudgetCapture``); the
    interval is derived only after the capture passes the probe's recheck on the
    live secondary origin. The command prints only the staged paths and bounds.
    """
    import argparse

    from tests.dashboard_packages import theiss_v2_live_checks as probe

    parser = argparse.ArgumentParser(
        description="Stage the isolated DV2 presentation fixture handoff.",
    )
    parser.add_argument(
        "--workspace",
        required=True,
        type=Path,
        help="absolute operator-owned workspace directory",
    )
    parser.add_argument(
        "--frozen-v1",
        required=True,
        type=Path,
        help=f"directory or zip exported from {FROZEN_V1_REVISION}",
    )
    parser.add_argument(
        "--manifest",
        required=True,
        type=Path,
        help="probe manifest bound to the run's recorded generation",
    )
    parser.add_argument(
        "--capture",
        required=True,
        type=Path,
        help="the captured market/structure/combined results to derive the "
        "row budget from (never the packaged default)",
    )
    arguments = parser.parse_args(argv)
    target = probe.ProbeTarget.from_environment(os.environ)
    manifest = probe.load_manifest(arguments.manifest)
    results = json.loads(Path(arguments.capture).read_text(ENCODING))
    transport = probe.live_recheck_client()
    try:
        handoff = prepare_presentation_fixture(
            arguments.workspace,
            arguments.frozen_v1,
            budget_inputs=BudgetInputs(
                target=target,
                client=transport,
                clock=probe.system_clock(),
                manifest=manifest,
                results=results,
            ),
        )
    finally:
        close = getattr(transport, "close", None)
        if close is not None:
            close()
    sys.stdout.write(
        f"handoff: {handoff.handoff_path}\n"
        f"preconditions: {handoff.probe_preconditions}\n"
        f"runbook: {handoff.runbook_path}\n"
        f"probe manifest: {handoff.manifest_path}\n"
        f"row budget: {handoff.budget.max_rows_total} total / "
        f"{handoff.budget.max_rows_per_graph} per graph\n"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - the operator's entry point
    raise SystemExit(_main())
