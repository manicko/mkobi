"""Preparation half of the legacy CSV processing flow.

``prepare_csv_frame`` owns the processing-config pipeline that used to sit inline
in ``workers/data_worker.py::_run_with_transaction``: settings extraction, the
load through the injected :class:`CSVLoader`, the decimal-separator replacement,
the declared column-type casts, the renames, validation, computed fields, the
``ProcessingConfig`` boundary, the transformations, the conditional aggregations
and the post-aggregation limit. It returns one typed
:class:`CsvPreparationResult`.

The unit is deliberately persistence-free: it takes no session, commits nothing,
writes no status row, unlinks no artefact and composes no durable failure
message. Every orchestration decision -- the claim, the rebuild exclusion, the
terminal transitions, the aggregate write, the filter-vocabulary rebuild, the
unlink sites and their order relative to the commit -- stays in ``data_worker``.
The two helpers that belong to this pipeline,
:func:`_validate_processing_config` and :func:`_apply_post_aggregation_limit`,
live here and are re-exported by name from ``data_worker`` so existing callers
keep one import surface (``data_worker -> csv_preparation`` stays one-way).

The ``CSVLoader`` is injected rather than constructed here. The byte ceiling
must stay ``get_config().max_file_size`` read at the worker's own call site,
where the configuration seam is patched, and the loader's hard-coded 100 MiB
default must never be reachable by accident.

A validation failure raises :class:`CsvValidationFailure` -- a typed
``AppException`` carrying ``VALIDATION_ERROR`` and the validator's composed
detail -- so the orchestration can perform the one pre-raise FAILED write this
arm owns and then re-raise the same object for the type-first classifier
(DP-209). Every other failure this unit can raise passes through untouched: the
loader's typed refusals, the cast and configuration refusals, the Polars faults
and the untyped ``pydantic.ValidationError`` from ``ProcessingConfig`` all keep
the classification they had before the extraction.
"""

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl

from mkobi.data.loaders.loader import CSVLoader
from mkobi.data.loaders.validator import DataValidator
from mkobi.data.processing.transformations import (
    _add_computed_fields,
    apply_transformations,
    calculate_aggregations,
)
from mkobi.models.data import LoaderConfig, ProcessingConfig, ValidationResult
from mkobi.models.enums import ErrorCode
from mkobi.utils.exceptions import AppException

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CsvPreparationResult:
    """The shaped frame and the validator verdict of one preparation.

    Attributes:
        frame: The post-transformation, post-aggregation, post-limit frame. It is
            the only thing the payload build and the aggregate write read.
        validation: The validator's verdict on the cast and renamed frame. It is
            the provenance object, returned rather than re-derived so the
            orchestration never reconstructs a ``LoaderConfig`` to describe it.
        validation_summary: The formatted warning summary, or ``None`` when the
            verdict carries no warnings. Pre-computed because
            ``get_validation_summary`` is an instance method of the validator
            that lives inside this unit; ``None`` is the one unambiguous
            "no warnings" state.
    """

    frame: pl.DataFrame
    validation: ValidationResult
    validation_summary: str | None


class CsvValidationFailure(AppException):
    """The validator rejected the prepared frame.

    The extraction left two responsibilities in one place: the verdict ("this
    data is invalid") and the pre-raise FAILED write that the run has always
    performed for this arm only. This type is the discriminator between them, so
    the orchestration writes that row for exactly this failure and for no other:
    the cast, configuration and loader arms raise a typed ``AppException`` too,
    and none of them ever wrote before raising.

    The code and the detail are the ones the failure already carried, so the
    type-first classifier (DP-209) and the durable ``detail`` column are
    unchanged by the extraction.
    """

    def __init__(self, detail: str) -> None:
        """Initialize the failure with the validator's composed detail.

        Args:
            detail: The composed ``"Data validation failed: ..."`` sentence.
        """
        super().__init__(code=ErrorCode.VALIDATION_ERROR, detail=detail)


def _validate_processing_config(config: ProcessingConfig) -> None:
    """Validate ProcessingConfig fields before processing.

    Checks for invalid values in config fields that would cause errors
    during processing. Raises AppException with VALIDATION_ERROR code
    if any invalid values are found.

    Args:
        config: ProcessingConfig to validate.

    Raises:
        AppException: If any config field contains invalid values.
    """
    # Validate aggregations
    if config.aggregations:
        for agg in config.aggregations:
            column = getattr(agg, "column", None)
            if not column:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid aggregation: column name is missing or empty",
                )
            function = getattr(agg, "function", None)
            if not function:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid aggregation: function is missing or empty",
                )

    # Validate groupby for empty strings
    if config.groupby:
        if any(not col for col in config.groupby):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config has empty groupby column name",
            )

    # Validate sort_by for empty strings
    if config.sort_by:
        if any(not col for col in config.sort_by):
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config has empty sort_by column name",
            )

    # Validate yoy_config required fields
    if config.yoy_config:
        year_col = getattr(config.yoy_config, "year_column", None)
        value_col = getattr(config.yoy_config, "value_column", None)
        if not year_col:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config yoy_config missing required field: year_column",
            )
        if not value_col:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config yoy_config missing required field: value_column",
            )

    # Validate share_config required fields
    if config.share_config:
        value_col = getattr(config.share_config, "value_column", None)
        if not value_col:
            raise AppException(
                code=ErrorCode.VALIDATION_ERROR,
                detail="Processing config share_config missing required field: value_column",
            )

    # Validate custom_metrics required fields
    if config.custom_metrics:
        for metric in config.custom_metrics:
            name = getattr(metric, "name", None)
            expr = getattr(metric, "expr", None)
            if not name:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid custom_metric: name is missing or empty",
                )
            if not expr:
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail=f"Processing config has invalid custom_metric '{name}': expression is missing or empty",
                )

    # Validate metrics
    if config.metrics:
        for metric_dict in config.metrics:
            if not all(str(k) and str(v) for k, v in metric_dict.items()):
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail="Processing config has invalid metric: both name and type are required",
                )


def _apply_post_aggregation_limit(
    df: pl.DataFrame,
    sort_by: list[str] | None,
    descending: bool,
    limit: int | None,
) -> pl.DataFrame:
    """Apply the configured ordering and row limit to the aggregated frame.

    The truncation point for ``limit`` is here -- **after** aggregation -- and
    the frame it truncates is the frame this function is handed, i.e. the one
    returned by ``calculate_aggregations`` (or by ``apply_transformations`` when
    the configuration runs no aggregation, which is the same frame). It is
    intentionally not applied inside ``apply_transformations``: a limit there
    truncated the raw input rows before any ``sum``/``mean`` was computed, so a
    configured ``limit: 3`` aggregated three rows instead of aggregating all
    rows and keeping three groups (DP-008), and the stored value depended on the
    CSV row order.

    ``sort_by`` orders the frame the limit is taken from, so the sort and the
    limit describe one operation -- "top N by this metric". Ordering by an
    aggregate column (e.g. ``revenue_sum``) is the common case, and such a
    column exists only after aggregation, which is why the sort belongs here and
    not in ``apply_transformations``.

    The truncation is **global across the frame**: ``limit`` is a frame-level
    settings field, not a per-graph one. The frame is truncated once and the
    per-graph ``AggregationService`` then aggregates the surviving rows. Making
    it per-graph would require the limit to be applied inside the per-graph
    loop, which is a different layer and a different setting shape.

    Args:
        df: The frame to order and truncate (aggregated, when aggregation ran).
        sort_by: Columns to order by. When None the frame's existing order is
            kept; a bare ``limit`` over an unordered grouped frame keeps N groups
            but does not define which -- the aggregate of every row is still
            correct, which is what DP-008 is about.
        descending: Whether to order descending.
        limit: Maximum number of rows to keep. When None the frame is unchanged.

    Returns:
        pl.DataFrame: The ordered, truncated frame.
    """
    if sort_by:
        logger.debug("Post-aggregation sort by: %s (desc=%s)", sort_by, descending)
        df = df.sort(sort_by, descending=descending)
    if limit:
        logger.debug("Post-aggregation row limit: %s", limit)
        df = df.head(limit)
    return df


async def prepare_csv_frame(
    file_path: Path,
    processing_config_dict: dict[str, Any] | None,
    *,
    loader: CSVLoader,
) -> CsvPreparationResult:
    """Load, shape and validate one CSV through the processing configuration.

    The stages run in the order the inline body ran them, because that order is
    part of the result: the decimal replacement must precede the declared casts,
    the casts and the renames must precede validation (one namespace), computed
    fields must run after validation and before the transformations, and the
    limit must truncate the aggregated frame.

    Args:
        file_path: The accepted upload's path.
        processing_config_dict: The stored processing configuration, or None.
        loader: The CSV loader, constructed by the caller so the byte ceiling
            stays the worker's configured value.

    Returns:
        CsvPreparationResult: The shaped frame, the validator verdict and the
            warning summary (``None`` when there are no warnings).

    Raises:
        CsvValidationFailure: The validator rejected the frame.
        AppException: A typed refusal from the loader, a declared cast or the
            processing configuration.
    """
    # Extract CSV parsing config from processing_config
    csv_parse_config: dict[str, Any] = {}
    column_types: dict[str, str] = {}
    settings: dict[str, Any] | None = None

    if processing_config_dict:
        settings = processing_config_dict.get("settings", processing_config_dict)
        if settings.get("separator"):
            csv_parse_config["separator"] = settings["separator"]
        if settings.get("encoding"):
            csv_parse_config["encoding"] = settings["encoding"]
        if settings.get("column_types"):
            column_types = settings["column_types"]

    # Load CSV (run in thread since Polars is sync).
    df = await asyncio.to_thread(
        loader.load_csv, file_path, csv_parse_config if csv_parse_config else None
    )
    logger.info("File loaded: %d rows, %d columns", df.shape[0], df.shape[1])

    # Apply decimal separator transformation for float columns with comma decimal
    if settings and settings.get("decimal_separator") == ",":
        for col_name, col_type in column_types.items():
            if col_type == "float" and col_name in df.columns:
                # Only apply if column is still a string (not already parsed as float)
                if df[col_name].dtype == pl.Utf8:
                    df = df.with_columns(
                        pl
                        .col(col_name)
                        .str.replace(",", ".")
                        .cast(pl.Float64)
                        .alias(col_name)
                    )
                    logger.debug(
                        "Applied decimal separator transformation to column: %s",
                        col_name,
                    )

    # Apply column type casting from processing config. A declared cast is a
    # contract with the operator: when it cannot be honoured the run fails
    # with the offending column and declared type named in the detail rather
    # than silently leaving the column uncast and storing mis-typed rows
    # (DP-208). The detail names the field only and never carries file
    # contents; the raw exception text stays in the operator log.
    if column_types:
        date_format = settings.get("date_format") if settings else None
        for col_name, col_type in column_types.items():
            if col_name not in df.columns:
                logger.error(
                    "column_types key '%s' (declared type '%s') matches no loaded column",
                    col_name,
                    col_type,
                )
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail=(
                        f"Declared column type names column '{col_name}' "
                        f"(declared type '{col_type}') which is not present in the data"
                    ),
                )
            if col_type == "date" and not date_format:
                logger.error(
                    "column '%s' declared as date but no date_format configured",
                    col_name,
                )
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail=(
                        f"Column '{col_name}' is declared as date but no "
                        "date_format is configured; a date format is required"
                    ),
                )
            try:
                if col_type == "date":
                    # Parse date string with explicit format
                    df = df.with_columns(
                        pl
                        .col(col_name)
                        .str.strptime(pl.Date, date_format)
                        .alias(col_name)
                    )
                    logger.debug(
                        "Cast column '%s' to Date with format '%s'",
                        col_name,
                        date_format,
                    )
                elif col_type == "float":
                    # Cast declared floats so the validator's float check can
                    # become true. The decimal-separator block above casts to
                    # the same target (``pl.Float64``).
                    df = df.with_columns(pl.col(col_name).cast(pl.Float64))
                elif col_type == "int":
                    df = df.with_columns(pl.col(col_name).cast(pl.Int64))
                elif col_type == "str":
                    df = df.with_columns(pl.col(col_name).cast(pl.Utf8))
                elif col_type == "bool":
                    df = df.with_columns(pl.col(col_name).cast(pl.Boolean))
            except Exception as e:
                logger.error(
                    "Failed to cast column '%s' to declared type %s: %s",
                    col_name,
                    col_type,
                    e,
                )
                raise AppException(
                    code=ErrorCode.VALIDATION_ERROR,
                    detail=(
                        f"Failed to cast column '{col_name}' to declared "
                        f"type '{col_type}'"
                    ),
                ) from e

    # Apply column renames from processing config
    if settings and settings.get("renames"):
        rename_map = settings["renames"]
        logger.debug("Applying column renames: %s", rename_map)
        df = df.rename(rename_map)

    # Validate loaded data using DataValidator, AFTER the frame is cast and
    # renamed. Validating the pre-rename, pre-cast frame made the validator
    # inspect a namespace the frame no longer had: a configured
    # ``required_columns`` naming a post-rename name failed, and a
    # ``column_types`` check inspected Utf8 columns that are Int64 by
    # aggregation time. One namespace, one order.
    loader_config = LoaderConfig(
        # ``or []`` (not ``.get(k, [])``): the producer builds
        # ``dict(config_response.settings)``, which emits EVERY declared
        # field, so an unset ``required_columns`` arrives as a PRESENT key
        # carrying ``None``. ``.get``'s default only applies to an ABSENT
        # key, so it would return the present ``None`` and ``LoaderConfig``
        # (``list[str]``, non-nullable) would reject the whole run (DP-101).
        # Truthiness coerces present ``None``, absent key and ``[]`` alike.
        required_columns=(settings.get("required_columns") or []) if settings else [],
        column_types=column_types,
    )
    validator = DataValidator(config=loader_config)
    validation_result = validator.validate(df)
    if not validation_result.is_valid:
        error_msg = f"Data validation failed: {'; '.join(validation_result.errors)}"
        logger.error(error_msg)
        # Typed at the source so the failure keeps one domain code through
        # the boundary classifier (DP-209); the detail stays the validator's
        # safe, identifier-only summary. The type is the orchestration's only
        # cue to perform this arm's pre-raise FAILED write.
        raise CsvValidationFailure(error_msg)

    # Apply computed fields from processing config
    if settings and settings.get("computed_fields"):
        computed_fields = settings["computed_fields"]
        logger.debug("Applying computed fields: %s", computed_fields)
        df = await asyncio.to_thread(_add_computed_fields, df, computed_fields)

    # Apply processing config if provided
    if processing_config_dict:
        # The producer builds ``dict(config_response.settings)``, which emits
        # EVERY declared field, so an unset nullable field arrives as a
        # PRESENT key carrying ``None`` (the DP-101 ``dict(model)`` shape).
        # ``ProcessingConfig`` declares ``descending`` as a non-nullable
        # ``bool``, so a present ``None`` reaches it and is rejected. Drop
        # the ``None``-valued keys and let each field's own declared default
        # apply -- the same read-side coercion the LoaderConfig and metric_agg
        # reads take, applied once at this boundary instead of per key.
        config = ProcessingConfig(**{
            key: value
            for key, value in processing_config_dict.items()
            if value is not None
        })
        _validate_processing_config(config)

        # Apply transformations in thread. ``sort_by`` is NOT passed here:
        # ordering and the row limit are post-aggregation concerns (DP-008),
        # applied by _apply_post_aggregation_limit below. A configured sort
        # key is commonly an aggregate column (e.g. ``revenue_sum``) that
        # does not exist until calculate_aggregations has run, so sorting
        # here would raise rather than order the limit's candidates.
        df = await asyncio.to_thread(
            apply_transformations,
            df=df,
            filters=config.filters,
            groupby=config.groupby if not config.aggregations else None,
        )

        # Apply aggregations in thread
        if (
            config.aggregations
            or config.yoy_config
            or config.share_config
            or config.custom_metrics
        ):
            # calculate_aggregations unpacks yoy_config/share_config with
            # ``**`` and passes custom_metrics to _add_computed_fields, which
            # reads each field as a mapping. Hand it the model_dump of the
            # Pydantic models, not the models themselves: a ``**`` on a model
            # raises ``TypeError`` and ``.get`` on a model raises
            # ``AttributeError``. exclude_none keeps unset fields out of the
            # configuration the receiving functions read. mypy cannot see
            # this: the asyncio.to_thread boundary erases the argument types.
            df = await asyncio.to_thread(
                calculate_aggregations,
                df=df,
                groupby=config.groupby,
                aggregations=config.aggregations,
                yoy_config=(
                    config.yoy_config.model_dump(exclude_none=True)
                    if config.yoy_config
                    else None
                ),
                share_config=(
                    config.share_config.model_dump(exclude_none=True)
                    if config.share_config
                    else None
                ),
                custom_metrics=(
                    [
                        metric.model_dump(exclude_none=True)
                        for metric in config.custom_metrics
                    ]
                    if config.custom_metrics
                    else None
                ),
            )

        # Truncate after aggregation, not before (DP-008).
        df = await asyncio.to_thread(
            _apply_post_aggregation_limit,
            df,
            config.sort_by,
            config.descending,
            config.limit,
        )

    validation_summary = (
        validator.get_validation_summary(validation_result)
        if validation_result.warnings
        else None
    )
    return CsvPreparationResult(
        frame=df,
        validation=validation_result,
        validation_summary=validation_summary,
    )
