"""Focused tests for the CSV preparation unit (Plan 86 B15 / QLT-008).

The end-to-end worker modules remain the parity gate: they prove the prepared
frame still produces the same aggregates, payload and status transitions through
the transaction body. These tests pin the unit's own contract instead, so an
edit inside preparation is caught without a dashboard, a session or an RQ job.
"""

import inspect
from dataclasses import fields
from pathlib import Path
from typing import Any

import pytest

import polars as pl

from mkobi.data.loaders.loader import CSVLoader
from mkobi.models.data import LoaderConfig
from mkobi.models.enums import ErrorCode
from mkobi.models.types import ProcessingSettingsModel
from mkobi.utils.exceptions import AppException
from mkobi.workers.csv_preparation import (
    CsvPreparationResult,
    CsvValidationFailure,
    prepare_csv_frame,
)


def _loader() -> CSVLoader:
    """Return a loader with an explicit ceiling, as the orchestration builds it."""
    return CSVLoader(config=LoaderConfig(max_file_size=1_000_000))


def _write_csv(tmp_path: Path, body: str) -> Path:
    """Write ``body`` to a temporary CSV and return its path."""
    path = tmp_path / "data.csv"
    path.write_text(body, encoding="utf-8")
    return path


def test_result_carries_exactly_the_three_preparation_outputs() -> None:
    """The typed result is the frame, the verdict and the optional summary."""
    assert [field.name for field in fields(CsvPreparationResult)] == [
        "frame",
        "validation",
        "validation_summary",
    ]


def test_unit_is_persistence_free_by_signature() -> None:
    """Preparation cannot open, commit or roll back anything: it has no session.

    The rule is structural, not a convention: the function receives the path,
    the configuration and the loader, and nothing that could carry a database
    transaction.
    """
    parameters = set(inspect.signature(prepare_csv_frame).parameters)

    assert parameters == {"file_path", "processing_config_dict", "loader"}
    assert "session" not in parameters


async def test_known_csv_yields_expected_columns_dtypes_and_no_warnings(
    tmp_path: Path,
) -> None:
    """Parsing, decimal replacement, casts and renames run in the documented order.

    The comma decimal is normalised before the declared cast, the cast names the
    pre-rename column, the rename happens before validation (so a
    ``required_columns`` entry can name the post-rename column), and a clean
    frame produces no warnings at all -- which the summary reports as ``None``.
    """
    path = _write_csv(
        tmp_path,
        "category;year;sales\n"
        "A;2024;10,50\n"
        "B;2023;4,25\n",
    )

    result = await prepare_csv_frame(
        path,
        {
            "settings": {
                "separator": ";",
                "decimal_separator": ",",
                "column_types": {"year": "int", "sales": "float"},
                "renames": {"sales": "revenue"},
                "required_columns": ["category", "revenue"],
            }
        },
        loader=_loader(),
    )

    frame = result.frame
    assert frame.columns == ["category", "year", "revenue"]
    assert frame.schema["category"] == pl.Utf8
    assert frame.schema["year"] == pl.Int64
    assert frame.schema["revenue"] == pl.Float64
    assert frame["revenue"].to_list() == [10.5, 4.25]
    assert frame["year"].to_list() == [2024, 2023]

    assert result.validation.is_valid
    assert result.validation.warnings == []
    assert result.validation.row_count == 2
    assert result.validation_summary is None


async def test_validation_warnings_reach_the_summary(tmp_path: Path) -> None:
    """A warning verdict is summarised; an empty warning list is ``None``.

    The summary is the validator's own formatted text, returned rather than
    re-derived so the orchestration never rebuilds a loader configuration just
    to format it.
    """
    path = _write_csv(
        tmp_path,
        "category,sales\n"
        "A,10\n"
        "A,10\n",
    )

    result = await prepare_csv_frame(path, None, loader=_loader())

    assert result.validation.is_valid
    assert len(result.validation.warnings) == 1
    assert "duplicate rows" in result.validation.warnings[0]
    assert result.validation_summary is not None
    assert "duplicate rows" in result.validation_summary


async def test_validation_failure_is_typed_with_the_composed_detail(
    tmp_path: Path,
) -> None:
    """The invalid verdict raises the one typed failure the orchestration owns.

    The code is the validator's own ``VALIDATION_ERROR`` and the detail is the
    composed sentence, so the type-first classifier and the durable ``detail``
    column keep exactly what this failure carried before the extraction. The
    exception is raised, not written: preparation holds no session to write it
    on.
    """
    path = _write_csv(tmp_path, "category,sales\nA,10\n")

    with pytest.raises(CsvValidationFailure) as exc_info:
        await prepare_csv_frame(
            path,
            {"required_columns": ["category", "missing_column"]},
            loader=_loader(),
        )

    exc = exc_info.value
    assert isinstance(exc, AppException)
    assert exc.code is ErrorCode.VALIDATION_ERROR
    assert exc.detail == str(exc)
    assert exc.detail.startswith("Data validation failed: ")
    assert "missing_column" in exc.detail


async def test_absent_declared_column_is_a_typed_refusal_not_a_warning(
    tmp_path: Path,
) -> None:
    """DP-208: a declared type naming an absent column fails the run.

    The refusal precedes validation and is a plain typed ``AppException``: it is
    deliberately not ``CsvValidationFailure``, because this arm never performed
    the validation arm's pre-raise FAILED write.
    """
    path = _write_csv(tmp_path, "category,sales\nA,10\n")

    with pytest.raises(AppException) as exc_info:
        await prepare_csv_frame(
            path,
            {"settings": {"column_types": {"revenue": "float"}}},
            loader=_loader(),
        )

    exc = exc_info.value
    assert not isinstance(exc, CsvValidationFailure)
    assert exc.code is ErrorCode.VALIDATION_ERROR
    assert "revenue" in exc.detail
    assert "float" in exc.detail


async def test_present_none_settings_still_load(tmp_path: Path) -> None:
    """DP-101: the producer's ``dict(model)`` shape carries present ``None``s.

    Every declared settings key arrives present and ``None``; the loader
    configuration must coerce ``required_columns`` to an empty list rather than
    reject it, and the configuration boundary must drop the ``None``-valued keys
    rather than hand ``descending=None`` to a non-nullable field.
    """
    path = _write_csv(tmp_path, "category,sales\nA,10\nB,20\n")
    settings = dict(ProcessingSettingsModel.model_validate({}))
    assert "required_columns" in settings
    assert settings["required_columns"] is None

    result = await prepare_csv_frame(path, settings, loader=_loader())

    assert result.frame.shape[0] == 2
    assert result.validation.is_valid


async def test_computed_fields_precede_aggregation_and_the_limit_follows_it(
    tmp_path: Path,
) -> None:
    """DP-008: the limit truncates the aggregated frame, not the input rows.

    ``profit`` is computed from the per-row columns, so a successful
    ``profit_sum`` proves computed fields ran before aggregation (``cost`` is
    gone afterwards). Limiting the raw rows to two would produce a single
    surviving group with a partial sum; the sums below cover every input row of
    the two surviving groups, and the third group is the only thing dropped.
    """
    path = _write_csv(
        tmp_path,
        "category,sales,cost\n"
        "A,10,1\n"
        "A,5,2\n"
        "B,40,4\n"
        "C,100,10\n",
    )

    result = await prepare_csv_frame(
        path,
        {
            "settings": {
                "computed_fields": [{"name": "profit", "expr": "sales - cost"}]
            },
            "groupby": ["category"],
            "aggregations": [
                {"column": "sales", "function": "sum"},
                {"column": "profit", "function": "sum"},
            ],
            "sort_by": ["sales_sum"],
            "descending": True,
            "limit": 2,
        },
        loader=_loader(),
    )

    frame = result.frame
    assert frame.columns == ["category", "sales_sum", "profit_sum"]
    assert frame.shape[0] == 2
    assert frame["category"].to_list() == ["C", "B"]
    assert frame["sales_sum"].to_list() == [100, 40]
    assert frame["profit_sum"].to_list() == [90, 36]


async def test_post_aggregation_limit_without_sort_keeps_the_grouped_shape(
    tmp_path: Path,
) -> None:
    """A bare limit keeps the aggregated shape and drops whole groups only.

    Every group carries two input rows, so the surviving group's value (11, 22
    or 33) can only be a complete group sum: a limit applied before aggregation
    would leave a single input row's value instead.
    """
    path = _write_csv(
        tmp_path,
        "category,sales\n"
        "A,10\n"
        "A,1\n"
        "B,20\n"
        "B,2\n"
        "C,30\n"
        "C,3\n",
    )
    config: dict[str, Any] = {
        "groupby": ["category"],
        "aggregations": [{"column": "sales", "function": "sum"}],
        "limit": 1,
    }

    result = await prepare_csv_frame(path, config, loader=_loader())

    assert result.frame.columns == ["category", "sales_sum"]
    assert result.frame.shape[0] == 1
    assert result.frame["sales_sum"].to_list()[0] in {11, 22, 33}
