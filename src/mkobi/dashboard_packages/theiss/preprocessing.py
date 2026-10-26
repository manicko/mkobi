"""Lazy source projection and validation, with no application or persistence state."""

import polars as pl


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
        "RtgPerSum", "StandRtgPerSum", "SalesRtgPerSum",
        "StandSalesRtgPerSum", "duration_seconds",
    ]


def _validate_eligibility(batch: pl.DataFrame) -> pl.DataFrame:
    """Reject unavailable or unrecognized eligibility rather than guessing yes."""
    invalid = batch.filter(
        pl.col("competitor").is_null()
        | ~pl.col("competitor").is_in(["yes", "no"])
    ).height
    if invalid:
        raise ValueError(f"Competitor: {invalid} invalid eligibility values; expected yes or no")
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
        raise ValueError("Missing required source columns: " + ", ".join(sorted(missing)))
    if "QuantitySum" in available:
        mapping["QuantitySum"] = "placements"
    projected = source.select(
        [pl.col(raw).alias(canonical) for raw, canonical in mapping.items()]
    ).with_columns(
        pl.col("competitor").cast(pl.String).str.strip_chars().str.to_lowercase()
    )
    eligible = projected.map_batches(
        _validate_eligibility,
        predicate_pushdown=False,
        projection_pushdown=False,
        slice_pushdown=False,
        streamable=True,
    ).filter(pl.col("competitor") == "yes").drop("competitor")
    numeric = _numeric_fields()
    if "QuantitySum" in available:
        numeric.append("placements")
    text = [
        "audience", "category", "advertiser", "brand", "ad_type",
        "distribution", "prime_status", "position",
    ]
    parsed = eligible.with_columns(
        pl.col("date").cast(pl.String).str.strptime(pl.Date, "%Y-%m-%d", strict=True),
        *[
            pl.col(name).cast(pl.String).str.strip_chars()
            .str.replace_all(",", ".").cast(pl.Float64, strict=True)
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
        pl.when(pl.col("prime_status").str.to_lowercase() == "n/a")
        .then(pl.lit("Unknown"))
        .otherwise(pl.col("prime_status"))
        .alias("prime_status"),
    )
    return parsed.map_batches(
        _validate_retained,
        predicate_pushdown=False,
        projection_pushdown=False,
        slice_pushdown=False,
        streamable=True,
    )
