"""Measure-key vocabulary shared by the aggregation writer and the worker.

A stored aggregate measure is a column keyed ``f"{metric}_{aggregation}"``. That
spelling is one contract: the aggregation service writes the measure columns, the
worker's APPEND contract compares the stored keys, and the stored-record
projection reads them back. The formula and its aggregation resolver live here, in
the vocabulary layer, so the service and the worker share one implementation
instead of re-deriving it -- or the worker importing the service's private helper
across a module boundary (task 297).
"""

from mkobi.models.enums import AggregationFunctionEnum, ErrorCode
from mkobi.utils.exceptions import AppException


def resolve_metric_agg(
    metric_agg: AggregationFunctionEnum | str,
) -> AggregationFunctionEnum:
    """Normalise and validate an aggregation function name.

    Accepts either an :class:`AggregationFunctionEnum` member or the stored
    string. The string is normalised (``strip()`` + ``lower()``) and resolved
    against the enum. An unrecognised name **fails loudly** with
    :class:`AppException` and ``VALIDATION_ERROR`` rather than silently falling
    back to ``sum`` under the requested name (DP-018).

    Args:
        metric_agg: Aggregation function as an enum member or a string.

    Returns:
        The matching AggregationFunctionEnum member.

    Raises:
        AppException: If the name is not a member of AggregationFunctionEnum.
    """
    if isinstance(metric_agg, AggregationFunctionEnum):
        return metric_agg
    normalised = str(metric_agg).strip().lower()
    try:
        return AggregationFunctionEnum(normalised)
    except ValueError:
        raise AppException(
            code=ErrorCode.VALIDATION_ERROR,
            detail=f"Unsupported aggregation function: '{metric_agg}'",
        ) from None


def build_measure_key(metric: str, aggregation: AggregationFunctionEnum | str) -> str:
    """Return the stored measure key for one metric and aggregation function.

    This is the single ``f"{metric}_{aggregation}"`` formula. Callers that also
    exclude ``_``-prefixed helper aliases (the worker's APPEND expected-key set)
    keep that filter at their call site; the builder itself never drops a key, so
    the writer, the APPEND contract and the stored-record projection spell every
    measure from the same resolved enum value (DP-212).

    Args:
        metric: The metric (column) name.
        aggregation: Aggregation function as an enum member or a stored string.

    Returns:
        The measure key, e.g. ``"revenue_mean"``.

    Raises:
        AppException: If ``aggregation`` is not a recognised function name.
    """
    return f"{metric}_{resolve_metric_agg(aggregation).value}"
