"""Deterministic first-stage qualification fixture, oracles and result contract.

This module is the pure half of task 510: it owns the Theiss first-stage
synthetic recipe, its deterministic CSV bytes, the independent expected
batch/chart/option oracles, the timing statistics, and the sanitized
``mkobi.qualification-cell/v1`` result builder. It imports no production
service, repository, data or API module, so the expected numbers are derived
from the recipe's own arithmetic rather than from the live query path.

The approved scope (PO decision 519, corrected 2026-12-20) is exact:

* 1x base corpus: 180 dates over 2025 and 2026, 2 audiences, 8 brands,
  4 categories, 2 advertisers and one fact per ``(date, audience, brand)``
  (2,880 facts; 2,880 stored rows on each of 8 stored graphs = 23,040 rows);
* 3x row/fact-volume variant at fixed distinct cardinality: three category
  variants per brand, so 8,640 facts and 69,120 stored rows while every
  dimension cardinality stays unchanged. It is never called 10x and is not
  cardinality or period growth;
* disjoint APPEND variant: new 2024 dates only (1,440 facts, 11,520 stored
  rows), so post-append state is 4,320 rows per graph and revision 2 with
  ``overlap.level == "none"`` and ``confirmation_required == false``.

Measured limits are recorded honestly: the fixture stays below the unchanged
production output caps (``max_rows_per_graph=2000``, ``max_rows_total=20000``),
so the exact output-limit refusal is unmeasured and no cap is relaxed.
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any
from uuid import UUID

# --- Recipe identity ---------------------------------------------------------

RECIPE_NAME = "theiss-first-stage-synthetic-v1"
RECIPE_VERSION = "v1"
PACKAGE_KEY = "theiss"
PACKAGE_VERSION = "2.0.0"
PACKAGE_SCHEMA_VERSION = 1
PACKAGE_PROCESSOR = "theiss_v1"
PACKAGE_PROCESSOR_VERSION = 2
PACKAGE_APPEND_POLICY = "date_only"
#: ``definition_fingerprints(load_dashboard_package("theiss"))`` for 2.0.0.
PACKAGE_FINGERPRINT = "889b5fdbcde7549b0198a8cc2658bece1e8da7a1bc10e606f9b9489d36335cf1"
PACKAGE_DATA_CONTRACT_FINGERPRINT = (
    "b2e48fd93d5d936bd0bd872857ce29af8489856f9675ea9b6a8b42a436dbc281"
)
BUSINESS_TIMEZONE = "UTC"

CSV_DELIMITER = ";"
CSV_ENCODING = "utf-8"
DECIMAL_SEPARATOR = ","

CSV_HEADERS: tuple[str, ...] = (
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
    "QuantitySum",
)

#: The two declared members, split by audience.
MEMBER_FILES: tuple[tuple[str, str], ...] = (
    ("member-a.csv", "A1"),
    ("member-b.csv", "A2"),
)
AUDIENCES: tuple[str, ...] = ("A1", "A2")
BRANDS: tuple[str, ...] = tuple(f"B{index:02d}" for index in range(1, 9))
CATEGORIES: tuple[str, ...] = ("C1", "C2", "C3", "C4")
ADVERTISERS: tuple[str, ...] = ("Adv1", "Adv2")

MEASURES: tuple[str, ...] = (
    "RtgPerSum",
    "StandRtgPerSum",
    "SalesRtgPerSum",
    "StandSalesRtgPerSum",
)
#: Constant per-fact measures; every fact observes every declared measure.
FACT_METRICS: dict[str, float] = {
    "RtgPerSum": 10.0,
    "StandRtgPerSum": 5.0,
    "SalesRtgPerSum": 20.0,
    "StandSalesRtgPerSum": 8.0,
    "QuantitySum": 1.0,
}

SEGMENT_VALUES: dict[str, tuple[str, ...]] = {
    "duration_seconds": ("10", "20", "30", "40", "50"),
    "ad_type": ("T1", "T2", "T3", "T4"),
    "distribution": ("D1", "D2", "D3"),
    "prime_status": ("Prime", "Unknown"),
    "position": ("P1", "P2", "P3", "P4"),
    "channel": ("C1", "C2", "C3", "C4"),
}
#: A source channel label whose processor-derived ``channel`` is the C-code.
SOURCE_CHANNELS: dict[str, str] = {
    channel: f"{channel} (Synthetic Feed)" for channel in SEGMENT_VALUES["channel"]
}

BASE_DATES: tuple[str, ...] = tuple(
    day.isoformat()
    for year in (2025, 2026)
    for day in (
        date(year, 1, 1) + timedelta(days=offset)
        for offset in range((date(year, 4, 1) - date(year, 1, 1)).days)
    )
)
#: 2024 is a leap year, so Q1 has 91 calendar days. The approved APPEND
#: cardinality is 90 disjoint dates (1,440 facts, equal 90-day year totals);
#: the 90-date window therefore ends on 2024-03-30 inclusive.
APPEND_DATE_COUNT = 90
APPEND_DATES: tuple[str, ...] = tuple(
    (date(2024, 1, 1) + timedelta(days=offset)).isoformat()
    for offset in range(APPEND_DATE_COUNT)
)

STORED_GRAPH_KEYS: tuple[str, ...] = (
    "annual-brand-volume",
    "duration-mix",
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "position-mix",
    "channel-mix",
    "weekly-weight-scatter",
)
STORED_GRAPH_COUNT = len(STORED_GRAPH_KEYS)

#: Chart local ids in package declaration / layout order.
CHART_ORDER: tuple[str, ...] = (
    "annual-brand-volume",
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
    "duration-mix",
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "position-mix",
    "channel-mix",
    "weekly-weight-scatter",
)
CHART_CODES: dict[str, str] = {
    "annual-brand-volume": "G01",
    "annual-brand-share": "G02",
    "brand-year-comparison": "G03",
    "weekly-brand-comparison": "G04",
    "duration-mix": "G05",
    "ad-type-mix": "G06",
    "distribution-mix": "G07",
    "prime-mix": "G08",
    "position-mix": "G09",
    "channel-mix": "G10",
    "weekly-weight-scatter": "G11",
}
STORED_GRAPH_FOR_CHART: dict[str, str] = {
    "annual-brand-volume": "annual-brand-volume",
    "annual-brand-share": "annual-brand-volume",
    "brand-year-comparison": "annual-brand-volume",
    "weekly-brand-comparison": "annual-brand-volume",
    "duration-mix": "duration-mix",
    "ad-type-mix": "ad-type-mix",
    "distribution-mix": "distribution-mix",
    "prime-mix": "prime-mix",
    "position-mix": "position-mix",
    "channel-mix": "channel-mix",
    "weekly-weight-scatter": "weekly-weight-scatter",
}
#: Segment field per profile chart (G05-G10); None for the rest.
CHART_SEGMENT_FIELD: dict[str, str | None] = {
    "duration-mix": "duration_seconds",
    "ad-type-mix": "ad_type",
    "distribution-mix": "distribution",
    "prime-mix": "prime_status",
    "position-mix": "position",
    "channel-mix": "channel",
}

SELECTED_AUDIENCE = "A1"
SELECTED_MEASURE = "RtgPerSum"
SELECTED_PROFILE_YEAR = 2026
SELECTED_ENTITIES: tuple[str, ...] = ("B01", "B02")
CANONICAL_REFERENCE_DATE = "1970-01-01"
#: Pinned request bodies the scenario sends to the live Managed route.
FULL_DASHBOARD_REQUEST_BODY: dict[str, Any] = {
    "audience": SELECTED_AUDIENCE,
    "measure": SELECTED_MEASURE,
    "profile_year": SELECTED_PROFILE_YEAR,
    "entity_scope": {
        "dimension_mode": "brand",
        "category_ids": [],
        "entity_ids": list(SELECTED_ENTITIES),
    },
}
OPTIONS_CONTROL_ORDER: tuple[str, ...] = (
    "category",
    "audience",
    "entity_ids",
    "profile-year",
    "period",
    "rating",
    "dimension_mode",
)
OPTIONS_PAGE_LIMIT = 100
OPTIONS_REQUEST_BODY: dict[str, Any] = {
    "chart_ids": [],
    "audience": SELECTED_AUDIENCE,
    "measure": SELECTED_MEASURE,
    "profile_year": SELECTED_PROFILE_YEAR,
    "entity_scope": {
        "dimension_mode": "brand",
        "category_ids": [],
        "entity_ids": [],
    },
    "options": [
        {"control_id": control_id, "offset": 0, "limit": OPTIONS_PAGE_LIMIT}
        for control_id in OPTIONS_CONTROL_ORDER
    ],
}

#: Production output caps that remain unchanged (no cap is relaxed).
PRODUCTION_MAX_ROWS_PER_GRAPH = 2000
PRODUCTION_MAX_ROWS_TOTAL = 20000
PRODUCTION_MAX_GRAPHS_PER_DASHBOARD = 50
PRODUCTION_MANAGED_QUERY_TIMEOUT_SECONDS = 30
PRODUCTION_TEARDOWN_GRACE_SECONDS = 3.0

#: Samples protocol for read shapes.
READ_WARMUPS = 3
READ_MEASURED_SAMPLES = 30
MIN_P95_SAMPLES = 15
P95_METHOD = "nearest_rank_ceil_0.95n"
NOISE_MAX_DRIFT_FRACTION = 0.05
CONCURRENCY_CLIENT_COUNT = 4
CONCURRENCY_MAX_REQUESTS_PER_CLIENT = 30

#: DIA options-only target provenance (bounded fixture only).
DIA_OPTIONS_TARGET_MS = 200.0
DIA_TARGET_PROVENANCE = "519/507/504"

#: Canonical synthetic dashboard identifier used for pinned reference hashes.
CANONICAL_DASHBOARD_ID = "00000000-0000-4000-8000-000000000510"

#: Static package metadata mirrored from the immutable 2.0.0 resource files.
MEASURE_CATALOG: tuple[dict[str, Any], ...] = (
    {
        "id": "RtgPerSum",
        "label": "TVR",
        "family": "ordinary",
        "standardized": False,
    },
    {
        "id": "StandRtgPerSum",
        "label": "TVR 20 seconds",
        "family": "ordinary",
        "standardized": True,
    },
    {
        "id": "SalesRtgPerSum",
        "label": "Sales TVR",
        "family": "sales",
        "standardized": False,
    },
    {
        "id": "StandSalesRtgPerSum",
        "label": "Sales TVR 20 seconds",
        "family": "sales",
        "standardized": True,
    },
)
CONTEXT_CONTROLS: tuple[dict[str, Any], ...] = (
    {
        "control_id": "category",
        "label": "\u041a\u0430\u0442\u0435\u0433\u043e\u0440\u0438\u044f",
        "kind": "multiselect",
        "scope": "global",
        "binding": "row",
        "default_policy": "all",
        "default": None,
        "multiple": True,
        "required": False,
        "context_slots": ["audience", "date_interval"],
    },
    {
        "control_id": "period",
        "label": "\u041f\u0435\u0440\u0438\u043e\u0434",
        "kind": "date_interval",
        "scope": "global",
        "binding": "row",
        "default_policy": "loaded_range",
        "default": None,
        "multiple": False,
        "required": False,
        "context_slots": ["audience", "category_ids"],
    },
    {
        "control_id": "rating",
        "label": "\u0422\u0438\u043f \u0440\u0435\u0439\u0442\u0438\u043d\u0433\u043e\u0432",
        "kind": "select",
        "scope": "global",
        "binding": "measure",
        "default_policy": None,
        "default": "RtgPerSum",
        "multiple": False,
        "required": True,
        "context_slots": [],
    },
    {
        "control_id": "audience",
        "label": "\u0410\u0443\u0434\u0438\u0442\u043e\u0440\u0438\u044f",
        "kind": "select",
        "scope": "global",
        "binding": "row",
        "default_policy": "require_choice",
        "default": None,
        "multiple": False,
        "required": True,
        "context_slots": ["category_ids", "date_interval"],
    },
    {
        "control_id": "dimension_mode",
        "label": "\u0420\u0435\u0436\u0438\u043c",
        "kind": "select",
        "scope": "global",
        "binding": "parameter",
        "default_policy": None,
        "default": "brand",
        "multiple": False,
        "required": False,
        "context_slots": [],
    },
    {
        "control_id": "entity_ids",
        "label": "\u0411\u0440\u0435\u043d\u0434",
        "kind": "multiselect",
        "scope": "global",
        "binding": "parameter",
        "default_policy": None,
        "default": [],
        "multiple": True,
        "required": False,
        "context_slots": [
            "audience",
            "category_ids",
            "date_interval",
            "dimension_mode",
        ],
    },
    {
        "control_id": "profile-year",
        "label": "\u0413\u043e\u0434",
        "kind": "segmented",
        "scope": "profile",
        "binding": "row",
        "default_policy": "latest_year",
        "default": None,
        "multiple": False,
        "required": True,
        "context_slots": ["audience", "category_ids", "date_interval"],
    },
)


# --- Deterministic fixture ---------------------------------------------------


class FixtureVariant(StrEnum):
    """Approved fixture variants; no 10x or cardinality-growth variant exists."""

    BASE = "1x"
    TRIPLE = "3x"
    APPEND = "append"


class OracleState(StrEnum):
    """Stored corpus state a cell's query oracle describes."""

    FRESH_1X = "fresh_1x"
    READ_3X = "read_3x"
    POST_APPEND = "post_append"


@dataclass(frozen=True)
class VariantSpec:
    """One variant's dates, category multiplicity and resulting counts."""

    variant: FixtureVariant
    dates: tuple[str, ...]
    category_variants: int
    labels: str

    @property
    def date_count(self) -> int:
        return len(self.dates)

    @property
    def facts(self) -> int:
        return self.date_count * len(AUDIENCES) * len(BRANDS) * self.category_variants

    @property
    def facts_per_member(self) -> int:
        return self.facts // len(AUDIENCES)

    @property
    def stored_rows_per_graph(self) -> int:
        return self.facts

    @property
    def stored_rows_total(self) -> int:
        return self.facts * STORED_GRAPH_COUNT

    @property
    def aggregate_rows_per_member(self) -> int:
        return self.facts_per_member * STORED_GRAPH_COUNT


_VARIANT_SPECS: dict[FixtureVariant, VariantSpec] = {
    FixtureVariant.BASE: VariantSpec(
        variant=FixtureVariant.BASE,
        dates=BASE_DATES,
        category_variants=1,
        labels="row_fact_volume_1x_fixed_cardinality",
    ),
    FixtureVariant.TRIPLE: VariantSpec(
        variant=FixtureVariant.TRIPLE,
        dates=BASE_DATES,
        category_variants=3,
        labels="row_fact_volume_3x_fixed_cardinality_not_10x",
    ),
    FixtureVariant.APPEND: VariantSpec(
        variant=FixtureVariant.APPEND,
        dates=APPEND_DATES,
        category_variants=1,
        labels="disjoint_append_dates_1x",
    ),
}


def variant_spec(variant: FixtureVariant | str) -> VariantSpec:
    """Resolve one approved variant; unknown variants are refused."""
    resolved = FixtureVariant(str(variant))
    return _VARIANT_SPECS[resolved]


def _decimal(value: float) -> str:
    """Canonical decimal text with the package's comma decimal separator."""
    text = f"{float(value):.1f}"
    return text.replace(".", DECIMAL_SEPARATOR)


def _segment_value(segment: str, index: int) -> str:
    values = SEGMENT_VALUES[segment]
    return values[index % len(values)]


@cache
def fact_records(variant: FixtureVariant | str) -> tuple[dict[str, Any], ...]:
    """Every variant fact in deterministic member order.

    Segment fields cycle by ``(date_index, audience_index, brand_index)`` over
    the declared value sets; the three 3x category variants share that cycle so
    the distinct segment cardinality is unchanged.
    """
    spec = variant_spec(variant)
    records: list[dict[str, Any]] = []
    for date_index, day in enumerate(spec.dates):
        for audience_index, audience in enumerate(AUDIENCES):
            for brand_index, brand in enumerate(BRANDS):
                segment_index = date_index + audience_index + brand_index
                segments = {
                    segment: _segment_value(segment, segment_index)
                    for segment in SEGMENT_VALUES
                }
                for k in range(spec.category_variants):
                    category = CATEGORIES[(brand_index + k) % len(CATEGORIES)]
                    advertiser = ADVERTISERS[brand_index % len(ADVERTISERS)]
                    records.append({
                        "date": day,
                        "audience": audience,
                        "category": category,
                        "advertiser": advertiser,
                        "brand": brand,
                        "segments": segments,
                        "metrics": {
                            measure: FACT_METRICS[measure] for measure in MEASURES
                        },
                        "duration_seconds": int(segments["duration_seconds"]),
                        "channel": segments["channel"],
                        "source_channel": SOURCE_CHANNELS[segments["channel"]],
                    })
    return tuple(records)


def _member_rows(variant: FixtureVariant | str, audience: str) -> list[dict[str, Any]]:
    return [
        record for record in fact_records(variant) if record["audience"] == audience
    ]


def _csv_fields(record: Mapping[str, Any]) -> list[str]:
    segments = record["segments"]
    metrics = record["metrics"]
    return [
        "YES",
        str(record["date"]),
        str(record["audience"]),
        str(record["category"]),
        str(record["advertiser"]),
        str(record["brand"]),
        _decimal(metrics["RtgPerSum"]),
        _decimal(metrics["StandRtgPerSum"]),
        _decimal(metrics["SalesRtgPerSum"]),
        _decimal(metrics["StandSalesRtgPerSum"]),
        _decimal(record["duration_seconds"]),
        str(segments["ad_type"]),
        str(segments["distribution"]),
        str(segments["prime_status"]),
        str(segments["position"]),
        str(record["source_channel"]),
        _decimal(FACT_METRICS["QuantitySum"]),
    ]


@cache
def generate_members(
    variant: FixtureVariant | str,
) -> tuple[tuple[str, bytes], ...]:
    """Return deterministic ``(filename, bytes)`` pairs split by audience."""
    header = CSV_DELIMITER.join(CSV_HEADERS)
    members: list[tuple[str, bytes]] = []
    for filename, audience in MEMBER_FILES:
        lines = [header]
        lines.extend(
            CSV_DELIMITER.join(_csv_fields(record))
            for record in _member_rows(variant, audience)
        )
        payload = ("\n".join(lines) + "\n").encode(CSV_ENCODING)
        members.append((filename, payload))
    return tuple(members)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def member_digests(variant: FixtureVariant | str) -> dict[str, str]:
    """SHA-256 of every deterministic member CSV for one variant."""
    return {
        filename: sha256_bytes(payload)
        for filename, payload in generate_members(variant)
    }


def expected_batch_counts(variant: FixtureVariant | str) -> dict[str, int]:
    """Exact ``BatchCounts`` of one publication round for the variant."""
    spec = variant_spec(variant)
    return {
        "source_rows": spec.facts,
        "eligible_rows": spec.facts,
        "excluded_rows": 0,
        "aggregate_rows": spec.stored_rows_total,
    }


def expected_member_counts(
    variant: FixtureVariant | str,
) -> tuple[dict[str, int], ...]:
    """Exact per-member counts in declared member order."""
    spec = variant_spec(variant)
    return tuple(
        {
            "source_rows": spec.facts_per_member,
            "eligible_rows": spec.facts_per_member,
            "excluded_rows": 0,
            "aggregate_rows": spec.aggregate_rows_per_member,
        }
        for _filename, _audience in MEMBER_FILES
    )


def expected_stored_counts(
    variant: FixtureVariant | str, *, post_append: bool = False
) -> dict[str, int]:
    """Stored SQL row counts per graph and total for a variant/state."""
    spec = variant_spec(variant)
    rows_per_graph = spec.stored_rows_per_graph
    if post_append:
        if spec.variant != FixtureVariant.BASE:
            raise ValueError("post_append state requires the 1x fresh variant")
        rows_per_graph += variant_spec(FixtureVariant.APPEND).stored_rows_per_graph
    return {
        "graphs": STORED_GRAPH_COUNT,
        "rows_per_graph": rows_per_graph,
        "total_rows": rows_per_graph * STORED_GRAPH_COUNT,
    }


def expected_distinct_counts(variant: FixtureVariant | str) -> dict[str, Any]:
    """Distinct dimension and segment cardinalities of one variant."""
    records = fact_records(variant)
    distinct: dict[str, set[Any]] = {
        "dates": set(),
        "audiences": set(),
        "categories": set(),
        "advertisers": set(),
        "brands": set(),
    }
    segment_sets: dict[str, set[str]] = {segment: set() for segment in SEGMENT_VALUES}
    for record in records:
        distinct["dates"].add(record["date"])
        distinct["audiences"].add(record["audience"])
        distinct["categories"].add(record["category"])
        distinct["advertisers"].add(record["advertiser"])
        distinct["brands"].add(record["brand"])
        for segment, value in record["segments"].items():
            segment_sets[segment].add(value)
    return {
        "dates": len(distinct["dates"]),
        "audiences": len(distinct["audiences"]),
        "categories": len(distinct["categories"]),
        "advertisers": len(distinct["advertisers"]),
        "brands": len(distinct["brands"]),
        "segments": {segment: len(values) for segment, values in segment_sets.items()},
    }


def state_fact_records(state: OracleState | str) -> tuple[dict[str, Any], ...]:
    """Facts backing one query-oracle state."""
    resolved = OracleState(str(state))
    if resolved is OracleState.FRESH_1X:
        return fact_records(FixtureVariant.BASE)
    if resolved is OracleState.READ_3X:
        return fact_records(FixtureVariant.TRIPLE)
    if resolved is OracleState.POST_APPEND:
        return fact_records(FixtureVariant.BASE) + fact_records(FixtureVariant.APPEND)
    raise ValueError(f"unsupported oracle state: {resolved}")


def state_stored_counts(state: OracleState | str) -> dict[str, int]:
    resolved = OracleState(str(state))
    if resolved is OracleState.FRESH_1X:
        return expected_stored_counts(FixtureVariant.BASE)
    if resolved is OracleState.READ_3X:
        return expected_stored_counts(FixtureVariant.TRIPLE)
    return expected_stored_counts(FixtureVariant.BASE, post_append=True)


def recipe_document() -> dict[str, Any]:
    """The canonical recipe document whose SHA-256 the manifest pins."""
    specs = {
        spec.variant.value: {
            "dates": {
                "years": sorted({int(day[:4]) for day in spec.dates}),
                "start": spec.dates[0],
                "end": spec.dates[-1],
                "date_count": spec.date_count,
            },
            "category_variants_per_brand": spec.category_variants,
            "facts": spec.facts,
            "facts_per_member": spec.facts_per_member,
            "stored_rows_per_graph": spec.stored_rows_per_graph,
            "stored_rows_total": spec.stored_rows_total,
            "axis_label": spec.labels,
        }
        for spec in _VARIANT_SPECS.values()
    }
    return {
        "name": RECIPE_NAME,
        "version": RECIPE_VERSION,
        "package": {
            "key": PACKAGE_KEY,
            "version": PACKAGE_VERSION,
            "schema_version": PACKAGE_SCHEMA_VERSION,
            "processor": PACKAGE_PROCESSOR,
            "processor_version": PACKAGE_PROCESSOR_VERSION,
            "append_policy": PACKAGE_APPEND_POLICY,
            "fingerprint": PACKAGE_FINGERPRINT,
            "data_contract_fingerprint": PACKAGE_DATA_CONTRACT_FINGERPRINT,
        },
        "source_format": {
            "delimiter": CSV_DELIMITER,
            "encoding": CSV_ENCODING,
            "decimal_separator": DECIMAL_SEPARATOR,
            "headers": list(CSV_HEADERS),
        },
        "members": [
            {"filename": filename, "audience": audience}
            for filename, audience in MEMBER_FILES
        ],
        "dimensions": {
            "audiences": list(AUDIENCES),
            "brands": list(BRANDS),
            "categories": list(CATEGORIES),
            "advertisers": list(ADVERTISERS),
            "category_rule": "((brand_index - 1 + k) % 4) + 1 for k in category_variants",
            "advertiser_rule": "Adv1 for odd brand index, Adv2 for even brand index",
        },
        "segments": {
            "values": {
                segment: list(values) for segment, values in SEGMENT_VALUES.items()
            },
            "cycle_rule": ("(date_index + audience_index + brand_index) % len(values)"),
            "source_channel_rule": "{channel} (Synthetic Feed)",
        },
        "metrics": {
            "per_fact": dict(FACT_METRICS),
            "observed_measures": list(MEASURES),
        },
        "variants": specs,
        "scope": {
            "cells": [
                "baseline_1x",
                "read_3x",
                "fresh",
                "append",
                "concurrent_load",
            ],
            "three_x_is": "row_fact_volume_at_fixed_distinct_cardinality",
            "ten_x": "unmeasured_and_unapproved",
            "cardinality_growth": "unmeasured",
            "period_growth": "unmeasured",
            "overlap_confirmation": "unmeasured",
            "repeated_append": "unmeasured",
            "soak": "unmeasured",
            "export_render_apply": "unmeasured",
            "capacity_claim": "none",
        },
    }


def canonical_json_bytes(document: Any) -> bytes:
    """Deterministic compact JSON bytes used for canonical digests."""
    return json.dumps(
        document,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(document: Any) -> str:
    return sha256_bytes(canonical_json_bytes(document))


def recipe_sha256() -> str:
    """Canonical SHA-256 pinned as ``recipe.sha256`` in the manifest."""
    return canonical_sha256(recipe_document())


# --- Independent query/options oracles --------------------------------------

GROUP_ORDER: tuple[str, ...] = (
    *(f"brand:{entity}" for entity in SELECTED_ENTITIES),
    "others",
)
#: Entity facts behind the selected entities in one 90-day year/audience.
_PROFILE_YEAR = SELECTED_PROFILE_YEAR
_MARKET_CUTOFF_DATE = BASE_DATES[-1]
_PROFILE_SCOPE_START = f"{_PROFILE_YEAR}-01-01"
_PROFILE_SCOPE_END = f"{_PROFILE_YEAR}-12-31"


def _typed(value: float | int | None, reason: str | None = None) -> dict[str, Any]:
    return {"value": value, "reason": reason}


def _typed_value(value: float) -> dict[str, Any]:
    return {"value": float(value), "reason": None}


def _group_identity(group_id: str) -> dict[str, Any]:
    if group_id == "others":
        return {
            "kind": "others",
            "value": None,
            "id": "others",
            "label": "OTHERS",
        }
    _kind, _, value = group_id.partition(":")
    return {
        "kind": "brand",
        "value": value,
        "id": group_id,
        "label": value,
    }


def _groups_payload(group_ids: Sequence[str]) -> list[dict[str, Any]]:
    return [_group_identity(group_id) for group_id in group_ids]


def _group_of(record: Mapping[str, Any]) -> str:
    brand = str(record["brand"])
    if brand in SELECTED_ENTITIES:
        return f"brand:{brand}"
    return "others"


def _measure_value(record: Mapping[str, Any]) -> float:
    return float(record["metrics"][SELECTED_MEASURE])


def _sum_measure(records: Iterable[Mapping[str, Any]]) -> float:
    return float(sum(_measure_value(record) for record in records))


def _record_year(record: Mapping[str, Any]) -> int:
    return int(str(record["date"])[:4])


def _iso_week(record: Mapping[str, Any]) -> tuple[int, int]:
    iso = date.fromisoformat(str(record["date"])).isocalendar()
    return int(iso[0]), int(iso[1])


def _date_bounds(records: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    days = [str(record["date"]) for record in records]
    return min(days), max(days)


def _month_length(year: int, month: int) -> int:
    lengths = (
        31,
        29 if _is_leap(year) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    )
    return lengths[month - 1]


def _is_leap(year: int) -> bool:
    return (year % 4 == 0 and year % 100 != 0) or year % 400 == 0


def _iso_year_lacks_week53(iso_year: int) -> bool:
    jan1 = date(iso_year, 1, 1)
    weekday = jan1.isoweekday()
    if weekday == 4:
        return False
    return not (weekday == 3 and _is_leap(iso_year))


def _scope(
    *,
    profile: bool = False,
    weekly_periods: Sequence[Mapping[str, Any]] = (),
    current_partial_week: bool = False,
) -> dict[str, Any]:
    return {
        "audience": SELECTED_AUDIENCE,
        "category": None,
        "advertisers": [],
        "date_start": _PROFILE_SCOPE_START if profile else None,
        "date_end": _PROFILE_SCOPE_END if profile else None,
        "profile_year": _PROFILE_YEAR if profile else None,
        "iso_year": None,
        "iso_week_start": None,
        "iso_week_end": None,
        "current_partial_week": current_partial_week,
        "active_week_threshold": None,
        "weekly_periods": [dict(period) for period in weekly_periods],
        "prior_date_start": None,
        "prior_date_end": None,
        "prior_reason": None,
    }


def _observed_range(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    start, end = _date_bounds(records)
    return {
        "coverage": "observed_only",
        "observed_start": start,
        "observed_end": end,
    }


def _measure_coverage(
    *,
    observed_facts: int,
    applicable_facts: int,
    measured_facts: int,
    missing_dimension_facts: int = 0,
    ratio_observed_weeks: int | None = None,
    observed_measure: int | None = None,
) -> dict[str, Any]:
    observed = observed_facts if observed_measure is None else int(observed_measure)
    return {
        "strict": True,
        "observed_facts": int(observed_facts),
        "applicable_facts": int(applicable_facts),
        "measured_facts": int(measured_facts),
        "missing_dimension_facts": int(missing_dimension_facts),
        "ratio_observed_weeks": (
            None if ratio_observed_weeks is None else int(ratio_observed_weeks)
        ),
        "measures": {
            SELECTED_MEASURE: {
                "observed": observed,
                "available": observed > 0,
            }
        },
        "unavailable_reason": None if observed > 0 else "no_data",
    }


def _chart_payload(
    chart_id: str,
    *,
    status: str,
    scope: Mapping[str, Any],
    groups: Sequence[str],
    rows: list[dict[str, Any]],
    comparisons: list[dict[str, Any]] | None = None,
    annotations: list[dict[str, Any]] | None = None,
    scatter_points: list[dict[str, Any]] | None = None,
    scatter_summaries: list[dict[str, Any]] | None = None,
    true_row_count: int,
    returned_row_count: int | None = None,
    unavailable_reason: str | None = None,
    comparable_ytd: dict[str, Any] | None = None,
    segment_order: list[str] | None = None,
    profile_scatter: dict[str, Any] | None = None,
    metric_coverage: dict[str, Any] | None = None,
    observed_range: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chart_id": chart_id,
        "status": status,
        "scope": dict(scope),
        "groups": _groups_payload(groups),
        "rows": rows,
        "comparisons": comparisons or [],
        "annotations": annotations or [],
        "scatter_points": scatter_points or [],
        "scatter_summaries": scatter_summaries or [],
        "true_row_count": int(true_row_count),
        "returned_row_count": int(
            true_row_count if returned_row_count is None else returned_row_count
        ),
        "unavailable_reason": unavailable_reason,
    }
    if comparable_ytd is not None:
        payload["comparable_ytd"] = comparable_ytd
    if segment_order is not None:
        payload["segment_order"] = segment_order
    if profile_scatter is not None:
        payload["profile_scatter"] = profile_scatter
    if metric_coverage is not None:
        payload["metric_coverage"] = metric_coverage
    if observed_range is not None:
        payload["observed_range"] = observed_range
    return payload


def _year_group_counts(
    records: Sequence[Mapping[str, Any]],
) -> dict[int, dict[str, int]]:
    result: dict[int, dict[str, int]] = {}
    for record in records:
        year = _record_year(record)
        group = _group_of(record)
        bucket = result.setdefault(year, {})
        bucket[group] = bucket.get(group, 0) + 1
    return result


def _group_ids_present(records: Sequence[Mapping[str, Any]]) -> list[str]:
    present = {_group_of(record) for record in records}
    return [group for group in GROUP_ORDER if group in present]


def _annual_rows(
    records: Sequence[Mapping[str, Any]], *, with_share: bool
) -> list[dict[str, Any]]:
    per_year = _year_group_counts(records)
    rows: list[dict[str, Any]] = []
    for year in sorted(per_year):
        groups = per_year[year]
        year_total = float(sum(groups.values())) * _measure_value(records[0])
        for group in GROUP_ORDER:
            if group not in groups:
                continue
            value = float(groups[group]) * _measure_value(records[0])
            typed_values = {"value": _typed_value(value)}
            if with_share:
                typed_values["share"] = _typed_value(value / year_total)
            rows.append({
                "key": {"year": year, "group": group},
                "values": typed_values,
            })
    return rows


def _annual_g01(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rows = _annual_rows(records, with_share=False)
    annotations: list[dict[str, Any]] = []
    for year in sorted({_record_year(record) for record in records}):
        total = _sum_measure(r for r in records if _record_year(r) == year)
        annotations.append({
            "key": f"stack:year:{year}",
            "value": _typed_value(total),
            "kind": "stack_total",
            "dimensions": {"year": year},
        })
    return _chart_payload(
        "annual-brand-volume",
        status="complete",
        scope=_scope(),
        groups=GROUP_ORDER,
        rows=rows,
        annotations=annotations,
        true_row_count=len(rows),
        metric_coverage=_measure_coverage(
            observed_facts=len(records),
            applicable_facts=len(records),
            measured_facts=len(records),
        ),
        observed_range=_observed_range(records),
    )


def _annual_g02(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    rows = _annual_rows(records, with_share=True)
    return _chart_payload(
        "annual-brand-share",
        status="complete",
        scope=_scope(),
        groups=GROUP_ORDER,
        rows=rows,
        true_row_count=len(rows),
        metric_coverage=_measure_coverage(
            observed_facts=len(records),
            applicable_facts=len(records),
            measured_facts=len(records),
        ),
        observed_range=_observed_range(records),
    )


def _comparable_g03(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    cutoff = name_to_date = date.fromisoformat(_date_bounds(records)[1])
    del name_to_date
    windowed = [
        record
        for record in records
        if (
            date.fromisoformat(str(record["date"])).month,
            date.fromisoformat(str(record["date"])).day,
        )
        <= (cutoff.month, cutoff.day)
    ]
    rows = _annual_rows(windowed, with_share=False)
    windows: list[dict[str, Any]] = []
    for year in sorted({_record_year(record) for record in windowed}):
        year_records = [r for r in windowed if _record_year(r) == year]
        start, end = _date_bounds(year_records)
        windows.append({
            "year": year,
            "start": f"{year:04d}-01-01",
            "end": (
                f"{year:04d}-{cutoff.month:02d}-"
                f"{min(cutoff.day, _month_length(year, cutoff.month)):02d}"
            ),
            "observed_start": start,
            "observed_end": end,
        })
    metadata = {"cutoff": cutoff.isoformat(), "windows": windows}
    return _chart_payload(
        "brand-year-comparison",
        status="complete",
        scope=_scope(),
        groups=GROUP_ORDER,
        rows=rows,
        true_row_count=len(rows),
        comparable_ytd=metadata,
        metric_coverage=_measure_coverage(
            observed_facts=len(windowed),
            applicable_facts=len(windowed),
            measured_facts=len(windowed),
        ),
        observed_range=_observed_range(windowed),
    )


def _weekly_g04(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    weekly_counts: dict[tuple[int, int], dict[str, int]] = {}
    weekly_totals: dict[tuple[int, int], float] = {}
    for record in records:
        key = _iso_week(record)
        group = _group_of(record)
        bucket = weekly_counts.setdefault(key, {})
        bucket[group] = bucket.get(group, 0) + 1
        weekly_totals[key] = weekly_totals.get(key, 0.0) + _measure_value(record)
    rows: list[dict[str, Any]] = []
    comparisons: list[dict[str, Any]] = []
    for year, week in sorted(weekly_counts):
        for group in GROUP_ORDER:
            count = weekly_counts[(year, week)].get(group)
            if not count:
                continue
            key = {"iso_year": year, "iso_week": week, "group": group}
            value = float(count) * _measure_value(records[0])
            rows.append({"key": key, "values": {"value": _typed_value(value)}})
            prior = weekly_totals.get((year - 1, week))
            if prior is not None:
                prior_value = _typed_value(prior)
            elif week == 53 and _iso_year_lacks_week53(year - 1):
                prior_value = _typed(None, "missing_iso_week")
            else:
                prior_value = _typed(None, "no_prior_data")
            comparisons.append({"key": dict(key), "values": {"prior": prior_value}})
    annotations = [
        {
            "key": f"stack:iso:{year}:{week}",
            "value": _typed_value(total),
            "kind": "stack_total",
            "dimensions": {"iso_year": year, "iso_week": week},
        }
        for (year, week), total in sorted(weekly_totals.items())
    ]
    periods: list[dict[str, Any]] = []
    for year, week in sorted(weekly_counts):
        week_start = date.fromisocalendar(year, week, 1)
        week_end = date.fromisocalendar(year, week, 7)
        missing_prior = week == 53 and _iso_year_lacks_week53(year - 1)
        periods.append({
            "iso_year": year,
            "iso_week": week,
            "week_start": week_start.isoformat(),
            "week_end": week_end.isoformat(),
            "effective_start": week_start.isoformat(),
            "effective_end": week_end.isoformat(),
            "current_partial_week": False,
            "prior_start": (
                None
                if missing_prior
                else date.fromisocalendar(year - 1, week, 1).isoformat()
            ),
            "prior_end": (
                None
                if missing_prior
                else date.fromisocalendar(year - 1, week, 7).isoformat()
            ),
            "prior_reason": "missing_iso_week" if missing_prior else None,
        })
    return _chart_payload(
        "weekly-brand-comparison",
        status="complete",
        scope=_scope(weekly_periods=periods),
        groups=GROUP_ORDER,
        rows=rows,
        comparisons=comparisons,
        annotations=annotations,
        true_row_count=len(rows),
        metric_coverage=_measure_coverage(
            observed_facts=len(records),
            applicable_facts=len(records),
            measured_facts=len(records),
        ),
        observed_range=_observed_range(records),
    )


def _profile_records(records: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    return [r for r in records if _record_year(r) == _PROFILE_YEAR]


def _profile_segment_rows(
    records: Sequence[Mapping[str, Any]], segment_field: str
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    group_totals: dict[str, int] = {}
    segment_counts: dict[tuple[str, str], int] = {}
    for record in records:
        group = _group_of(record)
        group_totals[group] = group_totals.get(group, 0) + 1
        if segment_field == "duration_seconds":
            label = str(int(float(record["duration_seconds"])))
        elif segment_field == "channel":
            label = str(record["channel"])
        else:
            label = str(record["segments"][segment_field])
        segment_counts[(group, label)] = segment_counts.get((group, label), 0) + 1
    rows: list[dict[str, Any]] = []
    for group in GROUP_ORDER:
        if group not in group_totals:
            continue
        labels = sorted(
            (label for (gid, label) in segment_counts if gid == group),
            key=(
                (lambda label: (float(label), label))
                if segment_field == "duration_seconds"
                else (lambda label: label)
            ),
        )
        group_total = float(group_totals[group]) * _measure_value(records[0])
        for label in labels:
            count = segment_counts[(group, label)]
            value = float(count) * _measure_value(records[0])
            rows.append({
                "key": {"group": group, "segment": label},
                "values": {
                    "value": _typed_value(value),
                    "share": _typed_value(value / group_total),
                },
            })
    return rows, group_totals


def _profile_g05(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    profile = _profile_records(records)
    rows, group_totals = _profile_segment_rows(profile, "duration_seconds")
    annotations: list[dict[str, Any]] = []
    ordered_groups = sorted(
        group_totals,
        key=lambda gid: (
            gid.partition(":")[0],
            "" if gid == "others" else gid.partition(":")[2],
        ),
    )
    for group in ordered_groups:
        count = group_totals[group]
        raw_sum = float(count) * float(FACT_METRICS["RtgPerSum"])
        standard_sum = float(count) * float(FACT_METRICS["StandRtgPerSum"])
        average = 20.0 * standard_sum / raw_sum
        annotations.append({
            "key": group,
            "value": _typed_value(average),
            "kind": "duration_average",
            "dimensions": {"group": group},
        })
    return _chart_payload(
        "duration-mix",
        status="complete",
        scope=_scope(profile=True),
        groups=GROUP_ORDER,
        rows=rows,
        annotations=annotations,
        true_row_count=len(rows),
        metric_coverage=_measure_coverage(
            observed_facts=len(profile),
            applicable_facts=len(profile),
            measured_facts=len(profile),
        ),
        observed_range=_observed_range(profile),
    )


def _profile_segment_chart(
    records: Sequence[Mapping[str, Any]],
    *,
    chart_id: str,
    segment_field: str,
    rank_segments: bool = False,
) -> dict[str, Any]:
    profile = _profile_records(records)
    rows, _group_totals = _profile_segment_rows(profile, segment_field)
    segment_order: list[str] | None = None
    if rank_segments:
        volumes: dict[str, float] = {}
        for record in profile:
            label = (
                str(record["channel"])
                if segment_field == "channel"
                else str(record["segments"][segment_field])
            )
            volumes[label] = volumes.get(label, 0.0) + _measure_value(record)
        segment_order = sorted(volumes, key=lambda label: (-volumes[label], label))
    return _chart_payload(
        chart_id,
        status="complete",
        scope=_scope(profile=True),
        groups=GROUP_ORDER,
        rows=rows,
        true_row_count=len(rows),
        segment_order=segment_order,
        metric_coverage=_measure_coverage(
            observed_facts=len(profile),
            applicable_facts=len(profile),
            measured_facts=len(profile),
        ),
        observed_range=_observed_range(profile),
    )


def _profile_scatter_g11(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    profile = _profile_records(records)
    entity_week_sets: dict[str, set[tuple[int, int]]] = {}
    entity_rating: dict[str, float] = {}
    entity_facts: dict[str, int] = {}
    for record in profile:
        brand = str(record["brand"])
        entity_week_sets.setdefault(brand, set()).add(_iso_week(record))
        entity_rating[brand] = entity_rating.get(brand, 0.0) + _measure_value(record)
        entity_facts[brand] = entity_facts.get(brand, 0) + 1
    points: list[dict[str, Any]] = []
    for entity in SELECTED_ENTITIES:
        if entity not in entity_rating:
            continue
        weeks = len(entity_week_sets[entity])
        rating_weeks = weeks
        total = float(entity_rating[entity])
        points.append({
            "group": _group_identity(f"brand:{entity}"),
            "total_rating": total,
            "observed_weeks": weeks,
            "aww": total / rating_weeks,
        })
    market_size = len(entity_rating)
    market_rating = float(sum(entity_rating.values()))
    market_weeks = sum(len(weeks) for weeks in entity_week_sets.values())
    market_rating_weeks = market_weeks
    x_center = float(market_weeks) / float(market_size) if market_size else None
    y_center = (
        market_rating / float(market_rating_weeks) if market_rating_weeks else None
    )
    metadata = {
        "year": _PROFILE_YEAR,
        "points": points,
        "x_center": (
            _typed_value(x_center) if x_center is not None else _typed(None, "no_data")
        ),
        "y_center": (
            _typed_value(y_center) if y_center is not None else _typed(None, "no_data")
        ),
    }
    scoped_facts = sum(
        entity_facts[entity] for entity in SELECTED_ENTITIES if entity in entity_facts
    )
    rated_weeks = sum(
        len(entity_week_sets[entity])
        for entity in SELECTED_ENTITIES
        if entity in entity_week_sets
    )
    scoring_groups = [
        f"brand:{entity}" for entity in SELECTED_ENTITIES if entity in entity_rating
    ]
    return _chart_payload(
        "weekly-weight-scatter",
        status="complete",
        scope=_scope(profile=True),
        groups=scoring_groups,
        rows=[],
        true_row_count=len(points),
        profile_scatter=metadata,
        metric_coverage=_measure_coverage(
            observed_facts=scoped_facts,
            applicable_facts=scoped_facts,
            measured_facts=scoped_facts,
            ratio_observed_weeks=rated_weeks,
            observed_measure=scoped_facts,
        ),
        observed_range=_observed_range(profile),
    )


def _context_payload(
    *, measure: str = SELECTED_MEASURE, reference_date: str = CANONICAL_REFERENCE_DATE
) -> dict[str, Any]:
    measure_entry = next(entry for entry in MEASURE_CATALOG if entry["id"] == measure)
    return {
        "measures": {
            "selected": measure,
            "selected_label": measure_entry["label"],
            "family": measure_entry["family"],
            "standardized": measure_entry["standardized"],
            "catalog": [dict(entry) for entry in MEASURE_CATALOG],
        },
        "controls": [
            {
                **control,
                "default": (
                    list(control["default"])
                    if isinstance(control["default"], list)
                    else control["default"]
                ),
                "context_slots": list(control["context_slots"]),
            }
            for control in CONTEXT_CONTROLS
        ],
        "business_timezone": BUSINESS_TIMEZONE,
        "reference_date": reference_date,
    }


def _generation_payload(
    dashboard_id: str | UUID, *, published_revision: int | None
) -> dict[str, Any]:
    return {
        "dashboard_id": str(dashboard_id),
        "package_key": PACKAGE_KEY,
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "version": PACKAGE_VERSION,
        "definition_revision": 1,
        "data_contract_fingerprint": PACKAGE_DATA_CONTRACT_FINGERPRINT,
        "fingerprint": PACKAGE_FINGERPRINT,
        "published_revision": published_revision,
        "reset_epoch": 0,
    }


def expected_full_dashboard_response(
    state: OracleState | str,
    *,
    dashboard_id: str | UUID = CANONICAL_DASHBOARD_ID,
    published_revision: int | None = 1,
    reference_date: str = CANONICAL_REFERENCE_DATE,
) -> dict[str, Any]:
    """Exact expected full-dashboard response (all 11 charts) for one state."""
    records = state_fact_records(state)
    a1_records = [r for r in records if r["audience"] == SELECTED_AUDIENCE]
    charts = [
        _annual_g01(a1_records),
        _annual_g02(a1_records),
        _comparable_g03(a1_records),
        _weekly_g04(a1_records),
        _profile_g05(a1_records),
        _profile_segment_chart(
            a1_records,
            chart_id="ad-type-mix",
            segment_field="ad_type",
        ),
        _profile_segment_chart(
            a1_records,
            chart_id="distribution-mix",
            segment_field="distribution",
        ),
        _profile_segment_chart(
            a1_records,
            chart_id="prime-mix",
            segment_field="prime_status",
        ),
        _profile_segment_chart(
            a1_records,
            chart_id="position-mix",
            segment_field="position",
        ),
        _profile_segment_chart(
            a1_records,
            chart_id="channel-mix",
            segment_field="channel",
            rank_segments=True,
        ),
        _profile_scatter_g11(a1_records),
    ]
    days = sorted({str(record["date"]) for record in a1_records})
    start, end = days[0], days[-1]
    span_days = (date.fromisoformat(end) - date.fromisoformat(start)).days + 1
    coverage = {
        "coverage": "observed_only",
        "observed_start": start,
        "observed_end": end,
        "observed_date_count": len(days),
        "observed_gaps": len(days) < span_days,
    }
    return {
        "generation": _generation_payload(
            dashboard_id, published_revision=published_revision
        ),
        "context": _context_payload(
            measure=SELECTED_MEASURE, reference_date=reference_date
        ),
        "charts": charts,
        "options": [],
        "coverage": coverage,
        "total_returned_rows": sum(
            int(chart["returned_row_count"]) for chart in charts
        ),
        "output_limit_reached": False,
        "entity_scope": {
            "dimension_mode": "brand",
            "category_ids": [],
            "entity_ids": list(SELECTED_ENTITIES),
        },
    }


def _option_page(
    control_id: str,
    *,
    total_count: int,
    values: Sequence[str],
    valid: Sequence[str] = (),
    invalid: Sequence[str] = (),
    offset: int = 0,
    limit: int = OPTIONS_PAGE_LIMIT,
) -> dict[str, Any]:
    return {
        "control_id": control_id,
        "total_count": int(total_count),
        "offset": int(offset),
        "limit": int(limit),
        "values": [{"value": value, "label": value} for value in values],
        "validity": {
            "control_id": control_id,
            "valid": list(valid),
            "invalid": list(invalid),
        },
    }


def _validity(
    selected: Sequence[str], complete: Sequence[str]
) -> tuple[list[str], list[str]]:
    complete_set = set(complete)
    valid = [value for value in selected if value in complete_set]
    invalid = [value for value in selected if value not in complete_set]
    return valid, invalid


def expected_options_response(
    state: OracleState | str,
    *,
    dashboard_id: str | UUID = CANONICAL_DASHBOARD_ID,
    published_revision: int | None = 1,
    reference_date: str = CANONICAL_REFERENCE_DATE,
) -> dict[str, Any]:
    """Exact expected options-only response for the pinned options request."""
    records = state_fact_records(state)
    a1_records = [r for r in records if r["audience"] == SELECTED_AUDIENCE]
    request = OPTIONS_REQUEST_BODY
    pages: list[dict[str, Any]] = []
    for option_request in request["options"]:
        control_id = option_request["control_id"]
        offset = int(option_request.get("offset", 0))
        limit = int(option_request.get("limit", OPTIONS_PAGE_LIMIT))
        if control_id == "category":
            all_values = sorted({str(r["category"]) for r in a1_records})
            selected: tuple[str, ...] = ()
            candidates = [value for value in all_values if value not in selected]
            valid, invalid = _validity(selected, all_values)
            total_count = len(candidates)
            page = candidates[offset : offset + limit]
        elif control_id == "audience":
            all_values = sorted({str(r["audience"]) for r in records})
            selected = (request["audience"],)
            candidates = [value for value in all_values if value not in selected]
            valid, invalid = _validity(selected, all_values)
            total_count = len(candidates)
            page = candidates[offset : offset + limit]
        elif control_id == "entity_ids":
            all_values = sorted({str(r["brand"]) for r in a1_records})
            selected = tuple(request["entity_scope"]["entity_ids"])
            candidates = [value for value in all_values if value not in selected]
            valid, invalid = _validity(selected, all_values)
            total_count = len(candidates)
            page = candidates[offset : offset + limit]
        elif control_id == "profile-year":
            all_values = sorted({str(_record_year(r)) for r in a1_records})
            selected = (str(request["profile_year"]),)
            candidates = list(all_values)
            valid, invalid = _validity(selected, all_values)
            total_count = len(candidates)
            page = candidates[offset : offset + limit]
        elif control_id == "period":
            start, end = _date_bounds(a1_records)
            all_values = [start, end] if start != end else [start]
            selected = ()
            candidates = list(all_values)
            valid, invalid = _validity(selected, all_values)
            total_count = len(candidates)
            page = candidates[offset : offset + limit]
        elif control_id == "rating":
            all_values = [str(CONTEXT_CONTROLS[2]["default"])]
            selected = ()
            candidates = []
            valid, invalid = _validity(selected, all_values)
            total_count = 0
            page = []
        elif control_id == "dimension_mode":
            all_values = ["brand", "advertiser"]
            selected = (str(request["entity_scope"]["dimension_mode"]),)
            candidates = list(all_values)
            valid, invalid = _validity(selected, all_values)
            total_count = len(candidates)
            page = candidates[offset : offset + limit]
        else:
            raise ValueError(f"unsupported option control: {control_id}")
        pages.append(
            _option_page(
                control_id,
                total_count=total_count,
                values=page,
                valid=valid,
                invalid=invalid,
                offset=offset,
                limit=limit,
            )
        )
    return {
        "generation": _generation_payload(
            dashboard_id, published_revision=published_revision
        ),
        "context": _context_payload(
            measure=str(request["measure"]), reference_date=reference_date
        ),
        "charts": [],
        "options": pages,
        "coverage": {
            "coverage": "uncomputed",
            "observed_start": None,
            "observed_end": None,
            "observed_date_count": 0,
            "observed_gaps": False,
        },
        "total_returned_rows": 0,
        "output_limit_reached": False,
        "entity_scope": {
            "dimension_mode": "brand",
            "category_ids": [],
            "entity_ids": [],
        },
    }


def normalize_query_response(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Return the response with only the wall-clock ``context.reference_date`` removed."""
    normalized = json.loads(json.dumps(payload, allow_nan=False))
    context = normalized.get("context")
    if isinstance(context, dict):
        context.pop("reference_date", None)
    return normalized


def _diff_paths(expected: Any, actual: Any, path: str, limit: int) -> list[str]:
    if len(path) > 400:
        return [f"{path}: value differs"]
    if type(expected) is not type(actual):
        return [
            f"{path}: expected {type(expected).__name__}, got {type(actual).__name__}"
        ]
    if isinstance(expected, dict):
        mismatches: list[str] = []
        for key in sorted(set(expected) | set(actual)):
            if len(mismatches) >= limit:
                break
            child = f"{path}.{key}" if path else str(key)
            if key not in expected:
                mismatches.append(f"{child}: unexpected key")
            elif key not in actual:
                mismatches.append(f"{child}: missing key")
            else:
                mismatches.extend(
                    _diff_paths(
                        expected[key], actual[key], child, limit - len(mismatches)
                    )
                )
        return mismatches[:limit]
    if isinstance(expected, list):
        mismatches = []
        if len(expected) != len(actual):
            mismatches.append(
                f"{path}: expected {len(expected)} items, got {len(actual)}"
            )
        for index, (left, right) in enumerate(zip(expected, actual, strict=False)):
            if len(mismatches) >= limit:
                break
            mismatches.extend(
                _diff_paths(left, right, f"{path}[{index}]", limit - len(mismatches))
            )
        return mismatches[:limit]
    if expected != actual:
        return [f"{path}: expected {expected!r}, got {actual!r}"]
    return []


def compare_query_response(
    expected: Mapping[str, Any],
    actual: Mapping[str, Any],
    *,
    limit: int = 10,
) -> list[str]:
    """Exact normalized comparison; returns bounded mismatch paths."""
    left = normalize_query_response(expected)
    right = normalize_query_response(actual)
    if canonical_json_bytes(left) == canonical_json_bytes(right):
        return []
    return _diff_paths(left, right, "", max(1, limit))


def query_response_sha256(payload: Mapping[str, Any]) -> str:
    """Canonical SHA-256 of the normalized response (placeholder reference date)."""
    return canonical_sha256(normalize_query_response(payload))


# --- Statistics (runner-compatible nearest-rank semantics) ------------------


AA_METHOD = "chronological_half_and_duplicate_pair_interleaved_aa"


def _parse_chronological_samples(
    durations_ms: Sequence[float],
) -> tuple[list[float] | None, str | None]:
    chronological: list[float] = []
    for value in durations_ms:
        try:
            parsed = float(value)
        except (OverflowError, TypeError, ValueError):
            return None, "timing_statistics_unavailable"
        if not math.isfinite(parsed) or parsed < 0:
            return None, "timing_statistics_unavailable"
        chronological.append(parsed)
    return chronological, None


def _chronological_half_median_drift(
    chronological: Sequence[float],
) -> float | None:
    """First-half vs last-half median drift on the chronological sequence."""
    count = len(chronological)
    if count < 2:
        return None
    median_all = _median(chronological)
    if median_all <= 0:
        return None
    half = count // 2
    first = chronological[:half]
    second = chronological[count - half :]
    if not first or not second:
        return None
    try:
        return abs(_median(second) - _median(first)) / median_all
    except (OverflowError, ValueError, ZeroDivisionError):
        return None


def _duplicate_pair_aa_drift(chronological: Sequence[float]) -> float | None:
    """Duplicate-pair interleaved A/A drift.

    Consecutive chronological samples are paired as adjacent duplicate A/A
    requests; each pair's mean forms one block. Comparing the first and second
    halves of those block means detects temporal drift while cancelling bounded
    alternating jitter that is an ordering artifact, not trend.
    """
    pair_count = len(chronological) // 2
    if pair_count < 2:
        return None
    pair_means = [
        (chronological[2 * index] + chronological[2 * index + 1]) / 2.0
        for index in range(pair_count)
    ]
    return _chronological_half_median_drift(pair_means)


def temporal_aa_probe(durations_ms: Sequence[float]) -> dict[str, Any]:
    """Chronological and duplicate-pair A/A drift evidence for one sample set.

    Percentiles are computed on a sorted copy elsewhere; A/A drift is never
    derived from a sorted multi-set, because lower-vs-upper dispersion is not
    temporal drift. The decision drift prefers the duplicate-pair interleaved
    check when enough pairs exist, falling back to the chronological half
    median. Missing evidence is typed unavailable, never invented.
    """
    chronological, error = _parse_chronological_samples(durations_ms)
    if chronological is None:
        return {
            "count": len(durations_ms),
            "available": False,
            "unavailable": error or "timing_statistics_unavailable",
        }
    count = len(chronological)
    if count < 2:
        return {
            "count": count,
            "available": False,
            "method": AA_METHOD,
            "chronological_half_median_drift_fraction": None,
            "pair_interleaved_aa_drift_fraction": None,
            "aa_median_drift_fraction": None,
            "pair_count": count // 2,
            "reason": "insufficient_samples",
        }
    try:
        chronological_drift = _chronological_half_median_drift(chronological)
        pair_drift = _duplicate_pair_aa_drift(chronological)
    except (OverflowError, ValueError, ZeroDivisionError):
        return {
            "count": count,
            "available": False,
            "unavailable": "timing_statistics_unavailable",
        }
    decision = pair_drift if pair_drift is not None else chronological_drift
    return {
        "count": count,
        "available": decision is not None,
        "method": AA_METHOD,
        "chronological_half_median_drift_fraction": (
            round(chronological_drift, 6) if chronological_drift is not None else None
        ),
        "pair_interleaved_aa_drift_fraction": (
            round(pair_drift, 6) if pair_drift is not None else None
        ),
        "aa_median_drift_fraction": (
            round(decision, 6) if decision is not None else None
        ),
        "pair_count": count // 2,
    }


def duplicate_interleaved_aa_drift(
    samples_a: Sequence[float], samples_b: Sequence[float]
) -> dict[str, Any]:
    """Explicit duplicate-interleaved A/A probe over two duplicate sets."""
    parsed_a, error_a = _parse_chronological_samples(samples_a)
    parsed_b, error_b = _parse_chronological_samples(samples_b)
    if parsed_a is None or parsed_b is None:
        return {
            "available": False,
            "unavailable": error_a or error_b or "timing_statistics_unavailable",
        }
    if not parsed_a or not parsed_b:
        return {
            "available": False,
            "reason": "insufficient_samples",
            "count_a": len(parsed_a),
            "count_b": len(parsed_b),
        }
    median_a = _median(parsed_a)
    median_b = _median(parsed_b)
    denominator = _median([*parsed_a, *parsed_b])
    if denominator <= 0:
        return {
            "available": False,
            "reason": "zero_median_denominator",
            "count_a": len(parsed_a),
            "count_b": len(parsed_b),
        }
    return {
        "available": True,
        "method": "duplicate_interleaved_aa_median_drift",
        "count_a": len(parsed_a),
        "count_b": len(parsed_b),
        "median_a_ms": round(median_a, 3),
        "median_b_ms": round(median_b, 3),
        "aa_median_drift_fraction": round(abs(median_b - median_a) / denominator, 6),
    }


def run_stats(durations_ms: Sequence[float]) -> dict[str, Any]:
    """Nearest-rank p95 (only for n >= 15), median, spread and temporal A/A drift.

    Median, minimum, maximum, spread and nearest-rank p95 follow the same
    definitions as ``qualification_runner.run_stats`` and use a sorted copy.
    The A/A drift is a chronological/duplicate-pair probe (never sorted
    dispersion), and is reported unavailable when there are no usable pairs.
    The p95 is reported only when at least ``MIN_P95_SAMPLES`` samples exist;
    an insufficient sample never produces an invented percentile.
    """
    chronological, error = _parse_chronological_samples(durations_ms)
    if chronological is None:
        return {
            "count": len(durations_ms),
            "unavailable": error or "timing_statistics_unavailable",
        }
    ordered = sorted(chronological)
    count = len(ordered)
    if count == 0:
        return {"count": 0}
    probe = temporal_aa_probe(chronological)
    try:
        median_all = _median(ordered)
        stats: dict[str, Any] = {
            "count": count,
            "median_ms": round(median_all, 3),
            "min_ms": round(ordered[0], 3),
            "max_ms": round(ordered[-1], 3),
            "spread_ms": round(ordered[-1] - ordered[0], 3),
            "aa_median_drift_fraction": probe.get("aa_median_drift_fraction"),
            "chronological_half_median_drift_fraction": probe.get(
                "chronological_half_median_drift_fraction"
            ),
            "pair_interleaved_aa_drift_fraction": probe.get(
                "pair_interleaved_aa_drift_fraction"
            ),
            "aa_method": AA_METHOD,
            "aa_pair_count": probe.get("pair_count"),
        }
        if count >= MIN_P95_SAMPLES:
            stats["p95_ms"] = round(ordered[math.ceil(0.95 * count) - 1], 3)
            stats["p95_method"] = P95_METHOD
        else:
            stats["p95_ms"] = None
            stats["p95_method"] = "not_computed_below_15_samples"
    except (OverflowError, ValueError, ZeroDivisionError):
        return {
            "count": count,
            "unavailable": "timing_statistics_unavailable",
        }
    for value in stats.values():
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and not math.isfinite(float(value))
        ):
            return {
                "count": count,
                "unavailable": "timing_statistics_unavailable",
            }
    return stats


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    count = len(ordered)
    if count == 0:
        return 0.0
    middle = count // 2
    if count % 2:
        return ordered[middle]
    return ordered[middle - 1] / 2.0 + ordered[middle] / 2.0


# --- Cell result contract ---------------------------------------------------

CELL_RESULT_SCHEMA_VERSION = "mkobi.qualification-cell/v1"
APPROVED_CELL_NAMES: tuple[str, ...] = (
    "baseline_1x",
    "read_3x",
    "fresh",
    "append",
    "concurrent_load",
)
CELL_STATUSES: tuple[str, ...] = ("passed", "failed", "blocked")
ALLOWED_CELL_RESULT_KEYS: tuple[str, ...] = (
    "schema_version",
    "cell",
    "status",
    "metrics",
    "oracles",
    "timings",
    "resource",
    "notes",
    "blockers",
    "noise",
)
MAX_CELL_RESULT_BYTES = 1024 * 1024
MAX_CELL_RESULT_DEPTH = 64
MAX_SAFE_INT = (1 << 63) - 1


class CellResultError(ValueError):
    """The cell result violates the bounded sanitized contract."""


def _sanitize_value(value: Any, *, depth: int) -> Any:
    if depth > MAX_CELL_RESULT_DEPTH:
        return {"unavailable": "depth_limit"}
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        if abs(value) > MAX_SAFE_INT:
            return {"unavailable": "int_range"}
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            return {"unavailable": "non_finite"}
        return value
    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for key, child in value.items():
            if not isinstance(key, str):
                continue
            sanitized[key] = _sanitize_value(child, depth=depth + 1)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, depth=depth + 1) for item in value]
    return {"unavailable": "unsupported_type"}


def _redact_strings(value: Any, secrets: Sequence[str]) -> Any:
    if isinstance(value, str):
        redacted = value
        for secret in secrets:
            if secret:
                redacted = redacted.replace(secret, "[redacted]")
        return redacted
    if isinstance(value, dict):
        return {
            str(key): _redact_strings(child, secrets) for key, child in value.items()
        }
    if isinstance(value, list):
        return [_redact_strings(item, secrets) for item in value]
    return value


def build_cell_result(
    *,
    cell: str,
    status: str,
    metrics: Mapping[str, Any] | None = None,
    oracles: Mapping[str, Any] | None = None,
    timings: Mapping[str, Any] | None = None,
    resource: Mapping[str, Any] | None = None,
    notes: Sequence[str] = (),
    blockers: Sequence[Mapping[str, Any]] = (),
    noise: Mapping[str, Any] | None = None,
    secrets: Sequence[str] = (),
) -> dict[str, Any]:
    """Build, sanitize and validate one ``mkobi.qualification-cell/v1`` result."""
    if cell not in APPROVED_CELL_NAMES:
        raise CellResultError(f"unapproved cell: {cell}")
    if status not in CELL_STATUSES:
        raise CellResultError(f"invalid cell status: {status}")
    if status != "blocked" and blockers:
        raise CellResultError("blockers are only valid for a blocked cell")
    document = {
        "schema_version": CELL_RESULT_SCHEMA_VERSION,
        "cell": cell,
        "status": status,
        "metrics": dict(metrics or {}),
        "oracles": dict(oracles or {}),
        "timings": dict(timings or {}),
        "resource": dict(resource or {}),
        "notes": [str(note) for note in notes],
        "blockers": [dict(blocker) for blocker in blockers],
        "noise": dict(noise or {}),
    }
    sanitized = _sanitize_value(document, depth=0)
    if secrets:
        sanitized = _redact_strings(sanitized, [s for s in secrets if s])
    validate_cell_result(sanitized)
    return sanitized


def encode_cell_result(document: Mapping[str, Any]) -> bytes:
    """Encode one validated result deterministically within the 1 MiB cap."""
    validate_cell_result(document)
    try:
        rendered = json.dumps(
            document,
            indent=2,
            sort_keys=True,
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError, RecursionError, OverflowError) as error:
        raise CellResultError("cell result is not finite JSON") from error
    encoded = (rendered + "\n").encode("utf-8")
    if len(encoded) > MAX_CELL_RESULT_BYTES:
        raise CellResultError("cell result exceeds the 1 MiB bound")
    return encoded


def validate_cell_result(document: Any) -> None:
    """Validate the runner's schema, allowed keys and finite/size bounds."""
    if not isinstance(document, Mapping):
        raise CellResultError("cell result must be a mapping")
    schema = document.get("schema_version")
    if schema != CELL_RESULT_SCHEMA_VERSION:
        raise CellResultError("cell result schema_version mismatch")
    cell = document.get("cell")
    if not isinstance(cell, str) or cell not in APPROVED_CELL_NAMES:
        raise CellResultError("cell result cell is unapproved")
    status = document.get("status")
    if status not in CELL_STATUSES:
        raise CellResultError("cell result status is invalid")
    unknown = set(document) - set(ALLOWED_CELL_RESULT_KEYS)
    if unknown:
        raise CellResultError(
            "cell result carries disallowed keys: " + ", ".join(sorted(unknown))
        )
    for key in ("metrics", "oracles", "timings", "resource", "noise"):
        if key in document and not isinstance(document[key], Mapping):
            raise CellResultError(f"cell result {key} must be a mapping")
    if "notes" in document and not isinstance(document["notes"], list):
        raise CellResultError("cell result notes must be a list")
    if "blockers" in document and not isinstance(document["blockers"], list):
        raise CellResultError("cell result blockers must be a list")

    def check(value: Any, depth: int) -> None:
        if depth > MAX_CELL_RESULT_DEPTH:
            raise CellResultError("cell result exceeds the depth bound")
        if value is None or isinstance(value, (bool, str)):
            return
        if isinstance(value, int):
            if abs(value) > MAX_SAFE_INT:
                raise CellResultError("cell result integer exceeds the bound")
            return
        if isinstance(value, float):
            if not math.isfinite(value):
                raise CellResultError("cell result contains a non-finite number")
            return
        if isinstance(value, Mapping):
            for key, child in value.items():
                if not isinstance(key, str):
                    raise CellResultError("cell result keys must be strings")
                check(child, depth + 1)
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                check(item, depth + 1)
            return
        raise CellResultError("cell result contains an unsupported value")

    check(document, 0)
    try:
        encoded = (
            json.dumps(
                document,
                indent=2,
                sort_keys=True,
                ensure_ascii=True,
                allow_nan=False,
            )
            + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError, RecursionError, OverflowError) as error:
        raise CellResultError("cell result is not serializable") from error
    if len(encoded) > MAX_CELL_RESULT_BYTES:
        raise CellResultError("cell result exceeds the 1 MiB bound")


def write_cell_result(path: Path, document: Mapping[str, Any]) -> bytes:
    """Write the validated result atomically via temp file + replace."""
    encoded = encode_cell_result(document)
    target = Path(path)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f".{target.name}.tmp")
        temporary.write_bytes(encoded)
        temporary.replace(target)
    except OSError as error:
        raise CellResultError("cell result could not be written") from error
    return encoded
