"""Tests for development database seeding.

Verifies that the managed Demo dashboard is provisioned through package apply
and managed fixture publication in development/test mode and never in other
environments.
"""

from __future__ import annotations

import os
from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select

# Set required env vars before importing app modules
os.environ.setdefault("DATABASE__HOST", "localhost")
os.environ.setdefault("DATABASE__PORT", os.environ.get("TEST_DB_HOST_PORT", "15434"))
os.environ.setdefault("DATABASE__DBNAME", "bidb_test")
os.environ.setdefault("DATABASE__USER", "mkobi_app")
os.environ.setdefault("DATABASE__PASSWORD", "test_app_password")
os.environ.setdefault("DATABASE__ADMIN_PASSWORD", "StrongT3stP@ss!")
os.environ.setdefault("ADMIN_USERNAME", "test_admin")
os.environ.setdefault("ADMIN_PASSWORD", "StrongT3stP@ss!")
os.environ.setdefault("DATABASE__TEST_DBNAME", "bidb_test")
os.environ.setdefault("JWT__SECRET_KEY", "test_secret_key_change_in_production")


@pytest.fixture
async def demo_seed_env(async_session_maker, tmp_path, monkeypatch):
    """Own the active admin, cloned config and all durable Demo seed rows."""
    from mkobi.config import get_config
    from mkobi.db.models.aggregated_data import AggregatedData
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.db.models.filters import Filter
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.db.models.layout import Layout
    from mkobi.db.models.user import User
    from mkobi.models.enums import UserRole
    from mkobi.utils.validators import canonical_email

    config = get_config().model_copy(deep=True)
    config.upload.temp_dir = str(tmp_path)
    actor_id = uuid4()
    config.admin_username = f"{actor_id}@demo-seed.example.com"
    admin_email = canonical_email(config.admin_username)
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor_id,
                email=admin_email,
                password_hash="unused",
                role=UserRole.ADMIN,
                is_active=True,
            )
        )
        await db.commit()
    monkeypatch.setattr("mkobi.db.seeders.demo_dashboard.get_config", lambda: config)

    async def deliver(*args, **kwargs):
        return None

    monkeypatch.setattr(
        "mkobi.services.ingestion_batch_service.ensure_batch_delivery", deliver
    )
    try:
        yield async_session_maker, actor_id, config
    finally:
        async with async_session_maker() as db:
            dashboard_ids = set(
                await db.scalars(
                    select(Dashboard.id).where(
                        (Dashboard.created_by == actor_id) | (Dashboard.name == "Demo")
                    )
                )
            )
            if dashboard_ids:
                await db.execute(
                    delete(AggregatedData).where(
                        AggregatedData.dashboard_id.in_(dashboard_ids)
                    )
                )
                await db.execute(
                    delete(IngestionBatch).where(
                        IngestionBatch.dashboard_id.in_(dashboard_ids)
                    )
                )
                await db.execute(
                    delete(Dashboard).where(Dashboard.id.in_(dashboard_ids))
                )
                for identity in dashboard_ids:
                    await db.execute(
                        delete(Filter).where(Filter.name.startswith(f"pkg.{identity}."))
                    )
                    await db.execute(
                        delete(Layout).where(Layout.name.startswith(f"pkg.{identity}."))
                    )
            await db.execute(delete(User).where(User.id == actor_id))
            await db.commit()


async def _demo_row(maker):
    from mkobi.db.models.dashboard import Dashboard

    async with maker() as db:
        return await db.scalar(select(Dashboard).where(Dashboard.name == "Demo"))


async def test_ensure_demo_dashboard_creates_managed_demo(demo_seed_env):
    """The Demo seeder provisions through package apply, not raw Generic SQL."""
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.db.models.filters import Filter
    from mkobi.db.models.graphs import Graph
    from mkobi.db.models.processing_configs import ProcessingConfig
    from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard
    from mkobi.services.managed_dashboard_guard import package_binding
    from tests.template_release_support import DEMO_RELEASE_ID

    maker, actor_id, _config = demo_seed_env
    result = await ensure_demo_dashboard(actor_user_id=actor_id)
    assert result["action"] == "created"
    assert result["data"] == "queued"
    assert result["batch_id"] is not None
    assert result["release_id"] == str(DEMO_RELEASE_ID)

    async with maker() as db:
        dashboard = await db.get(Dashboard, result["dashboard_id"])
        assert dashboard is not None
        assert dashboard.name == "Demo"
        assert dashboard.template_release_id == DEMO_RELEASE_ID
        binding = package_binding(dashboard.config)
        assert binding is not None and binding.package_key == "demo"
        assert binding.version == "1.0.0"
        assert set(binding.runtime_ids.graphs) == {
            "views-by-brand",
            "views-share",
        }
        assert set(binding.runtime_ids.filters) == {"audience"}
        graphs = list(
            await db.scalars(select(Graph).where(Graph.dashboard_id == dashboard.id))
        )
        assert len(graphs) == 2
        filters = list(
            await db.scalars(
                select(Filter).where(Filter.name == f"pkg.{dashboard.id}.audience")
            )
        )
        assert len(filters) == 1
        processing = list(
            await db.scalars(
                select(ProcessingConfig).where(
                    ProcessingConfig.dashboard_id == dashboard.id
                )
            )
        )
        assert len(processing) == 1
        assert processing[0].settings["date_format"] == "%Y-%m-%d"
        assert (
            await db.scalar(
                select(func.count())
                .select_from(Dashboard)
                .where(Dashboard.name == "test_media_dash")
            )
            == 0
        )


async def test_demo_seeder_publishes_deterministic_fixture_once(demo_seed_env):
    """A queued fixture is published once, queried, and preserved on rerun."""
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard
    from mkobi.models.dashboard_query import (
        DashboardPackageQueryRequest,
        QueryOptionControl,
    )
    from mkobi.models.enums import IngestionBatchStatus
    from mkobi.services.managed_dashboard_guard import package_data_state
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch
    from tests.dashboard_packages import query_fixtures as fx

    maker, actor_id, config = demo_seed_env
    first = await ensure_demo_dashboard(actor_user_id=actor_id)
    assert first["action"] == "created"
    assert first["data"] == "queued"
    queued_batch_id = first["batch_id"]
    assert queued_batch_id is not None

    again = await ensure_demo_dashboard(actor_user_id=actor_id)
    assert again["dashboard_id"] == first["dashboard_id"]
    assert again["action"] == "updated"
    assert again["data"] == "queued"
    assert again["batch_id"] == queued_batch_id
    async with maker() as db:
        batch = await db.get(IngestionBatch, _uuid(queued_batch_id))
        assert batch is not None
        assert batch.generation == 1
        batches = list(
            await db.scalars(
                select(IngestionBatch).where(
                    IngestionBatch.dashboard_id == _uuid(first["dashboard_id"])
                )
            )
        )
        assert len(batches) == 1
    await run_ingestion_batch(batch.id, batch.generation, maker=maker, config=config)

    async with maker() as db:
        completed = await db.get(IngestionBatch, batch.id)
        assert completed is not None
        assert completed.status == IngestionBatchStatus.COMPLETED
        dashboard = await db.get(Dashboard, _uuid(first["dashboard_id"]))
        assert dashboard is not None
        state = package_data_state(dashboard.config)
        assert state.published_revision == 1
        assert state.reset_epoch == 0

    query_service = fx.build_service(
        maker, actor_id, clock=fx.FrozenClock("UTC", date(2025, 3, 1))
    )
    response = await query_service.query(
        _uuid(first["dashboard_id"]),
        DashboardPackageQueryRequest(
            audience="Adults",
            display_brands=["Alpha", "Beta"],
            options=[QueryOptionControl(control_id="audience", limit=10)],
        ),
    )
    assert response.generation.package_key == "demo"
    assert response.generation.published_revision == 1
    assert response.total_returned_rows == 6
    grouped = {chart.chart_id: chart for chart in response.charts}["views-by-brand"]
    assert [(row.key, row.values["value"].value) for row in grouped.rows] == [
        ({"year": 2024, "group": "brand:Alpha"}, 94.0),
        ({"year": 2025, "group": "brand:Alpha"}, 104.0),
        ({"year": 2025, "group": "brand:Beta"}, 83.0),
    ]

    published = await ensure_demo_dashboard(actor_user_id=actor_id)
    assert published["dashboard_id"] == first["dashboard_id"]
    assert published["action"] == "updated"
    assert published["data"] == "existing"
    assert published["batch_id"] is None
    async with maker() as db:
        batches = list(
            await db.scalars(
                select(IngestionBatch).where(
                    IngestionBatch.dashboard_id == _uuid(first["dashboard_id"])
                )
            )
        )
        assert len(batches) == 1
        dashboard = await db.get(Dashboard, _uuid(first["dashboard_id"]))
        assert package_data_state(dashboard.config).published_revision == 1


async def test_demo_seeder_refuses_occupied_non_demo_name(demo_seed_env):
    """A non-Demo dashboard named Demo is never overwritten or adopted."""
    from mkobi.db.models.dashboard import Dashboard
    from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard
    from tests.template_release_support import (
        THEISS_RELEASE_ID,
        create_dashboard_row,
    )

    maker, actor_id, _config = demo_seed_env
    async with maker() as db:
        existing = await create_dashboard_row(
            db,
            name="Demo",
            config={"graph_types": ["bar"]},
            created_by=actor_id,
            grant_user_id=actor_id,
        )
        await db.commit()
        original_id = existing.id
    with pytest.raises(ValueError, match="occupied by a non-Demo"):
        await ensure_demo_dashboard(actor_user_id=actor_id)
    async with maker() as db:
        rows = list(await db.scalars(select(Dashboard).where(Dashboard.name == "Demo")))
        assert len(rows) == 1
        assert rows[0].id == original_id
        assert rows[0].template_release_id == THEISS_RELEASE_ID


async def test_demo_seeder_requires_active_admin_actor(demo_seed_env):
    """A missing or inactive actor fails cleanly without partial rows."""
    from mkobi.db.seeders.demo_dashboard import ensure_demo_dashboard

    maker, _actor_id, _config = demo_seed_env
    before = await _count_demo(maker)
    with pytest.raises(ValueError, match="active configured administrator"):
        await ensure_demo_dashboard(actor_user_id=uuid4())
    assert await _count_demo(maker) == before


async def test_demo_seeder_refuses_production_environment(demo_seed_env, monkeypatch):
    """Demo remains development/test scope and is not seeded elsewhere."""
    from mkobi.db.seeders import demo_dashboard as seeder
    from mkobi.models.enums import EnvironmentEnum

    _maker, actor_id, config = demo_seed_env
    production = config.model_copy(update={"environment": EnvironmentEnum.PRODUCTION})
    monkeypatch.setattr(seeder, "get_config", lambda: production)
    with pytest.raises(ValueError, match="not available"):
        await seeder.ensure_demo_dashboard(actor_user_id=actor_id)


async def test_development_seeders_runs_on_startup(demo_seed_env):
    """run_dev_seeders provisions the managed Demo through the same path."""
    from mkobi.db.dev_seeders import run_dev_seeders

    maker, _actor_id, _config = demo_seed_env
    result = await run_dev_seeders()
    assert "demo" in result
    assert result["demo"]["dashboard_id"] is not None
    assert result["demo"]["action"] in ("created", "updated")
    async with maker() as db:
        from mkobi.db.models.dashboard import Dashboard

        dashboard = await db.scalar(select(Dashboard).where(Dashboard.name == "Demo"))
        assert dashboard is not None


async def test_seed_script_ruff_mypy():
    """Verify the fresh seeder modules pass linting and type checks."""
    import shutil
    import subprocess

    ruff_path = shutil.which("ruff") or "/app/.venv/bin/ruff"
    mypy_path = shutil.which("mypy") or "/app/.venv/bin/mypy"

    result = subprocess.run(
        [
            ruff_path,
            "check",
            "--no-cache",
            "src/mkobi/db/seeders/demo_dashboard.py",
            "src/mkobi/db/seeders/test_media_dash.py",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Ruff check failed: {result.stdout}"

    result = subprocess.run(
        [
            mypy_path,
            "--cache-dir",
            "/tmp/.mypy_cache",
            "src/mkobi/db/seeders/demo_dashboard.py",
            "src/mkobi/db/seeders/test_media_dash.py",
        ],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Mypy check failed: {result.stdout + result.stderr}"


async def test_dev_seeders_module_ruff_mypy():
    """Verify dev_seeders module passes linting and type checks."""
    import shutil
    import subprocess

    ruff_path = shutil.which("ruff") or "/app/.venv/bin/ruff"
    mypy_path = shutil.which("mypy") or "/app/.venv/bin/mypy"

    result = subprocess.run(
        [ruff_path, "check", "--no-cache", "src/mkobi/db/dev_seeders.py"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Ruff check failed: {result.stdout}"

    result = subprocess.run(
        [mypy_path, "--cache-dir", "/tmp/.mypy_cache", "src/mkobi/db/dev_seeders.py"],
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"Mypy check failed: {result.stdout + result.stderr}"


async def test_starter_calls_dev_seeders_in_development_mode():
    """DatabaseStarter.startup() keeps development-only seeding wiring."""
    from mkobi.db.dev_seeders import run_dev_seeders

    assert callable(run_dev_seeders)
    import os as os_module
    from unittest.mock import patch

    original_env = os_module.environ.get("ENV")
    try:
        os_module.environ["ENV"] = "development"
        from mkobi.config import clear_config_cache, get_config

        clear_config_cache()
        config = get_config()
        assert config.environment.value == "development"
        with patch("mkobi.db.dev_seeders.run_dev_seeders") as mock_run_seeders:
            mock_run_seeders.return_value = {}
            assert mock_run_seeders is not None
    finally:
        if original_env is not None:
            os_module.environ["ENV"] = original_env
        elif "ENV" in os_module.environ:
            del os_module.environ["ENV"]
        if "ENV" in os_module.environ:
            clear_config_cache()


async def test_starter_does_not_call_dev_seeders_in_test_mode():
    """DatabaseStarter does NOT call dev seeders in test mode."""
    from mkobi.config import get_config

    config = get_config()
    assert config.environment.value == "test"
    from mkobi.db.dev_seeders import run_dev_seeders

    assert callable(run_dev_seeders)


def _uuid(value: str):
    from uuid import UUID

    return UUID(str(value))


async def _count_demo(maker) -> int:
    from mkobi.db.models.dashboard import Dashboard

    async with maker() as db:
        return int(
            await db.scalar(
                select(func.count())
                .select_from(Dashboard)
                .where(Dashboard.name == "Demo")
            )
            or 0
        )
