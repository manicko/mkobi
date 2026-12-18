"""Declaration-driven source preparation shared by scaffolded packages.

The projection, parsing and blank-numeric rules are derived only from one
validated processing declaration. This leaf imports no application layer and no
specific template package.
"""

from __future__ import annotations

import polars as pl

from mkobi.dashboard_packages.declarations import (
    numeric_fields,
    parse_decimal,
    resolve_source_columns,
)
from mkobi.dashboard_packages.models import PackageProcessingDefinition
from mkobi.models.enums import PackageParser

_BARRIER: dict[str, bool] = {
    "predicate_pushdown": False,
    "projection_pushdown": False,
    "slice_pushdown": False,
    "streamable": True,
}


def _numeric_value(
    token: str | None,
    *,
    field: str,
    separator: str,
    blank_numeric_is_null: bool,
) -> float | None:
    """Parse one declared numeric cell with the shared decimal semantics."""
    value = parse_decimal(token, separator)
    if value is None and not blank_numeric_is_null:
        raise ValueError(f"Invalid retained source rows: {field}: blank numeric value")
    return value


def _parse_numerics(
    batch: pl.DataFrame,
    fields: tuple[str, ...],
    separator: str,
    blank_numeric_is_null: bool,
) -> pl.DataFrame:
    """Replace stripped numeric text with parsed floats for one batch."""
    return batch.with_columns([
        pl.Series(
            name,
            [
                _numeric_value(
                    token,
                    field=name,
                    separator=separator,
                    blank_numeric_is_null=blank_numeric_is_null,
                )
                for token in batch[name].to_list()
            ],
            dtype=pl.Float64,
        )
        for name in fields
    ])


def prepare_declared_source(
    source: pl.LazyFrame,
    processing: PackageProcessingDefinition,
    *,
    blank_numeric_is_null: bool,
) -> pl.LazyFrame:
    """Project and normalize a source under one validated processing contract.

    Required declared headers must match exactly. Only declared fields are
    projected, text and eligibility values are stripped, dates parse strictly
    with the declared format, and numeric values use the declared separator and
    shared decimal parser. Version 1 rejects a blank declared numeric cell;
    version 2 records it as null while preserving a supplied zero. A declared
    eligibility pair filters to matching rows and drops the eligibility column.
    Derived fields stay package-owned and are refused here when declared.
    """
    if processing.derived_fields:
        raise ValueError(
            "Declaration-driven preparation does not derive declared fields: "
            + ", ".join(processing.derived_fields)
        )
    available = set(source.collect_schema().names())
    missing = {item.source for item in processing.fields if item.required} - available
    if missing:
        raise ValueError(
            "Missing required source columns: " + ", ".join(sorted(missing))
        )
    resolved = resolve_source_columns(processing, available)
    projected = source.select([
        pl.col(resolved[item.field]).alias(item.field)
        for item in processing.fields
        if item.field in resolved
    ])
    declared = [item.field for item in processing.fields if item.field in resolved]
    cleaned = projected.with_columns([
        pl.col(name).cast(pl.String).str.strip_chars() for name in declared
    ])
    eligibility = processing.eligibility_field
    if eligibility is not None:
        assert processing.eligibility_value is not None
        cleaned = cleaned.filter(
            pl.col(eligibility).str.to_lowercase()
            == processing.eligibility_value.lower()
        ).drop(eligibility)
    date_fields = [
        item.field
        for item in processing.fields
        if item.field in resolved and item.parser == PackageParser.DATE
    ]
    parsed = cleaned.with_columns([
        pl.col(name).str.strptime(pl.Date, format=processing.date_format, strict=True)
        for name in date_fields
    ])
    numeric = [name for name in numeric_fields(processing) if name in resolved]
    if not numeric:
        return parsed
    numeric_set = set(numeric)
    output_schema = {
        name: (pl.Float64 if name in numeric_set else dtype)
        for name, dtype in dict(parsed.collect_schema()).items()
    }
    return parsed.map_batches(
        lambda batch: _parse_numerics(
            batch,
            tuple(numeric),
            processing.decimal_separator,
            blank_numeric_is_null,
        ),
        **_BARRIER,
        schema=output_schema,
    )
