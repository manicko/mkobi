from collections.abc import AsyncGenerator
import asyncio
from contextvars import ContextVar
import logging
from typing import Any, Protocol, cast

from sqlalchemy import event
from sqlalchemy.engine.interfaces import DBAPIConnection, Dialect
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry, PoolProxiedConnection
from contextlib import asynccontextmanager

from mkobi.config import get_config
from mkobi.db.base import Base

logger = logging.getLogger(__name__)

# Every pooled connection is validated before use. Only True is correct: a
# connection killed invisibly by a server or proxy idle timeout would otherwise
# surface as a request-time failure. A setting whose sole valid value is its
# default is a constant, not a setting.
POOL_PRE_PING = True

# Global engine and sessionmaker (initialized once)
_engine = None
_SessionLocal = None


class _TerminableDriver(Protocol):
    def terminate(self) -> None: ...

    async def close(self, *, timeout: float) -> None: ...


class _DriverAdapter(Protocol):
    driver_connection: object


_LEASE_KEY = "mkobi.dashboard_query.acquisition_lease"
_acquisition_owner: ContextVar["DashboardQuerySessionOwnership | None"] = ContextVar(
    "managed_query_acquisition_owner", default=None,
)


class DashboardQuerySessionOwnership:
    """Track only this snapshot's checkout and its shared teardown deadline."""

    def __init__(self, grace_seconds: float) -> None:
        self.grace_seconds = grace_seconds
        self.teardown_started: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self.teardown_deadline: float | None = None
        self.connection: AsyncConnection | None = None
        self.raw: PoolProxiedConnection | None = None
        self.driver: object | None = None
        self.record: ConnectionPoolEntry | None = None
        self.adapter: DBAPIConnection | None = None
        self.lease_token: object | None = None
        self.forced = False

    def capture(
        self, record: ConnectionPoolEntry, adapter: DBAPIConnection,
        raw: PoolProxiedConnection | None = None,
    ) -> None:
        """Replace a creation lease with the exact checkout lease when promoted."""
        self.release()
        self.record, self.adapter, self.raw = record, adapter, raw
        self.driver = cast(_DriverAdapter, adapter).driver_connection
        self.lease_token = object()
        assert record.record_info is not None
        record.record_info[_LEASE_KEY] = (self, self.lease_token)

    def start_grace(self) -> float:
        """Start the one grace allowance, without extending it on later events."""
        if self.teardown_deadline is None:
            self.teardown_deadline = asyncio.get_running_loop().time() + self.grace_seconds
        return self.teardown_deadline

    def begin_teardown(self) -> None:
        """Notify the caller before directly awaiting rollback and close."""
        self.start_grace()
        if not self.teardown_started.done():
            self.teardown_started.set_result(None)

    def release(self) -> None:
        """Forget handles immediately after this session returns its checkout."""
        record = self.record
        if record is not None and record.record_info is not None:
            if record.record_info.get(_LEASE_KEY) == (self, self.lease_token):
                record.record_info.pop(_LEASE_KEY)
        self.connection = None
        self.raw = None
        self.driver = None
        self.record = None
        self.adapter = None
        self.lease_token = None

    def _owns_lease(self) -> bool:
        """Validate both the record marker and the exact physical connection."""
        record, adapter = self.record, self.adapter
        raw, driver = self.raw, self.driver
        if (
            record is None or adapter is None or driver is None or self.lease_token is None
            or record.record_info is None
            or record.record_info.get(_LEASE_KEY) != (self, self.lease_token)
            or record.dbapi_connection is not adapter
            or cast(_DriverAdapter, adapter).driver_connection is not driver
        ):
            return False
        return raw is None or (raw.is_valid and raw.driver_connection is driver)

    def _invalidate_owned(self) -> None:
        """Revoke a creation lease or hard-invalidate its exact checkout proxy."""
        if not self._owns_lease():
            return
        raw = self.raw
        # A failed constructor may leave an incomplete record. Its native driver
        # is already closed and its pool accounting unwinds in SQLAlchemy; never
        # invalidate/close/check in that record. A checked-out proxy supports
        # hard invalidation outside the greenlet without graceful-close tasks.
        if raw is not None:
            raw.invalidate(TimeoutError("Managed query connection discarded"), soft=False)
        self.release()

    def force_discard(self) -> None:
        """Discard a still-owned driver synchronously, before cancelling cleanup."""
        self.forced = True
        if self._owns_lease():
            cast(_TerminableDriver, self.driver).terminate()
            self._invalidate_owned()

    async def discard_failed_creation(self) -> None:
        """Close a failed constructor's driver within the one teardown grace."""
        if self.raw is not None or not self._owns_lease():
            return
        # Native close must finish its pending CancelRequest before transport
        # termination, or PostgreSQL can keep executing on the closed socket.
        # Notify the caller first so it never cancels this cleanup a second time.
        self.begin_teardown()
        token, driver = self.lease_token, self.driver
        deadline = self.start_grace()
        remaining = deadline - asyncio.get_running_loop().time()
        try:
            if remaining <= 0:
                raise TimeoutError("Managed query teardown grace expired")
            async with asyncio.timeout_at(deadline):
                await cast(_TerminableDriver, driver).close(timeout=remaining)
        except (Exception, asyncio.CancelledError):
            if self.lease_token is token and self._owns_lease():
                self.force_discard()
        else:
            if self.lease_token is token and self._owns_lease():
                self._invalidate_owned()


def _capture_query_connect(
    dialect: Dialect, record: ConnectionPoolEntry, cargs: list[Any], cparams: dict[str, Any],
) -> DBAPIConnection | None:
    owner = _acquisition_owner.get()
    if owner is None:
        return None
    adapter = dialect.connect(*cargs, **cparams)
    owner.capture(record, adapter)
    return adapter


def _capture_query_checkout(
    adapter: DBAPIConnection, record: ConnectionPoolEntry, raw: PoolProxiedConnection,
) -> None:
    owner = _acquisition_owner.get()
    if owner is not None:
        owner.capture(record, adapter, raw)


def _release_query_checkin(adapter: DBAPIConnection | None, record: ConnectionPoolEntry) -> None:
    marker = record.record_info.get(_LEASE_KEY) if record.record_info is not None else None
    if isinstance(marker, tuple) and len(marker) == 2:
        owner, token = marker
        if isinstance(owner, DashboardQuerySessionOwnership) and owner.lease_token is token:
            if owner.record is record:
                owner.release()


def register_dashboard_query_ownership(engine: AsyncEngine) -> None:
    """Install inert unmanaged hooks once, before this engine is first used.

    Managed creation returns the adapter and skips later do_connect listeners;
    an earlier returning listener would bypass capture. Connection-creation
    customization must preserve this hook as the sole returning listener.
    """
    for name, listener in (
        ("do_connect", _capture_query_connect),
        ("checkout", _capture_query_checkout),
        ("checkin", _release_query_checkin),
    ):
        if not event.contains(engine.sync_engine, name, listener):
            event.listen(engine.sync_engine, name, listener)


async def get_async_engine() -> AsyncEngine:
    """Return initialized SQLAlchemy async engine (creates on first call).

    Returns:
        AsyncEngine: SQLAlchemy async engine for database operations.
    """
    global _engine
    if _engine is None:
        config = get_config()
        DATABASE_URL = config.DATABASE_URL

        if DATABASE_URL is None:
            raise ValueError(
                "DATABASE_URL is not configured. "
                "Set DATABASE__PASSWORD environment variable for production "
                "or ensure database password is configured for development."
            )

        # Replace postgresql:// with postgresql+asyncpg://
        if DATABASE_URL.startswith("postgresql://"):
            DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)

        logger.info("Initializing async engine for %s", DATABASE_URL.split("@")[-1])
        pool = config.database
        _engine = create_async_engine(
            DATABASE_URL,
            echo=False,
            pool_pre_ping=POOL_PRE_PING,
            pool_size=pool.pool_size,
            max_overflow=pool.max_overflow,
            pool_timeout=pool.pool_timeout,
            pool_recycle=pool.pool_recycle,
            # asyncpg takes application_name as a server runtime parameter,
            # not a top-level connect() keyword, so it must nest under
            # server_settings. Passing it flat raises TypeError at connect time.
            connect_args={"server_settings": {"application_name": pool.application_name}},
        )
        register_dashboard_query_ownership(_engine)
    return _engine


async def get_async_sessionlocal() -> async_sessionmaker[AsyncSession]:
    """Return initialized async_sessionmaker (creates on first call).

    Returns:
        async_sessionmaker: Configured factory for async sessions.
    """
    global _SessionLocal
    if _SessionLocal is None:
        engine = await get_async_engine()
        _SessionLocal = async_sessionmaker(
            autocommit=False,
            autoflush=False,
            bind=engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )
    return _SessionLocal


@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """Async context manager for database sessions.

    Creates a new async session and ensures it is closed after use. It ends no
    transaction: leaving the context closes the session but does not commit.

    Example:
        ```python
        async with get_session() as db:
            result = await db.execute(select(User))
        ```

    Yields:
        AsyncSession: SQLAlchemy async session.
    """
    SessionLocal = await get_async_sessionlocal()
    async with SessionLocal() as db:
        yield db


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Generator for async sessions to be used in FastAPI dependencies.

    Yields:
        AsyncSession: SQLAlchemy async session.
    """
    async with get_session() as db:
        yield db


@asynccontextmanager
async def get_dashboard_query_session(
    ownership: DashboardQuerySessionOwnership | None = None,
) -> AsyncGenerator[AsyncSession, None]:
    """Yield a fresh REPEATABLE READ snapshot and directly finish its teardown.

    Isolation is set before the first SQL statement and only for this checkout.
    The managed caller owns the task and one shared teardown grace. Retained
    proxies permit synchronous discard before interrupting pending cleanup;
    other sessions and the engine's isolation/pool configuration are untouched.
    """
    SessionLocal = await get_async_sessionlocal()
    db = SessionLocal()
    try:
        token = _acquisition_owner.set(ownership)
        try:
            try:
                connection = await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            finally:
                _acquisition_owner.reset(token)
        except BaseException:
            # Constructor failure may already have restored pool accounting
            # while leaving its newly created adapter open. Start exact-lease
            # cleanup here, even if the caller has not entered grace handling.
            if ownership is not None and ownership.raw is None:
                await ownership.discard_failed_creation()
            raise
        if ownership is not None:
            ownership.connection = connection
        yield db
    finally:
        if ownership is not None:
            ownership.begin_teardown()
        try:
            try:
                await db.rollback()
                if ownership is not None:
                    ownership.release()
            finally:
                if ownership is None or not ownership.forced:
                    await db.close()
        except BaseException:
            if ownership is not None and ownership.forced:
                # The interrupted async/greenlet operation has now unwound.
                # Owned proxies were already discarded, so only bookkeeping
                # remains; never retry asynchronous close after forced expiry.
                db.sync_session.invalidate()
            raise
        finally:
            if ownership is not None:
                ownership.release()


async def init_db() -> None:
    """Create all tables defined in the models.

    Note:
        In production, it is preferable to use migrations (e.g., Alembic)
        instead of automatic table creation.
    """
    logger.info("Initializing database tables...")
    engine = await get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables initialized.")


async def drop_db() -> None:
    """Drop all tables defined in the models.

    Warning:
        Destructive operation! Use only for tests
        or when completely reinitializing the database.
    """
    logger.warning("Dropping all database tables!")
    engine = await get_async_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


async def dispose_engine() -> None:
    """Dispose the global database engine on application shutdown.

    This function safely disposes the async engine connection pool,
    releasing all database connections. Safe to call multiple times.
    """
    global _engine
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        logger.info("Database engine disposed cleanly")
