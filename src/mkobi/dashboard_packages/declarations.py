"""Shared declaration helpers: field resolution, blank handling and duration pairs.

This is a leaf module for every trusted package: it derives behaviour from a
validated declaration document and never imports an application layer or a
specific template package.
"""

import functools
from collections.abc import Iterable

from mkobi.dashboard_packages.models import (
    PackageMetricsDefinition,
    PackageProcessingDefinition,
)
from mkobi.models.enums import PackageParser

_UNPARSEABLE = "Supplied numeric token is not a decimal"
_SUPPORTED_SEPARATORS = frozenset({".", ","})


def numeric_fields(processing: PackageProcessingDefinition) -> tuple[str, ...]:
    """Return the canonical fields the package declares with the decimal parser."""
    return tuple(
        item.field for item in processing.fields if item.parser == PackageParser.DECIMAL
    )


def resolve_source_columns(
    processing: PackageProcessingDefinition, available: Iterable[str]
) -> dict[str, str]:
    """Map each declared canonical field to its raw source header, exactly.

    This is the one source resolution both the v2 processor and the blank
    diagnostics use, so they cannot disagree about what a header means.

    The case policy is deliberately exact: a declared ``source`` matches only a
    header spelled identically. A differently-cased header therefore fails the
    required-header barrier in the processor *and* comes back unresolved here.

    A **required** declaration is always returned, mapped to its declared source
    name even when the reader does not hold it, so a caller addressing it fails the
    read exactly as the processor does. An **optional** declaration is omitted when
    absent, so no consumer ever addresses a column the reader lacks.
    """
    present = set(available)
    return {
        item.field: item.source
        for item in processing.fields
        if item.required or item.source in present
    }


def is_blank_numeric(token: str | None, separator: str) -> bool:
    """Return whether a mapped numeric cell carries no observation.

    An absent cell and a cell that is empty or whitespace-only after stripping are
    blank. The separator is accepted so every numeric consumer shares one predicate
    signature; it never changes whether a token is blank.

    The token surface is exactly ``str | None``: the processor supplies the raw
    text cell and the diagnostics supply the outcome of this same predicate, never
    a parsed number. A wider type is refused rather than silently half-handled.
    """
    del separator
    if token is None:
        return True
    if not isinstance(token, str):
        raise TypeError(
            f"is_blank_numeric expects str | None, got {type(token).__name__}"
        )
    return not token.strip()


def parse_decimal(token: str | None, separator: str) -> float | None:
    """Parse a declared decimal cell, returning ``None`` for a blank cell.

    A supplied zero is a real observation. A nonblank token that is not a finite
    decimal in the declared separator is refused rather than reinterpreted. That
    includes a non-finite token (``nan``/``inf``), so no NaN ever leaves here.
    """
    if is_blank_numeric(token, separator):
        return None
    stripped = (token or "").strip()
    if separator not in _SUPPORTED_SEPARATORS:
        raise ValueError(f"{_UNPARSEABLE}: unsupported separator {separator!r}")
    foreign = "." if separator == "," else ","
    if foreign in stripped:
        raise ValueError(f"{_UNPARSEABLE}: {stripped!r} is not {separator!r}-separated")
    text = stripped if separator == "." else stripped.replace(separator, ".")
    try:
        value = float(text)
    except ValueError as exc:
        raise ValueError(f"{_UNPARSEABLE}: {stripped!r}") from exc
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError(f"{_UNPARSEABLE}: {stripped!r}")
    return value


@functools.cache
def _resolve_duration_pairs(
    measures: tuple[str, ...],
    families: tuple[tuple[str, str, str], ...],
    standardization: tuple[tuple[str, bool], ...],
) -> tuple[tuple[str, str], ...]:
    """Resolve the declared raw/standard pairs for one immutable metrics key."""
    by_measure = dict(standardization)
    bound = set(measures)
    return tuple(
        (raw_measure, standard_measure)
        for _family, raw_measure, standard_measure in families
        if {raw_measure, standard_measure} <= bound
        and not by_measure[raw_measure]
        and by_measure[standard_measure]
    )


def duration_pairs(
    metrics: PackageMetricsDefinition, measures: tuple[str, ...]
) -> tuple[tuple[str, str], ...]:
    """Return the declared raw/standard duration pairs one chart's measures form.

    A family pairs its two supplied sums so a ratio over them is read only from
    facts that observed both. A chart that binds neither member of a family
    declares no pair. The resolution is cached over an immutable family, measure
    and standardization key, so a frozen definition resolves each distinct tuple
    once.
    """
    families = tuple(
        (family.family.value, family.raw_measure, family.standard_measure)
        for family in metrics.duration_families
    )
    standardization = tuple(
        (measure.id, measure.standardized) for measure in metrics.measures
    )
    return _resolve_duration_pairs(measures, families, standardization)
