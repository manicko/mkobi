"""Actual PostgreSQL deadline, checkout ownership and cancellation lifecycle."""

from __future__ import annotations

import asyncio
import time
from uuid import uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from mkobi.db import session as session_module
from mkobi.models.dashboard_query import DashboardPackageQueryRequest
from mkobi.models.enums import ErrorCode
from mkobi.services.dashboard_query_service import DashboardQueryService
from mkobi.services.managed_dashboard_guard import ManagedDashboardGuard
from mkobi.utils.exceptions import AppException

pytestmark = pytest.mark.usefixtures("setup_test_database")


@pytest.fixture
async def owned_query(async_test_engine, monkeypatch):
    """Exercise production session creation with a real bounded asyncpg pool."""
    engine = create_async_engine(
        async_test_engine.url,
        pool_size=2,
        max_overflow=0,
        pool_pre_ping=True,
    )
    session_module.register_dashboard_query_ownership(engine)
    session_module.register_dashboard_query_ownership(engine)
    maker = async_sessionmaker(engine, expire_on_commit=False)

    async def sessionlocal():
        return maker

    monkeypatch.setattr(session_module, "get_async_sessionlocal", sessionlocal)
    service = DashboardQueryService(
        ManagedDashboardGuard(actor_user_id=uuid4()),
        timeout_seconds=1,
        teardown_grace_seconds=3,
    )
    try:
        yield service, engine, maker
    finally:
        await engine.dispose()


def _pending_cleanup():
    return [
        task
        for task in asyncio.all_tasks()
        if not task.done()
        and (
            task.get_name() == "managed-query-snapshot"
            or "Connection.close" in repr(task.get_coro())
            or "AsyncSession.close" in repr(task.get_coro())
            or "_terminate_graceful_close" in repr(task.get_coro())
            or "_close_candidates" in repr(task.get_coro())
            or "Connection._cancel" in repr(task.get_coro())
        )
    ]


@pytest.fixture
async def backend_observer(async_session_maker):
    """Warm an independent unmanaged connection before any injected acquisition delay."""
    async with async_session_maker() as observer:
        assert await observer.scalar(text("SELECT 1")) == 1
        yield observer


async def _assert_backend_gone(observer, pid):
    """Allow PostgreSQL to observe native transport termination, with a finite bound."""
    remaining = []
    try:
        async with asyncio.timeout(1):
            while True:
                await observer.execute(text("SELECT pg_stat_clear_snapshot()"))
                remaining = (
                    await observer.execute(
                        text(
                            "SELECT pid, state, wait_event_type, wait_event, query, backend_start, xact_start "
                            "FROM pg_stat_activity WHERE pid = :pid"
                        ),
                        {"pid": pid},
                    )
                ).all()
                if not remaining:
                    return
                await asyncio.sleep(0.02)
    except TimeoutError as exc:
        raise AssertionError(
            f"Native backend survived transport termination: {remaining!r}"
        ) from exc


def _capture_snapshot_outcome(task, outcomes):
    """Observe cleanup failures even when the caller preserves an earlier timeout."""
    try:
        outcomes.append(task.result())
    except BaseException as exc:
        outcomes.append(exc)


async def test_real_sleep_deadline_releases_lock_pool_and_other_checkout(
    owned_query,
    async_session_maker,
    monkeypatch,
):
    service, engine, maker = owned_query
    service.timeout_seconds = 0.2
    lock = uuid4().int % (2**62)
    observed = {}

    async def sleeping(self, dashboard_id, request, db):
        observed["pid"] = await db.scalar(text("SELECT pg_backend_pid()"))
        await db.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": lock})
        await db.execute(text("SELECT pg_sleep(20)"))

    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", sleeping)
    async with maker() as unrelated:
        unrelated_pid = await unrelated.scalar(text("SELECT pg_backend_pid()"))
        started = time.monotonic()
        with pytest.raises(AppException) as error:
            await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
        assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
        assert time.monotonic() - started < 3.6
        assert engine.pool.checkedout() == 1
        assert await unrelated.scalar(text("SELECT pg_backend_pid()")) == unrelated_pid
        async with async_session_maker() as observer:
            assert (
                await observer.scalar(
                    text("SELECT pg_try_advisory_xact_lock(:lock)"),
                    {"lock": lock},
                )
                is True
            )
            assert (
                await observer.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity "
                        "WHERE pid = :pid AND state = 'active'"
                    ),
                    {"pid": observed["pid"]},
                )
                == 0
            )
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_sequential_short_statements_exceed_total_budget(
    owned_query, monkeypatch
):
    service, engine, _ = owned_query
    service.timeout_seconds = 0.2
    completed = []

    async def cumulative(self, dashboard_id, request, db):
        for index in range(8):
            await db.execute(text("SELECT pg_sleep(0.075)"))
            completed.append(index)
        return "partial response must never escape"

    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", cumulative)
    started = time.monotonic()
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert 1 <= len(completed) <= 2
    assert time.monotonic() - started < 3.6
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_bounded_cpu_assembly_checks_monotonic_deadline(owned_query, monkeypatch):
    service, engine, _ = owned_query
    service.timeout_seconds = 0.08

    class SlowRows:
        def __iter__(self):
            for week in range(512):
                time.sleep(0.001)
                yield "brand", "A", week, 1.0

    async def assembling(self, dashboard_id, request, db):
        await self._pool_weeks(SlowRows(), 10)
        return "overdue response must never escape"

    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", assembling)
    started = time.monotonic()
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert time.monotonic() - started < 0.8
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_healthy_snapshot_reuses_checkout_without_termination(
    owned_query, monkeypatch
):
    service, engine, _ = owned_query
    global_engine = session_module._engine
    discarded = []

    def discard(self):
        discarded.append(self)
        raise AssertionError("A healthy checkout must not be discarded")

    async def healthy(self, dashboard_id, request, db):
        assert await db.scalar(text("SHOW transaction_isolation")) == "repeatable read"
        return await db.scalar(text("SELECT pg_backend_pid()"))

    monkeypatch.setattr(
        session_module.DashboardQuerySessionOwnership, "force_discard", discard
    )
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", healthy)
    first = await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    second = await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert first == second
    assert not discarded
    assert engine.pool.checkedout() == 0
    assert session_module._engine is global_engine
    assert not _pending_cleanup()


@pytest.mark.parametrize("delayed_method", ["rollback", "close"])
async def test_delayed_teardown_discards_owned_connection_without_retry(
    owned_query,
    async_session_maker,
    monkeypatch,
    delayed_method,
):
    service, engine, _ = owned_query
    service.teardown_grace_seconds = 0.15
    original = getattr(AsyncSession, delayed_method)
    target = {}
    calls = []
    lock = uuid4().int % (2**62)

    async def delayed(self):
        if self is target.get("db"):
            calls.append(delayed_method)
            await asyncio.sleep(10)
        return await original(self)

    async def healthy(self, dashboard_id, request, db):
        target["db"] = db
        await db.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": lock})
        return "complete"

    monkeypatch.setattr(AsyncSession, delayed_method, delayed)
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", healthy)
    started = time.monotonic()
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert time.monotonic() - started < 0.8
    assert calls == [delayed_method]
    assert engine.pool.checkedout() == 0
    async with async_session_maker() as observer:
        assert (
            await observer.scalar(
                text("SELECT pg_try_advisory_xact_lock(:lock)"),
                {"lock": lock},
            )
            is True
        )
    assert not _pending_cleanup()


async def test_stale_handle_does_not_terminate_reused_connection(
    owned_query, monkeypatch
):
    service, engine, maker = owned_query
    service.teardown_grace_seconds = 0.15
    original_close = AsyncSession.close
    closed = asyncio.Event()
    target = {}

    async def delayed_after_release(self):
        await original_close(self)
        if self is target.get("db"):
            closed.set()
            await asyncio.sleep(10)

    async def healthy(self, dashboard_id, request, db):
        target["db"] = db
        target["pid"] = await db.scalar(text("SELECT pg_backend_pid()"))
        return "complete"

    monkeypatch.setattr(AsyncSession, "close", delayed_after_release)
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", healthy)
    request = asyncio.create_task(
        service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    )
    await closed.wait()
    async with maker() as next_request:
        assert (
            await next_request.scalar(text("SELECT pg_backend_pid()")) == target["pid"]
        )
        with pytest.raises(AppException):
            await request
        # Force expiry happens while the same physical connection belongs to
        # this new request. The old proxy must not discard the new checkout.
        assert await next_request.scalar(text("SELECT 42")) == 42
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_second_caller_cancellation_does_not_abandon_cleanup(
    owned_query, monkeypatch
):
    service, engine, _ = owned_query
    work_started = asyncio.Event()
    rollback_started = asyncio.Event()
    release_rollback = asyncio.Event()
    original_rollback = AsyncSession.rollback
    target = {}

    async def delayed_rollback(self):
        if self is target.get("db"):
            rollback_started.set()
            await release_rollback.wait()
        await original_rollback(self)

    async def sleeping(self, dashboard_id, request, db):
        target["db"] = db
        work_started.set()
        await db.execute(text("SELECT pg_sleep(20)"))

    monkeypatch.setattr(AsyncSession, "rollback", delayed_rollback)
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", sleeping)
    request = asyncio.create_task(
        service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    )
    await work_started.wait()
    request.cancel()
    await rollback_started.wait()
    request.cancel()
    await asyncio.sleep(0)
    assert not request.done()
    release_rollback.set()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


@pytest.mark.parametrize("external_cancel", [False, True])
async def test_cancelled_pool_acquisition_unwinds_without_checkout(
    owned_query,
    external_cancel,
):
    service, engine, maker = owned_query
    service.timeout_seconds = 0.1
    async with maker() as first, maker() as second:
        await first.execute(text("SELECT 1"))
        await second.execute(text("SELECT 1"))
        request = asyncio.create_task(
            service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
        )
        await asyncio.sleep(0.03)
        assert engine.pool.checkedout() == 2
        if external_cancel:
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await request
        else:
            with pytest.raises(AppException) as error:
                await request
            assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
        assert engine.pool.checkedout() == 2
        assert await first.scalar(text("SELECT 1")) == 1
        assert await second.scalar(text("SELECT 1")) == 1
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_cancelled_native_connection_initialization_unwinds(
    owned_query,
    backend_observer,
    monkeypatch,
):
    service, engine, _ = owned_query
    service.timeout_seconds = 0.15
    observed = {}
    outcomes = []
    dialect_type = type(engine.sync_engine.dialect)
    original_initialize = dialect_type.initialize

    def delayed_initialize(self, connection):
        if self is engine.sync_engine.dialect:
            asyncio.current_task().add_done_callback(
                lambda task: _capture_snapshot_outcome(task, outcomes)
            )
            observed["pid"] = connection.exec_driver_sql(
                "SELECT pg_backend_pid()"
            ).scalar()
            observed["driver"] = connection.connection.driver_connection
            connection.exec_driver_sql("SELECT pg_sleep(20)")
        original_initialize(self, connection)

    monkeypatch.setattr(dialect_type, "initialize", delayed_initialize)
    started = time.monotonic()
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert time.monotonic() - started < 3.6
    assert engine.pool.checkedout() == 0
    assert len(outcomes) == 1 and isinstance(outcomes[0], asyncio.CancelledError)
    assert observed["driver"].is_closed()
    await _assert_backend_gone(backend_observer, observed["pid"])
    assert not _pending_cleanup()


async def test_forced_cleanup_unwinds_native_rollback_greenlet(
    owned_query, monkeypatch
):
    import asyncpg

    service, engine, _ = owned_query
    service.teardown_grace_seconds = 0.15
    original_execute = asyncpg.Connection.execute
    rollback_started = asyncio.Event()
    calls = []

    async def delayed_native_rollback(self, query, *args, **kwargs):
        if query == "ROLLBACK;":
            calls.append(query)
            rollback_started.set()
            await asyncio.sleep(10)
        return await original_execute(self, query, *args, **kwargs)

    async def healthy(self, dashboard_id, request, db):
        await db.execute(text("SELECT 1"))
        return "complete"

    monkeypatch.setattr(asyncpg.Connection, "execute", delayed_native_rollback)
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", healthy)
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert rollback_started.is_set()
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert calls == ["ROLLBACK;"]
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_response_finishing_at_deadline_cannot_escape(owned_query, monkeypatch):
    service, engine, _ = owned_query
    service.timeout_seconds = 0.05

    async def boundary(self, dashboard_id, request, db):
        await db.execute(text("SELECT 1"))
        # The event loop cannot run its timeout callback during this last
        # bounded synchronous chunk. The explicit pre-return check must win.
        time.sleep(0.08)
        return "overdue result"

    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", boundary)
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_server_statement_timeout_keeps_sqlstate_503_mapping(
    owned_query, monkeypatch
):
    from sqlalchemy.exc import DBAPIError

    service, engine, _ = owned_query

    async def shorter_statement_timeout(self, db):
        await db.execute(text("SELECT set_config('statement_timeout', '50ms', true)"))

    async def sleeping(self, dashboard_id, request, db):
        await db.execute(text("SELECT pg_sleep(20)"))

    monkeypatch.setattr(
        DashboardQueryService, "_install_timeout", shorter_statement_timeout
    )
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", sleeping)
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert isinstance(error.value.__cause__, DBAPIError)
    assert error.value.__cause__.orig.sqlstate == "57014"
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_stale_raw_proxy_ownership_gate_preserves_new_request(owned_query):
    _, engine, maker = owned_query
    ownership = session_module.DashboardQuerySessionOwnership(3)
    async with maker() as first:
        token = session_module._acquisition_owner.set(ownership)
        try:
            await first.connection()
        finally:
            session_module._acquisition_owner.reset(token)
        record, adapter, raw, driver, lease = (
            ownership.record,
            ownership.adapter,
            ownership.raw,
            ownership.driver,
            ownership.lease_token,
        )
        assert record is not None and adapter is not None and raw is not None
        assert raw.is_valid and raw.driver_connection is driver
        assert record.record_info[session_module._LEASE_KEY] == (ownership, lease)
        pid = await first.scalar(text("SELECT pg_backend_pid()"))
    assert ownership.lease_token is None and ownership.record is None
    assert ownership.raw is None and not raw.is_valid
    new_owner = session_module.DashboardQuerySessionOwnership(3)
    async with session_module.get_dashboard_query_session(new_owner) as next_request:
        assert await next_request.scalar(text("SELECT pg_backend_pid()")) == pid
        assert new_owner.record is record and new_owner.adapter is adapter
        # Replay the entire former lease as if an old callback retained it.
        # The current record owner/token, rather than missing fields, must
        # protect the reused physical connection.
        ownership.record, ownership.adapter, ownership.raw = record, adapter, raw
        ownership.driver, ownership.lease_token = driver, lease
        ownership.force_discard()
        assert record.record_info[session_module._LEASE_KEY] == (
            new_owner,
            new_owner.lease_token,
        )
        assert await next_request.scalar(text("SELECT 42")) == 42
    ownership.release()
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_caller_cancellation_during_owned_timeout_cleanup_wins(
    owned_query, monkeypatch
):
    service, engine, _ = owned_query
    service.timeout_seconds = 0.1
    service.teardown_grace_seconds = 0.15
    rollback_started = asyncio.Event()
    original_rollback = AsyncSession.rollback
    target = {}

    async def delayed_rollback(self):
        if self is target.get("db"):
            rollback_started.set()
            await asyncio.sleep(10)
        await original_rollback(self)

    async def sleeping(self, dashboard_id, request, db):
        target["db"] = db
        await db.execute(text("SELECT pg_sleep(20)"))

    monkeypatch.setattr(AsyncSession, "rollback", delayed_rollback)
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", sleeping)
    request = asyncio.create_task(
        service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    )
    await rollback_started.wait()
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


@pytest.mark.parametrize("victim", [0, 1])
async def test_concurrent_cold_creators_cancel_each_initialization_lease(
    owned_query,
    backend_observer,
    monkeypatch,
    victim,
):
    import asyncpg
    from sqlalchemy.util.concurrency import await_only

    service, engine, _ = owned_query
    service.timeout_seconds = 10
    first_initializing = asyncio.Event()
    both_created = asyncio.Event()
    release_first = asyncio.Event()
    drivers = []
    requests = []
    original_connect = asyncpg.connect
    dialect_type = type(engine.sync_engine.dialect)
    original_initialize = dialect_type.initialize

    async def observe_connect(*args, **kwargs):
        driver = await original_connect(*args, **kwargs)
        drivers.append(driver)
        if len(drivers) == 2:
            both_created.set()
        return driver

    def gated_initialize(self, connection):
        if self is engine.sync_engine.dialect and not first_initializing.is_set():
            first_initializing.set()
            await_only(release_first.wait())
        original_initialize(self, connection)

    async def healthy(self, dashboard_id, request, db):
        return await db.scalar(text("SELECT pg_backend_pid()"))

    monkeypatch.setattr(asyncpg, "connect", observe_connect)
    monkeypatch.setattr(dialect_type, "initialize", gated_initialize)
    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", healthy)
    try:
        async with asyncio.timeout(5):
            requests.append(
                asyncio.create_task(
                    service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
                )
            )
            await first_initializing.wait()
            requests.append(
                asyncio.create_task(
                    service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
                )
            )
            await both_created.wait()
            # The second driver exists while first-connect initialization holds
            # its mutex; a connect event cannot capture that second lease yet.
            pids = [driver.get_server_pid() for driver in drivers]
            requests[victim].cancel()
            with pytest.raises(asyncio.CancelledError):
                await requests[victim]
            assert drivers[victim].is_closed()
            await _assert_backend_gone(backend_observer, pids[victim])
            release_first.set()
            assert await requests[1 - victim] == pids[1 - victim]
            assert not drivers[1 - victim].is_closed()
    finally:
        release_first.set()
        for request in requests:
            if not request.done():
                request.cancel()
        await asyncio.gather(*requests, return_exceptions=True)
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


@pytest.mark.parametrize("failure_stage", ["checkout", "isolation"])
async def test_acquisition_failure_closes_driver_and_preserves_unmanaged_checkout(
    owned_query,
    backend_observer,
    monkeypatch,
    failure_stage,
):
    service, engine, maker = owned_query
    observed = {}
    dialect_type = type(engine.sync_engine.dialect)
    original_isolation = dialect_type.set_isolation_level

    def fail_checkout(adapter, record, raw):
        if session_module._acquisition_owner.get() is not None:
            observed["driver"] = raw.driver_connection
            observed["owner"] = session_module._acquisition_owner.get()
            raise RuntimeError("Injected checkout failure")

    def fail_isolation(self, adapter, level):
        if self is engine.sync_engine.dialect and level == "REPEATABLE READ":
            observed["driver"] = adapter.driver_connection
            observed["owner"] = session_module._acquisition_owner.get()
            raise RuntimeError("Injected isolation failure")
        return original_isolation(self, adapter, level)

    async with maker() as unrelated:
        unrelated_pid = await unrelated.scalar(text("SELECT pg_backend_pid()"))
        if failure_stage == "checkout":
            event.listen(engine.sync_engine, "checkout", fail_checkout)
        else:
            monkeypatch.setattr(dialect_type, "set_isolation_level", fail_isolation)
        try:
            with pytest.raises(RuntimeError, match=f"Injected {failure_stage} failure"):
                await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
        finally:
            if failure_stage == "checkout":
                event.remove(engine.sync_engine, "checkout", fail_checkout)
        driver = observed["driver"]
        assert observed["owner"].record is None
        assert observed["owner"].lease_token is None
        if failure_stage == "checkout":
            assert driver.is_closed()
            await _assert_backend_gone(backend_observer, driver.get_server_pid())
        else:
            # SQLAlchemy closes and checks in the connection when execution
            # option setup fails before the session owns its transaction.
            # That healthy returned checkout must remain available for reuse.
            assert not driver.is_closed()
            async with maker() as restored:
                assert (
                    await restored.scalar(text("SELECT pg_backend_pid()"))
                    == driver.get_server_pid()
                )
                assert (
                    await restored.scalar(text("SHOW transaction_isolation"))
                    == "read committed"
                )
        assert engine.pool.checkedout() == 1
        assert await unrelated.scalar(text("SELECT pg_backend_pid()")) == unrelated_pid
        assert await unrelated.scalar(text("SELECT 42")) == 42
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_reused_connection_pre_ping_cancellation_unwinds_library_cleanup(
    owned_query,
    backend_observer,
    monkeypatch,
):
    from sqlalchemy.util.concurrency import await_only

    service, engine, maker = owned_query
    service.timeout_seconds = 0.15
    observed = {}
    async with maker() as warmup:
        pid = await warmup.scalar(text("SELECT pg_backend_pid()"))

    def slow_ping(adapter):
        driver = adapter.driver_connection
        observed["driver"] = driver
        await_only(driver.execute("SELECT pg_sleep(20)"))
        return True

    monkeypatch.setattr(engine.sync_engine.dialect, "do_ping", slow_ping)
    started = time.monotonic()
    with pytest.raises(AppException) as error:
        await service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    assert time.monotonic() - started < 3.6
    assert observed["driver"].is_closed()
    await _assert_backend_gone(backend_observer, pid)
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_cancellation_at_snapshot_completion_boundary_preserves_caller_outcome(
    owned_query,
    monkeypatch,
):
    service, engine, _ = owned_query
    service.timeout_seconds = 0.1
    request_holder = {}

    async def sleeping(self, dashboard_id, request, db):
        snapshot = asyncio.current_task()
        snapshot.add_done_callback(lambda _: request_holder["request"].cancel())
        await db.execute(text("SELECT pg_sleep(20)"))

    monkeypatch.setattr(DashboardQueryService, "_query_in_snapshot", sleeping)
    request = asyncio.create_task(
        service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    )
    request_holder["request"] = request
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(request, 4)
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


async def test_native_handshake_cancellation_closes_transport_before_adapter_exists(
    owned_query,
    backend_observer,
    monkeypatch,
):
    import asyncpg
    from asyncpg import connect_utils

    service, engine, _ = owned_query
    service.timeout_seconds = 10
    handshake_complete = asyncio.Event()
    observed = {}
    loop = asyncio.get_running_loop()
    original_connector = loop.create_connection
    original_connect = asyncpg.connect

    class DelayedConnected(asyncio.Future):
        def __await__(self):
            result = yield from super().__await__()
            handshake_complete.set()
            yield from asyncio.sleep(20).__await__()
            return result

    async def observe_transport(*args, **kwargs):
        transport, protocol = await original_connector(*args, **kwargs)
        observed["transport"] = transport
        observed["protocol"] = protocol
        return transport, protocol

    async def connect_without_tls(*args, **kwargs):
        # The isolated test network uses plain TCP here so the transport exposes
        # the native protocol directly, without asyncpg's TLS upgrade wrapper.
        kwargs["ssl"] = False
        return await original_connect(*args, **kwargs)

    # Pause the native connected-future await inside asyncpg's own try/except,
    # while it has a real socket and server PID but no Connection/DBAPI adapter.
    # Native cancellation must close that transport without a creation lease.
    with monkeypatch.context() as patch:
        patch.setattr(asyncpg, "connect", connect_without_tls)
        patch.setattr(
            connect_utils, "_create_future", lambda loop: DelayedConnected(loop=loop)
        )
        patch.setattr(loop, "create_connection", observe_transport)
        request = asyncio.create_task(
            service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
        )
        try:
            await asyncio.wait_for(handshake_complete.wait(), 3)
            pid = observed["protocol"].get_server_pid()
            request.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(request, 4)
            assert observed["transport"].is_closing()
        finally:
            if not request.done():
                request.cancel()
            await asyncio.gather(request, return_exceptions=True)
    await _assert_backend_gone(backend_observer, pid)
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


@pytest.mark.parametrize("external_cancel", [False, True])
async def test_failed_creation_close_shares_grace_and_drains_repeated_cancellation(
    owned_query,
    backend_observer,
    monkeypatch,
    external_cancel,
):
    import asyncpg

    service, engine, _ = owned_query
    service.timeout_seconds = 0.1
    service.teardown_grace_seconds = 0.2
    close_started = asyncio.Event()
    observed = {}
    outcomes = []
    forced = []
    close_calls = []
    original_close = asyncpg.Connection.close
    original_force = session_module.DashboardQuerySessionOwnership.force_discard
    dialect_type = type(engine.sync_engine.dialect)
    original_initialize = dialect_type.initialize
    unrelated_pid = await backend_observer.scalar(text("SELECT pg_backend_pid()"))

    def delayed_initialize(self, connection):
        if self is engine.sync_engine.dialect:
            asyncio.current_task().add_done_callback(
                lambda task: _capture_snapshot_outcome(task, outcomes)
            )
            observed["driver"] = connection.connection.driver_connection
            observed["pid"] = connection.exec_driver_sql(
                "SELECT pg_backend_pid()"
            ).scalar()
            connection.exec_driver_sql("SELECT pg_sleep(20)")
        original_initialize(self, connection)

    async def delayed_native_close(self, *, timeout=None):
        if self is observed.get("driver"):
            close_calls.append(timeout)
            close_started.set()
            # This public native close is cooperative but exceeds the shared
            # grace, including asyncpg's preliminary cancellation-drain waits.
            await asyncio.sleep(10)
        await original_close(self, timeout=timeout)

    def observe_force(self):
        if self.driver is observed.get("driver"):
            assert self.raw is None and self._owns_lease()
            forced.append((self.record, self.lease_token))
        original_force(self)

    monkeypatch.setattr(dialect_type, "initialize", delayed_initialize)
    monkeypatch.setattr(asyncpg.Connection, "close", delayed_native_close)
    monkeypatch.setattr(
        session_module.DashboardQuerySessionOwnership, "force_discard", observe_force
    )
    started = time.monotonic()
    request = asyncio.create_task(
        service.query(uuid4(), DashboardPackageQueryRequest(chart_ids=[]))
    )
    try:
        await asyncio.wait_for(close_started.wait(), 2)
        if external_cancel:
            request.cancel()
            await asyncio.sleep(0)
            request.cancel()
            await asyncio.sleep(0)
            assert not request.done()
        expected = asyncio.CancelledError if external_cancel else AppException
        with pytest.raises(expected) as error:
            await asyncio.wait_for(request, 2)
        if not external_cancel:
            assert error.value.code == ErrorCode.SERVICE_UNAVAILABLE
    finally:
        if not request.done():
            request.cancel()
        await asyncio.gather(request, return_exceptions=True)
    assert time.monotonic() - started < 0.8
    assert len(close_calls) == 1 and 0 < close_calls[0] <= 0.2
    assert len(forced) == 1
    assert len(outcomes) == 1 and isinstance(outcomes[0], asyncio.CancelledError)
    record, lease = forced[0]
    assert lease is not None and session_module._LEASE_KEY not in record.record_info
    assert observed["driver"].is_closed()
    await _assert_backend_gone(backend_observer, observed["pid"])
    assert (
        await backend_observer.scalar(text("SELECT pg_backend_pid()")) == unrelated_pid
    )
    assert await backend_observer.scalar(text("SELECT 42")) == 42
    assert engine.pool.checkedout() == 0
    assert not _pending_cleanup()


def test_audience_index_leaves_the_request_deadline_and_row_caps_unchanged():
    """The access-path task changes no time budget, row cap or publication setting.

    The audience index and the literal trusted key alter only how the audience
    predicate is evaluated; the managed-query deadline and both row caps are the
    accepted values from the sizing gate and must not move with this change.
    """
    from mkobi.config import DataSettings

    settings = DataSettings()
    assert settings.managed_query_timeout_seconds == 30
    assert settings.max_rows_per_graph == 2_000
    assert settings.max_rows_total == 20_000
