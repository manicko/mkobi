"""An in-process application bound to one staged project's data (task 082).

The 082 boundary is the one task 083 established: **seed in-process, serve over
the socket**.

* The staged Compose project owns the data. Its API and ``rq-worker`` are the
  processes a browser talks to, and they are what a reader interrogates.
* Seeding needs the definition seam -- a one-line replacement of the package
  service's registry lookup -- and that replacement only means anything in the
  process that *owns* the class. Patching it inside a uvicorn process from
  outside cannot work, and was observed failing for task 082: the request
  returned ``200`` while ``_load_definition`` was never entered, because the
  server is a different process.
* So seeding runs here, in the driver process, against the **same database and
  broker** as the staged project, over ``httpx.ASGITransport`` on
  ``mkobi.main.app``. ``ASGITransport`` runs the real middleware, routes,
  RFC 9457 handlers and dependency graph but **not** the lifespan, so the
  staged database is never reset; the staged container keeps ``ENV=development``.
* The staged project then proves the result over **its own socket**: the routes,
  the populated V1 read and both refusals are read from the origin the browser
  uses. That is what makes the handoff a statement about the served target.

Nothing here patches a running server, and nothing here reads the staged rows
directly: the only readers of the staged data are its own public routes.
"""

from __future__ import annotations

import contextlib
import os
from collections.abc import AsyncIterator, Iterator, Mapping
from pathlib import Path

import httpx

from tests.dashboard_packages import theiss_v2_browser_targets as targets

API_PREFIX = targets.API_PREFIX

#: The staged project's own database name (``render_compose`` creates it).
STAGED_DB_NAME = "bidb"


class SeedingRefused(targets.TargetRefused):
    """The in-process application cannot be bound to the staged project's data."""


def staged_environment(
    *,
    host: str,
    port: int,
    user: str,
    password: str,
) -> dict[str, str]:
    """The settings that point an in-process app at one staged project's database.

    Only connection facts are stated here. The caller supplies the rest (the
    stage's synthetic broker, JWT secret, admin and upload directory), so the
    in-process app verifies the same tokens and reaches the same rows as the
    staged API.
    """
    return {
        "DATABASE__HOST": host,
        "DATABASE__PORT": str(port),
        "DATABASE__DBNAME": STAGED_DB_NAME,
        "DATABASE__USER": user,
        "DATABASE__PASSWORD": password,
    }


@contextlib.contextmanager
def bound_to_staged_project(environment: Mapping[str, str]) -> Iterator[None]:
    """Point this process's settings at one staged project, then restore them.

    ``mkobi.config.get_config`` caches one instance and both Redis clients are
    ``functools.cache``d, so all three caches are cleared on entry and on exit:
    the in-process app must not leave a settings object or a connection pool
    behind, and the caller's own configuration must survive untouched.
    """
    previous: dict[str, str | None] = {
        name: os.environ.get(name) for name in environment
    }
    for name, value in environment.items():
        os.environ[name] = value
    _clear_process_caches()
    try:
        yield
    finally:
        for name, original in previous.items():
            if original is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = original
        _clear_process_caches()


def _clear_process_caches() -> None:
    """Drop the cached settings and both cached Redis clients, in place.

    Called on entry and exit, so the in-process app always builds its clients
    from the active environment and the caller is never left holding a pool that
    points at the staged project.

    The Redis factories are cleared only when they still carry a cache: the
    suite's own harness may have substituted a plain callable for them, and a
    substitute has nothing to clear.
    """
    from mkobi.config import clear_config_cache
    from mkobi.core import redis_client

    clear_config_cache()
    for factory in (
        redis_client.get_redis_client,
        redis_client.get_async_redis_client,
    ):
        clear = getattr(factory, "cache_clear", None)
        if clear is not None:
            clear()


@contextlib.asynccontextmanager
async def in_process_app() -> AsyncIterator[httpx.AsyncClient]:
    """``mkobi.main.app`` over ASGI: real routes, no lifespan, no socket."""
    from mkobi.main import app

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=f"http://seed{API_PREFIX}",
    ) as client:
        yield client


async def login(client: httpx.AsyncClient, *, username: str, password: str) -> str:
    """Authenticate through the public route, exactly as the browser does."""
    response = await client.post(
        "/auth/login",
        json={"email": username, "password": password},
    )
    body = targets._require(response, 200, "in-process login")
    token = body.get("access_token")
    if not token:
        raise SeedingRefused("the in-process login returned no access token")
    return str(token)


async def populate(
    *,
    environment: Mapping[str, str],
    workspace: Path,
    v1_name: str,
    owned_name: str,
    unmanaged_name: str,
    frozen_v1: Path | None,
    admin_username: str,
    admin_password: str,
) -> targets.Targets:
    """Seed and publish every dashboard through the in-process application.

    The sequence is the one the socket path runs, because it *is* the socket
    path: :func:`targets.populate` with an injected client. The frozen V1
    dashboard is seeded first (revision 1 under the frozen definition), the owned
    V2 dashboard is created by the unmodified public apply, and the fixture CSV is
    published into V1 and then V2 through the public batch routes. Publication is
    queued here and consumed by the staged project's ``rq-worker``, so the bounded
    poll waits on the real worker.
    """
    with bound_to_staged_project(environment):
        async with in_process_app() as client:
            token = await login(
                client,
                username=admin_username,
                password=admin_password,
            )
            return await targets.populate(
                base_url=str(client.base_url),
                token=token,
                workspace=workspace,
                v1_name=v1_name,
                owned_name=owned_name,
                unmanaged_name=unmanaged_name,
                frozen_v1=frozen_v1,
                client=client,
            )


def fixture_expectations(fixture_root: Path) -> targets.FixtureExpectations:
    """The filter values the fixture published under, read from its manifest."""
    from tests.dashboard_packages import theiss_v2_live_fixture as fixture

    return targets.fixture_expectations(
        (Path(fixture_root) / fixture.MANIFEST_NAME).read_bytes(),
    )
