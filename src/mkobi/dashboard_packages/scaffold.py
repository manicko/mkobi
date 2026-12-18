"""Deterministic development scaffold for a new trusted dashboard package.

The scaffold validates the key, assembles every payload in memory, proves the
result through the shared resource model and writes bytes only after all checks
pass. It never overwrites an existing destination and never edits the reviewed
registry: registration remains an explicit reviewed edit.
"""

from __future__ import annotations

import json
import keyword
import random
import re
from pathlib import Path

from mkobi.dashboard_packages.models import DashboardPackageDefinition

SCAFFOLD_SEED = 489
SCAFFOLD_VERSION = "1.0.0"

_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
# Reviewed keys already registered in this release; scaffolding a new package
# must never shadow or regenerate them.
_RESERVED_KEYS = frozenset({"theiss", "demo"})
_SAMPLE_LAYOUT = (
    ("2025-01-06", "Adults", "Alpha"),
    ("2025-01-13", "Adults", "Beta"),
    ("2025-01-20", "Kids", "Alpha"),
    ("2025-02-03", "Kids", "Beta"),
)
SCAFFOLD_FILES = (
    "manifest.json",
    "processing.json",
    "metrics.json",
    "charts.json",
    "filters.json",
    "layout.json",
    "__init__.py",
    "preprocessing.py",
    "sample.csv",
    "README.md",
)


def validate_key(key: str) -> str:
    """Accept only a lowercase, importable, unregistered package key."""
    if not key or not _KEY_PATTERN.fullmatch(key) or keyword.iskeyword(key):
        raise ValueError(
            f"Invalid dashboard package key {key!r}: use a lowercase Python identifier"
        )
    if key in _RESERVED_KEYS:
        raise ValueError(f"Dashboard package key is reserved: {key!r}")
    return key


def _title(key: str) -> str:
    return key.replace("_", " ").title()


def _json_bytes(document: object) -> bytes:
    return (
        json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    ).encode("utf-8")


def _processing_document() -> dict[str, object]:
    return {
        "delimiter": ",",
        "encoding": "utf-8",
        "decimal_separator": ".",
        "date_format": "%Y-%m-%d",
        "fields": [
            {"source": "Date", "field": "date", "parser": "date"},
            {"source": "Audience", "field": "audience", "parser": "text"},
            {"source": "Brand", "field": "brand", "parser": "text"},
            {"source": "Value", "field": "value", "parser": "decimal"},
        ],
        "derived_fields": [],
        "base_grain": ["date", "audience", "brand"],
    }


def _metrics_document() -> dict[str, object]:
    return {
        "default": "value",
        "measures": [
            {
                "id": "value",
                "label": "Value",
                "field": "value",
                "family": "ordinary",
                "standardized": False,
                "reduction": "sum",
            }
        ],
        "duration_families": [],
    }


def _charts_document() -> list[dict[str, object]]:
    common = {
        "orientation": "v",
        "period": "calendar_year",
        "dimensions": ["date", "audience", "brand"],
        "measure_ids": ["value"],
    }
    return [
        {
            **common,
            "id": "value-by-brand",
            "code": "G01",
            "title": "Value by brand",
            "kind": "grouped_bar",
            "denominator": "none",
            "segment_labels": "absolute",
        },
        {
            **common,
            "id": "value-share",
            "code": "G02",
            "title": "Value share",
            "kind": "share_bar",
            "denominator": "eligible_year",
            "segment_labels": "percent",
        },
    ]


def _filters_document() -> list[dict[str, object]]:
    return [
        {
            "id": "audience",
            "label": "Audience",
            "kind": "select",
            "binding": "row",
            "field": "audience",
            "scope": "global",
            "required": True,
            "default_policy": "require_choice",
            "chart_ids": ["value-by-brand", "value-share"],
        }
    ]


def _layout_document() -> dict[str, object]:
    return {
        "top_filter_ids": ["audience"],
        "sections": [
            {
                "id": "main",
                "chart_ids": ["value-by-brand", "value-share"],
                "filter_ids": [],
            }
        ],
        "stack_on_narrow_screens": True,
    }


def _manifest_document(key: str) -> dict[str, object]:
    return {
        "key": key,
        "schema_version": 1,
        "version": SCAFFOLD_VERSION,
        "title": _title(key),
        "processor": f"{key}_v1",
        "processor_version": 2,
        "required_capabilities": ["measure_selection"],
        "files": {
            "processing": "processing.json",
            "metrics": "metrics.json",
            "charts": "charts.json",
            "filters": "filters.json",
            "layout": "layout.json",
        },
    }


def _preprocessing_source(key: str) -> bytes:
    return "\n".join([
        f'"""Generator-created {key} declaration-driven source preparation."""',
        "",
        "from importlib.resources import files",
        "",
        "import polars as pl",
        "",
        "from mkobi.dashboard_packages.declarative import (",
        "    prepare_declared_source,",
        ")",
        "from mkobi.dashboard_packages.models import PackageProcessingDefinition",
        "",
        "",
        "def processing_definition() -> PackageProcessingDefinition:",
        '    """Load this package\'s declared processing contract."""',
        '    document = files("mkobi.dashboard_packages.'
        + key
        + '").joinpath("processing.json")',
        "    return PackageProcessingDefinition.model_validate_json(",
        '        document.read_text(encoding="utf-8")',
        "    )",
        "",
        "",
        "def prepare_source(source: pl.LazyFrame) -> pl.LazyFrame:",
        '    """Version 1: refuse a blank declared numeric cell."""',
        "    return prepare_declared_source(",
        "        source, processing_definition(), blank_numeric_is_null=False",
        "    )",
        "",
        "",
        "def prepare_source_v2(source: pl.LazyFrame) -> pl.LazyFrame:",
        '    """Version 2: record a blank declared numeric cell as null."""',
        "    return prepare_declared_source(",
        "        source, processing_definition(), blank_numeric_is_null=True",
        "    )",
        "",
    ]).encode("utf-8")


def _sample_csv() -> bytes:
    rng = random.Random(SCAFFOLD_SEED)
    lines = ["Date,Audience,Brand,Value"]
    for day, audience, brand in _SAMPLE_LAYOUT:
        lines.append(f"{day},{audience},{brand},{rng.randint(10, 100)}")
    return ("\n".join(lines) + "\n").encode("utf-8")


def _readme(key: str) -> bytes:
    lines = [
        f"# {_title(key)} template package",
        "",
        "Generated by `python -m mkobi.dashboard_packages scaffold "
        f"{key}`. The files are deterministic; keep them in the reviewed",
        "registry edit and replace the placeholder declarations below.",
        "",
        "## Authoring checklist",
        "",
        "1. Replace the placeholder fields, measures, charts, filter and layout",
        "   with the package's real declarations.",
        "2. Keep every resource filename in `manifest.json` in sync with the",
        "   files on disk; the shared validator refuses missing or extra keys.",
        "3. Record the mandatory APPEND choice for this package in its review:",
        "   date-only or full-key checking. No APPEND policy JSON field exists",
        "   here yet; do not add undeclared JSON keys because resource models",
        "   reject extras. The shared APPEND policy schema is owned separately.",
        "4. Add reviewed processor entries in `registry._PROCESSORS` for",
        f'   `("{key}_v1", version)` covering versions 1 and 2, and add the',
        "   processor key to the package's reviewed registration.",
        "5. Register a `TrustedPackageAnchor` in `registry.TRUSTED_PACKAGES`",
        "   with processors, optional validation hook and optional environment",
        "   scope. Registration is an explicit reviewed edit; the scaffold never",
        "   edits the registry.",
        "6. Choose the package's environment scope explicitly; development and",
        "   test tiers must not be widened to production by accident.",
        f"7. Run `python -m mkobi.dashboard_packages validate {key}` from the",
        "   checkout after registration and keep it passing.",
        "8. Add a deterministic fixture and expected values derived from this",
        "   package's own schema, then exercise publication and query through",
        "   the shared managed path.",
        "9. Bump the manifest version whenever semantics or a reviewed hook",
        "   implementation changes; release identity covers both.",
        "10. Never put queue, storage, route, UI or monitoring code in a package.",
        "    Packages own declarations and reviewed preparation hooks only.",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def build_scaffold_payloads(key: str) -> dict[str, bytes]:
    """Build and validate the complete deterministic package file set."""
    validate_key(key)
    manifest = _manifest_document(key)
    processing = _processing_document()
    metrics = _metrics_document()
    charts = _charts_document()
    filters = _filters_document()
    layout = _layout_document()
    document = {
        "manifest": manifest,
        "processing": processing,
        "metrics": metrics,
        "charts": charts,
        "filters": filters,
        "layout": layout,
    }
    DashboardPackageDefinition.model_validate_json(json.dumps(document))
    payloads = {
        "manifest.json": _json_bytes(manifest),
        "processing.json": _json_bytes(processing),
        "metrics.json": _json_bytes(metrics),
        "charts.json": _json_bytes(charts),
        "filters.json": _json_bytes(filters),
        "layout.json": _json_bytes(layout),
        "__init__.py": f'"""{key} template package resources."""\n'.encode(),
        "preprocessing.py": _preprocessing_source(key),
        "sample.csv": _sample_csv(),
        "README.md": _readme(key),
    }
    return {name: payloads[name] for name in SCAFFOLD_FILES}


def write_scaffold(key: str, destination: Path) -> dict[str, bytes]:
    """Refuse an existing destination and write the validated scaffold bytes."""
    payloads = build_scaffold_payloads(key)
    target = Path(destination)
    if target.exists():
        raise FileExistsError(f"Scaffold destination already exists: {target}")
    target.mkdir(parents=True, exist_ok=False)
    for name in SCAFFOLD_FILES:
        (target / name).write_bytes(payloads[name])
    return payloads
