"""Factory for FastAPI application.

This module provides the create_app() function to create
a FastAPI instance using the factory pattern.
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

from mkobi.api import routes
from mkobi.api.deps import require_admin_role
from mkobi.config import get_config
from mkobi.core.logging_config import setup_logging
from mkobi.core.redis_client import get_async_redis_client, close_async_redis_client
from mkobi.core.reconciler_lease import (
    DEFAULT_LEASE_TTL_SECONDS,
    ReconcilerLease,
    ReconcilerStatus,
)
from mkobi.models.enums import EnvironmentEnum, LeaseAcquisitionResult, ReconcilerLeaseState
from mkobi.db.session import get_session
from mkobi.db.starter import (
    DatabaseStarter,
    DatabaseStarterConfig,
    DatabaseNotFoundError,
    SchemaNotFoundError,
)
from mkobi.workers.data_worker import start_stale_processing_cleanup_task
from mkobi.db.session import dispose_engine

# Get configuration and setup logging
config = get_config()
setup_logging(
    log_level=config.log_level,
    log_file=config.log_file,
    json_logging=config.logging.json_logging,
)

logger = logging.getLogger(__name__)


def build_security_headers() -> dict[str, str]:
    """Return the baseline security headers stamped on every response.

    The single definition both the ``SecurityHeadersMiddleware`` and the
    unhandled-500 handler in ``mkobi.utils.exceptions`` read. The middleware
    adds the two production-only headers (HSTS and CSP) on top; the three
    returned here apply in every environment, so an unhandled 500 that never
    traverses the middleware still carries them (SECB-3).

    Returns:
        dict[str, str]: Header name to value for the environment-independent set.
    """
    return {
        "X-Content-Type-Options": "nosniff",
        "X-XSS-Protection": "1; mode=block",
        "Referrer-Policy": "strict-origin-when-cross-origin",
    }


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Middleware to add security headers to all responses.

    Sets security headers at the application layer. Nginx proxies handle X-Frame-Options
    (SAMEORIGIN for iframe compatibility during Dash migration) and other baseline headers.

    Headers include:
    - X-Content-Type-Options: Prevents MIME type sniffing (all environments)
    - X-XSS-Protection: Enables browser XSS filter (all environments)
    - Referrer-Policy: Controls referrer information (all environments)
    - Strict-Transport-Security: Enforces HTTPS connections (HSTS) - production only
    - Content-Security-Policy: Prevents XSS and injection attacks (CSP) - production only
    """

    async def dispatch(self, request: Request, call_next: Any) -> Any:
        """Add security headers to response.

        Args:
            request: The incoming HTTP request.
            call_next: The next handler in the middleware chain.

        Returns:
            Response with security headers added.
        """
        response = await call_next(request)
        for header_name, header_value in build_security_headers().items():
            response.headers[header_name] = header_value

        config = get_config()
        if config.environment == EnvironmentEnum.PRODUCTION:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
            response.headers["Content-Security-Policy"] = "default-src 'self'"

        return response


def _terminate_process() -> None:
    """Terminate the process after a failed startup, bypassing cleanup handlers.

    A failed startup must not merely unwind the lifespan coroutine: uvicorn
    treats the resulting exception as a signal to restart the worker in-process,
    so the process acquires the lease, fails again, and loops forever without
    ever becoming healthy or reporting why. A non-zero process exit is what
    actually stops a container restart policy from respawning the worker.

    ``os._exit`` is deliberate over ``sys.exit``: ``sys.exit`` raises
    ``SystemExit``, which uvicorn's own loop can catch and turn back into a
    restart, and it would run this process's ``finally``/``atexit`` handlers a
    second time. ``os._exit`` terminates immediately with the given status. The
    lifespan's fail-isolated teardown has already run by the time this is
    called, so no resource is left unreleased by the abrupt exit.
    """
    os._exit(1)


@asynccontextmanager
async def lifespan(app: FastAPI) -> Any:
    """Application lifecycle manager.
    
    Handles startup and shutdown events with proper error handling.
    Logs all errors with context and ensures clean shutdown on startup failure.
    """
    config = get_config()
    starter_config = DatabaseStarterConfig(
        env=config.environment,
        main_database_url=config.DATABASE_URL,
        test_database_url=config.TEST_DATABASE_URL,
        test_admin_database_url=config.TEST_ADMIN_DATABASE_URL,
        auto_migrate=config.auto_migrate,
        migration_script_path=config.migration_script_path,
        alembic_ini_path=config.alembic_ini_path,
        recreate_test_db=config.recreate_test_db,
        logs_retention_days=config.logs_retention_days,
    )
    starter = DatabaseStarter(starter_config)

    # Shared observable state for the stale-processing reconciler. Published on
    # /health/detailed so a loop that has died is distinguishable from an idle
    # one.
    reconciler_status = ReconcilerStatus()
    app.state.reconciler_status = reconciler_status

    # One lease per process. The lease borrows the process-wide shared Redis
    # client (it does not own it and never closes it - see the teardown below).
    # The TTL is bounded by a third of the configured sweep interval, so a dead
    # holder is replaced within one interval.
    lease: ReconcilerLease | None = None

    # Background task for stale processing cleanup
    cleanup_task: asyncio.Task[None] | None = None

    # Set only by the startup-failure arms below. The terminal exit is taken
    # after the fail-isolated ``finally`` has run, never inside it: an exit
    # before the teardown (or inside an arm that a teardown step could skip)
    # would restore the bug commit b646ef1 fixed, where one failing release
    # skipped the rest.
    startup_failed = False

    try:
        logger.info("Initializing application...")
        await starter.startup()
        logger.info("Application initialized successfully")

        lease = ReconcilerLease(
            get_async_redis_client(), ttl_seconds=min(DEFAULT_LEASE_TTL_SECONDS, config.stale_processing_cleanup_interval_seconds // 3)
        )

        # Elect the reconciler holder at boot. The boot path never raises on
        # lease trouble - an unreachable Redis still boots (fail open). The
        # orphan reclamation is NOT run here: it rides the lease-guarded periodic
        # loop below, so a stranded row recovers on a tick rather than waiting
        # for a restart. Acquiring here still seeds ``holding`` so the loop does
        # not have to re-elect on its first tick.
        boot_outcome = await lease.acquire()
        if boot_outcome == LeaseAcquisitionResult.ACQUIRED:
            reconciler_status.lease_state = ReconcilerLeaseState.HOLDER
            logger.info("This replica holds the reconciler lease")
        elif boot_outcome == LeaseAcquisitionResult.NOT_ACQUIRED:
            reconciler_status.lease_state = ReconcilerLeaseState.NOT_HOLDER
            logger.info(
                "Another replica holds the reconciler lease; this replica will not sweep"
            )
        else:
            reconciler_status.lease_state = ReconcilerLeaseState.UNPROTECTED
            logger.critical(
                "Reconciler lease unreachable at startup; will sweep unprotected"
            )

        # Start background cleanup task for stale processing logs
        cleanup_task = asyncio.create_task(
            start_stale_processing_cleanup_task(
                interval_seconds=config.stale_processing_cleanup_interval_seconds,
                timeout_minutes=config.stale_processing_timeout_minutes,
                lease=lease,
                status=reconciler_status,
            )
        )
        logger.info("Started stale processing cleanup background task")

        yield
    except DatabaseNotFoundError as e:
        logger.error("Database not found: %s", e)
        startup_failed = True
        raise
    except SchemaNotFoundError as e:
        logger.error("Database schema not initialized: %s", e)
        startup_failed = True
        raise
    except Exception as e:
        logger.error("Failed to initialize application: %s", e, exc_info=True)
        startup_failed = True
        raise
    finally:
        logger.info("Shutting down application...")

        # Every teardown step below runs to completion even if an earlier one
        # fails: a single failure must not skip the remaining releases. Each
        # step is wrapped and logged, never swallowed silently.

        # Cancel background cleanup task
        if cleanup_task is not None and not cleanup_task.done():
            cleanup_task.cancel()
            try:
                await cleanup_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning("Cleanup task raised during shutdown: %s", e)
            logger.info("Stale processing cleanup task cancelled")

        # Best-effort, owner-checked lease release so a restart does not wait a
        # full TTL. The lease borrows the process-wide shared Redis client and
        # does not close it: that client is closed exactly once by
        # ``close_async_redis_client`` below, which owns its lifecycle. Closing
        # it here would evict the pooled connections every later request depends
        # on.
        if lease is not None:
            try:
                released = await lease.release()
                if released:
                    logger.info("Released reconciler lease")
            except Exception as e:
                logger.warning("Failed to release reconciler lease: %s", e)

        # Dispose the main application engine
        try:
            await dispose_engine()
        except Exception as e:
            logger.warning("Failed to dispose database engine: %s", e)

        # Close the process-wide shared Redis client and discard its cache entry
        # so a future startup can build a fresh one. This is its own step: a
        # failure here must not skip the starter shutdown below.
        try:
            await close_async_redis_client()
        except Exception as e:
            logger.warning("Failed to close shared Redis client: %s", e)

        try:
            await starter.shutdown()
        except Exception as e:
            logger.warning("Failed to shut down database starter: %s", e)

        # The fail-isolated teardown above has completed. Only now, on the
        # startup-failure path, do we terminate the process so a restart policy
        # cannot respawn a worker that will fail identically forever. This sits
        # at the end of the ``finally`` block - after every teardown step, never
        # between them - so a failing release cannot skip the remaining steps
        # before the exit (the property commit b646ef1 established). On a normal
        # shutdown ``startup_failed`` is False and the context manager exits
        # normally.
        if startup_failed:
            logger.critical("Startup failed after teardown; terminating the process")
            _terminate_process()


def create_app() -> FastAPI:
    """Creates and configures the FastAPI application.

    Creates a FastAPI instance using the factory pattern,
    configures middleware, error handlers, and registers routes.

    Returns:
        FastAPI: Configured FastAPI application.
    """
    # Create application
    config = get_config()

    # Validate JWT secret key is configured
    if not config.jwt.secret_key:
        logger.error("JWT secret key is not configured. Set JWT__SECRET_KEY environment variable.")
        raise ValueError("JWT_SECRET_KEY must be set")

    # Validate CORS configuration for production
    if config.environment == EnvironmentEnum.PRODUCTION:
        if not config.cors_origins:
            logger.error("CORS origins must be set in production environment")
            raise ValueError("CORS origins must be configured for production")

    # The three document URLs are gated together in the production tier. They
    # share one condition so the machine-readable /openapi.json cannot be left
    # served while /docs and /redoc are closed. In the shipped production
    # topology this is defence in depth only: nginx proxies /api and the health
    # paths, and serves the SPA for everything else, so it never asks the
    # application for these paths (hand-over HO-4).
    documents_enabled = config.environment != EnvironmentEnum.PRODUCTION

    # Slash handling runs ahead of route resolution and therefore ahead of every
    # Depends. With the default (True), a declared path ending in "/" requested
    # without its slash answers an anonymous 307 before any credential is
    # examined, which is an existence oracle over the four collection paths
    # (EB-4 / EXT-006). Disabling it makes the no-slash variant 404 instead. It
    # must be set here, on the application router: the redirect is decided by the
    # top-level router on the full path, so the per-router redirect_slashes flags
    # elsewhere cannot suppress it (phase 08's D-08-7 deletes those; the ones in
    # this tree are inert for this direction and left untouched). Re-declaring
    # the four routes on "" would only move the oracle to the slash direction.
    application = FastAPI(
        title=config.app.name,
        description="BI Dashboard System API",
        version=config.app.version,
        debug=config.debug,
        docs_url="/docs" if documents_enabled else None,
        redoc_url="/redoc" if documents_enabled else None,
        openapi_url="/openapi.json" if documents_enabled else None,
        redirect_slashes=False,
        lifespan=lifespan,
    )

    # Configure CORS middleware
    logger.info("Configuring CORS with allowed origins: %s", config.cors_origins)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "PATCH"],
        allow_headers=["Authorization", "Content-Type", "Accept"],
    )

    # Configure GZip middleware
    application.add_middleware(
        GZipMiddleware,
        minimum_size=1000,
    )

    # Configure security headers middleware
    application.add_middleware(SecurityHeadersMiddleware)

    # Register routers with /api/v1 prefix
    application.include_router(routes.auth.router, prefix="/api/v1")
    application.include_router(routes.users.router, prefix="/api/v1")
    application.include_router(routes.dashboards.router, prefix="/api/v1")
    application.include_router(routes.graphs.router, prefix="/api/v1")
    application.include_router(routes.layouts.router, prefix="/api/v1")
    application.include_router(routes.upload.router, prefix="/api/v1")
    application.include_router(routes.data.router, prefix="/api/v1")
    application.include_router(routes.client_errors.router, prefix="/api/v1")
    application.include_router(routes.processing_configs.router, prefix="/api/v1")
    application.include_router(routes.processing_logs.router, prefix="/api/v1")
    application.include_router(routes.admin.router, prefix="/api/v1")

    @application.get("/health", tags=["health"])
    async def health_check() -> Response:
        """Application health check endpoint.

        Verifies database connectivity by executing a simple query.
        Returns 503 if database is not accessible.
        """
        try:
            # Quick DB connectivity check
            async with get_session() as db:
                await db.execute(text("SELECT 1"))
            return JSONResponse(
                content={"status": "healthy", "database": "connected"}
            )
        except Exception as e:
            logger.error("Health check failed: %s", e)
            return JSONResponse(
                status_code=503,
                content={"status": "unhealthy", "database": "disconnected"},
            )

    @application.get("/health/detailed", tags=["health"])
    async def detailed_health_check(
        request: Request,
        _admin: Any = Depends(require_admin_role),
    ) -> dict[str, Any]:
        """Detailed health check with component status. Administrator only.

        Checks database connectivity and returns per-component status. The body
        is reduced to non-sensitive signals: no absolute filesystem path and no
        raw driver exception text (an unhandled connection error would otherwise
        disclose the host, port and database URL). The component structure and
        the operationally useful counters are kept.
        """
        health_status: dict[str, Any] = {
            "status": "healthy",
            "components": {},
        }

        components: dict[str, Any] = {}

        # Check database connectivity
        try:
            async with get_session() as db:
                await db.execute(text("SELECT 1"))
            components["database"] = {
                "status": "connected",
                "type": "postgresql",
            }
        except Exception as e:
            # Log the driver text server-side; never echo it in the body. It can
            # carry the host, port and connection string.
            logger.error("Database health check failed: %s", e)
            health_status["status"] = "unhealthy"
            components["database"] = {
                "status": "disconnected",
                "type": "postgresql",
            }

        # Check if static files are mounted. The path and the verdict come from
        # the one helper the mount itself uses, so this component can never
        # report a directory the mount does not serve (ART-007). The absolute
        # path is not disclosed; only the servability verdict.
        _bundle_dir, bundle_available = resolve_frontend_bundle()
        components["static_files"] = {
            "status": "available" if bundle_available else "unavailable",
        }

        # Check Redis connectivity. Redis is a hard dependency of every
        # authenticated request (revocation reads fail closed), so its outage has
        # to be observable - but it must never move the overall status or the
        # status code. /health stays database-only, and the anonymous /health
        # body must not grow a Redis key (DP-1, 2026-10-03; DP-2 closed). The
        # client is the process-wide shared one, so this check must NOT close it:
        # closing it here would evict the pooled connections every later request
        # depends on. It is closed once at lifespan teardown instead.
        try:
            await get_async_redis_client().ping()
            components["redis"] = {
                "status": "connected",
                "type": "redis",
            }
        except Exception as e:
            # warning, not error: Redis is degraded here, not a hard dependency
            # failure like the database. The asymmetry is deliberate. The driver
            # text stays in the log, not the body.
            logger.warning("Redis health check failed: %s", e)
            components["redis"] = {
                "status": "disconnected",
                "type": "redis",
            }

        # Report the stale-processing reconciler's liveness and lease state. A
        # dead loop is visible here as a frozen last_success_at; a Redis outage is
        # visible as lease_state "unprotected". This component never changes the
        # overall status - the production healthcheck and nginx gate on /health,
        # which must keep meaning "database reachable".
        status_snapshot = getattr(request.app.state, "reconciler_status", None)
        if status_snapshot is None:
            components["stale_processing_reconciler"] = {
                "status": "not_started",
                "lease_state": ReconcilerLeaseState.UNKNOWN.value,
                "last_success_at": None,
            }
        else:
            last_success = status_snapshot.last_success_at
            components["stale_processing_reconciler"] = {
                "status": "ok" if last_success is not None else "starting",
                "lease_state": status_snapshot.lease_state.value,
                "last_success_at": last_success.isoformat() if last_success is not None else None,
                "last_swept_count": status_snapshot.last_swept_count,
                "sweep_count": status_snapshot.sweep_count,
                "unprotected_ticks": status_snapshot.unprotected_ticks,
            }

        health_status["components"] = components
        return health_status

    # Root endpoint: API identification, documented in
    # docs/05-health/health-api.md §3. Registered before the SPA mount so the
    # exact "/" path returns JSON regardless of bundle presence; the mount
    # still serves client-side deep links (e.g. /dashboards/42).
    @application.get("/", tags=["health"])
    async def root() -> dict[str, str]:
        """Return basic API identification information.

        Returns:
            dict[str, str]: API name, status, and resolved version.
        """
        return {
            "message": "BI Dashboard API",
            "status": "active",
            "version": config.app.version,
        }

    # Register exception handlers before static files
    from mkobi.utils.exceptions import add_exception_handlers
    add_exception_handlers(application)

    # Setup static files for React SPA (after all health endpoints)
    _setup_static_files(application)

    return application


def resolve_frontend_bundle() -> tuple[Path, bool]:
    """Resolve the configured SPA bundle directory and its servability.

    The single source of truth for where the built frontend lives and whether it
    can be served. The directory is the configured ``FRONTEND__DIST_DIR``
    (default ``frontend/dist``) resolved to an absolute path, so the reported
    location is meaningful regardless of the process working directory. The
    bundle is servable only when the directory exists *and* carries an
    ``index.html``, which is exactly the condition the catch-all mount below
    requires.

    Both the mount in :func:`_setup_static_files` and the ``static_files``
    component of ``/health/detailed`` call this one helper, so the route table
    and the health verdict cannot drift apart (ART-007).

    Returns:
        tuple[Path, bool]: The resolved bundle directory and whether it is
            servable.
    """
    static_dir = Path(get_config().frontend.dist_dir).resolve()
    index_path = static_dir / "index.html"
    return static_dir, static_dir.is_dir() and index_path.is_file()


def _setup_static_files(application: FastAPI) -> None:
    """Sets up static file serving for React SPA.

    Mounts static files from the configured frontend bundle with SPA fallback
    enabled, but only when the shared bundle predicate reports the bundle
    servable. Uses custom SPAStaticFiles class to serve index.html for
    non-existent paths, enabling proper client-side routing for the React
    application.
    """
    from starlette.staticfiles import StaticFiles as BaseStaticFiles
    from starlette.responses import FileResponse
    from starlette.exceptions import HTTPException
    from mkobi.utils.exceptions import NotFoundException

    static_dir, bundle_available = resolve_frontend_bundle()
    index_path = static_dir / "index.html"

    # Only register static files and SPA fallback when the shared predicate
    # reports the bundle servable - the same predicate /health/detailed reports.
    if bundle_available:
        logger.info("Mounting static files from %s", static_dir)

        # Top-level path segments the client-side router (frontend/src/app/routes.tsx)
        # owns. Real files are served from disk before this list is consulted, so it
        # enumerates route segments only, never asset prefixes (`/assets/*`,
        # `/favicon.svg`). Paths in StaticFiles context arrive without a leading slash.
        SPA_TOP_LEVEL_SEGMENTS = frozenset(
            {"login", "register", "dashboards", "dashboard", "admin", "profile"}
        )

        # Custom StaticFiles that falls back to index.html for SPA-owned paths.
        class SPAStaticFiles(BaseStaticFiles):
            """StaticFiles subclass that serves index.html for SPA-owned paths.

            This enables proper SPA routing where the React router handles
            client-side navigation after the initial index.html is served.

            Real files are served first. The SPA shell is reserved for paths
            whose first segment the client router owns; API paths and any other
            undeclared path answer an RFC 7807 404 instead.
            """

            async def get_response(self, path: str, scope: dict[str, Any]) -> Any:
                """Override to serve index.html for SPA-owned paths.

                Args:
                    path: Requested file path (no leading slash in StaticFiles).
                    scope: ASGI scope dictionary.

                Returns:
                    Response for the requested path or index.html for SPA routes.

                Raises:
                    NotFoundException: For API paths and undeclared non-file paths.
                """
                first_segment = path.split("/", 1)[0]

                # Segment-aware API guard: `api` must be a full first segment, so
                # `/api` and `/api/v1/...` are API while `/apifoo` is not.
                if first_segment == "api":
                    raise NotFoundException()

                try:
                    return await super().get_response(path, scope)
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
                    # File not found: serve the SPA shell only for SPA-owned
                    # segments; every other undeclared path is a real 404.
                    if first_segment in SPA_TOP_LEVEL_SEGMENTS:
                        return FileResponse(str(index_path))
                    raise NotFoundException() from None

        application.mount(
            "/",
            SPAStaticFiles(directory=str(static_dir), html=True),
            name="static",
        )
    else:
        logger.warning(
            "Static directory '%s' not found or missing index.html. "
            "React SPA will not be served. Run 'cd frontend && npm run build' first.",
            static_dir,
        )
