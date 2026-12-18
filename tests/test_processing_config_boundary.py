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

from mkobi.models.enums import DashboardPermission, ProcessingStatus, UserRole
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


# ==================== T3 / T6 / T7: settings boundary ====================


@pytest.mark.asyncio
class TestSettingsBoundaryAPI:
    """DP-014 (ii): the request boundary forbids unknown settings keys."""

    async def test_t3_unknown_settings_key_is_422_validation_error(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """T3: an unknown settings key returns 422 with ``code=VALIDATION_ERROR``.

        A single status assertion, plus a guard that the rejection is not the
        misleading route-level "Settings cannot be empty" 422: an all-unknown
        body already 422s today with that detail, so a test that only checked
        the status would pass against the unfixed code for the wrong reason.
        """
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        response = await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            json={"settings": {"loader": "L", "bogus_key": 1}},
        )
        assert response.status_code == 422
        body = response.json()
        assert body["code"] == ErrorCode.VALIDATION_ERROR.value
        assert "Settings cannot be empty" not in response.text

    async def test_t6_full_settings_round_trip(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """T6: a PUT of all nineteen keys stores every key and GET returns them.

        Fails against the unfixed code on the five keys the TypedDict dropped:
        they never reach storage.
        """
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        put = await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            json={"settings": FULL_SETTINGS},
        )
        assert put.status_code == 200

        got = await authenticated_client.get(f"/processing-configs/{dashboard.id}")
        assert got.status_code == 200
        stored_settings = got.json()["settings"]
        # Every key survives; nested shapes may gain model defaults, so compare
        # the declared key set plus the scalar/simple values.
        assert set(stored_settings) >= set(FULL_SETTINGS)
        for key in (
            "separator",
            "encoding",
            "required_columns",
            "decimal_separator",
            "date_format",
            "renames",
            "groupby",
            "sort_by",
            "descending",
            "limit",
            "column_types",
            "metrics",
        ):
            assert stored_settings.get(key) == FULL_SETTINGS[key], (
                f"settings key {key!r} not stored"
            )

        # metric_agg still merges into / extracts from settings.
        assert got.json()["metric_agg"] == "mean"
        assert stored_settings["metric_agg"] == "mean"

    @pytest.mark.parametrize("key", NEWLY_DECLARED_KEYS)
    async def test_t7_newly_declared_keys_are_accepted(
        self,
        key: str,
        authenticated_client: AsyncClient,
        async_db_session,
        test_user: dict,
    ) -> None:
        """T7: the five newly-declared keys are accepted, not 422.

        Green-on-arrival guard, not proof of the fix: the boundary must not
        reject keys the worker reads, and the stored payload must keep them.
        """
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        response = await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            json={"settings": {key: FULL_SETTINGS[key]}},
        )
        assert response.status_code == 200
        assert response.json()["settings"][key] == FULL_SETTINGS[key]


# ==================== T4: OpenAPI tripwire ====================


class TestSettingsOpenAPISchema:
    """DP-014 (ii): the boundary type is visible in the OpenAPI document."""

    def test_t4_put_request_body_forbids_unknown_settings_keys(self) -> None:
        """T4: the PUT request body's settings object has ``additionalProperties: false``.

        Written from scratch -- ``tests/test_openapi.py`` had no ``app.openapi()``
        call. Only satisfiable once ``settings`` is a ``BaseModel``: a
        ``TypedDict`` emits no ``additionalProperties: false``. The property set
        must equal the nineteen declared keys.
        """
        from mkobi.main import app

        schema = app.openapi()
        put_path = next(
            path
            for path in schema["paths"]
            if path.endswith("/processing-configs/{dashboard_id}")
        )
        put = schema["paths"][put_path]["put"]
        request_schema = put["requestBody"]["content"]["application/json"]["schema"]
        resolved = _resolve_ref(schema, request_schema)
        settings_schema = _resolve_ref(schema, resolved["properties"]["settings"])

        assert settings_schema.get("additionalProperties") is False
        assert set(settings_schema["properties"]) == DECLARED_SETTINGS_KEYS


def _resolve_ref(schema: dict[str, Any], node: dict[str, Any]) -> dict[str, Any]:
    """Resolve a ``$ref`` node, unwrapping an ``anyOf`` null-union.

    FastAPI emits an optional field as ``{"anyOf": [{"$ref": ...}, {"type":
    "null"}]}``, so the object schema is the non-null branch.
    """
    if "anyOf" in node:
        for branch in node["anyOf"]:
            if branch.get("type") != "null":
                return _resolve_ref(schema, branch)
    if "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        return schema["components"]["schemas"][name]
    return node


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


# ==================== TEST-101: access-control refusal + matrix ====================


async def _make_user_without_grant(client: AsyncClient, db, *, role: UserRole) -> Any:
    """Create a non-admin user, mint a token and point ``client`` at it.

    The default ``authenticated_client`` fixture is an **admin**, which passes
    every dashboard access check through the admin bypass in
    ``check_dashboard_access``. To exercise the refusing side of the moved
    ``Depends`` gate, the request must come from a non-admin with no grant on
    the target dashboard. Returns the created user (its ``id`` is usable as the
    dashboard ``owner_id``); the dashboard is intentionally NOT granted to it.
    """
    from uuid import uuid4

    from mkobi.core.security import create_access_token
    from mkobi.db.repositories.user_repo import UserRepository

    user = await UserRepository().create(
        db=db,
        email=f"no-grant-{uuid4().hex[:8]}@example.com",
        password_hash="hash",
        role=role,
    )
    await db.flush()
    token = create_access_token({"user_id": str(user.id), "email": user.email})
    client.headers["Authorization"] = f"Bearer {token}"
    return user


@pytest.mark.asyncio
class TestProcessingConfigAccessControlRefusal:
    """TEST-101: the moved access checks refuse a user with no grant (403).

    Before this block the three handlers checked access with an inline
    ``check_dashboard_access(...)`` and had no refusal test. The checks now live
    on ``Depends(require_dashboard_read_access / require_dashboard_write_access)``
    and these tests drive the refusing side.
    """

    async def test_get_processing_config_without_grant_is_403(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """GET with a non-admin, no-grant user is a 403 ``PERMISSION_DENIED``."""
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.VIEWER
        )
        # A dashboard the user has no grant on. Access is refused before the
        # service is reached, so the dashboard need not exist.
        response = await async_client.get(f"/processing-configs/{uuid4()}")
        assert response.status_code == 403
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_put_processing_config_without_grant_is_403(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """PUT with a non-admin, no-grant user is a 403 ``PERMISSION_DENIED``."""
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.EDITOR
        )
        # An editor with no grant on this dashboard is still refused: the gate
        # is dashboard-scoped, not role-scoped.
        response = await async_client.put(
            f"/processing-configs/{uuid4()}",
            json={"settings": {"loader": "L"}},
        )
        assert response.status_code == 403
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_delete_processing_config_without_grant_is_403(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """DELETE with a non-admin, no-grant user is a 403 ``PERMISSION_DENIED``."""
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.EDITOR
        )
        response = await async_client.delete(f"/processing-configs/{uuid4()}")
        assert response.status_code == 403
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value


@pytest.mark.asyncio
class TestProcessingConfigAuthorizationValidationMatrix:
    """PRODUCT OWNER Q1: the full auth/validation matrix, measured not assumed.

    The access check moved from the handler body onto ``Depends``. FastAPI
    resolves dependencies and parses the body in a fixed order, so the *ordering*
    of a refusal can change when a request is invalid in more than one way. Two
    distinct measured orderings apply:

    * a **well-formed** body with an undeclared key + no grant -> ``403`` (the
      access dependency resolves before model validation);
    * an **unparseable** (malformed JSON) body + no grant -> ``422`` (the request
      parser rejects the body before the dependency chain resolves).

    Both statuses were MEASURED against the moved implementation — see the inline
    ``MEASURED`` comments — not assumed to be ``403``.
    """

    async def test_matrix_valid_body_with_grant_is_200(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """(1) valid body + grant -> 200."""
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        response = await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            json={"settings": {"loader": "L"}},
        )
        assert response.status_code == 200

    async def test_matrix_valid_body_without_grant_is_403(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """(2) valid body + no grant -> 403 ``PERMISSION_DENIED``."""
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.EDITOR
        )
        response = await async_client.put(
            f"/processing-configs/{uuid4()}",
            json={"settings": {"loader": "L"}},
        )
        assert response.status_code == 403
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_matrix_invalid_body_without_grant(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """(3) invalid body (undeclared key) + no grant -> MEASURED status.

        MEASURED: the ``Depends`` access check runs as a request dependency,
        before the body is parsed against the model, so the no-grant refusal is
        produced first and this returns ``403`` (not the pre-move ``422``).
        Asserting the measured value, with a guard that it is the access refusal
        and not an unrelated error.
        """
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.EDITOR
        )
        response = await async_client.put(
            f"/processing-configs/{uuid4()}",
            json={"metric_agg": "sum", "bogus_key": 1},
        )
        assert response.status_code == 403
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value

    async def test_matrix_invalid_body_with_grant_is_422(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """(4) invalid body (undeclared key) + grant -> 422 ``VALIDATION_ERROR``."""
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        response = await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            json={"metric_agg": "sum", "bogus_key": 1},
        )
        assert response.status_code == 422
        assert response.json()["code"] == ErrorCode.VALIDATION_ERROR.value

    async def test_matrix_malformed_json_without_grant(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """(5) malformed JSON (unparseable body) + no grant -> MEASURED status.

        MEASURED: ``422`` — NOT the ``403`` a naive "Depends runs first" model
        predicts. A body that fails JSON decoding is rejected by the request
        parser (Starlette request handling) before the dependency chain is
        resolved, so the unparseable body wins over the missing grant. This is
        the exact ambiguity the Product Owner required be measured rather than
        assumed: it differs from case (3), where a *well-formed* body with an
        undeclared key (so parse succeeds) returns ``403`` because the access
        ``Depends`` resolves before the body is validated against the model.

        Asserting the measured status. There is no ``code`` assertion here: the
        RFC 7807 envelope for a parse failure is produced by the framework's
        own handler, not by the access dependency.
        """
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.EDITOR
        )
        response = await async_client.put(
            f"/processing-configs/{uuid4()}",
            content=b"{not json",
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422

    async def test_matrix_malformed_json_with_grant_is_422(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """(6) malformed JSON (unparseable body) + grant -> 422."""
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        response = await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            content=b"{not json",
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422

    async def test_matrix_get_valid_with_grant_is_200(
        self, authenticated_client: AsyncClient, async_db_session, test_user: dict
    ) -> None:
        """GET valid + grant -> 200 (view-level endpoint arm of the matrix)."""
        dashboard = await _make_dashboard_with_edit_access(
            authenticated_client, async_db_session, test_user
        )
        await authenticated_client.put(
            f"/processing-configs/{dashboard.id}",
            json={"settings": {"loader": "L"}},
        )
        response = await authenticated_client.get(f"/processing-configs/{dashboard.id}")
        assert response.status_code == 200

    async def test_matrix_get_valid_without_grant_is_403(
        self, async_client: AsyncClient, async_db_session
    ) -> None:
        """GET valid + no grant -> 403 ``PERMISSION_DENIED``."""
        from uuid import uuid4

        await _make_user_without_grant(
            async_client, async_db_session, role=UserRole.VIEWER
        )
        response = await async_client.get(f"/processing-configs/{uuid4()}")
        assert response.status_code == 403
        assert response.json()["code"] == ErrorCode.PERMISSION_DENIED.value
