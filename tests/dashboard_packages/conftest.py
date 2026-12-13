"""Shared pytest fixtures for the managed dashboard query test modules.

The managed query service owns a request-wide Repeatable Read snapshot through
an injectable session factory. This fixture activates the real Theiss package,
seeds the independent literal bases and exposes a service wired to the test
engine's snapshot factory, owning explicit cleanup of every durable row it
creates (a ``Session`` commit inside a test is not undone by the savepoint
fixture).
"""

from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import delete

from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.db.models.filters import Filter
from mkobi.db.models.layout import Layout
from mkobi.db.models.user import User
from mkobi.models.enums import UserRole
from tests.dashboard_packages import query_fixtures as fx

# The pairing-cache clear lives in ``tests/conftest.py`` as the autouse
# ``_clear_pairing_cache``. It was declared here and was absent from the closure
# of this directory's items in a mixed session (a second directory node for this
# path never received the registration); the root declaration is unconditional.


@pytest.fixture
async def managed_query_env(async_session_maker):
    """An activated Theiss dashboard with independent literal bases seeded.

    Yields ``(maker, actor_id, service, apply_result)``. ``service`` is wired to
    the test engine's REPEATABLE READ snapshot factory and the activated actor.
    """
    actor = uuid4()
    async with async_session_maker() as db:
        db.add(
            User(
                id=actor,
                email=f"{actor}@query.example.com",
                password_hash="unused",
                role=UserRole.ADMIN,
            )
        )
        await db.commit()
    service = fx.build_service(async_session_maker, actor)
    result = await fx.activated(async_session_maker, actor)
    await fx.seed_bases(async_session_maker, result)
    try:
        yield async_session_maker, actor, service, result
    finally:
        async with async_session_maker() as db:
            await db.execute(
                delete(AggregatedData).where(
                    AggregatedData.dashboard_id == result.dashboard_id
                )
            )
            await db.execute(
                delete(Dashboard).where(Dashboard.id == result.dashboard_id)
            )
            await db.execute(
                delete(Filter).where(
                    Filter.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(
                delete(Layout).where(
                    Layout.name.startswith(f"pkg.{result.dashboard_id}.")
                )
            )
            await db.execute(delete(User).where(User.id == actor))
            await db.commit()
