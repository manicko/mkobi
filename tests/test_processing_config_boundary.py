"""Tests for the processing-settings boundary (DP-014).

Two contracts are pinned here.

* **Mutation order (worker).** ``workers/data_worker.py::_run_with_transaction``
  must validate the frame *after* the column cast and the rename, before the
  computed fields. Validating the pre-rename, pre-cast frame makes a configured
  ``required_columns`` inspect a namespace the frame no longer has by the time
  it is used, and makes a ``column_types`` check inspect ``Utf8`` columns that
  are ``Int64`` by aggregation time.
* **Settings shape.** ``ProcessingConfigUpdate.settings`` is
  ``ProcessingSettingsModel`` with ``extra="forbid"``. An unknown settings key
  is a request-boundary ``422`` instead of being silently dropped.

The T-numbers label the block's required tests so a later reader can find them.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest
from httpx import AsyncClient

from mkobi.models.enums import DashboardPermission, ProcessingStatus
from mkobi.models.types import ProcessingSettingsModel
from mkobi.utils.exceptions import AppException, ErrorCode
from tests.template_release_support import THEISS_RELEASE_ID, create_dashboard_fixture

# The nineteen keys the worker reads. Listed explicitly so the OpenAPI property
# assertion fails loudly if the model gains or loses a detail.
NINETEEN_SETTINGS_KEYS: frozenset[str] = frozenset({
    "separator",
    "encoding",
    "column_types",
    "required_columns",
    "decimal_separator",
    "date_format",
    "renames",
    "computed_fields",
    "metric_agg",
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

# Declared but read by nothing in src/, kept because the seeder writes them.
KEPT_UNREAD_SETTINGS_KEYS: frozenset[str] = frozenset({
    "loader",
    "date_column",
    "timezone",
})

# The full property set the boundary model declares.
DECLARED_SETTINGS_KEYS: frozenset[str] = (
    NINETEEN_SETTINGS_KEYS | KEPT_UNREAD_SETTINGS_KEYS
)

# The five keys the worker reads but which the retired TypedDict never declared,
# so they were silently dropped at the request boundary.
NEWLY_DECLARED_KEYS: tuple[str, ...] = (
    "required_columns",
    "limit",
    "sort_by",
    "descending",
    "metrics",
)

# Full payload used by the round-trip test (T6) -- every one of the nineteen
# keys, each with a value of its real runtime shape.
FULL_SETTINGS: dict[str, Any] = {
    "separator": ";",
    "encoding": "utf-8",
    "column_types": {"revenue": "float", "year": "int"},
    "required_columns": ["revenue", "year"],
    "decimal_separator": ",",
    "date_format": "%Y-%m-%d",
    "renames": {"revenue": "total_revenue"},
    "computed_fields": [{"name": "profit", "expr": "revenue - cost"}],
    "metric_agg": "mean",
    "filters": [{"column": "year", "operator": ">=", "value": 2020}],
    "groupby": ["category"],
    "aggregations": [{"column": "revenue", "function": "sum", "alias": "total"}],
    "sort_by": ["year"],
    "descending": True,
    "limit": 10,
    "yoy_config": {"year_column": "year", "value_column": "revenue"},
    "share_config": {"value_column": "revenue"},
    "custom_metrics": [{"name": "profit", "expr": "revenue - cost"}],
    "metrics": [{"name": "revenue", "type": "float"}],
}


async def _make_dashboard_with_edit_access(client: AsyncClient, db, user: dict) -> Any:
    """Create a dashboard owned by the test user and return it."""
    from uuid import uuid4

    from mkobi.db.repositories.access_repo import AccessRepository

    dashboard = await create_dashboard_fixture(
        name=f"boundary-test-{uuid4().hex[:8]}",
        config={"graph_types": ["bar"]},
        owner_id=user["id"],
        db=db,
    )
    await AccessRepository().grant_access(
        db=db,
        user_id=user["id"],
        dashboard_id=dashboard.id,
        permission=DashboardPermission.EDIT,
    )
    await db.commit()
    return dashboard


# ==================== T1 / T2 / T5: worker mutation order ====================


@pytest.mark.asyncio
class TestWorkerMutationOrder:
    """DP-014 (i): validation runs after the cast and the rename."""

    async def _seed_dashboard(
        self, db, *, metric: str = "revenue"
    ) -> tuple[Any, Any, str]:
        """Create a dashboard, a graph and a processing log; return them."""
        from uuid import uuid4

        from mkobi.db.repositories.dashboard_repo import DashboardRepository
        from mkobi.db.repositories.graph_repo import GraphRepository
        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository
        from mkobi.models.enums import GraphType

        dashboard = await DashboardRepository().create(
            db=db,
            name=f"mutation-order-{uuid4().hex[:8]}",
            description="mutation order dashboard",
            template_release_id=THEISS_RELEASE_ID,
        )
        graph = await GraphRepository().create(
            db=db,
            dashboard_id=dashboard.id,
            name="Boundary Graph",
            type=GraphType.TABLE,
            config={},
            dimensions=["category"],
            metrics=[metric],
        )
        log = await ProcessingLogRepository().create_log(
            dashboard_id=dashboard.id,
            status=ProcessingStatus.UPLOADED,
            message="Uploaded",
            db=db,
        )
        await db.commit()
        return dashboard, graph, str(log.id)

    async def test_t1_required_columns_use_post_rename_namespace(
        self, async_db_session
    ) -> None:
        """T1: ``required_columns`` naming the post-rename name completes.

        The CSV carries ``revenue``; a rename maps it to ``revenue_amount``; the
        configured ``required_columns`` names ``revenue_amount``. Validating
        after the rename is the only order in which the intended name resolves.
        Fails against the unfixed code with "Missing required columns:
        revenue_amount".
        """
        import tempfile
        from pathlib import Path

        await async_db_session.commit()
        dashboard, _graph, task_id = await self._seed_dashboard(
            async_db_session, metric="revenue_amount"
        )
        settings = {
            "renames": {"revenue": "revenue_amount"},
            "required_columns": ["revenue_amount"],
        }

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,revenue\nAlpha,10\n")
            csv_path = handle.name

        try:
            await _run_processing(
                csv_path=csv_path,
                task_id=task_id,
                dashboard_id=dashboard.id,
                settings=settings,
                db_session=async_db_session,
            )
            from mkobi.db.repositories.processing_log_repo import (
                ProcessingLogRepository,
            )

            log = await ProcessingLogRepository().get_by_id(task_id, async_db_session)
            assert log is not None
            assert log.status == ProcessingStatus.COMPLETED
        finally:
            Path(csv_path).unlink(missing_ok=True)

    async def test_t2_absent_column_type_fails_the_run_naming_the_column_and_type(
        self, async_db_session
    ) -> None:
        """T2: a ``column_types`` key naming an absent column fails the run.

        Re-derived from ``test_t2_absent_column_type_logs_warning_and_continues``
        (DP-208): the run no longer continues silently. It refuses with
        ``VALIDATION_ERROR`` naming the column and its declared type, and the
        same safe detail is persisted on the FAILED row.
        """
        import tempfile
        from pathlib import Path

        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        dashboard, _graph, task_id = await self._seed_dashboard(async_db_session)
        settings = {"column_types": {"ghost_column": "int"}}
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,revenue\nAlpha,10\n")
            csv_path = handle.name

        try:
            with pytest.raises(AppException) as exc_info:
                await _run_processing(
                    csv_path=csv_path,
                    task_id=task_id,
                    dashboard_id=dashboard.id,
                    settings=settings,
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
            assert "ghost_column" in exc_info.value.detail
            assert "int" in exc_info.value.detail

            log = await ProcessingLogRepository().get_by_id(task_id, async_db_session)
            assert log is not None
            assert log.status == ProcessingStatus.FAILED
            assert log.error_code == ErrorCode.VALIDATION_ERROR.value
            assert "ghost_column" in (log.detail or "")
        finally:
            Path(csv_path).unlink(missing_ok=True)

    async def test_declared_type_cast_failure_names_the_column(
        self, async_db_session
    ) -> None:
        """DP-208: a failed declared cast names the column and declared type.

        The run refuses instead of leaving the column uncast. The detail carries
        the field name and declared type only -- never the offending values.
        """
        import tempfile
        from pathlib import Path

        from mkobi.db.repositories.processing_log_repo import ProcessingLogRepository

        dashboard, _graph, task_id = await self._seed_dashboard(async_db_session)
        settings = {"column_types": {"revenue": "int"}}
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,revenue\nAlpha,not-a-number\n")
            csv_path = handle.name

        try:
            with pytest.raises(AppException) as exc_info:
                await _run_processing(
                    csv_path=csv_path,
                    task_id=task_id,
                    dashboard_id=dashboard.id,
                    settings=settings,
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
            assert "revenue" in exc_info.value.detail
            assert "int" in exc_info.value.detail
            assert "not-a-number" not in exc_info.value.detail

            log = await ProcessingLogRepository().get_by_id(task_id, async_db_session)
            assert log is not None
            assert log.status == ProcessingStatus.FAILED
            assert log.error_code == ErrorCode.VALIDATION_ERROR.value
            assert "revenue" in (log.detail or "")
        finally:
            Path(csv_path).unlink(missing_ok=True)

    async def test_declared_date_without_format_fails_the_run(
        self, async_db_session
    ) -> None:
        """DP-208: a declared date with no ``date_format`` fails the run.

        A date cannot be parsed without a format, so the run refuses naming the
        column and stating that a format is required, instead of storing an
        uncast column.
        """
        import tempfile
        from pathlib import Path

        dashboard, _graph, task_id = await self._seed_dashboard(async_db_session)
        settings = {"column_types": {"revenue": "date"}}
        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,revenue\nAlpha,2024-01-01\n")
            csv_path = handle.name

        try:
            with pytest.raises(AppException) as exc_info:
                await _run_processing(
                    csv_path=csv_path,
                    task_id=task_id,
                    dashboard_id=dashboard.id,
                    settings=settings,
                    db_session=async_db_session,
                )

            assert exc_info.value.code == ErrorCode.VALIDATION_ERROR
            assert "revenue" in exc_info.value.detail
            assert "date_format" in exc_info.value.detail
        finally:
            Path(csv_path).unlink(missing_ok=True)

    async def test_t5_column_types_check_record_still_present(
        self, async_db_session
    ) -> None:
        """T5 (the record this block changed): a correctly-cast float column does not warn.

        History, kept readable: this test was written by PB-8 to pin the shipped
        state at the time -- ``DataValidator._validate_column_types`` warned
        because the worker's cast guard carried ``and col_type != "float"`` and
        the ``float`` term was deliberately left untouched, with **PB-9** and
        ``D-05-F`` named as its owner. PB-9 removed that term and taught the cast
        loop to produce ``Float64``, so the warning this assertion used to require
        is no longer the truth: a declared ``{"revenue": "float"}`` column is now
        cast and the validator finds a matching ``Float64`` dtype.

        The assertion is therefore inverted, not deleted: the type-mismatch
        warning must now be **absent** for a correctly-cast float column. A
        genuinely mistyped column still warns -- pinned separately in
        ``tests/test_validation_warning_logging.py`` -- so the signal was fixed,
        not removed.
        """
        import tempfile
        from pathlib import Path

        dashboard, _graph, task_id = await self._seed_dashboard(async_db_session)
        # ``revenue`` is inferred as Int64 from the CSV; the declared type is
        # "float", so the cast loop now casts it to Float64 and the validator's
        # type correspondence check finds a match instead of warning.
        settings = {"column_types": {"revenue": "float"}}

        with tempfile.NamedTemporaryFile(
            mode="wb", suffix=".csv", delete=False
        ) as handle:
            handle.write(b"category,revenue\nAlpha,10\n")
            csv_path = handle.name

        records = _capture_logs("mkobi.data.loaders.validator")
        try:
            await _run_processing(
                csv_path=csv_path,
                task_id=task_id,
                dashboard_id=dashboard.id,
                settings=settings,
                db_session=async_db_session,
            )
            assert not any(
                "expected type 'float'" in record.getMessage() for record in records
            ), "a correctly-cast float column must not produce a type-mismatch warning"
        finally:
            _release_logs("mkobi.data.loaders.validator", records)
            Path(csv_path).unlink(missing_ok=True)


def _capture_logs(logger_name: str) -> list[logging.LogRecord]:
    """Attach a warning-level collector to a named logger.

    The application's logging setup runs with ``propagate=False`` on every
    named logger, so pytest's ``caplog`` root handler never sees these records.
    A handler attached directly to the emitting logger is the project's
    established capture pattern (see ``tests/test_starter.py``).
    """
    logger = logging.getLogger(logger_name)
    records: list[logging.LogRecord] = []

    class _Collector(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    collector = _Collector(level=logging.WARNING)
    collector._additional = (logger, logger.level, logger.disabled)  # type: ignore[attr-defined]
    logger.addHandler(collector)
    logger.setLevel(logging.WARNING)
    logger.disabled = False
    return records


def _release_logs(logger_name: str, records: list[logging.LogRecord]) -> None:
    """Detach the collector attached by :func:`_capture_logs`."""
    logger = logging.getLogger(logger_name)
    for handler in list(logger.handlers):
        if (
            isinstance(handler, logging.Handler)
            and getattr(handler, "_additional", None) is not None
        ):
            original_level = handler._additional[1]  # type: ignore[attr-defined]
            was_disabled = handler._additional[2]  # type: ignore[attr-defined]
            logger.removeHandler(handler)
            logger.setLevel(original_level)
            logger.disabled = was_disabled
            break


async def _run_processing(
    *,
    csv_path: str,
    task_id: str,
    dashboard_id: Any,
    settings: dict[str, Any],
    db_session: Any,
) -> None:
    """Run the real worker against a processing-configurable settings payload.

    Uses the top-level producer shape ``processing_config_dict`` that
    ``DataService._execute_upload`` builds, so the worker reads ``settings`` the
    same way production does.
    """
    from mkobi.workers.data_worker import process_csv_background

    await process_csv_background(
        file_path_str=csv_path,
        task_id=task_id,
        dashboard_id_str=str(dashboard_id),
        processing_config_dict={"settings": settings, **settings},
        mode="overwrite",
        db_session=db_session,
    )


# ==================== T8: seeder compatibility ====================


class TestSeederSettingsCompatibility:
    """T8: the seeder's stored settings still validate against the model."""

    def test_t8_seeder_settings_validate(self) -> None:
        """T8: the Demo package processing projection validates strictly.

        The managed Demo provisioner writes the package's projected processing
        settings through package apply; the strict boundary must accept them.
        """
        from mkobi.dashboard_packages.registry import load_dashboard_package
        from mkobi.services.dashboard_package_service import _processing_projection

        projection = _processing_projection(load_dashboard_package("demo"))
        model = ProcessingSettingsModel.model_validate(projection)
        assert model.separator == ","
        assert model.renames["Date"] == "date"
