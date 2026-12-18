"""The populated, genuinely bound dashboards a browser target is made of (task 082).

The browser stage (:mod:`tests.dashboard_packages.theiss_v2_browser_stage`) owns
the disposable Compose project, the bundle, the routes and the handoff. This
module owns the three dashboards those routes open and the proof that each one is
what it is called:

* **the owned V2 dashboard** -- created by the *unmodified* public package apply,
  so its stored binding is the shipped ``theiss`` resource;
* **the retained V1 dashboard** -- created through the same public apply route
  with the frozen V1 definition substituted at the service's single definition
  lookup (the in-process seam ``theiss_v2_package_rollback.PackageApi`` already
  uses for task 088). The route, the lock, the diff, the reconcile and the commit
  are unchanged service code; only the looked-up definition is the frozen one.
  This is a *seeded* binding and the handoff says so: the unmodified-route proof
  is the owned V2 apply, and the frozen resource itself cannot be selected through
  the registry (it admits only ``theiss``);
* **the unmanaged dashboard** -- an ordinary dashboard with no package at all,
  the route entry point no package manages.

Every dashboard is ownership-verified *before* anything (a batch, a publication)
is written to it, and publication goes through the public batch API so the
staged project's real ``rq-worker`` does the work.

The proof a reader needs is a query shape, not a role name: the frozen V1
definition answers a legacy request (no ``entity_scope``) with rows and *refuses*
``entity_scope``; the V2 definition does the exact opposite. A dashboard that is
merely *named* V1 cannot pass both halves.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx

from mkobi.models.dashboard_package import definition_fingerprints
from mkobi.services.managed_dashboard_guard import package_binding, package_data_state
from tests.dashboard_packages import (
    theiss_v2_live_fixture as fixture,
    theiss_v2_package_rollback as rollback,
)

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"

#: The five browser route families the staged origin serves.
DASHBOARDS_ROUTE = "/dashboards"
DASHBOARD_ROUTE_PREFIX = "/dashboard"
LOGIN_ROUTE = "/login"
BROWSER_ROUTE_KEYS: tuple[str, ...] = (
    "login",
    "dashboards",
    "owned",
    "retained_v1",
    "unmanaged",
)

#: The stage's own vocabulary for the dashboard that belongs to no package.
UNMANAGED = "unmanaged"
#: The stage's role name for the owned dashboard.
ROLE_PRIMARY = fixture.ROLE_PRIMARY

DASHBOARD_PATH = "/dashboards/{dashboard_id}"
DASHBOARD_ACCESS_PATH = "/dashboards/{dashboard_id}/access"
QUERY_PATH = "/dashboards/{dashboard_id}/package-query"
BATCHES_PATH = "/dashboards/{dashboard_id}/ingestion-batches"
BATCH_PATH = BATCHES_PATH + "/{batch_id}"
MEMBER_PATH = BATCHES_PATH + "/{batch_id}/members/{member_id}"
FINALIZE_PATH = BATCHES_PATH + "/{batch_id}/finalize"
PACKAGE_PATH = "/dashboards/packages/{package_key}"
PREVIEW_PATH = PACKAGE_PATH + "/preview"
APPLY_PATH = PACKAGE_PATH + "/apply"

#: The capability the frozen V1 definition does not carry and the packaged V2 one does.
ENTITY_SCOPE_CAPABILITY = "entity_scope_v2"

#: The charts both presentations place, so the difference is observed on rows and
#: not only on the generation fingerprint.
MARKET_CHART_IDS = rollback.MARKET_CHART_IDS

#: The G11 scatter the owned dashboard's centres are derived from.
SCATTER_CHART_ID = "weekly-weight-scatter"

#: The committed frozen V1 export, used when the operator supplies no other source.
COMMITTED_FROZEN_V1 = Path(__file__).parent / "fixtures" / "theiss_frozen_v1"

#: The frozen V1 and packaged identities the bindings are proven against.
FROZEN_V1_FINGERPRINT = rollback.FROZEN_V1_FINGERPRINT
PACKAGED_FINGERPRINT = rollback.PACKAGED_FINGERPRINT

#: A V2-style display scope over the geometry window. The frozen V1 dashboard must
#: refuse it and the packaged V2 dashboard must accept it.
V2_SCOPE = {"dimension_mode": "brand", "entity_ids": []}

#: The single definitions the fixture's staging places in both dashboards.
EXPECTED_DEFINITION_REVISION = 1

#: A bounded publication poll: a batch no worker consumes must not hang.
PUBLICATION_TIMEOUT_SECONDS = 300.0
PUBLICATION_INTERVAL_SECONDS = 0.5

#: The batch phases that end a poll.
COMPLETED = "completed"
AWAITING_CONFIRMATION = "awaiting_confirmation"
FAILED_PHASES = frozenset({"failed", "cancelled", "expired"})

DASHBOARD_PATH = "/dashboards/{dashboard_id}"
QUERY_PATH = "/dashboards/{dashboard_id}/package-query"
BATCHES_PATH = "/dashboards/{dashboard_id}/ingestion-batches"
BATCH_PATH = BATCHES_PATH + "/{batch_id}"
MEMBER_PATH = BATCHES_PATH + "/{batch_id}/members/{member_id}"
FINALIZE_PATH = BATCHES_PATH + "/{batch_id}/finalize"

Clock = Callable[[], float]
Sleeper = Callable[[float], Awaitable[None]]


class TargetRefused(RuntimeError):
    """The staged dashboards cannot be proven to be what the handoff claims."""


class OwnershipRefused(TargetRefused):
    """The caller cannot prove it owns the dashboard, so nothing is written there."""


@dataclass(frozen=True)
class StagedDashboard:
    """One staged dashboard, its role and the evidence ownership was proven on."""

    role: str
    dashboard_id: UUID
    name: str
    owner_verified: bool
    access_entries: int


@dataclass(frozen=True)
class FixtureExpectations:
    """The filter values the fixture publishes under, read from its own manifest."""

    measure: str
    audience: str
    category: str
    geometry_category: str
    geometry_year: int


# --- Records -----------------------------------------------------------------


@dataclass(frozen=True)
class V1ShapeProof:
    """The positive V1 read, the V2-shape refusal and the mirrored V2 refusal."""

    chart_count: int
    complete_rows: dict[str, int]
    generation: dict[str, Any]
    v2_shape_refusal: dict[str, Any]
    mirrored_refusal: dict[str, Any]

    @staticmethod
    def _refusal(status: int, body: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "status": status,
            "code": body.get("code"),
            "detail": body.get("detail"),
        }

    def as_payload(self) -> dict[str, Any]:
        return {
            "v1_request_shape": (
                "chart_ids + measure + audience + category; no entity_scope and no "
                "expected_generation (the V1 contract predates both)"
            ),
            "charts_answered": self.chart_count,
            "complete_rows": dict(sorted(self.complete_rows.items())),
            "generation": dict(self.generation),
            "v2_shape_refused": dict(self.v2_shape_refusal),
            "v2_dashboard_legacy_request_refused": dict(self.mirrored_refusal),
        }


@dataclass(frozen=True)
class BoundDashboard:
    """One staged dashboard and every fact the handoff states about it."""

    role: str
    dashboard_id: UUID
    name: str
    owner_verified: bool
    access_entries: int
    origin: str
    bound_by: str
    fingerprint: str | None = None
    data_contract_fingerprint: str | None = None
    version: str | None = None
    definition_revision: int | None = None
    required_capabilities: tuple[str, ...] = ()
    published_revision: int | None = None
    publication_counts: dict[str, int] = field(default_factory=dict)
    v1_shape: V1ShapeProof | None = None

    @property
    def route(self) -> str:
        """The dashboard's browser route on the staged origin."""
        return f"{self.origin}/dashboard/{self.dashboard_id}"

    @property
    def scope_capable(self) -> bool:
        """Whether the stored definition carries the V2 display-scope capability."""
        return ENTITY_SCOPE_CAPABILITY in self.required_capabilities

    def as_payload(self) -> dict[str, Any]:
        return {
            "role": self.role,
            "dashboard_id": str(self.dashboard_id),
            "name": self.name,
            "route": self.route,
            "owner_verified": self.owner_verified,
            "access_entries": self.access_entries,
            "bound_by": self.bound_by,
            "fingerprint": self.fingerprint,
            "data_contract_fingerprint": self.data_contract_fingerprint,
            "version": self.version,
            "definition_revision": self.definition_revision,
            "required_capabilities": list(self.required_capabilities),
            "published_revision": self.published_revision,
            "publication_counts": dict(sorted(self.publication_counts.items())),
            "v1_shape_proof": None
            if self.v1_shape is None
            else self.v1_shape.as_payload(),
        }


@dataclass(frozen=True)
class Targets:
    """The three staged dashboards of one populated browser target."""

    owned: BoundDashboard
    v1: BoundDashboard
    unmanaged: BoundDashboard
    frozen_v1_revision: str
    frozen_v1_source: str
    fixture_csv_sha256: str
    expected_centres: dict[str, float]
    fixture_root: Path

    def with_shape(self, proof: V1ShapeProof) -> Targets:
        """The same target, carrying the shape proven from the *served* origin.

        The seeding run proves the shape too, but over its own transport; this
        replaces that proof with the one the socket supplied, so the handoff
        states what a reader can reproduce at the origin it names.
        """
        return replace(self, v1=replace(self.v1, v1_shape=proof))

    def staged(self, role: str) -> StagedDashboard:
        """The stage's own record of one dashboard (for the routes and the handoff)."""
        entry = {entry.role: entry for entry in (self.owned, self.v1, self.unmanaged)}[
            role
        ]
        return StagedDashboard(
            role=entry.role,
            dashboard_id=entry.dashboard_id,
            name=entry.name,
            owner_verified=entry.owner_verified,
            access_entries=entry.access_entries,
        )

    def as_payload(self) -> dict[str, Any]:
        return {
            "frozen_v1": {
                "revision": self.frozen_v1_revision,
                "source": self.frozen_v1_source,
                "binding_seeded_through": (
                    "the frozen definition substituted at the service's single definition "
                    "lookup on the public apply route (the same seam the 088 rollback "
                    "rehearsal uses); the unmodified-route proof is the owned V2 apply"
                ),
            },
            "fixture_csv_sha256": self.fixture_csv_sha256,
            "expected_centres": dict(self.expected_centres),
            "dashboards": {
                entry.role: entry.as_payload()
                for entry in (self.owned, self.v1, self.unmanaged)
            },
        }


# --- HTTP helpers ------------------------------------------------------------


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", "Accept": "application/json"}


def _body(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _require(response: httpx.Response, expected: int, what: str) -> dict[str, Any]:
    body = _body(response)
    if response.status_code != expected or not isinstance(body, dict):
        raise TargetRefused(
            f"{what} answered {response.status_code}: {response.text[:400]}"
        )
    return body


def _client(base_url: str, timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=f"{base_url.rstrip('/')}{API_PREFIX}",
        timeout=timeout,
    )


@contextlib.asynccontextmanager
async def _transport(
    base_url: str,
    timeout: float,
    client: httpx.AsyncClient | None,
) -> AsyncIterator[httpx.AsyncClient]:
    """The caller's client when one is given, otherwise this call's own socket client.

    Seeding in-process (the driver, bound to the staged project's data) passes its
    ASGI client; every socket verification passes ``None`` and gets a real
    connection to the staged origin. Both therefore run the identical route
    sequence, and neither can quietly substitute a different transport.
    """
    if client is not None:
        yield client
        return
    async with _client(base_url, timeout) as owned:
        yield owned


# --- Binding -----------------------------------------------------------------


def frozen_v1_source(override: Path | None = None) -> tuple[Path, str]:
    """The frozen V1 resource to seed, and where it came from.

    The committed export is the default; an operator-supplied tree (a worktree or
    an export of :data:`fixture.FROZEN_V1_REVISION`) replaces it. Either way the
    definition is validated against the recorded V1 fingerprint before use, so a
    relabelled shipped resource is refused.
    """
    if override is None:
        return COMMITTED_FROZEN_V1, "committed export of the frozen V1 resource"
    return Path(override).resolve(), "operator-supplied frozen V1 resource"


async def read_binding(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    timeout: float = 30.0,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """The stored package facts of one dashboard, read back from the API."""
    async with _transport(base_url, timeout, client) as connection:
        response = await connection.get(
            DASHBOARD_PATH.format(dashboard_id=dashboard_id),
            headers=_bearer(token),
        )
    body = _require(response, 200, f"dashboard read for {dashboard_id}")
    config = body.get("config") if isinstance(body.get("config"), dict) else {}
    binding = package_binding(config)
    state = package_data_state(config)
    empty = {
        "fingerprint": None,
        "data_contract_fingerprint": None,
        "version": None,
        "definition_revision": None,
        "required_capabilities": (),
    }
    if binding is None:
        return {
            **empty,
            "published_revision": state.published_revision,
            "published_status": str(state.status),
        }
    manifest = binding.snapshot.manifest
    return {
        "fingerprint": binding.fingerprint,
        "data_contract_fingerprint": binding.data_contract_fingerprint,
        "version": manifest.version,
        "definition_revision": binding.definition_revision,
        "required_capabilities": tuple(
            str(capability) for capability in manifest.required_capabilities
        ),
        "published_revision": state.published_revision,
        "published_status": str(state.status),
    }


async def seed_frozen_v1(
    *,
    base_url: str,
    token: str,
    name: str,
    source: Path,
    timeout: float = 120.0,
    client: httpx.AsyncClient | None = None,
) -> UUID:
    """Create a dashboard genuinely bound to the frozen V1 definition.

    The definition is validated against :data:`rollback.FROZEN_V1_FINGERPRINT`
    (so the shipped V2 resource can never stand in), then the **public** apply
    route is called with no target and the definition substituted at the
    service's single lookup. The route creates the dashboard, grants the caller
    ``ADMIN``, reconciles the V1 charts/filters/layout and commits the binding.
    """
    definition = rollback.frozen_v1_definition(Path(source))
    async with _transport(base_url, timeout, client) as connection:
        api = rollback.PackageApi(connection)
        created: UUID = await api.create_dashboard(token, name, definition=definition)
        return created


async def require_frozen_v1_binding(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Refuse anything that is not the frozen V1 binding the handoff will claim."""
    facts = await read_binding(
        base_url=base_url,
        token=token,
        dashboard_id=dashboard_id,
        client=client,
    )
    expected = rollback.FROZEN_V1_FINGERPRINT
    if (
        facts["fingerprint"] != expected[0]
        or facts["data_contract_fingerprint"] != expected[1]
    ):
        raise TargetRefused(
            f"dashboard {dashboard_id} is not bound to the frozen V1 resource: "
            f"fingerprints {facts['fingerprint']}/{facts['data_contract_fingerprint']}, "
            f"expected {expected[0]}/{expected[1]}"
        )
    if facts["version"] != "1.0.0":
        raise TargetRefused(
            f"dashboard {dashboard_id} carries version {facts['version']!r}, expected '1.0.0'"
        )
    if ENTITY_SCOPE_CAPABILITY in facts["required_capabilities"]:
        raise TargetRefused(
            f"dashboard {dashboard_id} carries {ENTITY_SCOPE_CAPABILITY}; it is not V1"
        )
    if facts["definition_revision"] != EXPECTED_DEFINITION_REVISION:
        raise TargetRefused(
            f"dashboard {dashboard_id} records definition revision "
            f"{facts['definition_revision']!r}, expected the seeded "
            f"{EXPECTED_DEFINITION_REVISION}"
        )
    return facts


async def apply_package(
    *,
    base_url: str,
    token: str,
    name: str,
    package_key: str = "theiss",
    timeout: float = 60.0,
    client: httpx.AsyncClient | None = None,
) -> UUID:
    """Apply the packaged definition, creating the **owned** dashboard it lands on.

    The package contract refuses to *synchronize* a dashboard that does not yet
    carry the package, so the first apply of a fresh target names no dashboard and
    the service creates one whose owner is the authenticated caller. The preview
    must not demand a data-invalidation acknowledgement (nothing is retained yet),
    and the apply must answer the created dashboard's UUID. This is the
    **unmodified** public route: nothing is substituted.
    """
    async with _transport(base_url, timeout, client) as connection:
        preview = await connection.post(
            PREVIEW_PATH.format(package_key=package_key),
            json={},
            headers=_bearer(token),
        )
        preview_body = _require(preview, 200, "package preview")
        if preview_body.get("requires_acknowledgement"):
            raise TargetRefused(
                "the package would invalidate retained data on the target"
            )
        applied = _require(
            await connection.post(
                APPLY_PATH.format(package_key=package_key),
                json={"name": name},
                headers=_bearer(token),
            ),
            200,
            "package apply",
        )
    if not applied.get("dashboard_id"):
        raise TargetRefused("the package apply returned no dashboard identifier")
    return UUID(str(applied["dashboard_id"]))


async def require_packaged_binding(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Refuse anything that is not the packaged V2 binding of the owned dashboard."""
    facts = await read_binding(
        base_url=base_url,
        token=token,
        dashboard_id=dashboard_id,
        client=client,
    )
    expected = definition_fingerprints(rollback.load_dashboard_package("theiss"))
    if (
        facts["fingerprint"] != expected[0]
        or facts["data_contract_fingerprint"] != expected[1]
    ):
        raise TargetRefused(
            f"dashboard {dashboard_id} is not bound to the packaged resource: "
            f"fingerprints {facts['fingerprint']}/{facts['data_contract_fingerprint']}, "
            f"expected {expected[0]}/{expected[1]}"
        )
    if ENTITY_SCOPE_CAPABILITY not in facts["required_capabilities"]:
        raise TargetRefused(
            f"dashboard {dashboard_id} is the packaged resource but carries no "
            f"{ENTITY_SCOPE_CAPABILITY}"
        )
    return facts


# --- Ownership before writes -------------------------------------------------


async def verify_dashboard_ownership(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    timeout: float = 30.0,
    client: httpx.AsyncClient | None = None,
) -> int:
    """Prove the caller owns ``dashboard_id`` before anything is written to it.

    Ownership is proven on two public read surfaces: the dashboard read must
    answer for exactly this UUID, and the access list (which only that
    dashboard's administrator may list) must answer ``200``. A refusal, another
    dashboard's answer, or an unreadable body is :class:`OwnershipRefused`; the
    caller then stages nothing on that target.
    """
    async with _transport(base_url, timeout, client) as connection:
        detail = await connection.get(
            DASHBOARD_PATH.format(dashboard_id=dashboard_id),
            headers=_bearer(token),
        )
        if detail.status_code != 200:
            raise OwnershipRefused(
                f"the caller cannot read dashboard {dashboard_id} "
                f"(status {detail.status_code}); refusing to stage into a foreign dashboard"
            )
        body = _body(detail)
        answered = body.get("id") if isinstance(body, dict) else None
        if str(answered) != str(dashboard_id):
            raise OwnershipRefused(
                f"the dashboard read answered for {answered!r}, "
                f"expected the owned {dashboard_id}"
            )
        access = await connection.get(
            DASHBOARD_ACCESS_PATH.format(dashboard_id=dashboard_id),
            headers=_bearer(token),
        )
        if access.status_code != 200:
            raise OwnershipRefused(
                f"the caller cannot administer dashboard {dashboard_id} "
                f"(access list status {access.status_code})"
            )
        entries = _body(access)
    if not isinstance(entries, list):
        raise OwnershipRefused("the access list is not a list; ownership is unproven")
    return len(entries)


async def create_dashboard(
    *,
    base_url: str,
    token: str,
    name: str,
    timeout: float = 30.0,
    client: httpx.AsyncClient | None = None,
) -> UUID:
    """Create one release-backed, unmanaged dashboard the stage then owns.

    The Generic blank-create HTTP route refuses after task 491, so the test
    stage seeds the row directly in the target database through the
    authoritative release reference and grants its caller ownership.
    """
    from mkobi.core.security import decode_token
    from mkobi.db.session import get_async_sessionlocal
    from tests.template_release_support import create_dashboard_row

    payload = decode_token(token) or {}
    actor_value = payload.get("user_id")
    if not actor_value:
        raise TargetRefused("the staged token carries no user identity")
    actor_id = UUID(str(actor_value))
    maker = await get_async_sessionlocal()
    async with maker() as db:
        dashboard = await create_dashboard_row(
            db,
            name=name,
            config={"graph_types": ["bar"]},
            created_by=actor_id,
            grant_user_id=actor_id,
        )
        await db.commit()
        return dashboard.id


async def require_owned_then(
    *,
    base_url: str,
    token: str,
    entry: StagedDashboard,
    write: Callable[[], Awaitable[Any]],
    client: httpx.AsyncClient | None = None,
) -> Any:
    """Prove the caller owns ``entry`` and only then run the write.

    Ownership is re-proven on the same origin immediately before the write, so a
    caller cannot publish into a dashboard it does not administer even if the
    record was staged elsewhere.
    """
    if not entry.owner_verified:
        raise OwnershipRefused(
            f"the {entry.role} dashboard was never ownership-verified; refusing the write"
        )
    await verify_dashboard_ownership(
        base_url=base_url,
        token=token,
        dashboard_id=entry.dashboard_id,
        client=client,
    )
    return await write()


# --- Publication -------------------------------------------------------------

#: How one status read is obtained for a batch (the public read, by default).
StatusReader = Callable[[], Awaitable[dict[str, Any]]]


async def _pause(seconds: float) -> None:
    """The poll's only wait: yields to the event loop so a slow worker is not a hang."""
    await asyncio.sleep(seconds)


async def await_terminal_status(
    initial: Mapping[str, Any],
    *,
    base_url: str,
    token: str,
    deadline: float = PUBLICATION_TIMEOUT_SECONDS,
    clock: Clock = time.monotonic,
    sleep: Sleeper = _pause,
    request_status: StatusReader | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Poll a batch from its ``initial`` envelope to ``completed``, or refuse.

    The staged project runs the real ``rq-worker``, so a batch that never leaves
    ``queued``/``preparing``/``publishing`` is a target with no consumer and is
    refused, never waited on indefinitely. A confirmation request on a fresh
    dashboard means the batch overlaps data the target already publishes -- an
    unexpected overlap the stage will not confirm.

    ``initial`` is the batch's own status envelope, so the poll can be driven
    from a captured answer as well as from the network.
    """
    batch_id = str(initial.get("id"))
    dashboard = str(initial.get("dashboard_id"))
    current: Mapping[str, Any] = initial
    started = clock()

    async def _read() -> dict[str, Any]:
        if request_status is not None:
            return await request_status()
        async with _transport(base_url, 30.0, client) as connection:
            body = _require(
                await connection.get(
                    BATCH_PATH.format(dashboard_id=dashboard, batch_id=batch_id),
                    headers=_bearer(token),
                ),
                200,
                "batch status",
            )
        return body

    while True:
        phase = str(current.get("status"))
        if phase == COMPLETED:
            return dict(current)
        if phase == AWAITING_CONFIRMATION:
            raise TargetRefused(
                f"batch {batch_id} on {dashboard} requested an overlap confirmation; "
                "the stage never loads unconfirmed overlap"
            )
        if phase in FAILED_PHASES:
            raise TargetRefused(
                f"batch {batch_id} on {dashboard} entered {phase}: {current.get('error')!r}"
            )
        if clock() - started > deadline:
            raise TargetRefused(
                f"batch {batch_id} on {dashboard} did not complete within {deadline:.0f}s "
                f"(last {phase!r}); no worker is consuming the queue"
            )
        await sleep(PUBLICATION_INTERVAL_SECONDS)
        current = await _read()


async def publish_fixture(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    filename: str,
    payload: bytes,
    timeout: float = 30.0,
    deadline: float = PUBLICATION_TIMEOUT_SECONDS,
    clock: Clock = time.monotonic,
    sleep: Sleeper = _pause,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Publish one CSV member through the public batch API and await the worker.

    Create -> upload -> finalize -> bounded poll to ``completed`` through the
    public status route (see :func:`await_terminal_status`).
    """
    async with _transport(base_url, timeout, client) as connection:
        created = _require(
            await connection.post(
                BATCHES_PATH.format(dashboard_id=dashboard_id),
                json={"members": [{"filename": filename, "extension": "csv"}]},
                headers=_bearer(token),
            ),
            201,
            "batch creation",
        )
        members = created.get("members")
        if not isinstance(members, list) or len(members) != 1:
            raise TargetRefused(f"the batch declared {members!r}, expected one member")
        batch_id = str(created["id"])
        _require(
            await connection.put(
                MEMBER_PATH.format(
                    dashboard_id=dashboard_id,
                    batch_id=batch_id,
                    member_id=str(members[0]["id"]),
                ),
                files={"file": (filename, payload, "text/csv")},
                headers=_bearer(token),
            ),
            200,
            "member upload",
        )
        _require(
            await connection.post(
                FINALIZE_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
                headers=_bearer(token),
            ),
            202,
            "finalize",
        )
        last = _require(
            await connection.get(
                BATCH_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
                headers=_bearer(token),
            ),
            200,
            "batch status",
        )
    terminal = await await_terminal_status(
        last,
        base_url=base_url,
        token=token,
        deadline=deadline,
        clock=clock,
        sleep=sleep,
        client=client,
    )
    raw_result = terminal.get("result")
    result: Mapping[str, Any] = raw_result if isinstance(raw_result, dict) else {}
    raw_counts = result.get("counts")
    counts: Mapping[str, Any] = raw_counts if isinstance(raw_counts, dict) else {}
    published = result.get("published_revision")
    if not isinstance(published, int) or published < 1:
        raise TargetRefused(
            f"batch {batch_id} on {dashboard_id} completed at revision {published!r}; "
            "the worker published nothing"
        )
    return {
        "batch_id": batch_id,
        "generation": terminal.get("generation"),
        "published_revision": published,
        "counts": {str(key): int(value) for key, value in counts.items()},
    }


# --- The query shape ---------------------------------------------------------


async def _query(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    body: Mapping[str, Any],
    timeout: float = 60.0,
    client: httpx.AsyncClient | None = None,
) -> tuple[int, dict[str, Any]]:
    async with _transport(base_url, timeout, client) as connection:
        response = await connection.post(
            QUERY_PATH.format(dashboard_id=dashboard_id),
            json=dict(body),
            headers=_bearer(token),
        )
    decoded = _body(response)
    return response.status_code, decoded if isinstance(decoded, dict) else {}


def legacy_request(manifest: FixtureExpectations) -> dict[str, Any]:
    """A request the frozen V1 definition accepts and the packaged V2 one refuses."""
    return {
        "chart_ids": list(MARKET_CHART_IDS),
        "measure": manifest.measure,
        "audience": manifest.audience,
        "category": manifest.category,
    }


def scoped_request(manifest: FixtureExpectations) -> dict[str, Any]:
    """The same charts under a V2 display scope."""
    return {
        "chart_ids": list(MARKET_CHART_IDS),
        "measure": manifest.measure,
        "audience": manifest.audience,
        "entity_scope": dict(V2_SCOPE),
    }


def _complete_rows(body: Mapping[str, Any]) -> dict[str, int]:
    charts = body.get("charts")
    if not isinstance(charts, list):
        return {}
    rows: dict[str, int] = {}
    for chart in charts:
        if not isinstance(chart, dict) or chart.get("status") != "complete":
            continue
        count = chart.get("returned_row_count")
        if isinstance(count, int) and not isinstance(count, bool) and count > 0:
            rows[str(chart.get("chart_id"))] = count
    return rows


async def require_v1_shape(
    *,
    base_url: str,
    token: str,
    v1: UUID,
    owned: UUID,
    manifest: FixtureExpectations,
    client: httpx.AsyncClient | None = None,
) -> V1ShapeProof:
    """Prove the retained dashboard answers the V1 contract and the owned one V2.

    Four observations, each of which a V1-*named* dashboard bound to V2 fails:

    1. the legacy read (no ``entity_scope``) answers ``200`` with no echoed scope
       and at least one ``complete`` chart holding rows;
    2. its generation names the frozen V1 fingerprint at a published revision,
       so the rows were published by the worker *under the V1 definition*;
    3. the same legacy request plus ``entity_scope`` is refused;
    4. the owned V2 dashboard refuses the legacy request outright.
    """
    status, body = await _query(
        base_url=base_url,
        token=token,
        dashboard_id=v1,
        body=legacy_request(manifest),
        client=client,
    )
    if status != 200:
        raise TargetRefused(
            f"the retained V1 dashboard refused its own query shape ({status}): "
            f"{str(body)[:400]}"
        )
    if "entity_scope" in body:
        raise TargetRefused("the V1 response echoes a V2 entity scope")
    complete = _complete_rows(body)
    if not complete:
        raise TargetRefused(
            "the retained V1 dashboard answered no complete chart with rows; it is "
            "not populated"
        )
    generation = body.get("generation")
    if not isinstance(generation, dict):
        raise TargetRefused("the V1 response carries no generation")
    if generation.get("fingerprint") != rollback.FROZEN_V1_FINGERPRINT[0]:
        raise TargetRefused(
            f"the V1 generation names {generation.get('fingerprint')!r}, not the frozen "
            f"V1 fingerprint {rollback.FROZEN_V1_FINGERPRINT[0]}"
        )
    published = generation.get("published_revision")
    if not isinstance(published, int) or published < 1:
        raise TargetRefused(
            f"the V1 generation reports published_revision {published!r}; "
            "nothing was published"
        )

    scope_status, scope_body = await _query(
        base_url=base_url,
        token=token,
        dashboard_id=v1,
        body=scoped_request(manifest),
        client=client,
    )
    if scope_status != 422 or "does not support entity_scope" not in str(
        scope_body.get("detail", "")
    ):
        raise TargetRefused(
            "the retained V1 dashboard did not refuse entity_scope as V1 must "
            f"({scope_status}): {str(scope_body)[:300]}"
        )

    mirror_status, mirror_body = await _query(
        base_url=base_url,
        token=token,
        dashboard_id=owned,
        body=legacy_request(manifest),
        client=client,
    )
    if mirror_status != 422 or "requires entity_scope" not in str(
        mirror_body.get("detail", "")
    ):
        raise TargetRefused(
            "the owned V2 dashboard did not refuse the legacy shape as V2 must "
            f"({mirror_status}): {str(mirror_body)[:300]}"
        )

    return V1ShapeProof(
        chart_count=len(body.get("charts") or []),
        complete_rows=complete,
        generation={
            "fingerprint": generation.get("fingerprint"),
            "published_revision": published,
            "definition_revision": generation.get("definition_revision"),
            "reset_epoch": generation.get("reset_epoch"),
        },
        v2_shape_refusal=V1ShapeProof._refusal(scope_status, scope_body),
        mirrored_refusal=V1ShapeProof._refusal(mirror_status, mirror_body),
    )


# --- G11 centres, derived from returned data ---------------------------------


def _axis_number(axis: object) -> float:
    """One numeric coordinate from a chart axis, however the renderer encoded it."""
    if isinstance(axis, bool) or axis is None:
        raise TargetRefused(f"a chart axis value {axis!r} is not a coordinate")
    if isinstance(axis, (int, float)):
        return float(axis)
    if isinstance(axis, list) and len(axis) == 1:
        return _axis_number(axis[0])
    raise TargetRefused(f"a chart axis value {axis!r} is not a coordinate")


def _centre_value(axis: object) -> float:
    """One placement value, whether the contract states it plainly or with a reason.

    The response states each centre as a typed value: ``{"value": ..., "reason": ...}``
    when the chart could not place it, a bare number otherwise. A stated ``reason``
    means there is no centre, which is a refusal rather than a zero.
    """
    if isinstance(axis, Mapping):
        if axis.get("reason") is not None:
            raise TargetRefused(
                f"the G11 centre is not placeable: {axis.get('reason')!r}"
            )
        return _axis_number(axis.get("value"))
    return _axis_number(axis)


def centres_of(chart: Mapping[str, Any]) -> dict[str, float]:
    """The ``{x_center, y_center}`` the G11 chart's own answer states.

    The scatter states its placement under ``profile_scatter``; the derivation
    reads the contract's own keys rather than a constant.
    """
    scatter = chart.get("profile_scatter")
    if not isinstance(scatter, Mapping):
        raise TargetRefused("the G11 chart carries no profile scatter to place")
    if not scatter.get("points"):
        raise TargetRefused("the G11 chart returned no points to place")
    return {
        "x_center": _centre_value(scatter.get("x_center")),
        "y_center": _centre_value(scatter.get("y_center")),
    }


async def derive_centres(
    *,
    base_url: str,
    token: str,
    dashboard_id: UUID,
    manifest: FixtureExpectations,
    client: httpx.AsyncClient | None = None,
) -> dict[str, float]:
    """The G11 centres the owned dashboard's own answer states.

    The scatter is read under the geometry window the fixture publishes
    (``profile_year`` and the geometry category as the display scope), so the
    numbers come from returned data rather than from a constant.
    """
    body = {
        "chart_ids": [SCATTER_CHART_ID],
        "measure": manifest.measure,
        "audience": manifest.audience,
        "profile_year": manifest.geometry_year,
        "entity_scope": {
            "dimension_mode": "brand",
            "category_ids": [manifest.geometry_category],
            "entity_ids": [],
        },
    }
    status, answer = await _query(
        base_url=base_url,
        token=token,
        dashboard_id=dashboard_id,
        body=body,
        client=client,
    )
    if status != 200:
        raise TargetRefused(
            f"the owned dashboard refused its G11 read ({status}): {str(answer)[:400]}"
        )
    charts = [chart for chart in answer.get("charts") or [] if isinstance(chart, dict)]
    scatter = next(
        (chart for chart in charts if chart.get("chart_id") == SCATTER_CHART_ID),
        None,
    )
    if scatter is None or scatter.get("status") != "complete":
        raise TargetRefused(
            f"the owned dashboard returned no complete G11 chart: {charts!r:.600}"
        )
    return centres_of(scatter)


# --- The whole target --------------------------------------------------------


def _bound(
    *,
    role: str,
    entry: StagedDashboard,
    origin: str,
    facts: Mapping[str, Any],
    bound_by: str,
    publication: Mapping[str, Any] | None,
    shape: V1ShapeProof | None = None,
) -> BoundDashboard:
    return BoundDashboard(
        role=role,
        dashboard_id=entry.dashboard_id,
        name=entry.name,
        owner_verified=entry.owner_verified,
        access_entries=entry.access_entries,
        origin=origin,
        bound_by=bound_by,
        fingerprint=facts.get("fingerprint"),
        data_contract_fingerprint=facts.get("data_contract_fingerprint"),
        version=facts.get("version"),
        definition_revision=facts.get("definition_revision"),
        required_capabilities=tuple(facts.get("required_capabilities") or ()),
        published_revision=None
        if publication is None
        else publication["published_revision"],
        publication_counts={} if publication is None else dict(publication["counts"]),
        v1_shape=shape,
    )


async def _stage_dashboard(
    *,
    base_url: str,
    token: str,
    role: str,
    name: str,
    dashboard_id: UUID,
    client: httpx.AsyncClient | None = None,
) -> StagedDashboard:
    """Ownership first, then the record: never the other way round."""
    entries = await verify_dashboard_ownership(
        base_url=base_url,
        token=token,
        dashboard_id=dashboard_id,
        client=client,
    )
    return StagedDashboard(
        role=role,
        dashboard_id=dashboard_id,
        name=name,
        owner_verified=True,
        access_entries=entries,
    )


def _prepare(
    workspace: Path,
    frozen_v1: Path | None,
) -> tuple[fixture.LiveFixture, Path]:
    """Write the fixture beside the workspace and validate the frozen V1 source.

    The frozen V1 source (a directory or an export of
    :data:`fixture.FROZEN_V1_REVISION`) is refused unless its definition is the
    recorded V1 one, and refused unless it shares the packaged resource's retained
    data contract -- otherwise one CSV could not populate both dashboards. The
    definitions themselves are bound by the dashboards :func:`populate` creates.
    """
    source, _label = frozen_v1_source(frozen_v1)
    if not source.is_dir():
        files = fixture.read_frozen_v1(source)
        scratch = Path(workspace) / fixture.V1_STAGE_DIRNAME
        scratch.mkdir(parents=True, exist_ok=True)
        for filename, payload in files.items():
            (scratch / filename).write_bytes(payload)
        source = scratch
    v1_definition = rollback._resource_definition(source)
    v1_fingerprints = definition_fingerprints(v1_definition)
    if v1_fingerprints != rollback.FROZEN_V1_FINGERPRINT:
        raise TargetRefused(
            f"the supplied V1 source is not the frozen V1 resource: {v1_fingerprints}"
        )
    packaged = definition_fingerprints(rollback.load_dashboard_package("theiss"))
    if packaged[1] != v1_fingerprints[1]:
        raise TargetRefused(
            "the frozen V1 and packaged V2 resources do not share the retained-data "
            "contract; one CSV cannot populate both"
        )
    return fixture.generate_live_fixture(Path(workspace) / "fixture"), source


async def populate(
    *,
    base_url: str,
    token: str,
    workspace: Path,
    v1_name: str,
    owned_name: str,
    unmanaged_name: str,
    frozen_v1: Path | None = None,
    client: httpx.AsyncClient | None = None,
) -> Targets:
    """Bind, prove ownership, publish (V1 first, then V2) and prove the shapes.

    The order is the contract:

    1. stage the fixture and the two resources beside the workspace;
    2. seed the frozen V1 binding, create the unmanaged dashboard and apply the
       packaged definition -- each dashboard is ownership-verified before its
       first write;
    3. publish the fixture CSV into the **retained V1** dashboard first (its first
       publication is revision 1 under the frozen definition), then into the
       owned V2 dashboard, through the public batch API and the real worker;
    4. read the bindings back and prove the V1 shape and derive the G11 centres.

    The retained V1 and V2 data contracts are byte-identical, so the same CSV is
    accepted by both; nothing here depends on the secondary's row budgets.
    """
    live, source = _prepare(Path(workspace), frozen_v1)
    expectations = fixture_expectations(live.manifest_bytes)
    origin = base_url.rstrip("/")

    unmanaged_id = await create_dashboard(
        base_url=base_url,
        token=token,
        name=unmanaged_name,
        client=client,
    )
    unmanaged = await _stage_dashboard(
        base_url=base_url,
        token=token,
        role=UNMANAGED,
        client=client,
        name=unmanaged_name,
        dashboard_id=unmanaged_id,
    )

    v1_id = await seed_frozen_v1(
        base_url=base_url,
        token=token,
        name=v1_name,
        source=source,
        client=client,
    )
    v1 = await _stage_dashboard(
        base_url=base_url,
        token=token,
        role=fixture.ROLE_V1,
        client=client,
        name=v1_name,
        dashboard_id=v1_id,
    )
    v1_facts = await require_frozen_v1_binding(
        base_url=base_url,
        token=token,
        dashboard_id=v1_id,
        client=client,
    )

    owned_id = await apply_package(
        base_url=base_url,
        token=token,
        name=owned_name,
        client=client,
    )
    owned = await _stage_dashboard(
        base_url=base_url,
        token=token,
        role=fixture.ROLE_PRIMARY,
        client=client,
        name=owned_name,
        dashboard_id=owned_id,
    )
    owned_facts = await require_packaged_binding(
        base_url=base_url,
        token=token,
        dashboard_id=owned_id,
        client=client,
    )

    payload = live.csv_bytes
    v1_publication = await require_owned_then(
        base_url=base_url,
        token=token,
        entry=v1,
        client=client,
        write=lambda: publish_fixture(
            base_url=base_url,
            token=token,
            dashboard_id=v1_id,
            client=client,
            filename=fixture.CSV_NAME,
            payload=payload,
        ),
    )
    owned_publication = await require_owned_then(
        base_url=base_url,
        token=token,
        entry=owned,
        client=client,
        write=lambda: publish_fixture(
            base_url=base_url,
            token=token,
            dashboard_id=owned_id,
            client=client,
            filename=fixture.CSV_NAME,
            payload=payload,
        ),
    )

    shape = await require_v1_shape(
        base_url=base_url,
        token=token,
        v1=v1_id,
        owned=owned_id,
        manifest=expectations,
        client=client,
    )
    centres = await derive_centres(
        base_url=base_url,
        token=token,
        dashboard_id=owned_id,
        client=client,
        manifest=expectations,
    )
    unmanaged_facts = await read_binding(
        base_url=base_url,
        token=token,
        dashboard_id=unmanaged_id,
        client=client,
    )
    if unmanaged_facts["fingerprint"] is not None:
        raise TargetRefused(
            f"the unmanaged dashboard {unmanaged_id} carries a package binding; it is "
            "no longer the route entry point no package manages"
        )
    logger.info(
        "Populated the 082 target: retained V1 revision %s, owned V2 revision %s",
        v1_publication["published_revision"],
        owned_publication["published_revision"],
    )
    return Targets(
        owned=_bound(
            role=fixture.ROLE_PRIMARY,
            entry=owned,
            origin=origin,
            facts=owned_facts,
            bound_by="public package apply (unmodified route)",
            publication=owned_publication,
        ),
        v1=_bound(
            role=fixture.ROLE_V1,
            entry=v1,
            origin=origin,
            facts=v1_facts,
            bound_by="frozen V1 definition seeded through the definition seam",
            publication=v1_publication,
            shape=shape,
        ),
        unmanaged=_bound(
            role=UNMANAGED,
            entry=unmanaged,
            origin=origin,
            facts=unmanaged_facts,
            bound_by="ordinary dashboard, no package",
            publication=None,
        ),
        frozen_v1_revision=fixture.FROZEN_V1_REVISION,
        frozen_v1_source=f"{frozen_v1_source(frozen_v1)[1]}: {source}",
        fixture_csv_sha256=live.csv_sha256,
        expected_centres=centres,
        fixture_root=Path(workspace) / "fixture",
    )


def fixture_expectations(raw: bytes) -> FixtureExpectations:
    """The filter values the fixture's own manifest names.

    The manifest is the fixture's description of its data; it carries no
    ``generation`` (the stage reads the published generations back from the
    dashboards instead), so the probe's generation-bound reader cannot consume it
    and is not used here.
    """
    document = json.loads(raw)
    try:
        market = document["expected"]["market"]["category"]
        geometry = document["expected"]["geometry"]["window"]
        return FixtureExpectations(
            measure=str(document["measures"][0]),
            audience=fixture.WIDE_AUDIENCE,
            category=str(market),
            geometry_category=str(geometry["category"]),
            geometry_year=int(geometry["year"]),
        )
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise TargetRefused(f"the fixture manifest is not readable: {exc}") from exc
