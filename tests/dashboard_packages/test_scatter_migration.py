"""Rehearse the additive enum revision against an isolated existing baseline."""

import asyncio
from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from mkobi.config import get_config
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.graphs import Graph
from mkobi.db.starter import DatabaseStarter, DatabaseStarterConfig
from mkobi.models.enums import EnvironmentEnum, GraphType


async def test_existing_baseline_upgrade_retains_rows_and_allows_later_scatter():
    config = get_config()
    name = "bidb_test_b02" + uuid4().hex[:12]
    url = make_url(config.DATABASE_URL).set(database=name).render_as_string(hide_password=False)
    admin_url = make_url(config.test_admin_database_url).set(database=name).render_as_string(hide_password=False)
    starter = DatabaseStarter(DatabaseStarterConfig(
        env=EnvironmentEnum.TEST, main_database_url=config.DATABASE_URL,
        test_database_url=url, test_admin_database_url=admin_url, recreate_test_db=True))

    async def migrate_baseline(db_url):
        migration = Config("alembic.ini")
        migration.set_main_option("sqlalchemy.url", db_url)
        await asyncio.to_thread(command.upgrade, migration, "000000000000")

    starter._apply_migrations = migrate_baseline
    engine = create_async_engine(url)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    dashboard_id, graph_id = uuid4(), uuid4()
    try:
        await starter.recreate_test_database()
        async with maker() as db:
            db.add(Dashboard(id=dashboard_id, name="Baseline dashboard", config={"graph_types": ["bar"]}))
            await db.flush()
            db.add(Graph(id=graph_id, dashboard_id=dashboard_id, name="Existing bar", type=GraphType.BAR, dimensions=[], metrics=[], config={}))
            await db.commit()
        migration = Config("alembic.ini")
        migration.set_main_option("sqlalchemy.url", url)
        await asyncio.to_thread(command.upgrade, migration, "head")
        async with maker() as db:
            existing = await db.get(Graph, graph_id)
            assert existing.name == "Existing bar" and existing.type == GraphType.BAR
            db.add(Graph(dashboard_id=dashboard_id, name="New scatter", type=GraphType.SCATTER, dimensions=[], metrics=[], config={}))
            await db.commit()
        async with maker() as db:
            assert set(await db.scalars(select(Graph.type))) == {GraphType.BAR, GraphType.SCATTER}
    finally:
        await engine.dispose()
        await starter.drop_test_database()
