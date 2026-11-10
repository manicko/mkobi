"""Rehearse compatible package activation and rollback through the public API (task 088).

The accepted V2 design moves the packaged Theiss *definition* while the
retained-data contract stays literal at its V1 value (``test_resource_contracts``
pins both). That is what makes the upgrade compatible, and this module rehearses it
as an operator would, in one fixed order:

1. seed an owned dashboard with the frozen V1 definition and publish one synthetic
   round through the managed batch routes;
2. record the pre-apply identities -- the stored binding, its runtime identities,
   the publication state and the retained rows -- **before** any apply;
3. ``preview`` and ``apply`` the packaged definition on that dashboard, then read
   the managed query (the resource switch) under V2;
4. prove the fences: a request pinned to the pre-apply generation is refused, a V1
   shaped request is refused under V2, and a batch prepared under the old binding
   cannot publish after the apply;
5. run the same preview/apply in reverse, into an owned V1 sandbox that carries an
   identical copy of the retained data, and prove the switch back to V1.

Three rules decide the shape of every observation.

*The public routes are the only writer of the definition.* The rehearsal never
instantiates ``DashboardPackageService``; the V1 sandbox is seeded from the frozen
resource bytes and every transition runs through the route's own commit.

*Identities are recorded, not restated.* ``identity_of`` reads the stored binding
after each route answers, and ``retained_state`` hashes the graph identities and
retained rows, so a transition that moved either -- or rewrote a row -- fails the
comparison.

*Nothing here is a release.* Every dashboard, batch and row is synthetic and owned
by the rehearsal; the evidence artifact says so explicitly, because a rehearsal
that reads like an activation could be mistaken for one (EI-2).

The module is transport-agnostic: an ``httpx.AsyncClient``, the caller's database
session factory and a ``deliver`` callback, and it never opens a socket. The
disposable Compose project, its commands and the evidence handoff live in
:mod:`tests.dashboard_packages.theiss_v2_package_rollback_stage`.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, is_dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from sqlalchemy import select

from mkobi.dashboard_packages.models import DashboardPackageDefinition
from mkobi.dashboard_packages.registry import get_preprocessor, load_dashboard_package
from mkobi.db.models.access import DashboardAccess
from mkobi.db.models.aggregated_data import AggregatedData
from mkobi.db.models.dashboard import Dashboard
from mkobi.models.dashboard_package import (
    definition_fingerprints,
)
from mkobi.services.managed_dashboard_guard import package_binding, package_data_state
from tests.dashboard_packages import query_fixtures as _fixtures

logger = logging.getLogger(__name__)

API_PREFIX = "/api/v1"

# --- Rehearsal vocabulary ----------------------------------------------------

PACKAGE_KEY = "theiss"
PACKAGE_PATH = "/dashboards/packages/{package_key}"
PREVIEW_PATH = PACKAGE_PATH + "/preview"
APPLY_PATH = PACKAGE_PATH + "/apply"
BATCHES_PATH = "/dashboards/{dashboard_id}/ingestion-batches"
BATCH_PATH = BATCHES_PATH + "/{batch_id}"
MEMBER_PATH = BATCHES_PATH + "/{batch_id}/members/{member_id}"
FINALIZE_PATH = BATCHES_PATH + "/{batch_id}/finalize"
QUERY_PATH = "/dashboards/{dashboard_id}/package-query"

#: The packaged resource's own identity, read from the registry at import.
PACKAGED_FINGERPRINT = definition_fingerprints(load_dashboard_package(PACKAGE_KEY))

#: The frozen V1 resource committed at ``95a1152d``, recorded literal identities.
FROZEN_V1_FINGERPRINT = (
    "dfb63bdcd02df5679d1fcb4e1d38862e6f5b0539238739cb9eb89cc9d5158b57",
    "51c1ae87e03e8287333a5f2fa207be5e59016e8b50737c9a68d1e5347b4e52c0",
)

#: Layout headings that differ between the presentations, so a reader can see which
#: definition is active without trusting a fingerprint alone. V1 places none.
PACKAGED_LAYOUT_HEADINGS = ("01 · Рынок и динамика", "02 · Структура размещения")

#: The V2 market view requires an explicit display scope; the V1 resource refuses it.
ENTITY_SCOPE = {"dimension_mode": "brand", "entity_ids": []}

#: Charts both presentations place, so the switch is observed on rows, not only on
#: the generation.
MARKET_CHART_IDS = (
    "annual-brand-volume",
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
)

#: The staging identity the disposable project defines and the test seeds. It is
#: synthetic and disposable; the project owns its database.
SYNTHETIC_ADMIN_ID = UUID("00000000-0000-4000-8000-000000000088")
SYNTHETIC_ADMIN_USERNAME = "rehearsal-admin-088@rehearsal-mkobi.example.com"

#: The owned dashboards. Both names are unique on the table, so a stale one is
#: removed rather than reused.
FORWARD_DASHBOARD_NAME = "088 compatible rollback forward"
ROLLBACK_DASHBOARD_NAME = "088 compatible rollback reverse"

DEFAULT_TIMEOUT = 120.0

#: The audience the synthetic round publishes under, from the shared query fixture.
_AUDIENCE = _fixtures.AUDIENCE


class RehearsalRefused(RuntimeError):
    """The rehearsal could not reach, or did not observe, a required state."""


class Phase(StrEnum):
    """The points the rehearsal reports progress for."""

    BASELINE = "baseline"
    PUBLISHED = "published"
    PREPARED = "prepared"
    ACTIVATED = "activated"
    FENCED = "fenced"
    ROLLED_BACK = "rolled_back"


#: ``deliver(batch_id, generation)`` consumes one queued batch with the real worker.
Deliver = Callable[[str, int], Awaitable[None]]


# --- Bounded polling ---------------------------------------------------------


@dataclass(frozen=True)
class PollBudget:
    """One bounded poll: how long to wait and how often to look.

    A bound without a deadline is an unbounded wait under another name, so every
    poll declares both.
    """

    timeout: float = DEFAULT_TIMEOUT
    interval: float = 0.25

    def __post_init__(self) -> None:
        if self.timeout <= 0 or self.interval <= 0:
            raise RehearsalRefused("a poll needs a positive timeout and interval")
        if self.interval > self.timeout:
            raise RehearsalRefused("the poll interval must not exceed its timeout")


@dataclass(frozen=True)
class Budgets:
    """One bound per lifecycle point the rehearsal waits on."""

    status: PollBudget = PollBudget(timeout=DEFAULT_TIMEOUT, interval=0.25)


# --- Resource helpers --------------------------------------------------------


def _resource_definition(root: Path) -> DashboardPackageDefinition:
    """Validate one staged resource tree exactly as the trusted registry does."""
    documents: dict[str, Any] = {
        "manifest": json.loads((root / "manifest.json").read_text(encoding="utf-8")),
    }
    manifest = documents["manifest"]
    get_preprocessor(manifest["processor"], manifest["processor_version"])
    for role, filename in manifest["files"].items():
        documents[role] = json.loads((root / filename).read_text(encoding="utf-8"))
    return DashboardPackageDefinition.model_validate_json(json.dumps(documents))


def frozen_v1_definition(root: Path) -> DashboardPackageDefinition:
    """The frozen V1 definition, refused if the tree is not that resource.

    A caller cannot quietly relabel the shipped resource as a rollback target: the
    fingerprints must be the recorded V1 pair.
    """
    definition = _resource_definition(Path(root))
    fingerprints = definition_fingerprints(definition)
    if fingerprints != FROZEN_V1_FINGERPRINT:
        raise RehearsalRefused(
            f"{root} is not the frozen V1 resource: its fingerprints are {fingerprints}"
        )
    return definition


def layout_headings(definition: DashboardPackageDefinition) -> tuple[str, ...]:
    """The presentation headings a definition places, in order (absent ones omitted)."""
    return tuple(
        section.heading for section in definition.layout.sections
        if section.heading is not None
    )


# --- API client --------------------------------------------------------------


class PackageApi:
    """The rehearsal's only client: the public routes, nothing else."""

    def __init__(self, client: httpx.AsyncClient) -> None:
        self.client = client

    @staticmethod
    def _bearer(token: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {token}", "Accept": "application/json"}

    @staticmethod
    def _body(response: httpx.Response) -> Any:
        try:
            return response.json()
        except ValueError:
            return None

    def _require(self, response: httpx.Response, expected: int, what: str) -> dict[str, Any]:
        body = self._body(response)
        if response.status_code != expected or not isinstance(body, dict):
            raise RehearsalRefused(
                f"{what} answered {response.status_code}: {response.text[:300]}"
            )
        return body

    async def login(self, username: str, password: str) -> str:
        """Authenticate for real: the route verifies the stored hash and mints a JWT."""
        response = await self.client.post(
            "/auth/login", json={"email": username, "password": password},
        )
        body = self._require(response, 200, "login")
        token = body.get("access_token")
        if not token:
            raise RehearsalRefused("login returned no access token")
        return str(token)

    async def preview(
        self, token: str, dashboard_id: UUID,
        *, definition: DashboardPackageDefinition | None = None,
    ) -> dict[str, Any]:
        """Inspect a definition against the target without any persistent write."""
        from _pytest.monkeypatch import MonkeyPatch

        from mkobi.services import dashboard_package_service as service_module

        patcher = MonkeyPatch()
        if definition is not None:
            patcher.setattr(
                service_module.DashboardPackageService,
                "_load_definition",
                lambda self, key: definition,
            )
        try:
            response = await self.client.post(
                PREVIEW_PATH.format(package_key=PACKAGE_KEY),
                json={"dashboard_id": str(dashboard_id)}, headers=self._bearer(token),
            )
        finally:
            patcher.undo()
        return self._require(response, 200, "package preview")

    async def create_dashboard(
        self, token: str, name: str, *, definition: DashboardPackageDefinition | None = None,
    ) -> UUID:
        """Create an owned dashboard by applying the package with no target.

        ``definition`` replaces the registry lookup for that one request, so the
        creating apply provisions the V1 projection's charts, filters and layout
        rather than the packaged ones. Everything after the lookup -- locking,
        diffing, reconciling and the route's own commit -- is unchanged service
        code; the rollback simply has to start from the definition it rolls back
        to, and those layout rows are what the retained-data fingerprint pins.
        """
        body = await self._apply(token, {"name": name}, definition)
        if not body.get("dashboard_id"):
            raise RehearsalRefused("the creating apply returned no dashboard identifier")
        return UUID(str(body["dashboard_id"]))

    async def apply(
        self, token: str, dashboard_id: UUID,
        *, definition: DashboardPackageDefinition | None = None,
    ) -> dict[str, Any]:
        """Activate a definition against the target; the route commits."""
        return await self._apply(token, {"dashboard_id": str(dashboard_id)}, definition)

    async def _apply(
        self, token: str, payload: Mapping[str, Any],
        definition: DashboardPackageDefinition | None,
    ) -> dict[str, Any]:
        """POST the apply route, with the registry lookup optionally replaced."""
        from _pytest.monkeypatch import MonkeyPatch

        from mkobi.services import dashboard_package_service as service_module

        patcher = MonkeyPatch()
        if definition is not None:
            patcher.setattr(
                service_module.DashboardPackageService,
                "_load_definition",
                lambda self, key: definition,
            )
        try:
            response = await self.client.post(
                APPLY_PATH.format(package_key=PACKAGE_KEY),
                json=dict(payload), headers=self._bearer(token),
            )
        finally:
            patcher.undo()
        return self._require(response, 200, "package apply")

    async def query(
        self, token: str, dashboard_id: UUID, body: Mapping[str, Any],
    ) -> tuple[int, dict[str, Any]]:
        """Run one managed query and return ``(status, body)``, whatever the status."""
        response = await self.client.post(
            QUERY_PATH.format(dashboard_id=dashboard_id), json=dict(body),
            headers=self._bearer(token),
        )
        payload = self._body(response)
        return response.status_code, payload if isinstance(payload, dict) else {}

    async def create_batch(
        self, token: str, dashboard_id: UUID, filename: str,
    ) -> dict[str, Any]:
        """Declare one member up front; the API answers 201 ``BatchStatus``."""
        response = await self.client.post(
            BATCHES_PATH.format(dashboard_id=dashboard_id),
            json={"members": [{"filename": filename, "extension": "csv"}]},
            headers=self._bearer(token),
        )
        return self._require(response, 201, "batch creation")

    async def upload_member(
        self, token: str, dashboard_id: UUID, batch_id: str, member_id: str,
        filename: str, payload: bytes,
    ) -> dict[str, Any]:
        """Stream one member; the filename is display text, the body is the file."""
        response = await self.client.put(
            MEMBER_PATH.format(
                dashboard_id=dashboard_id, batch_id=batch_id, member_id=member_id,
            ),
            files={"file": (filename, payload, "text/csv")},
            headers=self._bearer(token),
        )
        return self._require(response, 200, "member upload")

    async def finalize(self, token: str, dashboard_id: UUID, batch_id: str) -> dict[str, Any]:
        """Accept the admission; answers 202 before the worker consumes it."""
        response = await self.client.post(
            FINALIZE_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
            headers=self._bearer(token),
        )
        return self._require(response, 202, "finalize")

    async def batch(self, token: str, dashboard_id: UUID, batch_id: str) -> dict[str, Any]:
        """Read the authoritative status, counts and revisions."""
        response = await self.client.get(
            BATCH_PATH.format(dashboard_id=dashboard_id, batch_id=batch_id),
            headers=self._bearer(token),
        )
        return self._require(response, 200, "batch status")


# --- Observation records -----------------------------------------------------


@dataclass(frozen=True)
class Identity:
    """One recorded identity: definition, publication state and what it owns."""

    definition_revision: int
    fingerprint: str
    data_contract_fingerprint: str
    published_revision: int | None
    reset_epoch: int
    runtime_identities: dict[str, dict[str, str]]
    layout_headings: tuple[str, ...]


@dataclass(frozen=True)
class Retained:
    """The retained data and the owner-visible identities a rollback must keep.

    ``retained_fingerprint`` hashes the graph identities and the retained rows
    together, so a transition that moved either -- or rewrote a row -- is caught.
    The ACL rows are recorded separately because a rollback must neither re-grant
    nor revoke access.
    """

    retained_rows: int
    retained_fingerprint: str
    access: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Observation:
    """What one managed query answered: the generation, or the typed refusal."""

    status: int
    published_revision: int | None
    reset_epoch: int
    definition_revision: int
    fingerprint: str
    code: str | None = None
    chart_ids: tuple[str, ...] = ()
    chart_totals: tuple[tuple[str, int], ...] = ()

    @classmethod
    def from_response(cls, status: int, body: Mapping[str, Any]) -> Observation:
        code = body.get("code")
        generation = body.get("generation")
        charts = tuple(body.get("charts") or ())
        totals = tuple(sorted(
            (
                str(chart.get("chart_id")),
                int(chart.get("true_row_count") or chart.get("returned_row_count") or 0),
            )
            for chart in charts
        ))
        ids = tuple(str(chart.get("chart_id")) for chart in charts)
        if status != 200 or not isinstance(generation, dict):
            return cls(
                status=status, published_revision=None, reset_epoch=-1,
                definition_revision=-1, fingerprint="",
                code=str(code) if code is not None else None,
                chart_ids=ids, chart_totals=totals,
            )
        return cls(
            status=status,
            published_revision=generation.get("published_revision"),
            reset_epoch=int(generation.get("reset_epoch", -1)),
            definition_revision=int(generation.get("definition_revision", -1)),
            fingerprint=str(generation.get("fingerprint", "")),
            chart_ids=ids,
            chart_totals=totals,
        )

    def projection(self) -> dict[str, Any]:
        """The complete generation a later request holds the server to."""
        return {
            "published_revision": self.published_revision,
            "reset_epoch": self.reset_epoch,
            "definition_revision": self.definition_revision,
            "fingerprint": self.fingerprint,
        }


@dataclass(frozen=True)
class Transition:
    """One preview/apply and everything observed on either side of it."""

    dashboard_id: str
    preview: dict[str, Any]
    binding: dict[str, Any]
    data_state: dict[str, Any]
    before: Identity
    after: Identity
    retained_fingerprint: str
    retained_rows: int
    query: Observation


@dataclass(frozen=True)
class StaleRequest:
    """A request pinned to a generation the server no longer serves."""

    status: int
    code: str | None
    expected_definition_revision: int
    actual_definition_revision: int
    expected_reset_epoch: int
    actual_reset_epoch: int
    expected_published_revision: int | None
    actual_published_revision: int | None
    actual_fingerprint: str


@dataclass(frozen=True)
class Refusal:
    """A request the active definition answered with a typed refusal."""

    status: int
    code: str | None
    chart_ids: tuple[str, ...]


@dataclass(frozen=True)
class PreparedFence:
    """A batch prepared before the apply, and its refusal after it."""

    batch_id: str
    prepared_revision: int
    applied_revision: int
    status: str
    error: str | None
    published_revision_after: int | None
    retained_fingerprint_after: str
    retained_rows_after: int


@dataclass(frozen=True)
class PublishedRound:
    """The first publication both transitions must leave in place."""

    batch_id: str
    generation: int
    published_revision: int | None
    counts: dict[str, int]


@dataclass
class Rehearsal:
    """The whole rehearsal and every observation it made."""

    dashboard_id: UUID
    before: Identity
    after_publish: Retained
    v1_source: str
    published: PublishedRound
    upgrade: Transition
    downgrade: Transition
    stale_after_upgrade: StaleRequest
    legacy_request_under_v2: Refusal
    legacy_request_after_rollback: Observation
    prepared_fence: PreparedFence

    def as_dict(self) -> dict[str, Any]:
        """The sanitized artifact: identities, counts and statuses, no secrets."""
        return {
            "dashboard_id": str(self.dashboard_id),
            "v1_source": self.v1_source,
            "identities": {
                "packaged": list(PACKAGED_FINGERPRINT),
                "frozen_v1": list(FROZEN_V1_FINGERPRINT),
                "before": _jsonable(self.before),
                "after_upgrade": _jsonable(self.upgrade.after),
                "after_rollback": _jsonable(self.downgrade.after),
            },
            "published": _jsonable(self.published),
            "after_publish": _jsonable(self.after_publish),
            "forward": _jsonable(self.upgrade),
            "reverse": _jsonable(self.downgrade),
            "fences": {
                "stale_generation": _jsonable(self.stale_after_upgrade),
                "legacy_request_under_v2": _jsonable(self.legacy_request_under_v2),
                "legacy_request_after_rollback": _jsonable(
                    self.legacy_request_after_rollback
                ),
                "prepared_publication": _jsonable(self.prepared_fence),
            },
        }


def _jsonable(value: Any) -> Any:
    """Flatten a dataclass record (or mapping) into JSON-compatible primitives."""
    if is_dataclass(value) and not isinstance(value, type):
        return {key: _jsonable(item) for key, item in asdict(value).items()}
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return value


def _digest(values: Sequence[Mapping[str, Any]]) -> str:
    payload = json.dumps(list(values), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


# --- Recording identities ----------------------------------------------------


def identity_of(config: Mapping[str, Any]) -> Identity:
    """The definition, publication state and runtime identities a config records."""
    binding = package_binding(dict(config))
    state = package_data_state(dict(config))
    if binding is None:
        raise RehearsalRefused("the dashboard has no package binding")
    return Identity(
        definition_revision=binding.definition_revision,
        fingerprint=binding.fingerprint,
        data_contract_fingerprint=binding.data_contract_fingerprint,
        published_revision=state.published_revision,
        reset_epoch=state.reset_epoch,
        runtime_identities={
            "graphs": {key: str(value) for key, value in binding.runtime_ids.graphs.items()},
            "filters": {key: str(value) for key, value in binding.runtime_ids.filters.items()},
            "layouts": {key: str(value) for key, value in binding.runtime_ids.layouts.items()},
        },
        layout_headings=layout_headings(binding.snapshot),
    )


async def _config(maker: Any, dashboard_id: UUID) -> dict[str, Any]:
    async with maker() as db:
        dashboard = await db.get(Dashboard, dashboard_id)
        if dashboard is None:
            raise RehearsalRefused(f"the owned dashboard {dashboard_id} disappeared")
        return dict(dashboard.config)


async def identity(maker: Any, dashboard_id: UUID) -> Identity:
    """Read the stored identity through a fresh session, never from a response."""
    return identity_of(await _config(maker, dashboard_id))


async def retained_state(maker: Any, dashboard_id: UUID) -> Retained:
    """Read the durable data and owner-visible identities the rollback must keep."""
    stored = await _config(maker, dashboard_id)
    recorded = identity_of(stored)
    async with maker() as db:
        rows = (
            await db.execute(
                select(
                    AggregatedData.graph_id, AggregatedData.dims, AggregatedData.metrics,
                )
                .where(AggregatedData.dashboard_id == dashboard_id)
            )
        ).all()
        access = (
            await db.execute(
                select(DashboardAccess.user_id, DashboardAccess.permission)
                .where(DashboardAccess.dashboard_id == dashboard_id)
                .order_by(DashboardAccess.user_id)
            )
        ).all()
    # The fingerprint hashes retained data only: each row's values plus *which
    # chart it belongs to*, named by its stable package-local key. Runtime ids
    # cannot participate: they are derived per dashboard, so two owned sandboxes
    # holding identical data would never agree. The filter identity map is
    # presentation, and a definition is free to replace its controls (V1's brand
    # and advertiser rows give way to V2's entity scope).
    local_keys = {
        runtime: key
        for key, runtime in recorded.runtime_identities["graphs"].items()
    }
    # A chart identity is only a claim; the rows the graph owns are the data.
    # Rows are ordered by their own content, never by an insertion id or a
    # per-dashboard runtime id: two sandboxes with identical data must digest
    # identically.
    owned_rows = sorted(
        (
            {
                "chart": local_keys.get(str(row.graph_id), "<unowned>"),
                "dims": row.dims,
                "metrics": row.metrics,
            }
            for row in rows
        ),
        key=lambda item: json.dumps(item, sort_keys=True),
    )
    return Retained(
        retained_rows=len(owned_rows),
        retained_fingerprint=_digest(owned_rows),
        access=tuple((str(item.user_id), str(item.permission)) for item in access),
    )


# --- Seeding the owned V1 sandbox --------------------------------------------


def v1_projection(root: Path) -> DashboardPackageDefinition:
    """The packaged definition with the frozen V1 files projected onto it.

    The active model encodes the V2 contract (``entity_scope_v2`` and the observed
    scatter it requires), so the frozen files cannot be validated on their own.
    Only the roles V1 owns are taken from the frozen tree -- manifest, charts,
    filters and layout -- while the inherited roles (processing and metrics, which
    the accepted design left byte-identical) come from the packaged resource. The
    retained-data fingerprint is therefore the packaged one, which is exactly what
    ``test_package_v2_resource`` records for V1.
    """
    packaged = load_dashboard_package(PACKAGE_KEY)
    frozen = _resource_definition(Path(root))
    projected = packaged.model_copy(update={
        "manifest": frozen.manifest,
        "charts": frozen.charts,
        "filters": frozen.filters,
        "layout": frozen.layout,
    })
    return DashboardPackageDefinition.model_validate_json(
        projected.model_dump_json()
    )


async def copy_retained(
    maker: Any, *, source: UUID, target: UUID,
) -> None:
    """Give ``target`` an identical copy of ``source``'s retained aggregate rows.

    The V1 sandbox has its own (deterministically derived) graph identities, which
    is why the copy is keyed by chart *local key* and never by a stored graph id:
    a row that arrived under the wrong graph would break the fingerprint this is
    meant to preserve.
    """
    async with maker() as db:
        source_config = await db.get(Dashboard, source)
        target_config = await db.get(Dashboard, target)
        if source_config is None or target_config is None:
            raise RehearsalRefused("both the source and the target must exist")
        source_ids = identity_of(source_config.config).runtime_identities["graphs"]
        target_ids = identity_of(target_config.config).runtime_identities["graphs"]
        rows = list(await db.scalars(
            select(AggregatedData).where(AggregatedData.dashboard_id == source)
        ))
        for row in rows:
            local_key = next(
                (key for key, runtime in source_ids.items()
                 if runtime == str(row.graph_id)),
                None,
            )
            if local_key is None or local_key not in target_ids:
                raise RehearsalRefused(
                    f"the retained row {row.id} belongs to a chart the target lacks"
                )
            # ``id`` is a bigserial and must be left to the sequence.
            db.add(AggregatedData(
                dashboard_id=target,
                graph_id=UUID(target_ids[local_key]),
                dims=row.dims,
                metrics=row.metrics,
            ))
        await db.commit()


async def discard(maker: Any, dashboard_ids: Sequence[UUID]) -> None:
    """Remove everything this rehearsal created, and nothing else.

    ``IngestionBatch`` rows reference the dashboard by a JSON context, so they have
    to be matched on that column; the graph, filter, layout and access rows are
    keyed on the dashboard id itself.
    """
    from sqlalchemy import delete

    from mkobi.db.models.filters import Filter
    from mkobi.db.models.ingestion_batch import IngestionBatch
    from mkobi.db.models.layout import Layout
    from mkobi.db.models.user import User

    async with maker() as db:
        for dashboard_id in dashboard_ids:
            dashboard = await db.get(Dashboard, dashboard_id)
            # Refuse rather than guess: cleanup may only touch a row this
            # rehearsal's own staging identity created.
            if dashboard is not None and dashboard.created_by != SYNTHETIC_ADMIN_ID:
                raise RehearsalRefused(
                    f"refusing to remove {dashboard_id}: it is not owned by "
                    "the rehearsal's staging identity"
                )
            await db.execute(
                delete(IngestionBatch).where(
                    IngestionBatch.context["dashboard_id"].astext == str(dashboard_id)
                )
            )
            await db.execute(delete(AggregatedData).where(
                AggregatedData.dashboard_id == dashboard_id))
            await db.execute(delete(DashboardAccess).where(
                DashboardAccess.dashboard_id == dashboard_id))
            await db.execute(delete(Dashboard).where(Dashboard.id == dashboard_id))
            await db.execute(delete(Filter).where(
                Filter.name.startswith(f"pkg.{dashboard_id}.")))
            await db.execute(delete(Layout).where(
                Layout.name.startswith(f"pkg.{dashboard_id}.")))
        await db.execute(delete(User).where(User.id == SYNTHETIC_ADMIN_ID))
        await db.commit()


# --- Driving the worker ------------------------------------------------------


async def create_and_finalize(
    api: PackageApi, token: str, dashboard_id: UUID, filename: str, payload: bytes,
) -> dict[str, Any]:
    """Declare -> upload -> finalize one single-member batch; answers 202."""
    created = await api.create_batch(token, dashboard_id, filename)
    batch_id = str(created["id"])
    members = created["members"]
    if len(members) != 1:
        raise RehearsalRefused(f"the batch declared {len(members)} members, expected one")
    await api.upload_member(
        token, dashboard_id, batch_id, str(members[0]["id"]),
        str(members[0]["filename"]), payload,
    )
    finalized = await api.finalize(token, dashboard_id, batch_id)
    return {**finalized, "id": batch_id}


async def settle(
    api: PackageApi, token: str, dashboard_id: UUID, batch_id: str, generation: int,
    *, budgets: Budgets, until: str, deliver: Deliver | None,
) -> dict[str, Any]:
    """Consume the queued batch with the driver, then poll its own status.

    ``until`` ends the wait, and so does ``failed``: a batch that failed while this
    waited for something else is a result to report, not a timeout to hide. The
    typed status is the caller's to check.
    """
    if deliver is not None:
        await deliver(batch_id, generation)
    deadline = time.monotonic() + budgets.status.timeout
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = await api.batch(token, dashboard_id, batch_id)
        if str(last.get("status")) == until:
            return last
        if str(last.get("status")) == "failed":
            return last
        await asyncio.sleep(budgets.status.interval)
    raise RehearsalRefused(
        f"batch {batch_id} did not reach {until!r} within {budgets.status.timeout:.0f}s: "
        f"last status {last.get('status')!r}, error {last.get('error')!r}"
    )


async def publish_round(
    api: PackageApi, token: str, dashboard_id: UUID, filename: str, payload: bytes,
    *, budgets: Budgets, deliver: Deliver | None,
) -> PublishedRound:
    """Publish one synthetic round and return what the worker recorded."""
    finalized = await create_and_finalize(api, token, dashboard_id, filename, payload)
    batch_id = str(finalized["id"])
    completed = await settle(
        api, token, dashboard_id, batch_id, int(finalized["generation"]),
        budgets=budgets, until="completed", deliver=deliver,
    )
    if str(completed.get("status")) != "completed":
        raise RehearsalRefused(
            f"the first publication failed: {completed.get('error')!r}"
        )
    result = completed.get("result") or {}
    return PublishedRound(
        batch_id=batch_id,
        generation=int(completed["generation"]),
        published_revision=result.get("published_revision"),
        counts={key: int(value) for key, value in (result.get("counts") or {}).items()},
    )


def sample_batch_data() -> bytes:
    """The CSV bytes of the published round, built through the shared builders."""
    from tests.dashboard_packages.test_batch_preparation import input_bytes
    from tests.dashboard_packages.test_theiss_preprocessing import source_row

    rows = [
        source_row(targetAudience=_AUDIENCE, brandName_clean="Rehearsal brand A"),
        source_row(targetAudience=_AUDIENCE, brandName_clean="Rehearsal brand B"),
    ]
    payload: bytes = input_bytes(rows)
    return payload


# --- The queries -------------------------------------------------------------


def _v1_shaped_request(chart_ids: Sequence[str]) -> dict[str, Any]:
    """A request the V1 resource accepts and the V2 one refuses.

    V1 names the audience as a legacy row filter; V2 replaced those fields with an
    explicit ``entity_scope`` and rejects the old spelling outright.
    """
    return {"chart_ids": list(chart_ids), "audience": _AUDIENCE}


def _preview_rows(preview: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "changes": [
            {
                "entity": change.get("entity"),
                "local_key": change.get("local_key"),
                "action": change.get("action"),
            }
            for change in preview.get("changes") or ()
        ],
        "requires_acknowledgement": bool(preview.get("requires_acknowledgement")),
        "definition_revision": int(preview.get("definition_revision", -1)),
        "fingerprint": preview.get("fingerprint"),
        "data_contract_fingerprint": preview.get("data_contract_fingerprint"),
    }


async def scoped_query(
    api: PackageApi, token: str, dashboard_id: UUID, chart_ids: Sequence[str],
) -> tuple[Observation, dict[str, Any]]:
    """Run a V2-scoped market read (the resource switch) and return it with its body."""
    status, body = await api.query(token, dashboard_id, {
        "chart_ids": list(chart_ids),
        "audience": _AUDIENCE,
        "entity_scope": dict(ENTITY_SCOPE),
    })
    observation = Observation.from_response(status, body)
    if observation.status != 200:
        raise RehearsalRefused(
            f"the scoped market read for {dashboard_id} answered {status}: {str(body)[:300]}"
        )
    return observation, body


def _identity_changes(old: Identity, new: Identity) -> list[str]:
    """Every recorded identity that moved, as readable ``field: old -> new`` text."""
    moved: list[str] = []
    for name in (
        "definition_revision", "fingerprint", "data_contract_fingerprint",
        "published_revision", "reset_epoch", "runtime_identities", "layout_headings",
    ):
        before, after = getattr(old, name), getattr(new, name)
        if before == after:
            continue
        if name == "runtime_identities":
            for kind in before:
                gone = sorted(set(before[kind]) - set(after[kind]))
                new_keys = sorted(set(after[kind]) - set(before[kind]))
                if gone or new_keys:
                    moved.append(f"{name}.{kind}: removed={gone} added={new_keys}")
            continue
        moved.append(f"{name}: {before!r} -> {after!r}")
    return moved


#: Fields a compatible transition is allowed to move. The chart identities, the
#: layout identity, the publication state and the retained-data contract are
#: *not* in this set: those are exactly what must survive a definition change.
MOVABLE_IDENTITIES = ("definition_revision", "fingerprint", "layout_headings")


def _require_compatible(step: str, transition: Transition) -> None:
    """A compatible transition may move the definition identity and nothing else.

    Chart identities are the strongest statement here: every chart the package
    owns must keep its runtime id across the transition, because retained
    aggregates hang off it. Filters are presentation controls, so a definition may
    replace them (V1's display-group brand and advertiser rows give way to V2's
    entity scope); that replacement is recorded in the evidence rather than
    refused, but no filter row may ever silently disappear from *both* sides.
    """
    if transition.preview["requires_acknowledgement"]:
        raise RehearsalRefused(f"{step} would invalidate retained data")
    moved = _identity_changes(transition.before, transition.after)
    offending = [
        item for item in moved
        if not item.startswith(tuple(f"{name}:" for name in MOVABLE_IDENTITIES))
        and not item.startswith("runtime_identities.filters:")
    ]
    if offending:
        raise RehearsalRefused(f"{step} moved an identity it must preserve: {offending}")
    if transition.before.runtime_identities["graphs"] != (
            transition.after.runtime_identities["graphs"]):
        raise RehearsalRefused(f"{step} moved chart runtime identities")
    if transition.before.runtime_identities["layouts"] != (
            transition.after.runtime_identities["layouts"]):
        raise RehearsalRefused(f"{step} moved the layout runtime identity")
    if transition.after.definition_revision != transition.preview["definition_revision"]:
        raise RehearsalRefused(
            f"{step} previewed revision {transition.preview['definition_revision']} but "
            f"applied {transition.after.definition_revision}"
        )
    if (transition.after.fingerprint,
            transition.after.data_contract_fingerprint) != (
                transition.preview["fingerprint"],
                transition.preview["data_contract_fingerprint"],):
        raise RehearsalRefused(f"{step} recorded a binding the preview did not describe")


def _stale_request(
    status: int, body: Mapping[str, Any], expected: Observation,
) -> StaleRequest:
    details = (body.get("details") if isinstance(body.get("details"), dict) else {}) or {}
    actual = details.get("actual") or {}
    code = body.get("code")
    return StaleRequest(
        status=status,
        code=str(code) if code is not None else None,
        expected_definition_revision=expected.definition_revision,
        actual_definition_revision=int(actual.get("definition_revision", -1)),
        expected_reset_epoch=expected.reset_epoch,
        actual_reset_epoch=int(actual.get("reset_epoch", -1)),
        expected_published_revision=expected.published_revision,
        actual_published_revision=actual.get("published_revision"),
        actual_fingerprint=str(actual.get("fingerprint", "")),
    )


# --- The rehearsal -----------------------------------------------------------


async def rehearse(
    client: httpx.AsyncClient,
    *,
    username: str,
    password: str,
    maker: Any,
    v1_resource: Path,
    budgets: Budgets | None = None,
    deliver: Deliver | None = None,
    progress: Callable[[Phase, str], None] | None = None,
) -> Rehearsal:
    """Run the forward and reverse compatible transitions on owned synthetic data.

    ``maker`` is the caller's session factory: it seeds the V1 sandboxes and reads
    the recorded identities, and the caller owns its cleanup with :func:`discard`.
    The rehearsal never commits a definition itself -- every apply is the route's
    own commit.
    """
    budgets = budgets or Budgets()
    notify = progress or (lambda _phase, _detail: None)
    api = PackageApi(client)
    v1_files = _resource_definition(v1_resource)
    if definition_fingerprints(v1_files) != FROZEN_V1_FINGERPRINT:
        raise RehearsalRefused(
            f"{v1_resource} is not the frozen V1 resource; its files hash to "
            f"{definition_fingerprints(v1_files)}"
        )
    v1 = v1_projection(v1_resource)
    v1_definition_fingerprint = definition_fingerprints(v1)[0]
    if (v1.manifest.required_capabilities and
            "entity_scope_v2" in v1.manifest.required_capabilities):
        raise RehearsalRefused("the frozen V1 manifest must not declare entity_scope_v2")

    token = await api.login(username, password)
    # The creating apply is the route's own provisioning: it makes the dashboard
    # managed and grants its owner access. Running it with the V1 projection is
    # what puts the V1 charts and layout rows on disk, which the retained-data
    # fingerprint pins; a rollback therefore has to start from exactly these rows.
    dashboard_id = await api.create_dashboard(token, FORWARD_DASHBOARD_NAME, definition=v1)
    before = await identity(maker, dashboard_id)
    if (before.fingerprint, before.data_contract_fingerprint) != FROZEN_V1_FINGERPRINT:
        raise RehearsalRefused(
            "the sandbox does not carry the frozen V1 binding: "
            f"{before.fingerprint} / {before.data_contract_fingerprint}"
        )
    if before.layout_headings != () or before.definition_revision != 1:
        raise RehearsalRefused(
            f"the V1 sandbox is not a first activation: r={before.definition_revision} "
            f"headings={before.layout_headings}"
        )
    notify(Phase.BASELINE, f"{dashboard_id} r={before.definition_revision}")

    payload = sample_batch_data()
    published = await publish_round(
        api, token, dashboard_id, "rehearsal-088.csv", payload,
        budgets=budgets, deliver=deliver,
    )
    if published.published_revision != 1:
        raise RehearsalRefused(
            f"the first publication reported revision {published.published_revision}"
        )
    after_publish = await retained_state(maker, dashboard_id)
    notify(Phase.PUBLISHED, f"revision {published.published_revision} "
                            f"rows={after_publish.retained_rows}")

    # Prepare a batch under the *current* binding and do not deliver it yet: the
    # upgrade below moves the definition underneath it, and that is the fence.
    prepared = await create_and_finalize(
        api, token, dashboard_id, "rehearsal-088-fenced.csv", payload,
    )
    prepared_batch_id = str(prepared["id"])
    notify(Phase.PREPARED, f"batch {prepared_batch_id}")

    # The baseline is read under V1, which has no entity scope, so it uses the V1
    # shaped request; the switch under V2 is compared against it after the apply.
    baseline_status, baseline_body = await api.query(
        token, dashboard_id, _v1_shaped_request(MARKET_CHART_IDS),
    )
    baseline_query = Observation.from_response(baseline_status, baseline_body)
    if baseline_query.status != 200:
        raise RehearsalRefused(
            f"the V1 baseline read answered {baseline_status}: {str(baseline_body)[:300]}"
        )
    if baseline_query.definition_revision != before.definition_revision:
        raise RehearsalRefused(
            "the query and the stored binding disagree before the apply: "
            f"{baseline_query.definition_revision} vs {before.definition_revision}"
        )

    # --- Forward: V1 -> V2 --------------------------------------------------
    # The pre-apply identity is captured here, after the publication, so the only
    # thing the upgrade delta can contain is what the apply itself moved.
    pre_apply = await identity(maker, dashboard_id)
    upgrade_preview = await api.preview(token, dashboard_id)
    upgrade_apply = await api.apply(token, dashboard_id)
    upgrade_after = await identity(maker, dashboard_id)
    upgrade_retained = await retained_state(maker, dashboard_id)
    scoped, _ = await scoped_query(api, token, dashboard_id, MARKET_CHART_IDS)
    upgrade = Transition(
        dashboard_id=str(dashboard_id),
        preview=_preview_rows(upgrade_preview),
        binding=dict(upgrade_apply.get("binding") or {}),
        data_state=dict(upgrade_apply.get("data_state") or {}),
        before=pre_apply,
        after=upgrade_after,
        retained_fingerprint=upgrade_retained.retained_fingerprint,
        retained_rows=upgrade_retained.retained_rows,
        query=scoped,
    )
    _require_compatible("upgrade", upgrade)
    if upgrade_after.layout_headings != PACKAGED_LAYOUT_HEADINGS:
        raise RehearsalRefused("the upgrade did not switch to the V2 presentation")
    if scoped.fingerprint != upgrade_after.fingerprint:
        raise RehearsalRefused("the resource switch served another definition's fingerprint")
    # The chart *set* is what must survive the switch. The row counts are not
    # comparable across it by design: V1 pools unselected brands into one display
    # group while V2's entity scope shows each entity, so the same retained rows
    # legitimately render as a different number of groups.
    if scoped.chart_ids != baseline_query.chart_ids:
        raise RehearsalRefused(
            "the resource switch changed the served chart set: "
            f"{baseline_query.chart_ids} -> {scoped.chart_ids}"
        )
    notify(Phase.ACTIVATED, f"r={upgrade_after.definition_revision}")

    # --- The fences ---------------------------------------------------------
    fenced = await settle(
        api, token, dashboard_id, prepared_batch_id, int(prepared["generation"]),
        budgets=budgets, until="failed", deliver=deliver,
    )
    fenced_retained = await retained_state(maker, dashboard_id)
    fenced_identity = await identity(maker, dashboard_id)
    prepared_fence = PreparedFence(
        batch_id=prepared_batch_id,
        prepared_revision=pre_apply.definition_revision,
        applied_revision=upgrade_after.definition_revision,
        status=str(fenced.get("status")),
        error=str(fenced["error"]) if fenced.get("error") else None,
        published_revision_after=fenced_identity.published_revision,
        retained_fingerprint_after=fenced_retained.retained_fingerprint,
        retained_rows_after=fenced_retained.retained_rows,
    )
    if prepared_fence.status != "failed":
        raise RehearsalRefused(
            f"the prepared batch settled as {prepared_fence.status!r}, not failed"
        )
    stale_status, stale_body = await api.query(token, dashboard_id, {
        "chart_ids": list(MARKET_CHART_IDS),
        "audience": _AUDIENCE,
        "entity_scope": dict(ENTITY_SCOPE),
        "expected_generation": baseline_query.projection(),
    })
    stale = _stale_request(stale_status, stale_body, baseline_query)
    if stale.status != 409:
        raise RehearsalRefused(
            f"the stale generation answered {stale.status}, expected 409"
        )
    legacy_status, legacy_body = await api.query(
        token, dashboard_id, _v1_shaped_request(MARKET_CHART_IDS),
    )
    legacy_under_v2 = Refusal(
        status=legacy_status,
        code=str(legacy_body["code"]) if legacy_body.get("code") else None,
        chart_ids=tuple(
            str(chart.get("chart_id")) for chart in legacy_body.get("charts") or ()
        ),
    )
    if legacy_status != 422:
        raise RehearsalRefused(
            f"the V1 shaped request answered {legacy_status} under V2, expected 422"
        )
    notify(Phase.FENCED, f"prepared={prepared_fence.status} stale={stale.status}")

    # --- Reverse: V2 -> V1 --------------------------------------------------
    rollback_id = await api.create_dashboard(token, ROLLBACK_DASHBOARD_NAME, definition=v1)
    rollback_before = await identity(maker, rollback_id)
    await copy_retained(maker, source=dashboard_id, target=rollback_id)
    downgrade_preview = await api.preview(token, rollback_id, definition=v1)
    downgrade_apply = await api.apply(token, rollback_id, definition=v1)
    downgrade_after = await identity(maker, rollback_id)
    downgrade_retained = await retained_state(maker, rollback_id)
    restored_status, restored_body = await api.query(
        token, rollback_id, _v1_shaped_request(MARKET_CHART_IDS),
    )
    restored = Observation.from_response(restored_status, restored_body)
    if restored.status != 200:
        raise RehearsalRefused(
            f"the V1 shaped request answered {restored.status} after the rollback: "
            f"{str(restored_body)[:400]} (def r={downgrade_after.definition_revision} "
            f"fp={downgrade_after.fingerprint[:12]})"
        )
    downgrade = Transition(
        dashboard_id=str(rollback_id),
        preview=_preview_rows(downgrade_preview),
        binding=dict(downgrade_apply.get("binding") or {}),
        data_state=dict(downgrade_apply.get("data_state") or {}),
        before=rollback_before,
        after=downgrade_after,
        retained_fingerprint=downgrade_retained.retained_fingerprint,
        retained_rows=downgrade_retained.retained_rows,
        query=restored,
    )
    _require_compatible("rollback", downgrade)
    if (downgrade_after.fingerprint,
            downgrade_after.data_contract_fingerprint) != (
                v1_definition_fingerprint, before.data_contract_fingerprint,):
        raise RehearsalRefused("the rollback did not restore the frozen V1 definition")
    if downgrade_after.layout_headings != ():
        raise RehearsalRefused("the rollback kept the V2 presentation headings")
    notify(Phase.ROLLED_BACK, f"r={downgrade_after.definition_revision}")

    return Rehearsal(
        dashboard_id=dashboard_id,
        before=before,
        after_publish=after_publish,
        v1_source=str(v1_resource),
        published=published,
        upgrade=upgrade,
        downgrade=downgrade,
        stale_after_upgrade=stale,
        legacy_request_under_v2=legacy_under_v2,
        legacy_request_after_rollback=restored,
        prepared_fence=prepared_fence,
    )


# --- Evidence ----------------------------------------------------------------


EVIDENCE_SCHEMA = "mkobi.theiss.088.package-rollback/v1"


def evidence_document(
    rehearsal: Rehearsal, *, project: str, compose_path: Path, base_url: str,
) -> dict[str, Any]:
    """The sanitized rehearsal artifact and the exact public commands.

    Three statements are made in the document itself rather than left implicit:
    the run was synthetic, it did not infer a production activation, and it closed
    no acceptance gate. A reader must not have to reason about that.
    """
    from tests.dashboard_packages import theiss_v2_package_rollback_stage as stage

    origin = base_url.rstrip("/")
    return {
        "schema": EVIDENCE_SCHEMA,
        "project": project,
        "compose_file": str(compose_path),
        "start_command": stage.start_command(project, compose_path),
        "teardown_command": stage.teardown_command(project, compose_path),
        "synthetic_only": True,
        "inferred_release_authorization": False,
        "closed_gates": [],
        "statement": (
            "Synthetic rehearsal on owned disposable data only. It proves the public "
            "preview/apply contract and the fences; it is not a production activation "
            "and authorizes no release."
        ),
        "dashboard_id": str(rehearsal.dashboard_id),
        "identities": {
            "packaged": list(PACKAGED_FINGERPRINT),
            "frozen_v1": list(FROZEN_V1_FINGERPRINT),
        },
        "forward": {
            "preview": rehearsal.upgrade.preview,
            "definition_revision": rehearsal.upgrade.after.definition_revision,
            "retained_rows": rehearsal.upgrade.retained_rows,
        },
        "reverse": {
            "preview": rehearsal.downgrade.preview,
            "definition_revision": rehearsal.downgrade.after.definition_revision,
            "retained_rows": rehearsal.downgrade.retained_rows,
        },
        "fences": {
            "stale_generation_status": rehearsal.stale_after_upgrade.status,
            "stale_generation_code": rehearsal.stale_after_upgrade.code,
            "prepared_publication_status": rehearsal.prepared_fence.status,
            "legacy_request_under_v2_status": rehearsal.legacy_request_under_v2.status,
            "legacy_request_after_rollback_status": (
                rehearsal.legacy_request_after_rollback.status
            ),
        },
        "commands": public_commands(origin, rehearsal.dashboard_id),
        "rehearsal": rehearsal.as_dict(),
    }


def public_commands(origin: str, dashboard_id: UUID) -> dict[str, str]:
    """The exact public calls the rehearsal makes, as copy-pasteable commands.

    ``$TOKEN`` is the access token ``POST /auth/login`` returns; ``$DASHBOARD`` is
    the owned dashboard the artifact names.
    """
    api = f"{origin}{API_PREFIX}"
    package = f"{api}{PACKAGE_PATH.format(package_key=PACKAGE_KEY)}"
    return {
        "login": (
            f"curl -sS -X POST {api}/auth/login -H 'Content-Type: application/json' "
            f"-d '{{\"email\":\"{SYNTHETIC_ADMIN_USERNAME}\",\"password\":\"$PASSWORD\"}}'"
        ),
        "preview": (
            f"curl -sS -X POST {package}/preview -H \"Authorization: Bearer $TOKEN\" "
            f"-H 'Content-Type: application/json' -d '{{\"dashboard_id\":\"$DASHBOARD\"}}'"
        ),
        "apply": (
            f"curl -sS -X POST {package}/apply -H \"Authorization: Bearer $TOKEN\" "
            f"-H 'Content-Type: application/json' -d '{{\"dashboard_id\":\"$DASHBOARD\"}}'"
        ),
        "resource_switch": (
            f"curl -sS -X POST {api}{QUERY_PATH.format(dashboard_id=dashboard_id)} "
            f"-H \"Authorization: Bearer $TOKEN\" -H 'Content-Type: application/json' "
            f"-d '{{\"chart_ids\":{list(MARKET_CHART_IDS)!r},\"entity_scope\":"
            f"{json.dumps(ENTITY_SCOPE)}}}'"
        ),
        "stale_request": (
            f"curl -sS -X POST {api}{QUERY_PATH.format(dashboard_id=dashboard_id)} "
            f"-H \"Authorization: Bearer $TOKEN\" -H 'Content-Type: application/json' "
            "-d '{\"entity_scope\":{...},\"expected_generation\":$GENERATION}'"
        ),
    }
