"""Canonical numeric input: field resolution, the blank predicate and decimal parsing.

This is a leaf module. It resolves declared numeric fields from the package
processing definition, so a source header rename only changes the mapping, and
it owns the single "blank numeric is missing" rule shared by the source
processor and the batch diagnostics. It has no application, worker or
persistence dependency and no import-time side effects.
"""

from mkobi.dashboard_packages.models import PackageProcessingDefinition
from mkobi.models.enums import PackageParser

_UNPARSEABLE = "Supplied numeric token is not a decimal"
_SUPPORTED_SEPARATORS = frozenset({".", ","})


def numeric_fields(processing: PackageProcessingDefinition) -> tuple[str, ...]:
    """Return the canonical fields the package declares with the decimal parser."""
    return tuple(
        item.field for item in processing.fields if item.parser == PackageParser.DECIMAL
    )


def is_blank_numeric(token: str | None, separator: str) -> bool:
    """Return whether a mapped numeric cell carries no observation.

    An absent cell, a cell that is empty or whitespace-only after stripping, and
    a cell the reader already parsed as ``NaN`` are blank. The separator is
    accepted so every numeric consumer shares one predicate signature; it never
    changes whether a token is blank.
    """
    del separator
    if isinstance(token, float) and token != token:
        return True
    return token is None or not token.strip()


def parse_decimal(token: str | None, separator: str) -> float | None:
    """Parse a declared decimal cell, returning ``None`` for a blank cell.

    A supplied zero is a real observation. A nonblank token that is not a finite
    decimal in the declared separator is refused rather than reinterpreted.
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
