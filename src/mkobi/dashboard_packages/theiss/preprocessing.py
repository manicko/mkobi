"""Lazy source projection and validation, with no application or persistence state.

Version 1 refuses a blank declared numeric cell. Version 2 keeps every other
rule and records a blank numeric cell as null, a real missing observation, while
a supplied zero stays an observation.
"""

from importlib.resources import files

import polars as pl

from mkobi.dashboard_packages.models import (
    PackageMetricsDefinition,
    PackageProcessingDefinition,
)
from mkobi.dashboard_packages.theiss.numeric_input import (
    numeric_fields,
    resolve_source_columns,
)

_BARRIER: dict[str, bool] = {
    "predicate_pushdown": False,
    "projection_pushdown": False,
    "slice_pushdown": False,
    "streamable": True,
}


def _source_mapping() -> dict[str, str]:
    """Return the deliberately narrow analytical source projection."""
    return {
        "Competitor": "competitor",
        "researchDate": "date",
        "targetAudience": "audience",
        "articleLevel4Name_clean": "category",
        "advertiserName_clean": "advertiser",
        "brandName_clean": "brand",
        "RtgPerSum": "RtgPerSum",
        "StandRtgPerSum": "StandRtgPerSum",
        "SalesRtgPerSum": "SalesRtgPerSum",
        "StandSalesRtgPerSum": "StandSalesRtgPerSum",
        "adStandardDuration": "duration_seconds",
        "adTypeName": "ad_type",
        "adDistributionTypeName": "distribution",
        "adPrimeTimeStatusName": "prime_status",
        "adPositionTypeName": "position",
        "tvCompanyName": "source_channel",
    }


def _numeric_fields() -> list[str]:
    """All four ratings are independent supplied sums, never reconstructed."""
    return [
        "RtgPerSum",
        "StandRtgPerSum",
        "SalesRtgPerSum",
        "StandSalesRtgPerSum",
        "duration_seconds",
    ]


def _text_fields() -> list[str]:
    return [
        "audience",
        "category",
        "advertiser",
        "brand",
        "ad_type",
        "distribution",
        "prime_status",
        "position",
    ]


def processing_definition() -> PackageProcessingDefinition:
    """The packaged processing contract: delimiter, separator and field mappings."""
    document = files("mkobi.dashboard_packages.theiss").joinpath("processing.json")
    definition: PackageProcessingDefinition = (
        PackageProcessingDefinition.model_validate_json(
            document.read_text(encoding="utf-8")
        )
    )
    return definition


def metrics_definition() -> PackageMetricsDefinition:
    """The packaged measure choices and their raw/standard duration families."""
    document = files("mkobi.dashboard_packages.theiss").joinpath("metrics.json")
    metrics: PackageMetricsDefinition = PackageMetricsDefinition.model_validate_json(
        document.read_text(encoding="utf-8")
    )
    return metrics


def _validate_eligibility(batch: pl.DataFrame) -> pl.DataFrame:
    """Reject unavailable or unrecognized eligibility rather than guessing yes."""
    invalid = batch.filter(
        pl.col("competitor").is_null() | ~pl.col("competitor").is_in(["yes", "no"])
    ).height
    if invalid:
        raise ValueError(
            f"Competitor: {invalid} invalid eligibility values; expected yes or no"
        )
    return batch


def _validate_retained(batch: pl.DataFrame) -> pl.DataFrame:
    """Keep required values and optional diagnostics explicit at collection time."""
    problems: list[str] = []
    numeric = _numeric_fields()
    if "placements" in batch.columns:
        numeric.append("placements")
    for name in batch.columns:
        invalid = pl.col(name).is_null()
        if name in numeric:
            invalid = invalid | ~pl.col(name).is_finite()
        elif batch.schema[name] == pl.String:
            invalid = invalid | (pl.col(name).str.strip_chars() == "")
        count = batch.filter(invalid).height
        if count:
            problems.append(f"{name}: {count} missing or invalid values")
    if problems:
        raise ValueError("Invalid retained source rows: " + "; ".join(problems))
    return batch


def _validate_decimal_tokens(
    batch: pl.DataFrame, numeric: list[str], separator: str
) -> pl.DataFrame:
    """Refuse a malformed numeric token while the supplied text is still visible.

    A blank cell is a missing observation and passes. A cast would collapse a
    malformed token into the same null as a blank cell, so this barrier inspects
    the raw stripped text before the declared separator is normalized. The
    decimal separator is the package's, not a literal, so a token using any other
    separator is refused instead of being reinterpreted.
    """
    problems: list[str] = []
    pattern = f"^[+-]?[0-9]+([{separator}][0-9]+)?$"
    for name in numeric:
        stripped = pl.col(name).str.strip_chars()
        supplied = pl.col(name).is_not_null() & (stripped != "")
        invalid = supplied & ~stripped.str.contains(pattern)
        count = batch.filter(invalid).height
        if count:
            problems.append(f"{name}: {count} missing or invalid values")
    if problems:
        raise ValueError("Invalid retained source rows: " + "; ".join(problems))
    return batch


def _validate_retained_observed(
    batch: pl.DataFrame, numeric: list[str]
) -> pl.DataFrame:
    """The version 1 retained rule, except a declared numeric field may be null.

    Text, dates and every other retained column keep the version 1 rule, so a
    blank text cell is still refused while a blank numeric cell is a null.
    """
    problems: list[str] = []
    for name in batch.columns:
        if name in numeric:
            invalid = pl.col(name).is_not_null() & ~pl.col(name).is_finite()
        else:
            invalid = pl.col(name).is_null()
            if batch.schema[name] == pl.String:
                invalid = invalid | (pl.col(name).str.strip_chars() == "")
        count = batch.filter(invalid).height
        if count:
            problems.append(f"{name}: {count} missing or invalid values")
    if problems:
        raise ValueError("Invalid retained source rows: " + "; ".join(problems))
    return batch


def _validate_ads(batch: pl.DataFrame) -> pl.DataFrame:
    """The shared derived-date and prime-status projection."""
    return batch.with_columns(
        pl.col("date").dt.year().alias("year"),
        pl.col("date").dt.iso_year().alias("iso_year"),
        pl.col("date").dt.week().alias("iso_week"),
        pl.col("date").dt.truncate("1w").alias("week_start"),
        pl.col("source_channel").str.split(" (").list.first().alias("channel"),
        pl
        .when(pl.col("prime_status").str.to_lowercase() == "n/a")
        .then(pl.lit("Unknown"))
        .otherwise(pl.col("prime_status"))
        .alias("prime_status"),
    )


def prepare_source(source: pl.LazyFrame) -> pl.LazyFrame:
    """Project and normalize eligible rows while deferring materialization.

    Schema errors are immediate; value errors surface when the returned lazy
    plan is collected. Validation barriers prevent downstream projection or
    filtering from hiding malformed retained values. Each barrier handles a
    batch and permits downstream aggregate reduction before collection.
    """
    mapping = _source_mapping()
    available = set(source.collect_schema().names())
    missing = set(mapping) - available
    if missing:
        raise ValueError(
            "Missing required source columns: " + ", ".join(sorted(missing))
        )
    if "QuantitySum" in available:
        mapping["QuantitySum"] = "placements"
    projected = source.select([
        pl.col(raw).alias(canonical) for raw, canonical in mapping.items()
    ]).with_columns(
        pl.col("competitor").cast(pl.String).str.strip_chars().str.to_lowercase()
    )
    eligible = (
        projected
        .map_batches(_validate_eligibility, **_BARRIER)
        .filter(pl.col("competitor") == "yes")
        .drop("competitor")
    )
    numeric = _numeric_fields()
    if "QuantitySum" in available:
        numeric.append("placements")
    text = _text_fields()
    parsed = eligible.with_columns(
        pl.col("date").cast(pl.String).str.strptime(pl.Date, "%Y-%m-%d", strict=True),
        *[
            pl
            .col(name)
            .cast(pl.String)
            .str.strip_chars()
            .str.replace_all(",", ".")
            .cast(pl.Float64, strict=True)
            for name in numeric
        ],
        *[pl.col(name).cast(pl.String).str.strip_chars() for name in text],
        pl.col("source_channel").cast(pl.String),
    ).with_columns(
        pl.col("date").dt.year().alias("year"),
        pl.col("date").dt.iso_year().alias("iso_year"),
        pl.col("date").dt.week().alias("iso_week"),
        pl.col("date").dt.truncate("1w").alias("week_start"),
        pl.col("source_channel").str.split(" (").list.first().alias("channel"),
        pl
        .when(pl.col("prime_status").str.to_lowercase() == "n/a")
        .then(pl.lit("Unknown"))
        .otherwise(pl.col("prime_status"))
        .alias("prime_status"),
    )
    return parsed.map_batches(_validate_retained, **_BARRIER)


def prepare_source_v2(
    source: pl.LazyFrame,
    processing: PackageProcessingDefinition | None = None,
) -> pl.LazyFrame:
    """Project and normalize eligible rows, recording a blank numeric as null.

    The package supplies the source mapping, the decimal fields and the decimal
    separator, so a source header rename is a mapping change only. Required
    headers, eligibility, dates, text, undeclared columns and malformed nonblank
    numeric tokens keep the version 1 outcomes. A blank numeric cell is a null
    and a supplied zero is an observation.

    ``processing`` defaults to the packaged contract; it is explicit so a caller
    holding a validated definition prepares with exactly that contract.
    """
    definition = processing or processing_definition()
    available = set(source.collect_schema().names())
    missing = {item.source for item in definition.fields if item.required} - available
    if missing:
        raise ValueError(
            "Missing required source columns: " + ", ".join(sorted(missing))
        )
    # One resolution, shared with the batch diagnostics: a declared ``source``
    # matches only a header spelled exactly the same, so both consumers agree.
    resolved = resolve_source_columns(definition, available)
    projected = list(_source_mapping().values())
    if "placements" in resolved:
        projected.append("placements")
    mapping = {
        resolved[canonical]: canonical
        for canonical in projected
        if canonical in resolved
    }
    projected = source.select([
        pl.col(raw).alias(canonical) for raw, canonical in mapping.items()
    ]).with_columns(
        pl.col("competitor").cast(pl.String).str.strip_chars().str.to_lowercase()
    )
    eligible = (
        projected
        .map_batches(_validate_eligibility, **_BARRIER)
        .filter(pl.col("competitor") == "yes")
        .drop("competitor")
    )
    numeric = [name for name in numeric_fields(definition) if name in mapping.values()]
    separator = definition.decimal_separator
    observed = eligible.with_columns(*[
        pl.col(name).cast(pl.String).str.strip_chars() for name in numeric
    ]).map_batches(
        lambda batch: _validate_decimal_tokens(batch, numeric, separator), **_BARRIER
    )
    parsed = _validate_ads(
        observed.with_columns(
            pl
            .col("date")
            .cast(pl.String)
            .str.strptime(pl.Date, "%Y-%m-%d", strict=True),
            *[
                # The token barrier above already refused every malformed nonblank
                # cell, so only a blank cell reaches this non-strict cast as null.
                pl
                .col(name)
                .str.replace_all(separator, ".")
                .cast(pl.Float64, strict=False)
                for name in numeric
            ],
            *[
                pl.col(name).cast(pl.String).str.strip_chars()
                for name in _text_fields()
            ],
            pl.col("source_channel").cast(pl.String),
        )
    )
    return parsed.map_batches(
        lambda batch: _validate_retained_observed(batch, numeric), **_BARRIER
    )
