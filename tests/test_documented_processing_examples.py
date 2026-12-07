"""Guard tests for the documented processing-settings keys and examples.

Two documentation contracts are pinned here, both observing structure rather
than prose so ordinary wording edits do not break them.

* **Key classification.** ``ProcessingSettingsModel`` declares every accepted
  settings key. The dashboard guide and the processing API document those keys,
  and three of them -- ``loader``, ``date_column`` and ``timezone`` -- are
  accepted compatibility keys the worker pipeline never reads. The tests fail
  when the model gains an unclassified field, when a compatibility key gains a
  reader in ``src/``, or when a document stops naming one as inert.
* **Example validity.** Every JSON example in the two documents that carries a
  ``settings`` object must validate against ``ProcessingSettingsModel``, whose
  ``extra="forbid"`` boundary rejects a key the DTO does not declare. The
  ``TransformationConfig`` schema example is validated too: it is the other
  hand-edited example the same defect class reached (``formula`` for ``expr``).

Extraction rules. A settings example is a fenced ```` ```json ```` block whose
top level carries a ``settings`` object. The guide's key table is read between
its ``**Key settings:**`` and ``**Compatibility keys.**`` markers; a row names a
key when its first cell is a backticked identifier. Reader detection is a
source scan for settings-shaped access only -- ``.get("key")``, ``["key"]`` and
``settings/config/processing_config.<key>`` -- so an unrelated local named
``loader`` or ``self.timezone`` never counts.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from mkobi.models.transformation_configs import TransformationConfig
from mkobi.models.types import ProcessingSettingsModel

_REPO_ROOT = Path(__file__).resolve().parents[1]
_GUIDE = _REPO_ROOT / "docs" / "11-guides" / "create-dashboard.md"
_API_DOC = _REPO_ROOT / "docs" / "03-processing" / "processing-api.md"
_SRC_ROOT = _REPO_ROOT / "src" / "mkobi"
# The worker pipeline. Reading the settings and building the config used to sit
# inline in ``data_worker.py``; preparation now lives in its own module, so the
# census scans both halves rather than pinning one file.
_WORKER_MODULES = (
    _SRC_ROOT / "workers" / "data_worker.py",
    _SRC_ROOT / "workers" / "csv_preparation.py",
)

#: Keys the worker pipeline reads out of the settings mapping (or the top level
#: for ``metric_agg``).
WORKER_READ_KEYS: frozenset[str] = frozenset({
    "separator",
    "encoding",
    "column_types",
    "required_columns",
    "decimal_separator",
    "date_format",
    "renames",
    "computed_fields",
    "metric_agg",
})

#: Keys reached through ``ProcessingConfig(**processing_config_dict)``.
TRANSFORM_KEYS: frozenset[str] = frozenset({
    "filters",
    "groupby",
    "aggregations",
    "sort_by",
    "descending",
    "limit",
    "yoy_config",
    "share_config",
    "custom_metrics",
    "metrics",
})

#: Accepted for compatibility with stored payloads; read by nothing in ``src/``.
COMPATIBILITY_KEYS: frozenset[str] = frozenset({"loader", "date_column", "timezone"})


def _src_text() -> str:
    """Return every Python source file under ``src/mkobi`` as one string."""
    return "".join(path.read_text(encoding="utf-8") for path in _SRC_ROOT.rglob("*.py"))


def _settings_read_patterns(key: str) -> tuple[str, ...]:
    """Return the settings-shaped access patterns that count as a reader."""
    return (
        rf"\.get\(\s*[\"']{key}[\"']",
        rf"\[\s*[\"']{key}[\"']\s*\]",
        rf"\b(?:settings|config|processing_config|processing_config_dict)\.{key}\b",
    )


def _is_read(text: str, key: str) -> bool:
    """Return whether ``text`` reads ``key`` the way the worker reads settings."""
    return any(re.search(pattern, text) for pattern in _settings_read_patterns(key))


def _guide_settings_rows() -> dict[str, str]:
    """Return ``{key: row}`` for the guide's documented settings table."""
    text = _GUIDE.read_text(encoding="utf-8")
    start = text.index("**Key settings:**")
    end = text.index("**Compatibility keys.**", start)
    rows: dict[str, str] = {}
    for line in text[start:end].splitlines():
        match = re.match(r"\|\s*`([a-z_]+)`\s*\|", line)
        if match:
            rows[match.group(1)] = line
    return rows


def _api_compatibility_row() -> str:
    """Return the processing API's accepted-compatibility-keys table row."""
    text = _API_DOC.read_text(encoding="utf-8")
    rows = [
        line
        for line in text.splitlines()
        if line.startswith("| Accepted compatibility keys")
    ]
    assert len(rows) == 1, (
        "the processing API must document exactly one accepted-compatibility "
        f"row, found {len(rows)}"
    )
    return rows[0]


def _json_examples(path: Path) -> list[Any]:
    """Return every fenced JSON block in ``path``, parsed."""
    text = path.read_text(encoding="utf-8")
    blocks: list[Any] = []
    for chunk in text.split("```json")[1:]:
        body, _, _rest = chunk.partition("```")
        blocks.append(json.loads(body))
    return blocks


def _settings_examples() -> list[tuple[str, dict[str, Any]]]:
    """Return ``(document name, settings object)`` for every documented example."""
    examples: list[tuple[str, dict[str, Any]]] = []
    for path in (_GUIDE, _API_DOC):
        for block in _json_examples(path):
            settings = block.get("settings") if isinstance(block, dict) else None
            if isinstance(settings, dict):
                examples.append((path.name, settings))
    return examples


def test_documented_processing_keys_are_the_ones_the_worker_reads() -> None:
    """The documented key classification must match the model and the reader."""
    declared = frozenset(ProcessingSettingsModel.model_fields)
    assert WORKER_READ_KEYS | TRANSFORM_KEYS | COMPATIBILITY_KEYS == declared, (
        "every declared settings key must be classified as worker-read, "
        "transform-reached or compatibility-only"
    )
    assert WORKER_READ_KEYS.isdisjoint(TRANSFORM_KEYS | COMPATIBILITY_KEYS)
    assert TRANSFORM_KEYS.isdisjoint(COMPATIBILITY_KEYS)

    worker_text = "".join(
        path.read_text(encoding="utf-8") for path in _WORKER_MODULES
    )
    for key in sorted(WORKER_READ_KEYS):
        assert _is_read(worker_text, key), (
            f"{key!r} is documented as worker-read but the worker pipeline never "
            "reads it"
        )
    for key in sorted(TRANSFORM_KEYS):
        assert re.search(rf"\bconfig\.{key}\b", worker_text), (
            f"{key!r} is documented as reached through ProcessingConfig but the "
            "worker pipeline never reads ``config." + key + "``"
        )

    src_text = _src_text()
    for key in sorted(COMPATIBILITY_KEYS):
        assert not _is_read(src_text, key), (
            f"{key!r} is documented as a compatibility key with no worker "
            "behaviour but some module in src/ reads it"
        )

    rows = _guide_settings_rows()
    assert set(rows) <= declared, (
        "the guide documents a settings key the DTO does not declare: "
        f"{sorted(set(rows) - declared)}"
    )
    for key in sorted(COMPATIBILITY_KEYS):
        row = rows.get(key)
        assert row is not None, f"the guide no longer documents {key!r}"
        assert "compatibility field" in row.lower(), (
            f"the guide's {key!r} row must call it a compatibility field"
        )
        assert "no worker behaviour" in row.lower(), (
            f"the guide's {key!r} row must state it has no worker behaviour"
        )
    assert "yoy_config.year_column" in rows["date_column"], (
        "the guide's date_column row must point year-over-year configuration at "
        "yoy_config's own time columns"
    )
    assert "yoy_config.year_column" in _GUIDE.read_text(encoding="utf-8"), (
        "the guide must name yoy_config's own time columns"
    )

    api_row = _api_compatibility_row()
    for key in sorted(COMPATIBILITY_KEYS):
        assert f"`{key}`" in api_row, (
            f"the processing API compatibility row no longer names {key!r}"
        )
    assert "yoy_config" in api_row and "year_column" in api_row, (
        "the processing API compatibility row must point at the effective "
        "yoy_config time columns"
    )


def test_documented_processing_examples_validate_against_the_settings_model() -> None:
    """Every documented settings example must survive the strict DTO boundary."""
    examples = _settings_examples()
    assert {name for name, _ in examples} == {_GUIDE.name, _API_DOC.name}, (
        "both documents must carry at least one extracted settings example"
    )

    for name, settings in examples:
        model = ProcessingSettingsModel.model_validate(settings)
        assert set(settings) <= set(ProcessingSettingsModel.model_fields), (
            f"{name} documents a key the settings model does not declare: "
            f"{sorted(set(settings) - set(ProcessingSettingsModel.model_fields))}"
        )
        assert set(model.model_dump(exclude_none=True)) >= set(settings), (
            f"{name} documents a key the settings model drops: "
            f"{sorted(set(settings) - set(model.model_dump(exclude_none=True)))}"
        )

    # The ``extra="forbid"`` boundary: a key the DTO does not declare is a
    # validation error at the request boundary, never a silent drop.
    with pytest.raises(ValidationError):
        ProcessingSettingsModel.model_validate({
            **examples[0][1],
            "unknown_setting": True,
        })

    # The historical computed-field defect: ``expression`` where the DTO wants
    # ``expr`` is rejected, so an edited example using it cannot pass.
    with pytest.raises(ValidationError):
        ProcessingSettingsModel.model_validate({
            "computed_fields": [
                {"name": "profit_margin", "expression": "revenue - cost"}
            ]
        })

    # The other hand-edited example: ``TransformationConfig`` forbids extras, so
    # its schema example pins ``expr`` and would fail on the retired ``formula``.
    example = TransformationConfig.model_config["json_schema_extra"]["example"]
    parsed = TransformationConfig.model_validate(example)
    assert parsed.computed_fields is not None
    assert all(field.expr for field in parsed.computed_fields)
    assert "formula" not in example["computed_fields"][0]
