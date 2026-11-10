"""Rehearse the managed batch lifecycle through the public API (task 083).

Recipe 8 of the verification playbook drives one managed batch through
``create -> members -> finalize -> Load/Cancel -> Clear``. This module runs that
recipe as an acceptance rehearsal on one owned synthetic dashboard.

The transport is ``httpx.ASGITransport`` over the module-level ``mkobi.main.app``,
the repository's established convention for driving the real routes (see
``test_agent_parity_scenarios``). It is chosen deliberately over a loopback
socket: the socket would have to run the application lifespan, and the lifespan
calls ``DatabaseStarter.startup()``, which recreates the test database whenever
``ENV=test`` -- dropping the seeded admin after the seed and before the first
request. ``ASGITransport`` exercises the same middleware stack, route table and
RFC 9457 handlers without the lifespan, so the suite keeps owning the schema.
The real network boundary is covered by the disposable Compose project that the
stage module renders, not here.

The worker is driven by awaiting the shipped ``run_ingestion_batch`` on the test
loop, exactly as the publication tests do. A background RQ worker is not used:
its real entry point disposes the global engine, and the queue transport is
already proven by ``test_batch_transport``.
"""

from __future__ import annotations

import asyncio

from collections.abc import AsyncIterator, Iterator
from typing import Any
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from mkobi.core.security import hash_password
from mkobi.db.models.user import User
from mkobi.models.enums import UserRole
from tests.dashboard_packages import theiss_v2_managed_batch_rehearsal_stage as stage
from tests.dashboard_packages import theiss_v2_managed_batch_rehearsal as rehearsal

pytestmark = pytest.mark.usefixtures("setup_test_database")

#: The password hashed into the seeded admin. The rehearsal logs in for real.
REHEARSAL_PASSWORD = "RehearsalB06-8341!"

#: A bounded schedule: the worker is driven deterministically, so every phase
#: settles in milliseconds and a timeout means the system, not the harness, stalled.
FAST_BUDGETS = rehearsal.Budgets(
    finalize=rehearsal.PollBudget(timeout=30.0, interval=0.05),
    confirmation=rehearsal.PollBudget(timeout=30.0, interval=0.05),
    completed=rehearsal.PollBudget(timeout=30.0, interval=0.05),
    cancelled=rehearsal.PollBudget(timeout=15.0, interval=0.05),
)


# --- The rehearsal harness ---------------------------------------------------


@pytest.fixture
async def rehearsal_admin(async_session_maker: Any) -> tuple[str, str]:
    """A login-capable admin, written through the suite's own session factory.

    The rehearsal authenticates with a genuine ``POST /auth/login``, so the row
    needs a real password hash and an active flag. ``ensure_admin_user`` is not
    used: under ``ENV=test`` it runs before the startup recreation and cannot be
    reached through any dependency override.
    """
    from uuid import uuid4

    email = f"rehearsal-admin-{uuid4().hex[:8]}@b06.example.com"
    async with async_session_maker() as db:
        db.add(User(
            email=email, password_hash=hash_password(REHEARSAL_PASSWORD),
            role=UserRole.ADMIN, is_active=True,
        ))
        await db.commit()
        stored = await db.scalar(select(User.password_hash).where(User.email == email))
    assert stored, "the rehearsal admin must exist after the commit"
    return email, REHEARSAL_PASSWORD


def _unpooled_sessions() -> tuple[Any, Any]:
    """A session factory over a ``NullPool`` engine bound to the test database.

    The suite's factory binds a pooled engine whose connections belong to the loop
    that opened them. A pooled connection handed to a second loop fails with
    ``attached to a different loop`` -- and which loop runs first depends on test
    ordering, so it passes alone and fails later in a full suite. ``NullPool`` makes
    every session open its own connection on the loop that uses it, so no
    connection outlives a session and ordering cannot matter.
    """
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    from tests.conftest import TEST_ASYNC_DB_URL

    engine = create_async_engine(TEST_ASYNC_DB_URL, poolclass=NullPool, pool_pre_ping=True)
    maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    return engine, maker


@pytest.fixture
def rehearsal_db() -> Iterator[Any]:
    """The rehearsal's session factory; its engine is disposed with the fixture."""
    engine, maker = _unpooled_sessions()
    try:
        yield maker
    finally:
        asyncio.run(engine.dispose())


@pytest.fixture
async def rehearsal_client(rehearsal_db: Any) -> AsyncIterator[AsyncClient]:
    """The real application over ASGI, with no connection escaping its session.

    Two entry points reach the database: the request-scoped ``get_db_dependency``
    and the managed query's snapshot session, which the service opens from the
    application's own module-level session factory. Both are pointed at the same
    unpooled factory, and the module-level cache is cleared afterwards, so no
    connection or factory outlives this fixture on any event loop.
    """
    from mkobi.api.deps import get_db_dependency
    from mkobi.db import session as session_module
    from mkobi.main import app

    async def session() -> AsyncIterator[Any]:
        async with rehearsal_db() as db:
            yield db

    app.dependency_overrides[get_db_dependency] = session
    previous_sessionlocal = session_module._SessionLocal
    session_module._SessionLocal = rehearsal_db
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app),
            base_url=f"http://rehearsal{rehearsal.API_PREFIX}",
        ) as client:
            yield client
    finally:
        session_module._SessionLocal = previous_sessionlocal
        app.dependency_overrides.pop(get_db_dependency, None)


@pytest.fixture
async def rehearsed(
    rehearsal_client: AsyncClient,
    rehearsal_admin: tuple[str, str],
) -> rehearsal.Rehearsal:
    """Run the whole rehearsal once and return every observation it made.

    After each submit the worker is driven exactly once, on the test's own loop,
    so the poll that follows reads a settled database rather than racing a
    background consumer. The worker gets its own unpooled factory: its coroutine
    runs on this loop, and a pooled connection from another loop would fail.

    On the way out the batches this rehearsal created are **retired through the
    real reconciler cleanup**. Every rehearsal batch is terminal when the run
    ends, and a terminal batch with ``cleanup_status != completed`` is a
    ``cleanup_candidates`` row for *every* later reconciler tick in this process
    -- including the periodic loop in ``tests/test_data_worker.py``, whose real
    tick then fetches and cleans each one inside a ~1s wall-clock budget it was
    never sized for. Four leftover batches were enough to make five of its tests
    fail. Leaving none behind keeps this module independent of what runs after it.
    """
    from mkobi.config import get_config
    from mkobi.workers.ingestion_batch_worker import run_ingestion_batch

    engine, maker = _unpooled_sessions()

    async def drive(batch_id: str, generation: int) -> None:
        await run_ingestion_batch(
            UUID(batch_id), generation, maker=maker, config=get_config(),
        )

    try:
        result = await rehearsal.rehearse(
            rehearsal_client,
            username=rehearsal_admin[0], password=rehearsal_admin[1],
            budgets=FAST_BUDGETS, deliver=drive,
            own_name=f"{rehearsal.OWNED_DASHBOARD_NAME} {rehearsal_admin[0]}",
        )
        await _retire_batches(result, maker)
        return result
    finally:
        await engine.dispose()


async def _retire_batches(result: rehearsal.Rehearsal, maker: Any) -> None:
    """Drive the real cleanup for this rehearsal's own batches until they finish.

    The reconciler's ``cleanup`` is the production path a periodic tick uses; the
    rehearsal calls it directly for the batches it created instead of leaving them
    for whichever module runs next.

    One pass is not a guarantee: ``cleanup`` answers ``False`` and leaves the row
    ``pending`` when a batch's staging namespace lock is still held, which is the
    production "retry on the next tick" path. This retries a bounded number of
    times and then fails with the ids that would have stayed behind, so a real
    leak is reported here instead of as timeouts in another module.
    """
    from sqlalchemy import func, select

    from mkobi.config import get_config
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.models.enums import IngestionCleanupStatus, IngestionBatchStatus
    from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler

    batch_ids = {
        UUID(result.first.batch_id),
        UUID(result.cancelled.batch_id),
        UUID(result.loaded.batch_id),
    }
    config = get_config()
    reconciler = IngestionBatchReconciler(config)
    terminal = (
        IngestionBatchStatus.COMPLETED,
        IngestionBatchStatus.FAILED,
        IngestionBatchStatus.CANCELLED,
        IngestionBatchStatus.EXPIRED,
    )

    async def unfinished() -> list[UUID]:
        async with maker() as db:
            rows = list(await db.scalars(
                select(IngestionBatch.id).where(
                    IngestionBatch.id.in_(batch_ids),
                    IngestionBatch.status.in_(terminal),
                    IngestionBatch.cleanup_status != IngestionCleanupStatus.COMPLETED,
                )
            ))
        return rows

    for _attempt in range(5):
        pending = await unfinished()
        if not pending:
            break
        async with maker() as db:
            own = list(await db.scalars(
                select(IngestionBatch).where(IngestionBatch.id.in_(pending))
            ))
        for candidate in own:
            await reconciler.cleanup(candidate, maker)
        await asyncio.sleep(0)

    remaining = await unfinished()
    async with maker() as db:
        total = await db.scalar(
            select(func.count()).select_from(IngestionBatch).where(
                IngestionBatch.id.in_(batch_ids)
            )
        )
    assert int(total or 0) == len(batch_ids), "every rehearsal batch must still exist"
    assert not remaining, (
        f"rehearsal batches {remaining} would stay cleanup candidates and slow every "
        "later reconciler tick in this process"
    )


# --- The rehearsal leaves nothing for a later reconciler tick ----------------


async def test_the_rehearsal_retires_its_own_batches(
    rehearsed: rehearsal.Rehearsal, rehearsal_db: Any,
) -> None:
    """No rehearsal batch stays a cleanup candidate after the module finishes.

    A terminal batch whose ``cleanup_status`` is not ``completed`` is a
    ``cleanup_candidates`` row for every reconciler tick in this process. The
    periodic loop in ``tests/test_data_worker.py`` runs a **real** tick inside a
    ~1s wall-clock budget; four leftover rehearsal batches made it spend that
    entire budget cleaning them, so five of its tests timed out. This asserts the
    rehearsal leaves the sweep empty, which is what makes it inert for whatever
    runs next -- and it is the regression that would have caught the defect.
    """
    from sqlalchemy import func, select

    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.models.enums import IngestionCleanupStatus, IngestionBatchStatus

    batch_ids = {
        UUID(rehearsed.first.batch_id),
        UUID(rehearsed.cancelled.batch_id),
        UUID(rehearsed.loaded.batch_id),
    }
    async with rehearsal_db() as db:
        unfinished = list(await db.scalars(
            select(IngestionBatch.id).where(
                IngestionBatch.id.in_(batch_ids),
                IngestionBatch.status.in_((
                    IngestionBatchStatus.COMPLETED,
                    IngestionBatchStatus.FAILED,
                    IngestionBatchStatus.CANCELLED,
                    IngestionBatchStatus.EXPIRED,
                )),
                IngestionBatch.cleanup_status != IngestionCleanupStatus.COMPLETED,
            )
        ))
        total = await db.scalar(
            select(func.count()).select_from(IngestionBatch).where(
                IngestionBatch.id.in_(batch_ids)
            )
        )
    assert int(total or 0) == len(batch_ids), "every rehearsal batch must still exist to inspect"
    assert unfinished == [], (
        "terminal rehearsal batches left as cleanup candidates; a later reconciler "
        "tick will spend its budget cleaning them"
    )


async def test_a_later_reconciler_tick_is_not_slowed_by_the_rehearsal(
    rehearsed: rehearsal.Rehearsal, rehearsal_db: Any,
) -> None:
    """The real tick stays far inside the worker loop's wall-clock budget.

    ``tests/test_data_worker.py`` measures progress with ~200 x 5 ms yields (about
    one second). A real tick that has candidates to clean takes seconds; with none
    it returns immediately. This measures the production tick the periodic loop
    actually calls, so a regression shows up here rather than as five timeouts in
    another module.
    """
    import time

    from mkobi.config import get_config
    from mkobi.services.ingestion_batch_reconciliation import IngestionBatchReconciler

    assert rehearsed.dashboard_id
    started = time.monotonic()
    recovered, cleaned = await IngestionBatchReconciler(get_config()).tick(
        maker=rehearsal_db,
    )
    elapsed = time.monotonic() - started
    assert (recovered, cleaned) == (0, 0), (
        "the rehearsal dashboard's batches must already be retired"
    )
    assert elapsed < 1.0, f"one real reconciler tick took {elapsed:.3f}s"


# --- The four movements ------------------------------------------------------


async def test_two_distinct_members_publish(
    rehearsed: rehearsal.Rehearsal, async_session_maker: Any,
) -> None:
    """Both declared members complete and the publication serves their rows.

    Each member carries its own audience and brand, so the served charts can only
    be attributed to both members if both files were ingested. The assertion also
    reads the durable per-member rows, so a batch that reported ``completed``
    without ingesting anything would fail here.
    """
    from mkobi.db.models.ingestion_batch import IngestionBatchMember

    first = rehearsed.first
    assert first.member_statuses == ("completed", "completed")
    # Two dates x two members: each member file carries both of the round's dates.
    assert first.counts["source_rows"] == 4
    assert first.counts["eligible_rows"] == 4
    assert first.counts["aggregate_rows"] > 0
    assert first.published_revision == 1

    async with async_session_maker() as db:
        members = list(await db.scalars(
            select(IngestionBatchMember).where(
                IngestionBatchMember.batch_id == UUID(first.batch_id)
            )
        ))
    assert sorted(member.status.value for member in members) == ["completed", "completed"]
    # Each member file carries both dates of the round, so each contributed two
    # eligible rows; a member that was declared but never uploaded counts zero.
    assert sorted(
        int((member.counts or {}).get("eligible_rows", 0)) for member in members
    ) == [2, 2], "each member carries both dates of the round"
    assert {member.filename for member in members} == {
        rehearsal.MEMBER_ONE[0], rehearsal.MEMBER_TWO[0],
    }


async def test_cancel_leaves_the_published_generation_intact(
    rehearsed: rehearsal.Rehearsal, async_session_maker: Any,
) -> None:
    """Cancel publishes nothing: same revision, same rows, same aggregate rows.

    The overlap is real -- the worker stopped at ``awaiting_confirmation`` because
    a date the batch carried was already retained -- so the fence is observed on
    durable state, not simulated. The direct row count is the backstop: the query
    response could in principle be cached, the table cannot.
    """
    from mkobi.db.models.aggregated_data import AggregatedData

    cancelled = rehearsed.cancelled
    assert cancelled.status == "cancelled"
    assert list(cancelled.statuses) == ["awaiting_confirmation", "cancelled"]
    # ``incoming_dates`` names only the dates whose data is already retained --
    # the actual overlap -- not every date the batch carried.
    assert cancelled.incoming_dates == (rehearsal.OVERLAP_DATE,)
    assert cancelled.observed_warning_revision == 1
    assert cancelled.published_revision_before == 1
    assert cancelled.published_revision_after == cancelled.published_revision_before
    assert rehearsed.snapshot_after_cancel["published_revision"] == 1
    assert rehearsed.snapshot_after_cancel["reset_epoch"] == 0

    # By the time the fixture returns, the explicit clear has already emptied this
    # dashboard, so a durable count here proves the *clear*, not the cancel. The
    # cancel's own effect is fenced inside :func:`rehearse`, on the query's rows
    # per chart read immediately either side of the cancel, where a cancel that
    # published would be visible.
    async with async_session_maker() as db:
        retained = await db.scalar(
            select(func.count()).select_from(AggregatedData).where(
                AggregatedData.dashboard_id == rehearsed.dashboard_id
            )
        )
    assert int(retained or 0) == 0, "the explicit clear must remove the aggregate rows"


async def test_load_applies_only_its_observed_tuple_and_reconciles(
    rehearsed: rehearsal.Rehearsal, async_session_maker: Any,
) -> None:
    """The load accepts its own tuple, completes, and agrees with the query.

    The tuple is the one the second batch's status carried -- never a hardcoded
    value -- and the completion's ``published_revision`` is compared with the
    generation the managed query answers with afterwards.
    """
    from mkobi.db.models.ingestion_batch import IngestionBatch

    loaded = rehearsed.loaded
    assert loaded.batch_id != rehearsed.cancelled.batch_id
    assert loaded.statuses[0] == "awaiting_confirmation"
    assert loaded.status == "completed"
    assert loaded.observed_warning_revision == loaded.published_revision_before == 1
    assert loaded.published_revision_after == 2
    assert rehearsed.snapshot_after_load["published_revision"] == 2
    assert rehearsed.snapshot_after_load["reset_epoch"] == 0
    assert sum(rehearsed.snapshot_after_load["rows_per_chart"].values()) > sum(
        rehearsed.snapshot_after_cancel["rows_per_chart"].values()
    )

    async with async_session_maker() as db:
        persisted = await db.get(IngestionBatch, UUID(loaded.batch_id))
    assert persisted is not None
    assert persisted.status.value == "completed"


async def test_clear_bumps_the_reset_epoch_and_refuses_a_stale_generation(
    rehearsed: rehearsal.Rehearsal,
) -> None:
    """The data-only clear bumps the epoch; the pre-clear generation is refused.

    A clear that left the epoch or the revision where it was would let a client
    pinned to the old generation keep reading stale rows. The refusal is the
    server's own ``409`` problem response.
    """
    cleared = rehearsed.cleared
    assert cleared.status == "empty"
    assert cleared.reset_epoch_before == 0
    assert cleared.reset_epoch_after == 1
    assert cleared.published_revision_before == 2
    assert cleared.published_revision_after == 3
    assert cleared.stale_request_status == 409
    assert cleared.stale_request_code == "DASHBOARD_PACKAGE_GENERATION_CONFLICT"
    assert rehearsed.query_after_clear.reset_epoch == 1
    assert rehearsed.query_after_clear.published_revision == 3


async def test_the_handoff_names_the_public_commands_for_the_dashboard(
    rehearsed: rehearsal.Rehearsal, tmp_path: Any,
) -> None:
    """The B06 handoff carries sanitized evidence and the exact public calls.

    A command that named another dashboard would rehearse something the evidence
    does not describe, so every per-dashboard command must carry this dashboard's
    identifier. Rehearsal evidence must never leak a secret.
    """
    import json

    compose_path = tmp_path / stage.COMPOSE_FILE_NAME
    document = stage.handoff_document(
        rehearsed, project=stage.DEFAULT_PROJECT, compose_path=compose_path,
        base_url="http://rehearsal",
    )
    assert document["schema"] == stage.HANDOFF_SCHEMA
    assert document["project"] == "mkobi-083-batch"

    dashboard = str(rehearsed.dashboard_id)
    codes = document["commands"]
    for name in ("create_batch", "status", "finalize", "load", "cancel", "clear"):
        assert dashboard in codes[name], f"{name} must name the rehearsed dashboard"

    body = document["rehearsal"]
    assert body["two_members"]["member_statuses"] == ["completed", "completed"]
    assert body["cancel"]["status"] == "cancelled"
    assert body["load"]["status"] == "completed"
    assert body["clear"]["stale_request_status"] == 409

    serialized = json.dumps(document)
    assert "password_hash" not in serialized
    assert "$2b$" not in serialized
