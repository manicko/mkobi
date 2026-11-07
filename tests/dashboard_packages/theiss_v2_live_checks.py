"""Headless DV2 scoped HTTP probe over the public batch and query routes.

Plan 26 DV2-3-VERIFY: "First run the same two scoped POST bodies and options-only
commands headlessly." This module is that first run. It reproduces the browser
gate through the public API before a browser opens and emits sanitized evidence
(statuses, chart IDs, generation, numeric centres) for ``G-PRESENTATION``.

The probe owns no network, no clock and no credentials:

* :class:`ProbeTarget` reads the isolated base URL, the authorized dashboard IDs
  and the credentials from the environment only. There is no argument that
  accepts a literal credential.
* The network client is injected as a callable object with one ``fetch`` method,
  so every test drives exact request construction without a socket.
* A :class:`ProbeClock` supplies monotonic time and bounded waits, so the
  deadline and transport-failure exits are deterministic.

Terminal behaviour is a *synthetic verdict*, never a hang or a raised transport
error: a dropped connection, an expired deadline or an unresolved overlap
warning ends the run with a typed :class:`ProbeReport` whose ``verdict`` names
the outcome. Only :class:`ProbeConfigurationError` is raised, and only before
any request is issued (a missing variable, a non-isolated target, a manifest that
is not bound to this probe's generation).

The fixture is the 002 artifact and is never regenerated: the caller passes the
``LiveFixture`` manifest and CSV bytes that
:mod:`tests.dashboard_packages.theiss_v2_live_fixture` already produced.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit
from uuid import UUID

from mkobi.app import API_PREFIX
from tests.dashboard_packages import theiss_v2_live_fixture as fixture

# --- Environment contract ----------------------------------------------------

ENV_BASE_URL = "MKOBI_DV2_BASE_URL"
ENV_USERNAME = "MKOBI_DV2_USERNAME"
ENV_PASSWORD = "MKOBI_DV2_PASSWORD"
ENV_DASHBOARD_ID = "MKOBI_DV2_DASHBOARD_ID"
ENV_LOW_BUDGET_ID = "MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID"
ENV_V1_ID = "MKOBI_DV2_V1_DASHBOARD_ID"
REQUIRED_ENV: tuple[str, ...] = (
    ENV_BASE_URL,
    ENV_USERNAME,
    ENV_PASSWORD,
    ENV_DASHBOARD_ID,
    ENV_LOW_BUDGET_ID,
    ENV_V1_ID,
)

# The isolated target is a loopback or an explicit container host. Any public
# host is refused before a single credential leaves the process.
ISOLATED_HOSTS: frozenset[str] = frozenset(
    {"localhost", "127.0.0.1", "::1", "test-app", "app", "mkobi-test", "testserver"}
)

# --- Probe bounds ------------------------------------------------------------

MAX_POLL_INTERVAL = 2.0
POLL_INITIAL_INTERVAL = 0.25
# Every request inherits the remaining probe budget, never an unbounded wait.
MAX_REQUEST_TIMEOUT = 30.0

# --- Chart vocabulary (the marked definition's declared order) ---------------

MARKET_CHART_IDS: tuple[str, ...] = (
    "annual-brand-volume",
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
)
STRUCTURE_CHART_IDS: tuple[str, ...] = (
    "duration-mix",
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "position-mix",
    "channel-mix",
    "weekly-weight-scatter",
)
SCATTER_CHART_ID = "weekly-weight-scatter"
MEASURE_ID = "RtgPerSum"
OPTIONS_CONTROL_ID = "entity_ids"
CATEGORY_CONTROL_ID = "category"

# --- Batch lifecycle vocabulary ---------------------------------------------

BATCH_MEMBER_FILENAME = fixture.CSV_NAME
BATCH_MEMBER_MEDIA_TYPE = "text/csv"

FAILED_STEP_STATUSES: frozenset[str] = frozenset({"failed", "cancelled", "expired"})
PENDING_STEP_STATUSES: frozenset[str] = frozenset({"admitting", "queued", "preparing"})
SCATTER_FOUND = "profile_scatter"


class ProbeConfigurationError(ValueError):
    """A probe that cannot start: the environment or the manifest is not usable."""


class ProbeClock(Protocol):
    """The two clock reads the probe needs; tests inject a deterministic one."""

    def monotonic(self) -> float:
        """Return the current monotonic seconds."""

    def sleep(self, seconds: float) -> None:
        """Wait ``seconds`` of wall time."""


class ProbeHttpClient(Protocol):
    """One request/response exchange, so the probe never owns a transport."""

    def fetch(
        self, method: str, url: str, *, headers: dict[str, str],
        json_body: Any = None, files: Any = None, timeout: float,
    ) -> tuple[int, Any]:
        """Return ``(status_code, decoded_json)`` or raise a transport error."""


@dataclass(frozen=True)
class ProbeTarget:
    """The isolated API target and the credentials it accepts."""

    base_url: str
    username: str
    password: str
    dashboard_id: UUID
    low_budget_dashboard_id: UUID
    v1_dashboard_id: UUID

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> ProbeTarget:
        """Read the complete target from environment values, refusing any gap."""
        missing = [name for name in REQUIRED_ENV if not environment.get(name, "").strip()]
        if missing:
            raise ProbeConfigurationError(
                "Missing probe environment variables: " + ", ".join(missing)
            )
        base_url = environment[ENV_BASE_URL].rstrip("/")
        host = (urlsplit(base_url).hostname or "").lower()
        if host not in ISOLATED_HOSTS:
            raise ProbeConfigurationError(
                f"{ENV_BASE_URL} must be an isolated loopback or container host, got {host!r}"
            )
        return cls(
            base_url=base_url,
            username=environment[ENV_USERNAME],
            password=environment[ENV_PASSWORD],
            dashboard_id=_uuid_env(environment, ENV_DASHBOARD_ID),
            low_budget_dashboard_id=_uuid_env(environment, ENV_LOW_BUDGET_ID),
            v1_dashboard_id=_uuid_env(environment, ENV_V1_ID),
        )


def _uuid_env(environment: Mapping[str, str], name: str) -> UUID:
    try:
        return UUID(environment[name])
    except ValueError as exc:
        raise ProbeConfigurationError(f"{name} must be a UUID") from exc


# --- Fixture manifest --------------------------------------------------------


@dataclass(frozen=True)
class ExpectedGeneration:
    """The complete generation every probe request is bound to."""

    published_revision: int | None
    reset_epoch: int
    definition_revision: int
    fingerprint: str

    def request_payload(self) -> dict[str, Any]:
        """The wire form of the closed ``expected_generation`` contract."""
        return {
            "published_revision": self.published_revision,
            "reset_epoch": self.reset_epoch,
            "definition_revision": self.definition_revision,
            "fingerprint": self.fingerprint,
        }

    def stale_payload(self) -> dict[str, Any]:
        """A generation that cannot match: the revision one past the expected one."""
        revision = None if self.published_revision is None else self.published_revision + 1
        if revision is None:
            # No data is published, so any revision is incompatible with "none".
            revision = 1
        return {
            "published_revision": revision,
            "reset_epoch": self.reset_epoch,
            "definition_revision": self.definition_revision,
            "fingerprint": self.fingerprint,
        }


@dataclass(frozen=True)
class ProbeManifest:
    """The subset of the 002 manifest this probe consumes, plus its generation."""

    generation: ExpectedGeneration
    audience: str
    measure: str
    category: str
    geometry_category: str
    geometry_year: int
    paging_category: str
    paging_total_count: int
    paging_page_limit: int
    search_cases: Mapping[str, tuple[str, ...]]
    expected_centres: Mapping[str, float]
    csv_sha256: str


def load_manifest(path: Path) -> ProbeManifest:
    """Read the generated fixture manifest and require its generation binding."""
    return load_manifest_bytes(Path(path).read_bytes())


def load_manifest_bytes(raw: bytes) -> ProbeManifest:
    """Validate manifest bytes, refusing one that is not bound to a generation."""
    try:
        document = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ProbeConfigurationError("Fixture manifest is not valid JSON") from exc
    generation = document.get("generation")
    if not isinstance(generation, dict):
        raise ProbeConfigurationError(
            "Fixture manifest carries no generation; bind published_revision, "
            "reset_epoch, definition_revision and fingerprint before probing"
        )
    if generation.get("published_revision") is None:
        raise ProbeConfigurationError(
            "Fixture manifest published_revision must be a published revision (>= 1)"
        )
    expected = document.get("expected", {})
    market = expected.get("market", {})
    geometry = expected.get("geometry", {})
    paging = expected.get("paging", {})
    window = geometry.get("window", {})
    centres = geometry.get("centres", {})
    search = expected.get("search", {})
    return ProbeManifest(
        generation=ExpectedGeneration(
            published_revision=generation["published_revision"],
            reset_epoch=generation["reset_epoch"],
            definition_revision=generation["definition_revision"],
            fingerprint=generation["fingerprint"],
        ),
        audience=fixture.WIDE_AUDIENCE,
        measure=MEASURE_ID,
        category=market.get("category", fixture.WIDE_CATEGORY),
        geometry_category=window.get("category", fixture.GEOMETRY_CATEGORY),
        geometry_year=int(window.get("year", fixture.GEOMETRY_YEAR)),
        paging_category=paging.get("category", fixture.PAGING_CATEGORY),
        paging_total_count=int(paging.get("total_count", 0)),
        paging_page_limit=int(paging.get("page_limit", fixture.MAX_OPTION_PAGE_LIMIT)),
        search_cases={
            query: tuple(search.get(query, ())) for query in fixture.SEARCH_QUERIES
        },
        expected_centres={
            "x_center": float(centres.get("x_center", 0.0)),
            "y_center": float(centres.get("y_center", 0.0)),
        },
        csv_sha256=str(document.get("csv", {}).get("sha256", "")),
    )


# --- Report ------------------------------------------------------------------


@dataclass(frozen=True)
class StepEvidence:
    """One named probe step and the sanitized evidence it produced."""

    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class BudgetEvidence:
    """The independent per-request budgets the two-scopes vs combined check proves."""

    scoped_scopes_complete: bool
    combined_output_limit: bool


@dataclass(frozen=True)
class ProbeReport:
    """The sanitized terminal verdict of one probe run."""

    verdict: str
    detail: str
    steps: tuple[StepEvidence, ...] = ()
    chart_ids: tuple[str, ...] = ()
    generation: Mapping[str, Any] = field(default_factory=dict)
    centres: Mapping[str, float] = field(default_factory=dict)
    budget: BudgetEvidence | None = None


def serialize_report(report: ProbeReport) -> str:
    """Stable sanitized JSON: statuses, chart IDs, generation and numeric evidence."""
    payload: dict[str, Any] = {
        "verdict": report.verdict,
        "detail": report.detail,
        "steps": [
            {"name": step.name, "status": step.status, "detail": step.detail}
            for step in report.steps
        ],
        "chart_ids": list(report.chart_ids),
        "generation": dict(report.generation),
        "centres": dict(report.centres),
        "budget": (
            None
            if report.budget is None
            else {
                "scoped_scopes_complete": report.budget.scoped_scopes_complete,
                "combined_output_limit": report.budget.combined_output_limit,
            }
        ),
    }
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True)


# --- Probe run ---------------------------------------------------------------


@dataclass
class _Run:
    """Mutable state of one probe run; nothing here reaches the verdict verbatim."""

    target: ProbeTarget
    client: ProbeHttpClient
    clock: ProbeClock
    manifest: ProbeManifest
    csv_bytes: bytes
    csv_name: str
    timeout_seconds: float
    deadline: float = 0.0
    token: str = ""
    steps: list[StepEvidence] = field(default_factory=list)


def _emit(level: int, message: str) -> None:
    """Log through a logger resolved at call time.

    The module is imported after other tests may have changed the effective
    logging configuration, so the probe re-resolves its logger on every emit
    instead of relying on the level captured at import.
    """
    logging.getLogger(__name__).log(level, message, stacklevel=2)


def run_probe(
    *,
    target: ProbeTarget,
    client: ProbeHttpClient,
    clock: ProbeClock,
    manifest: ProbeManifest,
    csv_bytes: bytes,
    csv_name: str,
    timeout_seconds: float,
) -> ProbeReport:
    """Drive the public routes and return a synthetic verdict on every terminal path.

    The only raised exception is a ``ProbeConfigurationError`` produced before
    the first request. Everything afterwards, including a dropped connection or
    an expired deadline, becomes a :class:`ProbeReport`.
    """
    deadline = clock.monotonic() + timeout_seconds
    run = _Run(
        target=target,
        client=client,
        clock=clock,
        manifest=manifest,
        csv_bytes=csv_bytes,
        csv_name=csv_name,
        timeout_seconds=timeout_seconds,
        deadline=deadline,
    )
    try:
        return _execute(run)
    except _ProbeDeadline:
        _emit(logging.WARNING, f"DV2 probe reached its deadline after {len(run.steps)} steps")
        return _report(run, "deadline_expired", "probe deadline expired before the run completed")
    except (TimeoutError, ConnectionError, OSError) as exc:
        if clock.monotonic() >= deadline:
            # A timeout or reset that lands on the deadline is a deadline exit.
            _emit(logging.WARNING, "DV2 probe hit its deadline during a transport failure")
            return _report(
                run, "deadline_expired", "probe deadline expired during a request")
        _emit(logging.WARNING, f"DV2 probe transport failure: {type(exc).__name__}")
        return _report(run, "transport_failure", f"transport error: {exc}")
    except _ProbeRefusal as exc:
        _emit(logging.WARNING, f"DV2 probe refused: {exc.detail}")
        return _report(run, exc.verdict, exc.detail)


class _ProbeDeadline(Exception):
    """Raised when the run has no time left for another request."""


class _ProbeRefusal(Exception):
    """Raised for a deterministic refusal that ends the run with its own verdict."""

    def __init__(self, verdict: str, detail: str) -> None:
        super().__init__(detail)
        self.verdict = verdict
        self.detail = detail


def _execute(run: _Run) -> ProbeReport:
    _login(run)
    _provision_marked_dashboard(run)
    _provision_v1_dashboard(run)
    _publish_fixture(run)
    _probe_options(run)
    market = _probe_market(run)
    structure = _probe_structure(run)
    _probe_stale_generation(run)
    _probe_v1(run)
    budget = _probe_independent_budgets(run)
    return _report(
        run,
        "completed",
        "all scoped probes completed",
        chart_ids=(*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS),
        generation={
            "published_revision": run.manifest.generation.published_revision,
            "reset_epoch": run.manifest.generation.reset_epoch,
            "definition_revision": run.manifest.generation.definition_revision,
            "fingerprint": run.manifest.generation.fingerprint,
        },
        centres=_centres_from(structure),
        budget=budget,
        extra_chart_count=len(market),
    )


# --- Requests ----------------------------------------------------------------


def _remaining(run: _Run) -> float:
    return run.deadline - run.clock.monotonic()


def _request(
    run: _Run, method: str, path: str, *, json_body: Any = None,
    files: Any = None, authed: bool = True, expect: int | tuple[int, ...] = (200,),
) -> tuple[int, Any]:
    """One bounded request; a deadline shortfall or non-expected status ends the run."""
    remaining = _remaining(run)
    if remaining <= 0:
        raise _ProbeDeadline()
    headers: dict[str, str] = {}
    if authed:
        headers["Authorization"] = f"Bearer {run.token}"
    url = urljoin(run.target.base_url + "/", f"{API_PREFIX}{path}")
    status, payload = run.client.fetch(
        method, url, headers=headers, json_body=json_body, files=files,
        timeout=min(remaining, MAX_REQUEST_TIMEOUT),
    )
    expected = (expect,) if isinstance(expect, int) else expect
    if status not in expected:
        raise _ProbeRefusal(
            "unexpected_status",
            f"{method} {path} returned {status}, expected {expected}",
        )
    if run.clock.monotonic() > run.deadline:
        raise _ProbeDeadline()
    return status, payload


def _login(run: _Run) -> None:
    _, payload = _request(
        run, "POST", "/auth/login", authed=False,
        json_body={"email": run.target.username, "password": run.target.password},
    )
    run.token = str(payload.get("access_token", ""))
    if not run.token:
        raise _ProbeRefusal("unexpected_status", "login returned no access token")
    run.steps.append(StepEvidence("login", "ok", "bearer token acquired"))


def _provision_marked_dashboard(run: _Run) -> None:
    _, payload = _request(
        run, "POST", "/dashboards/packages/theiss/apply",
        json_body={"name": "DV2 live probe"},
    )
    run.steps.append(StepEvidence(
        "provision_marked", "ok", f"dashboard {run.target.dashboard_id} applied "
        f"(definition revision {payload.get('definition_revision', '?')})",
    ))


def _provision_v1_dashboard(run: _Run) -> None:
    """The retained V1 dashboard is provisioned by the isolated target, not here.

    Plan 26 requires a separate V1 dashboard provisioned before the marked
    override is applied, so its frozen binding stays outside this probe. The
    probe only proves the binding answers without any V2 field.
    """
    run.steps.append(StepEvidence(
        "provision_v1", "bound",
        f"retained V1 dashboard {run.target.v1_dashboard_id} supplied by the target",
    ))


def _publish_fixture(run: _Run) -> None:
    """Create, upload and finalize one batch, then load it under the expected generation."""
    dashboard = run.target.dashboard_id
    _, created = _request(
        run, "POST", f"/dashboards/{dashboard}/ingestion-batches",
        json_body={"members": [{"filename": run.csv_name, "extension": "csv"}]},
        expect=201,
    )
    batch_id = created["id"]
    member = created["members"][0]["id"]
    _request(
        run, "PUT",
        f"/dashboards/{dashboard}/ingestion-batches/{batch_id}/members/{member}",
        files={"file": (run.csv_name, run.csv_bytes, BATCH_MEMBER_MEDIA_TYPE)},
    )
    _, finalized = _request(
        run, "POST", f"/dashboards/{dashboard}/ingestion-batches/{batch_id}/finalize",
        expect=202,
    )
    _await_batch(run, dashboard, batch_id, awaiting_confirmation=True)
    warning_revision = finalized.get("warning_revision")
    if warning_revision is None:
        raise _ProbeRefusal(
            "overlap_unresolved",
            "finalize returned no resolved warning revision; refusing to load",
        )
    _, loaded = _request(
        run, "POST", f"/dashboards/{dashboard}/ingestion-batches/{batch_id}/load",
        json_body={"generation": int(finalized["generation"]),
                   "warning_revision": int(warning_revision)},
        expect=202,
    )
    if loaded.get("warning_revision") is None:
        raise _ProbeRefusal(
            "overlap_unresolved",
            "load left an unresolved overlap warning; refusing the run",
        )
    _await_batch(run, dashboard, batch_id, awaiting_confirmation=False)
    run.steps.append(StepEvidence(
        "publish", "ok",
        f"batch {batch_id} published at revision "
        f"{(loaded.get('result') or {}).get('published_revision', '?')}",
    ))


def _await_batch(run: _Run, dashboard: UUID, batch_id: str, *, awaiting_confirmation: bool) -> None:
    """Bounded wait for a terminal phase; never sleeps outside the injected clock."""
    interval = POLL_INITIAL_INTERVAL
    while True:
        _, status = _request(run, "GET", f"/dashboards/{dashboard}/ingestion-batches/{batch_id}")
        phase = str(status.get("status", ""))
        if phase in FAILED_STEP_STATUSES:
            raise _ProbeRefusal("batch_failed", f"batch entered {phase}")
        if awaiting_confirmation and phase == "awaiting_confirmation":
            return
        if not awaiting_confirmation and status.get("result") is not None:
            return
        if phase in PENDING_STEP_STATUSES or phase == "awaiting_confirmation":
            if _remaining(run) - interval <= 0:
                raise _ProbeDeadline()
            run.clock.sleep(interval)
            interval = min(interval * 2, MAX_POLL_INTERVAL)
            continue
        raise _ProbeRefusal("batch_failed", f"unexpected batch phase {phase!r}")


def _query(run: _Run, dashboard: UUID, body: dict[str, Any],
           *, expect: int | tuple[int, ...] = (200,)) -> Any:
    _, payload = _request(
        run, "POST", f"/dashboards/{dashboard}/package-query",
        json_body=body, expect=expect,
    )
    return payload


def _scope(run: _Run, category: str) -> dict[str, Any]:
    return {"dimension_mode": "brand", "category_ids": [category], "entity_ids": []}


def _scoped_body(run: _Run, chart_ids: tuple[str, ...], category: str) -> dict[str, Any]:
    body: dict[str, Any] = {
        "chart_ids": list(chart_ids),
        "measure": run.manifest.measure,
        "audience": run.manifest.audience,
        "entity_scope": _scope(run, category),
        "expected_generation": run.manifest.generation.request_payload(),
    }
    if chart_ids is STRUCTURE_CHART_IDS or set(chart_ids) == set(STRUCTURE_CHART_IDS):
        body["profile_year"] = run.manifest.geometry_year
    return body


def _probe_options(run: _Run) -> None:
    """Options-only discovery including literal search, a second page and category pages."""
    base: dict[str, Any] = {"chart_ids": []}
    first = _query(run, run.target.dashboard_id, {
        **base,
        "options": [{"control_id": OPTIONS_CONTROL_ID, "offset": 0,
                     "limit": run.manifest.paging_page_limit}],
        "expected_generation": run.manifest.generation.request_payload(),
    })
    _require_options(run, first, "options_first_page")
    second = _query(run, run.target.dashboard_id, {
        **base,
        "options": [{"control_id": OPTIONS_CONTROL_ID, "offset": run.manifest.paging_page_limit,
                     "limit": run.manifest.paging_page_limit}],
        "expected_generation": run.manifest.generation.request_payload(),
    })
    _require_options(run, second, "options_second_page")
    for query in fixture.SEARCH_QUERIES:
        page = _query(run, run.target.dashboard_id, {
            **base,
            "options": [{"control_id": OPTIONS_CONTROL_ID, "search": query, "limit": 20}],
            "expected_generation": run.manifest.generation.request_payload(),
        })
        expected: tuple[str, ...] = run.manifest.search_cases.get(query, ())
        _require_literal_search(run, page, query, expected)
    categories = _query(run, run.target.dashboard_id, {
        **base,
        "options": [{"control_id": CATEGORY_CONTROL_ID, "limit": 50}],
        "expected_generation": run.manifest.generation.request_payload(),
    })
    _require_options(run, categories, "options_categories")
    run.steps.append(StepEvidence("options", "ok", "options-only discovery completed"))


def _page(payload: Any) -> dict[str, Any]:
    pages: list[dict[str, Any]] = payload.get("options") or [{}]
    return pages[0]


def _require_options(run: _Run, payload: Any, name: str) -> None:
    page = _page(payload)
    if page.get("control_id") != (CATEGORY_CONTROL_ID if "categories" in name else OPTIONS_CONTROL_ID):
        raise _ProbeRefusal("invalid_response", f"{name}: unexpected control id")
    run.steps.append(StepEvidence(name, "ok", f"{page.get('total_count')} candidates"))


def _require_literal_search(
    run: _Run, payload: Any, query: str, expected: tuple[str, ...],
) -> None:
    page = _page(payload)
    values = [item["value"] for item in page.get("values", [])]
    if values != sorted(expected):
        raise _ProbeRefusal(
            "invalid_response",
            f"literal search {query!r} returned {len(values)} values, expected {len(expected)}",
        )
    run.steps.append(StepEvidence(f"search:{query}", "ok", f"{len(values)} literal matches"))


def _probe_market(run: _Run) -> list[dict[str, Any]]:
    """G01-G04 under the market category at the expected generation."""
    payload = _query(run, run.target.dashboard_id,
                     _scoped_body(run, MARKET_CHART_IDS, run.manifest.category))
    charts = {chart["chart_id"]: chart for chart in payload.get("charts", [])}
    for chart_id in MARKET_CHART_IDS:
        if charts.get(chart_id, {}).get("status") not in {"complete", "empty"}:
            raise _ProbeRefusal(
                "invalid_response", f"market chart {chart_id} returned {charts.get(chart_id)}"
            )
    run.steps.append(StepEvidence(
        "market", "ok", f"{len(charts)} market charts at revision "
        f"{payload.get('generation', {}).get('published_revision')}",
    ))
    return list(charts.values())


def _probe_structure(run: _Run) -> list[dict[str, Any]]:
    """G05-G11 under the geometry category; the scatter must carry the 002 centres."""
    payload = _query(run, run.target.dashboard_id,
                     _scoped_body(run, STRUCTURE_CHART_IDS, run.manifest.geometry_category))
    charts = {chart["chart_id"]: chart for chart in payload.get("charts", [])}
    for chart_id in STRUCTURE_CHART_IDS:
        if charts.get(chart_id, {}).get("status") not in {"complete", "empty"}:
            raise _ProbeRefusal(
                "invalid_response", f"structure chart {chart_id} returned {charts.get(chart_id)}"
            )
    _require_centres(run, charts.get(SCATTER_CHART_ID, {}))
    run.steps.append(StepEvidence(
        "structure", "ok",
        f"{len(charts)} structure charts; G11 centres {run.manifest.expected_centres}",
    ))
    return list(charts.values())


def _require_centres(run: _Run, chart: dict[str, Any]) -> None:
    scatter = chart.get(SCATTER_FOUND) or {}
    for key, expected in run.manifest.expected_centres.items():
        actual = (scatter.get(key) or {}).get("value")
        if actual is None or abs(float(actual) - expected) > 1e-9:
            raise _ProbeRefusal(
                "invalid_response", f"G11 {key} {actual!r} does not match {expected}"
            )


def _probe_stale_generation(run: _Run) -> None:
    """A stale expected generation must be refused with the generation-conflict code."""
    body = _scoped_body(run, MARKET_CHART_IDS, run.manifest.category)
    body["expected_generation"] = run.manifest.generation.stale_payload()
    status, payload = _request(
        run, "POST", f"/dashboards/{run.target.dashboard_id}/package-query",
        json_body=body, expect=(409,),
    )
    if status != 409 or payload.get("code") != "DASHBOARD_PACKAGE_GENERATION_CONFLICT":
        raise _ProbeRefusal(
            "invalid_response",
            f"stale generation returned {status} {payload.get('code')!r}, expected 409 conflict",
        )
    run.steps.append(StepEvidence("stale_generation", "ok", "409 generation conflict"))


def _probe_v1(run: _Run) -> None:
    """The retained V1 dashboard answers without any V2 scope field."""
    body = {
        "chart_ids": list(MARKET_CHART_IDS),
        "measure": run.manifest.measure,
        "audience": run.manifest.audience,
        "category": run.manifest.category,
    }
    payload = _query(run, run.target.v1_dashboard_id, body)
    if "entity_scope" in payload:
        raise _ProbeRefusal("invalid_response", "V1 response carries a V2 entity scope")
    if payload.get("charts") is None:
        raise _ProbeRefusal("invalid_response", "V1 response carries no charts")
    run.steps.append(StepEvidence("v1", "ok", "V1 dashboard answered without V2 fields"))


def _probe_independent_budgets(run: _Run) -> BudgetEvidence:
    """Two scoped requests succeed on the low-budget target; the combined one is limited."""
    dashboard = run.target.low_budget_dashboard_id
    for chart_ids, category in (
        (MARKET_CHART_IDS, run.manifest.category),
        (STRUCTURE_CHART_IDS, run.manifest.geometry_category),
    ):
        payload = _query(run, dashboard, _scoped_body(run, chart_ids, category))
        if payload.get("output_limit_reached"):
            raise _ProbeRefusal(
                "invalid_response",
                "a single scoped request hit the low-budget target's total-row budget",
            )
    combined_body = _scoped_body(run, MARKETS_PLUS_STRUCTURE, run.manifest.category)
    combined = _query(run, dashboard, combined_body)
    if not combined.get("output_limit_reached"):
        raise _ProbeRefusal(
            "invalid_response", "the combined request did not hit the low-budget total row budget"
        )
    run.steps.append(StepEvidence(
        "independent_budgets", "ok",
        "two scoped requests complete; the combined request is output-limited",
    ))
    return BudgetEvidence(scoped_scopes_complete=True, combined_output_limit=True)


MARKETS_PLUS_STRUCTURE: tuple[str, ...] = (*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS)


def _centres_from(charts: list[dict[str, Any]]) -> dict[str, float]:
    for chart in charts:
        if chart.get("chart_id") == SCATTER_CHART_ID:
            scatter = chart.get(SCATTER_FOUND) or {}
            return {
                key: float((scatter.get(key) or {}).get("value", 0.0))
                for key in ("x_center", "y_center")
            }
    return {}


def _report(
    run: _Run, verdict: str, detail: str, *,
    chart_ids: tuple[str, ...] = (), generation: Mapping[str, Any] | None = None,
    centres: Mapping[str, float] | None = None, budget: BudgetEvidence | None = None,
    extra_chart_count: int = 0,
) -> ProbeReport:
    report = ProbeReport(
        verdict=verdict,
        detail=detail,
        steps=tuple(run.steps),
        chart_ids=chart_ids,
        generation=dict(generation or {}),
        centres=dict(centres or {}),
        budget=budget,
    )
    _emit(
        logging.INFO,
        f"DV2 probe verdict={verdict} steps={len(report.steps)} "
        f"charts={len(report.chart_ids) + extra_chart_count} detail={detail}",
    )
    return report


# --- Callable entry point for a live run -------------------------------------


def probe_from_environment(
    environment: Mapping[str, str], *, manifest_path: Path, csv_path: Path,
) -> ProbeReport:
    """Build the injected collaborators from their real implementations and run.

    The CLI and any agent call this function; it is the parity anchor that keeps
    the live run identical to the unit-tested one apart from the transport and
    clock. No credential is accepted from the caller.
    """
    import time

    import httpx

    class _TimeClock:
        def monotonic(self) -> float:
            return time.monotonic()

        def sleep(self, seconds: float) -> None:
            time.sleep(seconds)

    class _HttpxClient:
        def fetch(self, method: str, url: str, *, headers: dict[str, str],
                  json_body: Any = None, files: Any = None, timeout: float) -> tuple[int, Any]:
            response = httpx.request(
                method, url, headers=headers, json=json_body, files=files, timeout=timeout,
            )
            try:
                return response.status_code, response.json()
            except ValueError:
                return response.status_code, {}

    target = ProbeTarget.from_environment(environment)
    return run_probe(
        target=target,
        client=_HttpxClient(),
        clock=_TimeClock(),
        manifest=load_manifest(manifest_path),
        csv_bytes=Path(csv_path).read_bytes(),
        csv_name=Path(csv_path).name,
        timeout_seconds=120.0,
    )


__all__ = [
    "BudgetEvidence",
    "ExpectedGeneration",
    "ProbeConfigurationError",
    "ProbeManifest",
    "ProbeReport",
    "ProbeTarget",
    "StepEvidence",
    "load_manifest",
    "load_manifest_bytes",
    "mark_probe_generation",
    "probe_from_environment",
    "run_probe",
    "serialize_report",
]


def mark_probe_generation(manifest_bytes: bytes, generation: ExpectedGeneration) -> bytes:
    """Return manifest bytes bound to ``generation`` (used before the first probe).

    The 002 manifest describes the data; the generation is a property of the
    target that published it, so it is bound here rather than guessed.
    """
    document = json.loads(manifest_bytes)
    document["generation"] = generation.request_payload()
    text = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
    return (text + "\n").encode("utf-8")
