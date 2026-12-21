"""Factory for FastAPI application.

This module provides the create_app() function to create
a FastAPI instance using the factory pattern.
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from sqlalchemy import text
from starlette.status import HTTP_503_SERVICE_UNAVAILABLE

from mkobi.api import routes
from mkobi.api.deps import require_admin_role
from mkobi.api.multipart_spool_slots import (
    install as install_multipart_spool_slots,
    limiter_for as multipart_spool_limiter_for,
)
from mkobi.config import get_config
from mkobi.core.logging_config import setup_logging
from mkobi.core.operational_metrics import (
    configure_process_metrics,
    start_process_metrics_server,
)
from mkobi.core.reconciler_lease import (
    DEFAULT_LEASE_TTL_SECONDS,
    ReconcilerHeartbeatRead,
    ReconcilerLease,
    ReconcilerStatus,
    read_reconciler_heartbeat,
)
from mkobi.core.redis_client import close_async_redis_client, get_async_redis_client
from mkobi.core.request_body_admission import RequestBodyAdmissionMiddleware
from mkobi.core.request_duration import RequestDurationMiddleware
from mkobi.core.security_headers import SecurityHeadersMiddleware
from mkobi.core.temp_password_store import (
    DEFAULT_EXPIRY_CLEANUP_INTERVAL_SECONDS,
    TempPasswordStore,
)
from mkobi.db.session import dispose_engine, get_session
from mkobi.db.starter import (
    DatabaseNotFoundError,
    DatabaseStarter,
    DatabaseStarterConfig,
    SchemaNotFoundError,
)
from mkobi.models.enums import (
    EnvironmentEnum,
    ErrorCode,
    HealthStatus,
    LeaseAcquisitionResult,
    ReconcilerLeaseState,
)
from mkobi.models.error_response import ErrorResponse
from mkobi.utils import staging_capacity
from mkobi.utils.exceptions import get_error_title
from mkobi.workers.data_worker import start_stale_processing_cleanup_task

# Get configuration and setup logging
config = get_config()
setup_logging(
    log_level=config.log_level,
    log_file=config.log_file,
    json_logging=config.logging.json_logging,
    revision=config.app.revision,
    file_max_bytes=config.logging.file_max_bytes,
    file_backup_count=config.logging.file_backup_count,
)
configure_process_metrics(config.app.revision)

logger = logging.getLogger(__name__)

# The mounted prefix every API router shares. Declared once so the eleven
# registrations below cannot drift apart; the frontend default
# (frontend/src/shared/config/env.ts) is checked against this value by the
# cross-language parity test in env.test.ts (CFG-113).
API_PREFIX: Final[str] = "/api/v1"

# Top-level path segments the client-side router owns. This is the published
# SPA fallback vocabulary: real files are served from disk before it is
# consulted, so it enumerates route segments only, never asset prefixes
# (`/assets/*`, `/favicon.svg`). Its counterpart is the route declaration in
# `frontend/src/app/routes.tsx`; the offline ``offline.spa-route-segments``
# guard in ``.ai/tools/config_check.py`` compares the two, so a declared deep
# link cannot silently start 404ing. Paths in StaticFiles context arrive
# without a leading slash.
SPA_TOP_LEVEL_SEGMENTS: Final[frozenset[str]] = frozenset({
    "login",
    "register",
    "dashboards",
    "dashboard",
    "admin",
    "profile",
})


def _terminate_process() -> None:
    """Terminate the process after a failed startup, bypassing cleanup handlers.

    The production image runs a single Uvicorn process (the ``prod`` CMD has no
    ``--workers``), and the default Compose app service declares
    ``restart: "no"``, so a non-zero exit is a terminal failed deployment rather
    than a respawn loop. The development override keeps ``--reload`` together
    with ``restart: unless-stopped``. uvicorn 0.49.0 already treats an uncaught
    lifespan startup failure as terminal when ``workers == 1`` and reload is
    disabled: it logs ``Application startup failed. Exiting.`` and exits with
    its startup-failure code. This explicit exit takes the same non-zero path
    after the lifespan's fail-isolated teardown has completed, so the failure
    is visible to Compose and to the operator who corrects the configuration
    and starts the deployment again.

    ``os._exit`` is deliberate over ``sys.exit``: ``sys.exit`` raises
    ``SystemExit``, which uvicorn's lifespan loop catches as another startup
    failure, and it would run this process's ``finally``/``atexit`` handlers a
    second time. ``os._exit`` terminates immediately with the given status. The
    teardown has already released the database engine, Redis client, reconciler
    lease and database starter by the time this is called, so no resource is
    left unreleased by the abrupt exit.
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

    # One delegated-credential store per process. The plaintext of a temporary
    # password lives in this process's memory only (the store's holder); Redis
    # carries an opaque locator. A handle minted here is therefore unreadable by
    # any other process, which is why a deployed topology must run a single API
    # issuer before credential delivery is enabled.
    temp_password_store: TempPasswordStore | None = None
    temp_password_cleanup: asyncio.Task[None] | None = None

    # Set only by the startup-failure arms below. The terminal exit is taken
    # after the fail-isolated ``finally`` has run, never inside it: an exit
    # before the teardown (or inside an arm that a teardown step could skip)
    # would restore the bug commit b646ef1 fixed, where one failing release
    # skipped the rest.
    startup_failed = False

    # Internal process-metrics listener (bounded stdlib exposition, container
    # network only). The test tier never binds a port; no host port is
    # published and nginx has no route to it.
    metrics_server: asyncio.Server | None = None

    try:
        logger.info("Initializing application...")
        await starter.startup()

        if config.environment != EnvironmentEnum.TEST:
            try:
                metrics_server = await start_process_metrics_server()
            except OSError as exc:
                logger.warning(
                    "Process metrics listener unavailable: %s",
                    type(exc).__name__,
                )

        # Rewrite the shared artefact-byte counter from the filesystem before the
        # first admission can run. The walk runs in a worker thread, outside the
        # volume lock, and its failure is isolated: a busy lock or an I/O fault
        # records a probe failure and leaves the additive guard degraded to the
        # free-space reserve, never aborting startup.
        try:
            await asyncio.to_thread(
                staging_capacity.ensure_staged_baseline,
                config.upload.temp_dir,
                config,
                entry_budget=staging_capacity.walk_entry_budget(config),
                seconds_budget=staging_capacity.WALK_SECONDS_BUDGET,
            )
        except (staging_capacity.VolumeLockTimeout, OSError):
            staging_capacity.record_budget_probe_failure()
            logger.error(
                "Staged-byte baseline walk failed at startup; continuing on the "
                "free-space reserve",
                exc_info=True,
            )
        logger.info("Application initialized successfully")

        # Constructed once per process and published on application state so the
        # dependency returns this exact instance instead of building a holder per
        # request. Nothing is read from Redis here; the expiry sweep only walks
        # this process's own memory.
        temp_password_store = TempPasswordStore(
            redis_client=get_async_redis_client(),
            ttl_seconds=config.temp_password_ttl_seconds,
        )
        app.state.temp_password_store = temp_password_store
        temp_password_cleanup = asyncio.create_task(
            temp_password_store.holder.run_expiry_cleanup(
                DEFAULT_EXPIRY_CLEANUP_INTERVAL_SECONDS
            )
        )
        logger.info("Started temporary credential expiry cleanup task")

        lease = ReconcilerLease(
            get_async_redis_client(),
            ttl_seconds=min(
                DEFAULT_LEASE_TTL_SECONDS,
                config.stale_processing_cleanup_interval_seconds // 3,
            ),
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

        if metrics_server is not None:
            try:
                metrics_server.close()
                await metrics_server.wait_closed()
            except Exception as e:
                logger.warning("Failed to close process metrics listener: %s", e)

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

        # Stop the delegated-credential expiry sweep. Access is expiry-checked on
        # its own, so this only ends the periodic memory bound.
        if temp_password_cleanup is not None and not temp_password_cleanup.done():
            temp_password_cleanup.cancel()
            try:
                await temp_password_cleanup
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(
                    "Temporary credential cleanup task raised during shutdown: %s", e
                )
            logger.info("Temporary credential expiry cleanup task cancelled")

        # Outstanding delegated credentials die with the process. Their Redis
        # locators survive until the TTL elapses, but no local plaintext remains
        # for a claim to return, so such a handle answers "not found".
        if temp_password_store is not None:
            discarded = temp_password_store.holder.clear()
            app.state.temp_password_store = None
            if discarded:
                logger.info(
                    "Discarded %d outstanding temporary credential(s) at shutdown",
                    discarded,
                )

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
        # startup-failure path, do we take the terminal exit. The default
        # production Compose app service is ``restart: "no"``, so a failed
        # start stays a failed deployment until an operator corrects the
        # configuration; the development override keeps ``--reload`` with
        # ``unless-stopped``. This sits at the end of the ``finally`` block -
        # after every teardown step, never between them - so a failing release
        # cannot skip the remaining steps before the exit (the property commit
        # b646ef1 established). On a normal shutdown ``startup_failed`` is
        # False and the context manager exits normally.
        if startup_failed:
            logger.critical("Startup failed after teardown; terminating the process")
            _terminate_process()


def _build_reconciler_heartbeat_component(
    read: ReconcilerHeartbeatRead,
) -> dict[str, Any]:
    """Shape the aggregate heartbeat for the detailed health body.

    The aggregate is a deployment-wide signal read from Redis and bound to the
    replica that currently owns the lease. It is published *beside* the local
    per-replica ``stale_processing_reconciler`` component, never instead of it:
    on a Redis outage the caller keeps its own replica diagnostics and this
    component reports ``unavailable`` rather than fabricating a healthy state.

    Args:
        read: The ownership-bound heartbeat read.

    Returns:
        dict[str, Any]: The ``reconciler_heartbeat`` component.
    """
    age_seconds: float | None = None
    if read.written_at is not None:
        age_seconds = round((datetime.now(UTC) - read.written_at).total_seconds(), 3)
    return {
        "status": read.state.value,
        "holder_id": read.holder_id,
        "written_at": (
            read.written_at.isoformat() if read.written_at is not None else None
        ),
        "age_seconds": age_seconds,
        "last_tick_at": (
            read.last_tick_at.isoformat() if read.last_tick_at is not None else None
        ),
        "last_success_at": (
            read.last_success_at.isoformat()
            if read.last_success_at is not None
            else None
        ),
        "operations": {
            outcome.operation.value: {
                "ok": outcome.ok,
                "count": outcome.count,
                "failed_count": outcome.failed_count,
                "observed_at": outcome.observed_at.isoformat(),
                "error_category": outcome.error_category,
            }
            for outcome in read.operations.values()
        },
    }


def create_app() -> FastAPI:
    """Creates and configures the FastAPI application.

    Creates a FastAPI instance using the factory pattern,
    configures middleware, error handlers, and registers routes.

    Returns:
        FastAPI: Configured FastAPI application.
    """
    # Create application
    config = get_config()
    configure_process_metrics(config.app.revision)

    # Validate JWT secret key is configured
    if not config.jwt.secret_key:
        logger.error(
            "JWT secret key is not configured. Set JWT__SECRET_KEY environment variable."
        )
        raise ValueError("JWT_SECRET_KEY must be set")

    # Refuse an empty CORS origin list in every guarded tier. The predicate is
    # the same one the Settings validators use, so staging cannot drift below
    # production for this posture rule (CFG-202).
    if config.requires_production_guards and not config.cors_origins:
        logger.error(
            "CORS origins must be set in %s environment",
            config.environment.value,
        )
        raise ValueError(
            f"CORS origins must be configured for {config.environment.value}"
        )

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

    # One multipart parser-slot limiter per process, sized from the same count
    # the startup capacity check sized the spool from, so the declared and the
    # enforced number are one number. FastAPI reads a multipart body inside the
    # generated route handler -- before the endpoint and before any Depends --
    # so the bound cannot live in the handler; the guarded route class on the two
    # multipart admissions takes it before the body is parsed
    # (``mkobi.api.multipart_spool_slots``). It bounds concurrent parsers only:
    # the pre-parse byte ceiling for one body belongs to plan 10.
    install_multipart_spool_slots(application, config.upload.spool_parser_slots)

    # Bound the anonymous body routes before FastAPI parses them. This is
    # registered before the CORS/GZip/SecurityHeaders layers because Starlette
    # inserts each new middleware at the front, so the runtime order is
    # SecurityHeaders -> GZip -> CORS -> admission -> ExceptionMiddleware ->
    # router: the 413 this produces still gets the security and CORS layers.
    # The middleware renders its own RFC 9457 document because it sits outside
    # ExceptionMiddleware and cannot raise AppException.
    application.add_middleware(RequestBodyAdmissionMiddleware, api_prefix=API_PREFIX)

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

    # Measure every request by route template and status. Registered last so it
    # is the outermost user middleware and records the status the client finally
    # receives, including the error layer's 500. It never logs the path, query
    # string, headers, body, credentials or a user-supplied identifier.
    application.add_middleware(RequestDurationMiddleware)

    # Register routers under the shared API prefix (declared once above).
    application.include_router(routes.auth.router, prefix=API_PREFIX)
    application.include_router(routes.users.router, prefix=API_PREFIX)
    application.include_router(routes.dashboards.router, prefix=API_PREFIX)
    application.include_router(routes.ingestion_batches.router, prefix=API_PREFIX)
    application.include_router(routes.dashboard_queries.router, prefix=API_PREFIX)
    application.include_router(routes.client_errors.router, prefix=API_PREFIX)
    application.include_router(routes.admin.router, prefix=API_PREFIX)

    @application.get("/health", tags=["health"])
    async def health_check() -> Response:
        """Application health check endpoint.

        Verifies database connectivity by executing a simple query.
        Returns 503 if database is not accessible. The 503 body is RFC 9457
        Problem Details (``application/problem+json``) so a failed probe is
        shaped like every other error on the surface; the 200 body is
        deliberately left as the two-key liveness contract that the container
        healthcheck and nginx gate on (see docs/05-health/health-api.md 2.2).
        """
        try:
            # Quick DB connectivity check
            async with get_session() as db:
                await db.execute(text("SELECT 1"))
            return JSONResponse(
                content={
                    "status": HealthStatus.HEALTHY.value,
                    "database": HealthStatus.CONNECTED.value,
                }
            )
        except Exception as e:
            logger.error("Health check failed: %s", e)
            problem = ErrorResponse(
                type="https://api.mkobi.com/errors/service_unavailable",
                title=get_error_title(ErrorCode.SERVICE_UNAVAILABLE),
                status=HTTP_503_SERVICE_UNAVAILABLE,
                detail="Database is not reachable",
                code=ErrorCode.SERVICE_UNAVAILABLE,
            )
            return JSONResponse(
                status_code=HTTP_503_SERVICE_UNAVAILABLE,
                content=problem.model_dump(),
                media_type="application/problem+json",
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
            "status": HealthStatus.HEALTHY.value,
            # One bounded deployment identity (admin-only visibility here);
            # additive beside the pinned component set, never on /health.
            "revision": config.app.revision,
            "components": {},
        }

        components: dict[str, Any] = {}

        # Check database connectivity
        try:
            async with get_session() as db:
                await db.execute(text("SELECT 1"))
            components["database"] = {
                "status": HealthStatus.CONNECTED.value,
                "type": "postgresql",
            }
        except Exception as e:
            # Log the driver text server-side; never echo it in the body. It can
            # carry the host, port and connection string.
            logger.error("Database health check failed: %s", e)
            health_status["status"] = HealthStatus.UNHEALTHY.value
            components["database"] = {
                "status": HealthStatus.DISCONNECTED.value,
                "type": "postgresql",
            }

        # Check if the frontend bundle is servable. The path and the verdict come
        # from the one helper the fallback itself uses, so this component can
        # never report a directory the fallback does not serve (ART-007). The
        # absolute path is not disclosed; only the servability verdict.
        _bundle_dir, bundle_available = resolve_frontend_bundle()
        components["static_files"] = {
            "status": (
                HealthStatus.AVAILABLE.value
                if bundle_available
                else HealthStatus.UNAVAILABLE.value
            ),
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
                "status": HealthStatus.CONNECTED.value,
                "type": "redis",
            }
        except Exception as e:
            # warning, not error: Redis is degraded here, not a hard dependency
            # failure like the database. The asymmetry is deliberate. The driver
            # text stays in the log, not the body.
            logger.warning("Redis health check failed: %s", e)
            components["redis"] = {
                "status": HealthStatus.DISCONNECTED.value,
                "type": "redis",
            }

        # Report the stale-processing reconciler's liveness and lease state. A
        # dead loop is visible here as a frozen last_success_at; a Redis outage is
        # visible as lease_state "unprotected". This component never changes the
        # overall status - the production healthcheck and nginx gate on /health,
        # which must keep meaning "database reachable".
        #
        # The staging-capacity observation rides this same component, in its own
        # sub-record: it is process-wide state the request path overwrites on
        # every admission decision, so it is present before the reconciler has
        # started and does not need a component of its own (the component set is
        # pinned by tests and by the operator contract). It is kept apart from the
        # delivery and lock counters below: those count settlement and retirement
        # events, these describe one admission decision.
        capacity_view = staging_capacity.capacity_observation()
        capacity_component = {
            "observed_free_bytes": capacity_view.observed_free_bytes,
            "last_required_bytes": capacity_view.last_required_bytes,
            "effective_reserve_bytes": capacity_view.effective_reserve_bytes,
            "refusal_count": capacity_view.refusal_count,
            # Aggregate-budget observation (DP-10-7-v2): the shared artefact
            # counter, the configured budget, the reservation held for in-flight
            # preparation plus the file-log family, and the two budget counters.
            "staged_bytes": capacity_view.staged_bytes,
            "budget_bytes": capacity_view.budget_bytes,
            "budget_reserved_bytes": capacity_view.budget_reserved_bytes,
            "budget_refusal_count": capacity_view.budget_refusal_count,
            "budget_probe_failures": capacity_view.budget_probe_failures,
        }
        # The multipart parser-slot occupancy rides the same component, in its
        # own sibling sub-record. Like ``capacity`` it is process-wide request-
        # path state, so it is present before the reconciler has started. The
        # values are read from the very limiter the upload guard admits through
        # (the same ``limiter_for`` the routes call), so a published count can
        # never disagree with the enforced one; nothing here is sampled, the
        # peak is the high-water mark the acquisitions themselves maintain.
        spool_view = multipart_spool_limiter_for(request.app).observation()
        spool_component = {
            "slots": spool_view.slots,
            "in_use": spool_view.in_use,
            "refusals": spool_view.refusals,
            "peak_in_use": spool_view.peak_in_use,
        }
        status_snapshot = getattr(request.app.state, "reconciler_status", None)
        if status_snapshot is None:
            components["stale_processing_reconciler"] = {
                "status": HealthStatus.NOT_STARTED.value,
                "lease_state": ReconcilerLeaseState.UNKNOWN.value,
                "last_success_at": None,
                "capacity": capacity_component,
                "multipart_spool": spool_component,
            }
        else:
            last_success = status_snapshot.last_success_at
            components["stale_processing_reconciler"] = {
                "status": (
                    HealthStatus.OK.value
                    if last_success is not None
                    else HealthStatus.STARTING.value
                ),
                "lease_state": status_snapshot.lease_state.value,
                "last_success_at": last_success.isoformat()
                if last_success is not None
                else None,
                "last_swept_count": status_snapshot.last_swept_count,
                "last_failed_count": status_snapshot.last_failed_count,
                "sweep_count": status_snapshot.sweep_count,
                "unprotected_ticks": status_snapshot.unprotected_ticks,
                # The legacy-delivery settlement totals. They are published on
                # this same component and never folded into ``last_swept_count``
                # or ``sweep_count``: a settled row is its own lifecycle event,
                # not an item the age sweep disposed of.
                "settled_count": status_snapshot.settled_count,
                "terminal_count": status_snapshot.terminal_count,
                "busy_count": status_snapshot.busy_count,
                "unsafe_count": status_snapshot.unsafe_count,
                # Managed-batch lock retirement totals. Published beside the
                # delivery counters on this same component, never folded into
                # them: reclaiming a per-batch mutex is a filesystem lifecycle
                # event, not a settled delivery.
                "locks_reclaimed_count": status_snapshot.locks_reclaimed_count,
                "locks_busy_count": status_snapshot.locks_busy_count,
                "locks_unsafe_count": status_snapshot.locks_unsafe_count,
                # The staging-capacity observation: the last admission decision's
                # byte accounting plus this process's refusal total.
                "capacity": capacity_component,
                # The multipart parser-slot occupancy: the values the upload
                # guard enforces, plus its cumulative refusal total and the
                # whole-run high-water mark. Sibling of ``capacity``, never
                # folded into it: bytes describe the volume, slots describe the
                # admissions the parser may hold.
                "multipart_spool": spool_component,
            }

        # Publish the deployment-wide aggregate heartbeat beside the local
        # per-replica diagnostics above. It is read from Redis and bound to the
        # replica that currently owns the lease, so every replica answers with the
        # same current holder and a previous holder's record cannot look live.
        # When Redis is unreachable the reader reports ``unavailable`` and the
        # local ``stale_processing_reconciler`` component above is retained - the
        # aggregate is never fabricated as healthy.
        heartbeat_read = await read_reconciler_heartbeat(get_async_redis_client())
        components["reconciler_heartbeat"] = _build_reconciler_heartbeat_component(
            heartbeat_read
        )

        health_status["components"] = components
        return health_status

    # Root endpoint: API identification, documented in
    # docs/05-health/health-api.md §3. It is a registered route, so it is
    # dispatched before the post-routing SPA fallback and the exact "/" path
    # returns JSON regardless of bundle presence; the fallback still serves
    # client-side deep links (e.g. /dashboards/42).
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
    from mkobi.utils.exceptions import (
        add_exception_handlers,
        install_problem_json_openapi,
    )

    add_exception_handlers(application)
    install_problem_json_openapi(application)

    # Setup static files for React SPA (after all health endpoints)
    _setup_static_files(application)

    return application


def resolve_frontend_bundle() -> tuple[Path, bool]:
    """Resolve the configured SPA bundle directory and its servability.

    The single source of truth for where the built frontend lives and whether it
    can be served. The directory is the configured ``FRONTEND__DIST_DIR``
    (default ``frontend/dist``) made absolute by ``Path.resolve()``, which
    resolves it **against the process working directory** — a relative default
    therefore depends on where the process was started. The shipped image relies
    on this: it sets ``WORKDIR /app`` so the relative default resolves to the
    bundle it copied there. The bundle is servable only when the directory
    exists *and* carries an ``index.html``, which is exactly the condition the
    post-routing fallback below requires.

    Both the fallback installed in :func:`_setup_static_files` and the
    ``static_files`` component of ``/health/detailed`` call this one helper, so
    the route table and the health verdict cannot drift apart (ART-007).

    Returns:
        tuple[Path, bool]: The resolved bundle directory and whether it is
            servable.
    """
    static_dir = Path(get_config().frontend.dist_dir).resolve()
    index_path = static_dir / "index.html"
    return static_dir, static_dir.is_dir() and index_path.is_file()


# Marker attribute set on the post-routing SPA fallback so the route table can
# be inspected without relying on bound-method identity (TOPO-206). The fallback
# replaces the router's built-in 404 handler only when a bundle is servable.
_SPA_FALLBACK_MARKER: Final[str] = "_mkobi_spa_fallback"


def _setup_static_files(application: FastAPI) -> None:
    """Install the post-routing SPA/static fallback for the React frontend.

    The fallback is installed on ``application.router.default`` rather than as a
    catch-all ``Mount`` at ``/``. Starlette 1.3.1 runs the router's route loop -
    including partial (method-mismatch) matches that raise a 405 with an ``Allow``
    header - *before* it calls ``router.default`` (``starlette/routing.py``
    ``Router.app``). A ``Mount`` at ``/`` used to full-match every request and
    outrank the router's own handling: an API path called with the wrong method
    answered 404 (the mount's API segment guard raised before any method check),
    and a non-API path answered 405 without the framework ``Allow`` header.
    Moving the dispatch to ``router.default`` lets real routes and partial API
    matches complete first, exactly as the finding requires.

    Nothing is installed when the shared ``resolve_frontend_bundle()`` predicate
    reports the bundle unservable, so the router keeps its built-in 404 handler.
    """
    from starlette.exceptions import HTTPException
    from starlette.responses import FileResponse
    from starlette.staticfiles import StaticFiles as BaseStaticFiles
    from starlette.types import Receive, Scope, Send

    from mkobi.utils.exceptions import NotFoundException

    static_dir, bundle_available = resolve_frontend_bundle()
    index_path = static_dir / "index.html"

    # Only register the fallback when the shared predicate reports the bundle
    # servable - the same predicate /health/detailed reports. With no bundle the
    # router keeps its built-in not_found, so 404 semantics are unchanged.
    if not bundle_available:
        logger.warning(
            "Static directory '%s' not found or missing index.html. "
            "React SPA will not be served. Run 'cd frontend && npm run build' first.",
            static_dir,
        )
        return

    logger.info(
        "Serving static files from %s via the post-routing fallback", static_dir
    )

    # The SPA-owned segment vocabulary is the module-level constant above, so the
    # offline route-parity reader and this fallback cannot disagree.

    # Custom StaticFiles that falls back to index.html for SPA-owned paths.
    class SPAStaticFiles(BaseStaticFiles):
        """StaticFiles subclass that serves index.html for SPA-owned paths.

        This enables proper SPA routing where the React router handles
        client-side navigation after the initial index.html is served.

        Real files are served first. The SPA shell is reserved for paths
        whose first segment the client router owns; API paths and any other
        undeclared path answer an RFC 9457 404 instead.
        """

        async def get_response(self, path: str, scope: Scope) -> Any:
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

    spa_static = SPAStaticFiles(directory=str(static_dir), html=True)

    async def spa_fallback(scope: Scope, receive: Receive, send: Send) -> None:
        """Serve static files and the SPA shell for unmatched GET/HEAD requests.

        Runs only after the router has dispatched every real route and every
        partial (method-mismatch) match, so a known API path with an unsupported
        method has already answered 405 with its ``Allow`` header and never
        reaches here. Only GET/HEAD can be a static or SPA response; any other
        method on an unmatched path is treated as an unknown path and answered
        by the router's built-in 404 handler. Non-HTTP scopes (websockets) are
        delegated there too.
        """
        if scope["type"] != "http" or scope["method"] not in ("GET", "HEAD"):
            await application.router.not_found(scope, receive, send)
            return

        # Derive the path through StaticFiles.get_path so normalization, root_path
        # stripping and separator handling are the framework's, never hand-rolled.
        path = spa_static.get_path(scope)
        response = await spa_static.get_response(path, scope)
        await response(scope, receive, send)

    setattr(spa_fallback, _SPA_FALLBACK_MARKER, True)
    application.router.default = spa_fallback
