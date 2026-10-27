"""Rehearse managed-ingestion schema migration without touching development data."""

import asyncio
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from mkobi.config import get_config
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.models.user import User
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import DashboardPermission, EnvironmentEnum, GraphType, UserRole


async def test_upgrade_and_downgrade_preserve_existing_dashboard_graph_and_access():
    config = get_config()
    name = "bidb_test_b03" + uuid4().hex[:12]
    url = (
        make_url(config.DATABASE_URL)
        .set(database=name)
        .render_as_string(hide_password=False)
    )
    admin_url = (
        make_url(config.test_admin_database_url)
        .set(database=name)
        .render_as_string(hide_password=False)
    )
    starter = DatabaseStarter(
        DatabaseStarterConfig(
            env=EnvironmentEnum.TEST,
            main_database_url=config.DATABASE_URL,
            test_database_url=url,
            test_admin_database_url=admin_url,
            recreate_test_db=True,
        )
    )

    async def migrate_previous(db_url):
        migration = Config("alembic.ini")
        migration.set_main_option("sqlalchemy.url", db_url)
        await asyncio.to_thread(command.upgrade, migration, "000000000001")

    starter._apply_migrations = migrate_previous
    engine = create_async_engine(url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    actor, dashboard_id, graph_id = uuid4(), uuid4(), uuid4()
    migration = Config("alembic.ini")
    migration.set_main_option("sqlalchemy.url", url)
    try:
        await starter.recreate_test_database()
        async with maker() as db:
            db.add(
                User(
                    id=actor,
                    email=f"{actor}@migration.example",
                    password_hash="unused",
                    role=UserRole.ADMIN,
                )
            )
            await db.flush()
            db.add(
                Dashboard(
                    id=dashboard_id,
                    name="Existing managed migration",
                    created_by=actor,
                    config={"graph_types": ["bar"]},
                )
            )
            await db.flush()
            db.add(
                Graph(
                    id=graph_id,
                    dashboard_id=dashboard_id,
                    name="Existing graph",
                    type=GraphType.BAR,
                    dimensions=[],
                    metrics=[],
                    config={},
                )
            )
            db.add(
                DashboardAccess(
                    user_id=actor,
                    dashboard_id=dashboard_id,
                    permission=DashboardPermission.ADMIN,
                )
            )
            await db.commit()
        await asyncio.to_thread(command.upgrade, migration, "head")
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda c: inspect(c).get_table_names())
            assert {"ingestion_batches", "ingestion_batch_members"} <= set(tables)
            enums = await connection.run_sync(lambda c: inspect(c).get_enums())
            assert next(
                e["labels"] for e in enums if e["name"] == "ingestion_member_status"
            ) == [
                "declared",
                "uploaded",
                "preparing",
                "prepared",
                "completed",
                "failed",
            ]
        async with maker() as db:
            assert (await db.get(Graph, graph_id)).name == "Existing graph"
            assert (await db.get(Dashboard, dashboard_id)).created_by == actor
            assert (
                await db.scalar(
                    select(DashboardAccess.permission).where(
                        DashboardAccess.dashboard_id == dashboard_id
                    )
                )
                == DashboardPermission.ADMIN
            )
        await asyncio.to_thread(command.downgrade, migration, "000000000001")
        async with engine.connect() as connection:
            tables = await connection.run_sync(lambda c: inspect(c).get_table_names())
            assert (
                "ingestion_batches" not in tables
                and "ingestion_batch_members" not in tables
            )
            enums = await connection.run_sync(lambda c: inspect(c).get_enums())
            assert not any(e["name"].startswith("ingestion_") for e in enums)
        async with maker() as db:
            assert await db.get(Graph, graph_id) is not None
        await asyncio.to_thread(command.upgrade, migration, "head")
    finally:
        await engine.dispose()
        await starter.drop_test_database()
