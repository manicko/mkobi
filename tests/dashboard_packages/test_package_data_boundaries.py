"""Compatibility, canonical option addresses and legacy ingestion fences."""

from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import polars as pl
import pytest
from sqlalchemy import select

from mkobi.api.deps import get_db_dependency, get_filter_values_service, require_dashboard_read_access
from mkobi.api.routes.filter_values import router as options_router
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.graphs import Graph
from mkobi.db.models.processing_logs import ProcessingLog
from mkobi.db.repositories.dashboard_filter_values_repo import DashboardFilterValuesRepository
from mkobi.models.enums import ErrorCode, ProcessingStatus
from mkobi.models.filters import FilterRead
from mkobi.models.graph import GraphRead
from mkobi.services.aggregation_service import AggregationService
from mkobi.services.data_service import DataService
from mkobi.services.filter_values_service import FilterValuesService
from mkobi.services.managed_dashboard_guard import canonical_filter_fields
from mkobi.utils.exceptions import AppException, add_exception_handlers
from mkobi.workers.data_worker import _process_csv_file_async, _store_aggregates
from tests.dashboard_packages import test_package_lifecycle as lifecycle

activate = lifecycle.activate
package_env = lifecycle.package_env


async def test_namespaced_grouping_and_option_extraction(package_env):
    maker, _, service = package_env
    result = await activate(package_env)
    fields = canonical_filter_fields(result.binding, result.dashboard_id)
    name, column = next(iter(fields.items()))
    async with maker() as db:
        stored = await db.get(Filter, next(iter(result.binding.runtime_ids.filters.values())))
        filter_model = FilterRead.model_validate(stored)
        graph = await db.get(Graph, next(iter(result.binding.runtime_ids.graphs.values())))
        graph_model = GraphRead.model_validate(graph).model_copy(update={"dimensions": ["other"], "metrics": ["value"]})
        records = await AggregationService().aggregate_for_dashboard(
            pl.DataFrame({"other": ["x", "x"], column: ["a", "b"], "value": [1, 2]}),
            [graph_model], [filter_model], canonical_fields=fields)
        assert len(records) == 2
        values = await AggregationService().extract_filter_values(records, [name], canonical_fields=fields)
        assert values == {name: ["a", "b"]}
        assert name not in records[0]["dims"]
        legacy = filter_model.model_copy(update={"name": column})
        legacy_records = await AggregationService().aggregate_for_dashboard(
            pl.DataFrame({"other": ["x", "x"], column: ["a", "b"], "value": [1, 2]}), [graph_model], [legacy])
        assert sorted(legacy_records, key=lambda row: row["dims"][column]) == sorted(records, key=lambda row: row["dims"][column])


@pytest.mark.parametrize("read", ["aggregates", "bounded", "page", "count", "metrics", "dimensions", "validate", "options"])
async def test_incompatible_data_is_refused_before_repository_reads(package_env, read):
    maker, _, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        dashboard = await db.get(Dashboard, result.dashboard_id)
        dashboard.config = {**dashboard.config, "package_data_state": {"status": "reupload_required", "reset_epoch": 1}}
        await db.commit()
        repo = AsyncMock()
        data = DataService(repo, AsyncMock(), AsyncMock(), guard=service.guard)
        graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
        with pytest.raises(AppException) as error:
            if read == "aggregates":
                await data.get_aggregated_data(dashboard.id, graph_id, db)
            elif read == "bounded":
                await data.get_bounded_aggregated_data(dashboard.id, graph_id, db, 10)
            elif read == "page":
                await data.get_dashboard_aggregated_page(
                    dashboard.id, db, per_graph_rows=10, max_rows_total=10
                )
            elif read == "count":
                await data.count_dashboard_aggregated_data(dashboard.id, db)
            elif read == "metrics":
                await data.get_available_metrics(dashboard.id, db)
            elif read == "dimensions":
                await data.get_available_dimensions(dashboard.id, db)
            elif read == "validate":
                await data.validate_filter_values(dashboard.id, {}, db)
            else:
                await FilterValuesService(repo, service.guard).get_filter_values(dashboard.id, "stored", db)
        assert error.value.code == ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE
        assert not repo.mock_calls


async def test_http_options_preserves_rfc_problem_409(package_env):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        dashboard = await db.get(Dashboard, result.dashboard_id)
        dashboard.config = {**dashboard.config, "package_data_state": {"status": "reupload_required"}}
        await db.commit()
    app = FastAPI()
    add_exception_handlers(app)
    app.include_router(options_router, prefix="/dashboards")

    async def session():
        async with maker() as db:
            yield db

    app.dependency_overrides[get_db_dependency] = session
    app.dependency_overrides[require_dashboard_read_access] = lambda: actor
    app.dependency_overrides[get_filter_values_service] = lambda: FilterValuesService(DashboardFilterValuesRepository(), service.guard)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get(f"/dashboards/{result.dashboard_id}/filter-values", params={"filter_name": "stored"})
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == ErrorCode.DASHBOARD_PACKAGE_DATA_INCOMPATIBLE


async def test_managed_upload_admission_creates_no_job(package_env, tmp_path):
    maker, actor, service = package_env
    result = await activate(package_env)
    async with maker() as db:
        logs = AsyncMock()
        data = DataService(AsyncMock(), logs, AsyncMock(), dashboard_repo=service.dashboard_repo, guard=service.guard)
        with pytest.raises(AppException):
            await data.process_upload(tmp_path / "input.csv", result.dashboard_id, db, user_id=actor)
        assert not logs.mock_calls
        assert not list(await db.scalars(select(ProcessingLog).where(ProcessingLog.dashboard_id == result.dashboard_id)))


async def test_queued_legacy_worker_preserves_data_options_and_cleans_file(package_env, tmp_path):
    maker, _, service = package_env
    result = await activate(package_env)
    graph_id = next(iter(result.binding.runtime_ids.graphs.values()))
    task_id = uuid4()
    path = tmp_path / "queued.csv"
    path.write_text("category,value\na,1\n", encoding="utf-8")
    repo = DashboardFilterValuesRepository()
    async with maker() as db:
        db.add(AggregatedData(dashboard_id=result.dashboard_id, graph_id=graph_id, dims={"old": "preserved"}, metrics={"value": 7}))
        db.add(ProcessingLog(id=task_id, dashboard_id=result.dashboard_id, status=ProcessingStatus.QUEUED))
        await repo.save_filter_values(result.dashboard_id, "old", ["preserved"], db)
        await db.commit()
        await service.guard.lock_dashboard(result.dashboard_id, db)
        with pytest.raises(AppException):
            await _store_aggregates(pl.DataFrame({"category": ["a"], "value": [1]}), result.dashboard_id, str(task_id), db, mode="overwrite")
        await db.rollback()
        with pytest.raises(AppException):
            await _process_csv_file_async(str(path), str(task_id), str(result.dashboard_id), db_session=db)
        await db.rollback()
    async with maker() as observer:
        stored = list(await observer.scalars(select(AggregatedData).where(AggregatedData.dashboard_id == result.dashboard_id)))
        assert len(stored) == 1 and stored[0].metrics == {"value": 7}
        assert await repo.get_filter_values(result.dashboard_id, "old", observer) == ["preserved"]
    assert not path.exists()
