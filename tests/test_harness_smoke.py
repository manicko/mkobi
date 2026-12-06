"""Infrastructure smoke for the documented covered entry point.

This module is an infrastructure check, not a product test: it asserts nothing
about production behaviour. It proves only that the documented covered mode,
the full suite via the ``test-all`` Makefile target with ``--cov=src/mkobi``,
can set up the test database, reach the migrated schema and run one query while
pytest still terminates with an ordinary summary.

The single test depends on the shared, session-scoped ``setup_test_database``
fixture (through ``async_test_engine``), so a broken harness fails here by name
instead of inside an unrelated product test.

It imports neither ``mkobi.main`` nor the file-processing path, so it stays
runnable wherever the suite runs. It adds no PostgreSQL version lane and no
image or driver pin; those belong to plan 10.
"""

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine

from mkobi.db.models.user import User


async def test_documented_covered_entry_point_runs_one_query(
    setup_test_database: str,
    async_test_engine: AsyncEngine,
) -> None:
    """Select a constant and read one migrated table through the engine.

    The constant proves the driver and dialect round trip work; the ``users``
    read proves the migrated schema is present. Row content is deliberately
    irrelevant, so an empty table is a pass.
    """
    async with async_test_engine.connect() as connection:
        constant = (await connection.execute(text("SELECT 1"))).scalar_one()
        user_emails = (
            (await connection.execute(select(User.email).limit(1)))
            .scalars()
            .all()
        )

    assert constant == 1
    assert len(user_emails) <= 1
