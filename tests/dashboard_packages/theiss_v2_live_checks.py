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
error: a dropped connection, an expired deadline, an unexpected overlap
confirmation or a missing publication result ends the run with a typed
:class:`ProbeReport` whose ``verdict`` names the outcome. Only
:class:`ProbeConfigurationError` is raised, and only before any request is
issued (a missing variable, a non-isolated target, a manifest that is not bound
to this probe's generation, or CSV bytes that are not the manifest's).

The run is bound to one dashboard the caller owns:

* The CSV bytes are verified against the manifest's SHA-256 before authentication,
  and the isolation check runs in :meth:`ProbeTarget.from_environment`, so no
  credential leaves the process for a fixture or a host that was not verified.
* Preview and apply name that dashboard's UUID, and both answers must name it
  too. An apply that would invalidate retained data, or find a preexisting
  publication, is refused before a batch exists.
* The batch is finalized exactly once. A fresh isolated target publishes nothing,
  so its batch never asks for an overlap confirmation; a confirmation request is
  an unexpected overlap and is refused without a load. The probe polls the public
  ``BatchStatus`` contract, requires a publication result, and reports the
  revision the batch actually published.
* Before any chart is read, the generation the target reports must be the
  fixture's generation; the failing ``stale generation`` case is the only request
  that deliberately alters it.

The fixture is the 002 artifact and is never regenerated: the caller passes the
``LiveFixture`` manifest and CSV bytes that
:mod:`tests.dashboard_packages.theiss_v2_live_fixture` already produced.

Two-target setup (task 034)
===========================

Budget isolation is only provable across two separately configured APIs, so the
probe requires two isolated origins. Set all of these in the environment:

``MKOBI_DV2_BASE_URL``
    The primary isolated API, where this run owns one fresh dashboard.
``MKOBI_DV2_USERNAME`` / ``MKOBI_DV2_PASSWORD``
    The primary credentials, used only for ``MKOBI_DV2_BASE_URL``.
``MKOBI_DV2_DASHBOARD_ID``
    The primary dashboard this run provisions, publishes and reads.
``MKOBI_DV2_V1_DASHBOARD_ID``
    A retained V1 dashboard on the primary API.

``MKOBI_DV2_LOW_BUDGET_BASE_URL``
    A *different* isolated API, configured with a small server-wide per-request
    row budget. It must not be the primary origin: an alias (the same origin, with
    or without a trailing slash) is refused before any request.
``MKOBI_DV2_LOW_BUDGET_USERNAME`` / ``MKOBI_DV2_LOW_BUDGET_PASSWORD``
    The second origin's own credentials. They are used only for the second
    origin; neither token crosses over.
``MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID``
    A dashboard that already publishes the fixture data on the second origin.

The first origin is written to (preview, apply, one batch); the second phase is
**read-only** — one login and package queries — so the budget check never changes
the API it measures. Both origins must publish the fixture's generation, and the
scoped and combined queries share one filter context so only the output limit
differs between them.

Live transport (task 041)
=========================

:func:`probe_from_environment` is the public callable adapter for a real run. It
builds one bounded HTTPX transport shared by both approved origins, with
redirects and inherited proxy configuration disabled, and re-raises every
network failure as :class:`ProbeTransportFailure`. The evidence and the log carry
only the failure class and the known operation: no URL, user info, credential or
exception text reaches a report.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit
from uuid import UUID

from pydantic import ValidationError

from mkobi.app import API_PREFIX
from mkobi.models.dashboard_package import (
    DashboardPackageApplyResult,
    DashboardPackagePreview,
)
from mkobi.models.dashboard_query import OptionPage
from mkobi.models.enums import ErrorCode
from mkobi.models.ingestion_batch import BatchPublicationResult, BatchStatus
from tests.dashboard_packages import theiss_v2_live_fixture as fixture

# --- Environment contract ----------------------------------------------------

ENV_BASE_URL = "MKOBI_DV2_BASE_URL"
ENV_USERNAME = "MKOBI_DV2_USERNAME"
ENV_PASSWORD = "MKOBI_DV2_PASSWORD"
ENV_DASHBOARD_ID = "MKOBI_DV2_DASHBOARD_ID"
ENV_LOW_BUDGET_ID = "MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID"
ENV_LOW_BUDGET_BASE_URL = "MKOBI_DV2_LOW_BUDGET_BASE_URL"
ENV_LOW_BUDGET_USERNAME = "MKOBI_DV2_LOW_BUDGET_USERNAME"
ENV_LOW_BUDGET_PASSWORD = "MKOBI_DV2_LOW_BUDGET_PASSWORD"
ENV_V1_ID = "MKOBI_DV2_V1_DASHBOARD_ID"

# The second-origin contract (task 034). The independent-budget check must talk
# to a separately configured API, so its origin and credentials are their own
# variables; the dashboard identity stays ``MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID``.
SECONDARY_ORIGIN_ENV: tuple[str, ...] = (
    ENV_LOW_BUDGET_BASE_URL,
    ENV_LOW_BUDGET_USERNAME,
    ENV_LOW_BUDGET_PASSWORD,
)
REQUIRED_ENV: tuple[str, ...] = (
    ENV_BASE_URL,
    ENV_USERNAME,
    ENV_PASSWORD,
    ENV_DASHBOARD_ID,
    ENV_LOW_BUDGET_ID,
    *SECONDARY_ORIGIN_ENV,
    ENV_V1_ID,
)

# The isolated target is a loopback or an explicit container host. Any public
# host is refused before a single credential leaves the process.
ISOLATED_HOSTS: frozenset[str] = frozenset({
    "localhost",
    "127.0.0.1",
    "::1",
    "test-app",
    "app",
    "mkobi-test",
    "testserver",
})

# --- Probe bounds ------------------------------------------------------------

MAX_POLL_INTERVAL = 2.0
POLL_INITIAL_INTERVAL = 0.25
# Every request inherits the remaining probe budget, never an unbounded wait.
MAX_REQUEST_TIMEOUT = 30.0
# Sanitized transport evidence names the failure class and the operation only.
MAX_TRANSPORT_DETAIL = 200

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

# --- Row-budget reconciliation vocabulary (task 081) --------------------------
#
# The service enforces ``max_rows_total`` as one running budget across a
# response: a chart is complete only when it fits, and a chart that does not fit
# is refused with no rows and consumes nothing. The API never reports its cap, so
# every budget response is reconciled against the cap the manifest attests.

# The typed verdict of a budget response the current service cannot produce.
ROW_BUDGET_VERDICT = "row_budget_mismatch"
# The statuses a chart result may carry; a response with any other status is not
# a chart result this probe can reconcile.
CHART_STATUSES: frozenset[str] = frozenset({
    "complete",
    "empty",
    "output_limit",
    "unavailable",
})
OUTPUT_LIMIT_STATUS = "output_limit"
_ROW_STATUSES: dict[str, str] = {
    "COMPLETE": "complete",
    "EMPTY": "empty",
    "OUTPUT_LIMIT": "output_limit",
    "UNAVAILABLE": "unavailable",
}
# The manifest key attesting the effective cap (written by the fixture handoff).
EVIDENCE_MANIFEST_KEY = fixture.DASHBOARD_ROW_EVIDENCE
# The scoped budget reads and the combined one; the combined scope's name is
# also the lookup key in the report evidence.
SCOPED_BUDGET_SCOPES: tuple[str, ...] = (
    "budget_scope_market",
    "budget_scope_structure",
)
COMBINED_BUDGET_SCOPE = "budget_scope_combined"
_SCOPE_LABEL_PREFIX = re.compile(r"^budget_scope_")


# --- Batch lifecycle vocabulary ---------------------------------------------

BATCH_MEMBER_FILENAME = fixture.CSV_NAME
BATCH_MEMBER_MEDIA_TYPE = "text/csv"

# The managed contract admits CSV and CSV.gz only. A ZIP display name declared
# as CSV must be refused at the request boundary before any batch exists.
ZIP_REFUSED_FILENAME = "dv2-probe-member.zip"
REFUSED_BATCH_STATUS = 422

FAILED_STEP_STATUSES: frozenset[str] = frozenset({"failed", "cancelled", "expired"})
PENDING_STEP_STATUSES: frozenset[str] = frozenset({
    "admitting",
    "queued",
    "preparing",
    "publishing",
})
SCATTER_FOUND = "profile_scatter"

# The one start and one terminal request the probe issues for publication.
CREATE_BATCH_PATH = "/dashboards/{dashboard}/ingestion-batches"
MEMBER_PATH = "/dashboards/{dashboard}/ingestion-batches/{batch}/members/{member}"
FINALIZE_PATH = "/dashboards/{dashboard}/ingestion-batches/{batch}/finalize"
BATCH_STATUS_PATH = "/dashboards/{dashboard}/ingestion-batches/{batch}"
PREVIEW_PATH = "/dashboards/packages/{package}/preview"
APPLY_PATH = "/dashboards/packages/{package}/apply"
PROBE_PACKAGE_KEY = "theiss"
PROBE_DASHBOARD_NAME = "DV2 live probe"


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
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: Any = None,
        files: Any = None,
        timeout: float,
        operation: str = "unknown",
    ) -> tuple[int, Any]:
        """Return ``(status_code, decoded_json)`` or raise a transport error.

        ``operation`` is the sanitized operation name the adapter may put in a
        failure's evidence; the adapter never reports the URL.
        """


@dataclass(frozen=True)
class ProbeTarget:
    """The primary isolated API target and the separate low-budget API origin.

    The independent-budget check (task 034) must prove that per-request row
    budgets are *scoped*, which is only meaningful across two separately
    configured APIs. ``low_budget_*`` therefore names its own origin and its own
    credentials; it is never the primary origin, which
    :meth:`from_environment` refuses as an alias.
    """

    base_url: str
    username: str
    password: str
    dashboard_id: UUID
    low_budget_base_url: str
    low_budget_username: str
    low_budget_password: str
    low_budget_dashboard_id: UUID
    v1_dashboard_id: UUID

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> ProbeTarget:
        """Read the complete two-origin target from environment values, refusing any gap."""
        missing = [
            name for name in REQUIRED_ENV if not environment.get(name, "").strip()
        ]
        if missing:
            raise ProbeConfigurationError(
                "Missing probe environment variables: " + ", ".join(missing)
            )
        base_url = _isolated_origin(environment, ENV_BASE_URL)
        low_budget_base_url = _isolated_origin(environment, ENV_LOW_BUDGET_BASE_URL)
        # The whole point of the second origin is that it is a *different* API:
        # the same base URL with another dashboard UUID is the defect this checks.
        if low_budget_base_url == base_url:
            raise ProbeConfigurationError(
                f"{ENV_LOW_BUDGET_BASE_URL} must be a distinct origin from {ENV_BASE_URL} "
                f"(got {low_budget_base_url!r}); the independent-budget check needs a "
                "separately configured API, not a second dashboard on the same one"
            )
        return cls(
            base_url=base_url,
            username=environment[ENV_USERNAME],
            password=environment[ENV_PASSWORD],
            dashboard_id=_uuid_env(environment, ENV_DASHBOARD_ID),
            low_budget_base_url=low_budget_base_url,
            low_budget_username=environment[ENV_LOW_BUDGET_USERNAME],
            low_budget_password=environment[ENV_LOW_BUDGET_PASSWORD],
            low_budget_dashboard_id=_uuid_env(environment, ENV_LOW_BUDGET_ID),
            v1_dashboard_id=_uuid_env(environment, ENV_V1_ID),
        )


def _isolated_origin(environment: Mapping[str, str], name: str) -> str:
    """Read one isolated base URL, refusing any non-isolated host."""
    base_url = environment[name].strip().rstrip("/")
    host = (urlsplit(base_url).hostname or "").lower()
    if host not in ISOLATED_HOSTS:
        raise ProbeConfigurationError(
            f"{name} must be an isolated loopback or container host, got {host!r}"
        )
    return base_url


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
        revision = (
            None if self.published_revision is None else self.published_revision + 1
        )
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
    """The subset of the 002 manifest this probe consumes, plus its generations.

    ``generation`` is the primary target's expected first publication. The
    retained V1 role and the secondary (low-budget) role each publish on their own
    dashboard, so their observed generations are recorded separately:
    ``v1_generation`` is the V1 definition's generation and ``secondary_generation``
    is the V2 generation the low-budget origin already published. When a role
    generation is absent the primary's is used, so a single-generation manifest
    keeps its old meaning.
    """

    generation: ExpectedGeneration
    audience: str
    measure: str
    category: str
    geometry_category: str
    geometry_year: int
    paging_category: str
    paging_total_count: int
    paging_page_limit: int
    expected_option_values: tuple[str, ...]
    search_cases: Mapping[str, tuple[str, ...]]
    expected_centres: Mapping[str, float]
    csv_sha256: str
    secondary_generation: ExpectedGeneration | None = None
    v1_generation: ExpectedGeneration | None = None
    row_evidence: dict[str, Any] | None = None
    """The attested cap every budget response is reconciled against (task 081).

    ``None`` when the manifest carries no evidence; the budget step then refuses
    instead of guessing, because the response model exposes no cap.
    """

    @property
    def secondary(self) -> ExpectedGeneration:
        """The low-budget origin's own generation (falls back to the primary's)."""
        return self.secondary_generation or self.generation

    def attested_row_cap(self) -> dict[str, Any]:
        """The cap the capture is bound to, or a refusal naming the missing key.

        Every entry of the evidence is a mapping so the probe can check the
        effective block against the configuration; the numbers themselves are
        validated by :func:`_row_cap`.
        """
        evidence = self.row_evidence
        if evidence is None:
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"the probe manifest carries no {EVIDENCE_MANIFEST_KEY}; the response model "
                "exposes no row cap, so the budget responses cannot be reconciled",
            )
        return evidence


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
        generation=_expected_generation(generation, "generation"),
        audience=fixture.WIDE_AUDIENCE,
        measure=MEASURE_ID,
        category=market.get("category", fixture.WIDE_CATEGORY),
        geometry_category=window.get("category", fixture.GEOMETRY_CATEGORY),
        geometry_year=int(window.get("year", fixture.GEOMETRY_YEAR)),
        paging_category=paging.get("category", fixture.PAGING_CATEGORY),
        paging_total_count=int(paging.get("total_count", 0)),
        paging_page_limit=int(paging.get("page_limit", fixture.MAX_OPTION_PAGE_LIMIT)),
        # The manifest's ``labels`` are the fixture's ordered candidate IDs; the
        # probe never re-derives them, so a changed fixture is visible here.
        expected_option_values=tuple(str(value) for value in paging.get("labels", ())),
        search_cases={
            query: tuple(search.get(query, ())) for query in fixture.SEARCH_QUERIES
        },
        expected_centres={
            "x_center": float(centres.get("x_center", 0.0)),
            "y_center": float(centres.get("y_center", 0.0)),
        },
        csv_sha256=str(document.get("csv", {}).get("sha256", "")),
        secondary_generation=_optional_generation(document, "secondary_generation"),
        v1_generation=_optional_generation(document, "v1_generation"),
        row_evidence=_optional_row_evidence(document),
    )


def _optional_row_evidence(document: dict[str, Any]) -> dict[str, Any] | None:
    """Read the attested cap block, refusing a present but malformed one."""
    raw = document.get(EVIDENCE_MANIFEST_KEY)
    if raw is None:
        return None
    if not isinstance(raw, dict) or not all(
        isinstance(raw.get(key), dict) for key in ("recommended", "scoped", "effective")
    ):
        raise ProbeConfigurationError(
            f"Fixture manifest {EVIDENCE_MANIFEST_KEY} must carry recommended, scoped and "
            "effective caps"
        )
    return raw


def _expected_generation(raw: Any, label: str) -> ExpectedGeneration:
    """Validate one generation object recorded in the bound manifest."""
    if not isinstance(raw, dict):
        raise ProbeConfigurationError(f"Fixture manifest {label} is not an object")
    for field_name in ("reset_epoch", "definition_revision"):
        if not isinstance(raw.get(field_name), int):
            raise ProbeConfigurationError(
                f"Fixture manifest {label}.{field_name} must be an integer"
            )
    if not isinstance(raw.get("fingerprint"), str) or not raw["fingerprint"]:
        raise ProbeConfigurationError(
            f"Fixture manifest {label}.fingerprint must be a non-empty string"
        )
    published = raw.get("published_revision")
    if published is not None and not isinstance(published, int):
        raise ProbeConfigurationError(
            f"Fixture manifest {label}.published_revision must be an integer or null"
        )
    return ExpectedGeneration(
        published_revision=published,
        reset_epoch=raw["reset_epoch"],
        definition_revision=raw["definition_revision"],
        fingerprint=raw["fingerprint"],
    )


def _optional_generation(
    document: dict[str, Any], key: str
) -> ExpectedGeneration | None:
    """Read an optional role generation, refusing a malformed one."""
    raw = document.get(key)
    if raw is None:
        return None
    return _expected_generation(raw, key)


# --- Fixture integrity and public contract parsing ---------------------------


def require_fixture_digest(manifest: ProbeManifest, csv_bytes: bytes) -> None:
    """Refuse bytes that are not the manifest's CSV, before any request is issued.

    The manifest describes one exact file; a missing digest proves nothing and a
    different digest proves the wrong file would be uploaded. Both are
    configuration errors, raised before the target is contacted.
    """
    if not manifest.csv_sha256:
        raise ProbeConfigurationError(
            "Fixture manifest carries no csv.sha256; the uploaded bytes cannot be verified"
        )
    if not csv_bytes:
        raise ProbeConfigurationError(
            "Fixture CSV is empty; refuse to upload an empty member"
        )
    actual = hashlib.sha256(csv_bytes).hexdigest()
    if actual != manifest.csv_sha256.lower():
        raise ProbeConfigurationError(
            "Fixture CSV digest does not match the manifest "
            f"(manifest {manifest.csv_sha256[:12]}…, file {actual[:12]}…)"
        )


def parse_batch_status(payload: Any) -> BatchStatus:
    """Validate one polled body against the production ``BatchStatus`` contract."""
    if not isinstance(payload, dict):
        raise _ProbeRefusal("invalid_response", "batch status is not a JSON object")
    try:
        return BatchStatus.model_validate(payload)
    except ValidationError as exc:
        raise _ProbeRefusal(
            "invalid_response",
            f"batch status does not match BatchStatus ({exc.error_count()} problems)",
        ) from exc


def parse_publication(result: BatchPublicationResult | None) -> int:
    """The published revision a completed batch reports; no result is a refusal."""
    if result is None:
        raise _ProbeRefusal(
            "missing_result", "the completed batch reports no publication result"
        )
    if result.published_revision is None:
        raise _ProbeRefusal(
            "missing_result", "the publication result carries no published revision"
        )
    return result.published_revision


def _parse_preview(payload: Any) -> DashboardPackagePreview:
    if not isinstance(payload, dict):
        raise _ProbeRefusal("invalid_response", "preview is not a JSON object")
    try:
        return DashboardPackagePreview.model_validate(payload)
    except ValidationError as exc:
        raise _ProbeRefusal(
            "invalid_response",
            f"preview does not match its public model ({exc.error_count()} problems)",
        ) from exc


def _parse_apply(payload: Any) -> DashboardPackageApplyResult:
    if not isinstance(payload, dict):
        raise _ProbeRefusal("invalid_response", "apply result is not a JSON object")
    try:
        return DashboardPackageApplyResult.model_validate(payload)
    except ValidationError as exc:
        # ``snapshot`` is a large nested resource; a deliberately minimal fake
        # transport may omit it, so only a broken envelope is refused here.
        raise _ProbeRefusal(
            "invalid_response",
            f"apply result does not match its public model ({exc.error_count()} problems)",
        ) from exc


# --- Report ------------------------------------------------------------------


@dataclass(frozen=True)
class StepEvidence:
    """One named probe step and the sanitized evidence it produced."""

    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class BudgetEvidence:
    """The independent per-request budgets the two-scopes vs combined check proves.

    ``returned_rows_by_scope`` are the reconciled totals the effective cap bounds;
    ``combined_chart_statuses`` is the warranted order of the combined read only,
    and ``recalculated_row_count`` the unaccounted rows the service counted without
    consuming (zero for every well-formed response, which is what the count
    reconciliation proves).
    """

    scoped_scopes_complete: bool
    combined_output_limit: bool
    effective_max_rows_total: int
    effective_max_rows_per_graph: int
    packaged_max_rows_total: int = 0
    returned_rows_by_scope: Mapping[str, int] = field(default_factory=dict)
    combined_chart_statuses: tuple[str, ...] = ()
    recalculated_row_count: int = 0

    @property
    def scoped_totals(self) -> dict[str, int]:
        """The reconciled scoped totals, keyed by scope name without its prefix."""
        return {
            _SCOPE_LABEL_PREFIX.sub("", scope): total
            for scope, total in self.returned_rows_by_scope.items()
        }

    @property
    def combined_total(self) -> int:
        """The reconciled returned-row total of the combined read."""
        return self.returned_rows_by_scope.get(COMBINED_BUDGET_SCOPE, 0)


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
    published_revision: int | None = None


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
                "effective_max_rows_total": report.budget.effective_max_rows_total,
                "effective_max_rows_per_graph": report.budget.effective_max_rows_per_graph,
                "packaged_max_rows_total": report.budget.packaged_max_rows_total,
                "returned_rows_by_scope": dict(report.budget.returned_rows_by_scope),
                "combined_chart_statuses": list(report.budget.combined_chart_statuses),
                "recalculated_row_count": report.budget.recalculated_row_count,
            }
        ),
        "published_revision": report.published_revision,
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
    """The primary origin's bearer token; never sent to the second origin."""
    secondary_token: str = ""
    """The second (low-budget) origin's own bearer token; never sent to the primary."""
    steps: list[StepEvidence] = field(default_factory=list)
    published_revision: int | None = None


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
    the first request — including a fixture whose bytes are not the manifest's
    CSV — and everything afterwards, including a dropped connection or an
    expired deadline, becomes a :class:`ProbeReport`.

    A transport failure is a :class:`ProbeTransportFailure` raised by the
    adapter, so the installed HTTPX exception classes never escape the adapter
    and never decide a verdict here; any other transport-like exception a fake
    client raises keeps the built-in handling.
    """
    require_fixture_digest(manifest, csv_bytes)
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
        _emit(
            logging.WARNING,
            f"DV2 probe reached its deadline after {len(run.steps)} steps",
        )
        return _report(
            run, "deadline_expired", "probe deadline expired before the run completed"
        )
    except ProbeTransportFailure as exc:
        if clock.monotonic() >= deadline:
            # A failure that lands on the deadline is a deadline exit.
            _emit(
                logging.WARNING, "DV2 probe hit its deadline during a transport failure"
            )
            return _report(
                run, "deadline_expired", "probe deadline expired during a request"
            )
        # ``exc.detail`` was sanitized where the failure happened (the adapter
        # named the failure class, or the request path named it), so it is used
        # verbatim: re-wrapping it would bury the real failure class.
        _emit(logging.WARNING, f"DV2 probe transport failure: {exc.detail}")
        return _report(run, "transport_failure", exc.detail)
    except (TimeoutError, ConnectionError, OSError) as exc:
        if clock.monotonic() >= deadline:
            # A timeout or reset that lands on the deadline is a deadline exit.
            _emit(
                logging.WARNING, "DV2 probe hit its deadline during a transport failure"
            )
            return _report(
                run, "deadline_expired", "probe deadline expired during a request"
            )
        # A built-in transport error: the evidence keeps its class and a capped
        # message, never an unbounded traceback or multi-line payload.
        detail = (
            f"transport error: {type(exc).__name__}: {' '.join(str(exc).split())}"
        )[:MAX_TRANSPORT_DETAIL]
        _emit(logging.WARNING, f"DV2 probe transport failure: {detail}")
        return _report(run, "transport_failure", detail)
    except _ProbeRefusal as exc:
        _emit(logging.WARNING, f"DV2 probe refused: {exc.detail}")
        return _report(run, exc.verdict, exc.detail)


class ProbeTransportFailure(Exception):
    """One network exchange failed; the message is bounded, sanitized evidence.

    The adapter raises this instead of the transport library's own exception
    classes, so the run loop never depends on which classes the installed HTTPX
    version defines and never sees a raw exception message.
    """

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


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
        published_revision=run.published_revision,
    )


# --- Requests ----------------------------------------------------------------


def _remaining(run: _Run) -> float:
    return run.deadline - run.clock.monotonic()


def _request(
    run: _Run,
    method: str,
    path: str,
    *,
    json_body: Any = None,
    files: Any = None,
    authed: bool = True,
    expect: int | tuple[int, ...] = (200,),
    base_url: str | None = None,
    token: str | None = None,
) -> tuple[int, Any]:
    """One bounded request; a deadline shortfall or non-expected status ends the run.

    ``base_url`` and ``token`` bind a request to one origin explicitly. Omitted,
    they are the primary target and its bearer token, so every existing call site
    stays on the primary origin; the independent-budget phase passes the second
    origin and *its* token, so a token never crosses origins.

    A failing exchange is re-raised as a :class:`ProbeTransportFailure` naming
    the known operation and the failure class only. The known operation is the
    route, never the URL: no origin, port, path parameter or user info reaches
    the verdict.
    """
    remaining = _remaining(run)
    if remaining <= 0:
        raise _ProbeDeadline()
    origin = run.target.base_url if base_url is None else base_url
    headers: dict[str, str] = {}
    if authed:
        headers["Authorization"] = f"Bearer {run.token if token is None else token}"
    url = urljoin(origin + "/", f"{API_PREFIX}{path}")
    try:
        status, payload = run.client.fetch(
            method,
            url,
            headers=headers,
            json_body=json_body,
            files=files,
            timeout=min(remaining, MAX_REQUEST_TIMEOUT),
            operation=_operation_name(path),
        )
    except ProbeTransportFailure:
        # The adapter already named the failure class and the operation.
        raise
    except Exception as exc:
        raise ProbeTransportFailure(_transport_detail(method, path, exc)) from exc
    expected = (expect,) if isinstance(expect, int) else expect
    if status not in expected:
        raise _ProbeRefusal(
            "unexpected_status",
            f"{method} {path} returned {status}, expected {expected}",
        )
    if run.clock.monotonic() > run.deadline:
        raise _ProbeDeadline()
    return status, payload


# Route names are the only operation vocabulary the evidence may carry.
_KNOWN_OPERATIONS: dict[str, str] = {
    "/auth/login": "login",
    PREVIEW_PATH: "preview",
    APPLY_PATH: "apply",
    CREATE_BATCH_PATH: "create_batch",
    MEMBER_PATH: "upload_member",
    FINALIZE_PATH: "finalize_batch",
    BATCH_STATUS_PATH: "batch_status",
    "/dashboards/{dashboard}/package-query": "package_query",
}


def _operation_name(path: str) -> str:
    """The operation name for one concrete request path (route parameters included).

    Call sites build a concrete path (``/dashboards/<uuid>/ingestion-batches/<uuid>``)
    while the vocabulary names the route templates, so both are split into
    segments and compared position by position: a template segment that is a
    parameter accepts any concrete segment, a literal one must match exactly.
    """
    known = _KNOWN_OPERATIONS.get(path)
    if known is not None:
        return known
    concrete = path.strip("/").split("/")
    for template, operation in _KNOWN_OPERATIONS.items():
        expected = template.strip("/").split("/")
        if len(expected) == len(concrete) and all(
            want.startswith("{") or want == have
            for want, have in zip(expected, concrete, strict=True)
        ):
            return operation
    return "unknown"


def _transport_detail(method: str, path: str, exc: BaseException) -> str:
    """Bounded evidence for a failed exchange: failure class and operation only."""
    return (
        f"transport error: {type(exc).__name__} during "
        f"{_operation_name(path)} ({method})"
    )[:MAX_TRANSPORT_DETAIL]


def _login(run: _Run) -> None:
    _, payload = _request(
        run,
        "POST",
        "/auth/login",
        authed=False,
        json_body={"email": run.target.username, "password": run.target.password},
    )
    run.token = str(payload.get("access_token", ""))
    if not run.token:
        raise _ProbeRefusal("unexpected_status", "login returned no access token")
    run.steps.append(StepEvidence("login", "ok", "bearer token acquired"))


def _login_secondary(run: _Run) -> None:
    """Authenticate the second origin with *its* credentials, once, read-only.

    The secondary phase issues no write: it only runs this login and package
    queries, so the separate API is never mutated by the budget check.
    """
    _, payload = _request(
        run,
        "POST",
        "/auth/login",
        authed=False,
        json_body={
            "email": run.target.low_budget_username,
            "password": run.target.low_budget_password,
        },
        base_url=run.target.low_budget_base_url,
    )
    run.secondary_token = str(payload.get("access_token", ""))
    if not run.secondary_token:
        raise _ProbeRefusal(
            "unexpected_status", "the second origin returned no access token"
        )


def _provision_marked_dashboard(run: _Run) -> None:
    """Preview, then apply, the package to the one dashboard this run owns.

    The owned UUID travels in both requests, so the target is never chosen by
    name, and each answer must name that same UUID: a response for another
    dashboard would mean the run is about to write somewhere it does not own.
    The apply must neither ask for a data-invalidation acknowledgement nor find
    a preexisting publication, because either would mean the target is not the
    fresh isolated dashboard the fixture was built for.
    """
    owned = str(run.target.dashboard_id)
    _, preview_payload = _request(
        run,
        "POST",
        PREVIEW_PATH.format(package=PROBE_PACKAGE_KEY),
        json_body={"dashboard_id": owned},
    )
    preview = _parse_preview(preview_payload)
    if preview.dashboard_id != run.target.dashboard_id:
        raise _ProbeRefusal(
            "target_mismatch",
            f"preview answered for dashboard {preview.dashboard_id}, expected the owned target",
        )
    if preview.requires_acknowledgement:
        raise _ProbeRefusal(
            "invalidation_required",
            "the package would invalidate retained data on the owned target; refusing to apply",
        )
    _, apply_payload = _request(
        run,
        "POST",
        APPLY_PATH.format(package=PROBE_PACKAGE_KEY),
        json_body={"dashboard_id": owned, "name": PROBE_DASHBOARD_NAME},
    )
    applied = _parse_apply(apply_payload)
    if applied.dashboard_id != run.target.dashboard_id:
        raise _ProbeRefusal(
            "target_mismatch",
            f"apply answered for dashboard {applied.dashboard_id}, expected the owned target",
        )
    if applied.preview.requires_acknowledgement:
        raise _ProbeRefusal(
            "invalidation_required",
            "apply reported a pending data-invalidation acknowledgement",
        )
    if applied.data_state.published_revision is not None:
        raise _ProbeRefusal(
            "preexisting_publication",
            "the owned target already publishes data; the fixture needs an empty target",
        )
    run.steps.append(
        StepEvidence(
            "provision_marked",
            "ok",
            f"owned dashboard {run.target.dashboard_id} applied "
            f"(definition revision {applied.preview.definition_revision})",
        )
    )


def _provision_v1_dashboard(run: _Run) -> None:
    """The retained V1 dashboard is provisioned by the isolated target, not here.

    Plan 26 requires a separate V1 dashboard provisioned before the marked
    override is applied, so its frozen binding stays outside this probe. The
    probe only proves the binding answers without any V2 field.
    """
    run.steps.append(
        StepEvidence(
            "provision_v1",
            "bound",
            f"retained V1 dashboard {run.target.v1_dashboard_id} supplied by the target",
        )
    )


def _probe_zip_refusal(run: _Run) -> None:
    """Prove the managed intake still refuses a ZIP display name declared as CSV.

    Runs immediately before the valid fixture admission and against the same
    existing, explicitly owned dashboard, so the refusal is observed on the
    routes the run is about to use. The request never reaches a member upload,
    so a refusal leaves no durable batch this run would have to clean up; the
    accepted contract is CSV and CSV.gz only.
    """
    dashboard = run.target.dashboard_id
    _, problem = _request(
        run,
        "POST",
        CREATE_BATCH_PATH.format(dashboard=dashboard),
        json_body={"members": [{"filename": ZIP_REFUSED_FILENAME, "extension": "csv"}]},
        expect=REFUSED_BATCH_STATUS,
    )
    code = problem.get("code") if isinstance(problem, dict) else None
    errors = problem.get("errors") if isinstance(problem, dict) else None
    if code != ErrorCode.VALIDATION_ERROR or not isinstance(errors, list) or not errors:
        # Acceptance (201), a different problem code, or a 422 that is not the
        # request-validation contract is a broken admission boundary, never
        # something to work around: stop with sanitized evidence. The refinement
        # is the ``errors`` array the body-model handler adds; a same-status
        # service refusal (for example the member limit) does not carry it.
        raise _ProbeRefusal(
            "zip_admission_accepted",
            f"synthetic {ZIP_REFUSED_FILENAME} batch admission was not refused "
            f"with a {ErrorCode.VALIDATION_ERROR} request-validation problem",
        )
    run.steps.append(
        StepEvidence(
            "zip_refusal",
            "ok",
            f"{ZIP_REFUSED_FILENAME} declared as csv refused before the fixture admission",
        )
    )


def _publish_fixture(run: _Run) -> None:
    """Create, upload and finalize one batch, then wait for its own publication.

    The worker requests a confirmation only when incoming dates overlap data the
    target already publishes; a fresh isolated target has none, so the probe
    finalizes exactly once and polls the public ``BatchStatus`` contract until
    the batch completes with a publication result. A batch that asks for a
    confirmation anyway is an unexpected overlap and is refused without a load.
    """
    _probe_zip_refusal(run)
    dashboard = run.target.dashboard_id
    _, created = _request(
        run,
        "POST",
        CREATE_BATCH_PATH.format(dashboard=dashboard),
        json_body={"members": [{"filename": run.csv_name, "extension": "csv"}]},
        expect=201,
    )
    batch_id = created["id"]
    member = created["members"][0]["id"]
    _request(
        run,
        "PUT",
        MEMBER_PATH.format(dashboard=dashboard, batch=batch_id, member=member),
        files={"file": (run.csv_name, run.csv_bytes, BATCH_MEMBER_MEDIA_TYPE)},
    )
    _request(
        run,
        "POST",
        FINALIZE_PATH.format(dashboard=dashboard, batch=batch_id),
        expect=202,
    )
    status = _await_batch(run, dashboard, batch_id)
    run.published_revision = parse_publication(status.result)
    run.steps.append(
        StepEvidence(
            "publish",
            "ok",
            f"batch {batch_id} published at revision {run.published_revision}",
        )
    )


def _await_batch(run: _Run, dashboard: UUID, batch_id: str) -> BatchStatus:
    """Poll the public batch status until it publishes; never load, never overlap."""
    interval = POLL_INITIAL_INTERVAL
    while True:
        _, payload = _request(
            run,
            "GET",
            BATCH_STATUS_PATH.format(dashboard=dashboard, batch=batch_id),
        )
        status = parse_batch_status(payload)
        phase = status.status.value
        if phase in FAILED_STEP_STATUSES:
            raise _ProbeRefusal("batch_failed", f"batch entered {phase}")
        if phase == "awaiting_confirmation":
            # A fresh isolated target publishes nothing, so nothing can overlap:
            # a confirmation request means the probe is not on the target it
            # owns, and it must never confirm a load it did not intend.
            raise _ProbeRefusal(
                "unexpected_overlap",
                "the batch requested an overlap confirmation on a fresh target; refusing to load",
            )
        if phase == "completed":
            return status
        if phase in PENDING_STEP_STATUSES:
            if _remaining(run) - interval <= 0:
                raise _ProbeDeadline()
            run.clock.sleep(interval)
            interval = min(interval * 2, MAX_POLL_INTERVAL)
            continue
        raise _ProbeRefusal("batch_failed", f"unexpected batch phase {phase!r}")


def _query(
    run: _Run,
    dashboard: UUID,
    body: dict[str, Any],
    *,
    expect: int | tuple[int, ...] = (200,),
    base_url: str | None = None,
    token: str | None = None,
) -> Any:
    _, payload = _request(
        run,
        "POST",
        f"/dashboards/{dashboard}/package-query",
        json_body=body,
        expect=expect,
        base_url=base_url,
        token=token,
    )
    return payload


def _observed_generation(
    run: _Run,
    payload: Any,
    generation: ExpectedGeneration | None = None,
) -> dict[str, Any]:
    """Require the generation the target reports to match the expected one.

    ``generation`` defaults to the primary's expected first publication; the
    retained V1 read and the read-only secondary budget reads pass their own role
    generation, so a target that reports another generation is refused rather than
    verified against data the probe did not prepare (task 078).
    """
    if not isinstance(payload, dict):
        raise _ProbeRefusal("invalid_response", "query response is not a JSON object")
    observed = payload.get("generation")
    if not isinstance(observed, dict):
        raise _ProbeRefusal("invalid_response", "query response carries no generation")
    expected = (generation or run.manifest.generation).request_payload()
    for field_name in (
        "published_revision",
        "reset_epoch",
        "definition_revision",
        "fingerprint",
    ):
        if observed.get(field_name) != expected[field_name]:
            raise _ProbeRefusal(
                "generation_mismatch",
                f"target reports {field_name}={observed.get(field_name)!r}, "
                f"the fixture expects {expected[field_name]!r}",
            )
    return observed


def _scope(run: _Run, category: str) -> dict[str, Any]:
    return {"dimension_mode": "brand", "category_ids": [category], "entity_ids": []}


def _filter_context(run: _Run, category: str) -> dict[str, Any]:
    """The one filter context every independent-budget request shares.

    Category, audience, measure, profile year and generation are identical for
    each scoped request and for the combined request; only ``chart_ids`` may
    differ. A budget comparison whose context changed would be meaningless, so
    the context is built once by :func:`_filter_context_from` and reused verbatim.
    """
    return _filter_context_from(run.manifest, category)


def _scoped_body(
    run: _Run, chart_ids: tuple[str, ...], category: str
) -> dict[str, Any]:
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


def _budget_body(
    run: _Run, chart_ids: tuple[str, ...], category: str
) -> dict[str, Any]:
    """One independent-budget request: the shared filter context plus its chart set."""
    return _budget_body_from(run.manifest, chart_ids, category)


def _probe_options(run: _Run) -> None:
    """Options-only discovery including literal search, a second page and category pages.

    Every paged answer is checked against the deterministic fixture: the pages
    must cover its complete ordered candidate relation exactly once (a repeated,
    reordered, lost or foreign page is refused), and each literal search case
    must answer its expected ordered candidates. A green discovery therefore
    proves pagination neither repeats nor loses candidates.
    """
    # Options-only discovery still needs the V2 mark's ``entity_scope``: the server
    # requires it on every request for an entity-scoped package, including an
    # options page (``chart_ids`` stays empty and no chart payload is sent). The
    # scope is the *paging* category, the one the options/paging fixture describes;
    # the market category yields a different, smaller candidate relation.
    base: dict[str, Any] = {
        "chart_ids": [],
        "entity_scope": _scope(run, run.manifest.paging_category),
    }
    expected = run.manifest.expected_option_values
    page_limit = run.manifest.paging_page_limit
    paged: list[str] = []
    for offset, name in (
        (0, "options_first_page"),
        (page_limit, "options_second_page"),
    ):
        payload = _query(
            run,
            run.target.dashboard_id,
            {
                **base,
                "options": [
                    {
                        "control_id": OPTIONS_CONTROL_ID,
                        "offset": offset,
                        "limit": page_limit,
                    }
                ],
                "expected_generation": run.manifest.generation.request_payload(),
            },
        )
        value_count = _require_options(
            payload,
            name,
            control_id=OPTIONS_CONTROL_ID,
            offset=offset,
            limit=page_limit,
            expected_total=run.manifest.paging_total_count,
        )
        values = [item.value for item in _option_page(payload, name).values]
        paged.extend(values)
        run.steps.append(StepEvidence(name, "ok", f"{value_count} candidates"))
    _require_complete_pages(run, paged, expected)
    for query in fixture.SEARCH_QUERIES:
        payload = _query(
            run,
            run.target.dashboard_id,
            {
                **base,
                "options": [
                    {"control_id": OPTIONS_CONTROL_ID, "search": query, "limit": 20}
                ],
                "expected_generation": run.manifest.generation.request_payload(),
            },
        )
        search_expected: tuple[str, ...] = run.manifest.search_cases.get(query, ())
        _require_options(
            payload,
            f"search:{query}",
            control_id=OPTIONS_CONTROL_ID,
            offset=0,
            limit=20,
            expected_total=len(search_expected),
        )
        _require_literal_search(payload, query, search_expected)
    categories = _query(
        run,
        run.target.dashboard_id,
        {
            **base,
            "options": [{"control_id": CATEGORY_CONTROL_ID, "limit": 50}],
            "expected_generation": run.manifest.generation.request_payload(),
        },
    )
    category_count = _require_options(
        categories,
        "options_categories",
        control_id=CATEGORY_CONTROL_ID,
        offset=0,
        limit=50,
    )
    run.steps.append(
        StepEvidence(
            "options_categories",
            "ok",
            f"{category_count} categories",
        )
    )
    run.steps.append(StepEvidence("options", "ok", "options-only discovery completed"))


def _option_page(payload: Any, name: str) -> OptionPage:
    """Validate one options-only answer against the production ``OptionPage`` model."""
    if not isinstance(payload, dict):
        raise _ProbeRefusal(
            "invalid_response", f"{name}: response is not a JSON object"
        )
    pages = payload.get("options")
    if not isinstance(pages, list) or len(pages) != 1:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: answered {0 if not isinstance(pages, list) else len(pages)} "
            "option pages, expected exactly one",
        )
    try:
        return OptionPage.model_validate(pages[0])
    except ValidationError as exc:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: option page does not match OptionPage ({exc.error_count()} problems)",
        ) from exc


def _require_options(
    payload: Any,
    name: str,
    *,
    control_id: str,
    offset: int,
    limit: int,
    expected_total: int | None = None,
) -> int:
    """One option page must echo its control, offset and limit and carry unique IDs.

    The count is checked independently of the page: a complete-relation count
    that moved would make the expected pages meaningless, and a duplicate ID
    inside one page would silently shift every later page.
    """
    page = _option_page(payload, name)
    if page.control_id != control_id:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: answered control {page.control_id!r}, expected {control_id!r}",
        )
    if page.offset != offset:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: answered offset {page.offset}, requested {offset}",
        )
    if page.limit != limit:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: answered limit {page.limit}, requested {limit}",
        )
    if expected_total is not None and page.total_count != expected_total:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: total_count {page.total_count} does not match the fixture's "
            f"{expected_total}",
        )
    values = [item.value for item in page.values]
    if len(values) != len(set(values)):
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: the page repeats a candidate; IDs must be unique",
        )
    if len(values) > limit:
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: the page carries {len(values)} candidates beyond its limit {limit}",
        )
    return page.total_count


def _require_complete_pages(
    run: _Run,
    observed: Sequence[str],
    expected: tuple[str, ...],
) -> None:
    """The observed pages must be the fixture's complete relation, in order, once.

    This is the check a repeated page, a reordered page or a page that dropped a
    candidate fails: concatenating the absolute-offset pages must reproduce the
    fixture's ordered candidate IDs exactly. ``observed`` is indexed by value
    identity, so it also proves the two pages do not overlap.
    """
    if list(observed) == list(expected):
        return
    if not observed:
        reason = "answered no candidates"
    elif len(observed) != len(set(observed)):
        reason = "repeats a candidate across pages"
    elif set(observed) != set(expected):
        reason = (
            f"is missing {len(set(expected) - set(observed))} and carries "
            f"{len(set(observed) - set(expected))} foreign candidates"
        )
    else:
        reason = "returned the expected candidates in a different order"
    raise _ProbeRefusal(
        "invalid_response",
        f"options_first_page/options_second_page: the pages {reason}; expected the "
        f"fixture's {len(expected)} ordered candidates from "
        f"{run.manifest.paging_category!r}",
    )


def _require_literal_search(
    payload: Any,
    query: str,
    expected: tuple[str, ...],
) -> None:
    """One literal search must answer exactly its expected ordered candidates."""
    page = _option_page(payload, f"search:{query}")
    values = [item.value for item in page.values]
    if values != list(expected):
        raise _ProbeRefusal(
            "invalid_response",
            f"literal search {query!r} returned {len(values)} values, expected "
            f"{len(expected)} literal matches",
        )


def _probe_market(run: _Run) -> list[dict[str, Any]]:
    """G01-G04 under the market category at the expected generation."""
    payload = _query(
        run,
        run.target.dashboard_id,
        _scoped_body(run, MARKET_CHART_IDS, run.manifest.category),
    )
    _observed_generation(run, payload)
    charts = {chart["chart_id"]: chart for chart in payload.get("charts", [])}
    for chart_id in MARKET_CHART_IDS:
        if charts.get(chart_id, {}).get("status") not in {"complete", "empty"}:
            raise _ProbeRefusal(
                "invalid_response",
                f"market chart {chart_id} returned {charts.get(chart_id)}",
            )
    run.steps.append(
        StepEvidence(
            "market",
            "ok",
            f"{len(charts)} market charts at revision "
            f"{payload.get('generation', {}).get('published_revision')}",
        )
    )
    return list(charts.values())


def _probe_structure(run: _Run) -> list[dict[str, Any]]:
    """G05-G11 under the geometry category; the scatter must carry the 002 centres."""
    payload = _query(
        run,
        run.target.dashboard_id,
        _scoped_body(run, STRUCTURE_CHART_IDS, run.manifest.geometry_category),
    )
    _observed_generation(run, payload)
    charts = {chart["chart_id"]: chart for chart in payload.get("charts", [])}
    for chart_id in STRUCTURE_CHART_IDS:
        if charts.get(chart_id, {}).get("status") not in {"complete", "empty"}:
            raise _ProbeRefusal(
                "invalid_response",
                f"structure chart {chart_id} returned {charts.get(chart_id)}",
            )
    _require_centres(run, charts.get(SCATTER_CHART_ID, {}))
    run.steps.append(
        StepEvidence(
            "structure",
            "ok",
            f"{len(charts)} structure charts; G11 centres {run.manifest.expected_centres}",
        )
    )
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
        run,
        "POST",
        f"/dashboards/{run.target.dashboard_id}/package-query",
        json_body=body,
        expect=(409,),
    )
    if status != 409 or payload.get("code") != "DASHBOARD_PACKAGE_GENERATION_CONFLICT":
        raise _ProbeRefusal(
            "invalid_response",
            f"stale generation returned {status} {payload.get('code')!r}, expected 409 conflict",
        )
    run.steps.append(StepEvidence("stale_generation", "ok", "409 generation conflict"))


def _probe_v1(run: _Run) -> None:
    """The retained V1 dashboard answers with usable chart rows and no V2 field.

    The V1 read is a plain chart request (no ``entity_scope``, no
    ``expected_generation``): the V1 contract predates both. A response that
    echoes a V2-only field, carries no charts, or carries no usable chart row is a
    broken V1 binding, not an empty-but-valid answer. When the manifest records the
    retained V1 generation, the answer must also belong to it (task 078).
    """
    body = {
        "chart_ids": list(MARKET_CHART_IDS),
        "measure": run.manifest.measure,
        "audience": run.manifest.audience,
        "category": run.manifest.category,
    }
    payload = _query(run, run.target.v1_dashboard_id, body)
    if not isinstance(payload, dict):
        raise _ProbeRefusal("invalid_response", "V1 response is not a JSON object")
    if "entity_scope" in payload:
        raise _ProbeRefusal("invalid_response", "V1 response carries a V2 entity scope")
    charts = payload.get("charts")
    if not isinstance(charts, list) or not charts:
        raise _ProbeRefusal(
            "invalid_response", "V1 response carries no usable chart result"
        )
    usable = [
        chart
        for chart in charts
        if isinstance(chart, dict)
        and chart.get("status") == "complete"
        and isinstance(chart.get("returned_row_count"), int)
        and not isinstance(chart["returned_row_count"], bool)
        and chart["returned_row_count"] > 0
    ]
    if not usable:
        raise _ProbeRefusal(
            "invalid_response", "V1 response carries no chart with usable rows"
        )
    if run.manifest.v1_generation is not None:
        _observed_generation(run, payload, run.manifest.v1_generation)
    run.steps.append(
        StepEvidence(
            "v1",
            "ok",
            f"V1 dashboard answered {len(charts)} charts, {len(usable)} with usable rows, "
            "no V2 fields",
        )
    )


def _probe_independent_budgets(run: _Run) -> BudgetEvidence:
    """Two scoped reads on the second API succeed; its combined read is limited.

    Every request here goes to the separately configured low-budget origin with
    that origin's own token, and every request shares one filter context
    (:func:`_filter_context`): the scoped market and structure reads and the
    combined read differ only by ``chart_ids`` and the output limit they provoke.

    Every answer is then reconciled against the effective cap the manifest
    attests (:func:`_attested_row_cap`, :func:`_require_row_budget_contract`): a
    capture the current service cannot produce is refused before any budget is
    claimed, never reinterpreted as evidence that budgets are independent.
    """
    origin = run.target.low_budget_base_url
    dashboard = run.target.low_budget_dashboard_id
    cap = _attested_row_cap(run.manifest)
    _login_secondary(run)
    # Both scopes use the manifest's one market category, so the scoped and
    # combined bodies differ only by ``chart_ids`` (task 034).
    category = run.manifest.category
    scoped_bodies: list[dict[str, Any]] = []
    scoped_scopes: list[str] = []
    totals: dict[str, int] = {}
    for chart_ids, name in zip(
        (MARKET_CHART_IDS, STRUCTURE_CHART_IDS),
        SCOPED_BUDGET_SCOPES,
        strict=True,
    ):
        body = _budget_body(run, chart_ids, category)
        scoped_bodies.append(body)
        payload = _query(
            run,
            dashboard,
            body,
            base_url=origin,
            token=run.secondary_token,
        )
        if payload.get("output_limit_reached"):
            raise _ProbeRefusal(
                "invalid_response",
                "a single scoped request hit the low-budget target's total-row budget",
            )
        # The scoped answer must belong to the secondary's own generation: a stale
        # or foreign answer would bound rows the probe never published (task 077),
        # and the budget requests carry that generation, not the primary's (078).
        _observed_generation(run, payload, run.manifest.secondary)
        # The row contract runs first: a response it refuses never becomes a
        # "chart set without usable rows", so the verdict names the real clause.
        totals[name] = _require_row_budget_contract(run, payload, name, chart_ids, cap)
        _require_scoped_chart_set(run, payload, chart_ids, name)
        scoped_scopes.append(name)
    combined_body = _budget_body(run, MARKETS_PLUS_STRUCTURE, category)
    _require_constant_context(run, scoped_bodies, combined_body)
    combined = _query(
        run, dashboard, combined_body, base_url=origin, token=run.secondary_token
    )
    if not combined.get("output_limit_reached"):
        raise _ProbeRefusal(
            "invalid_response",
            "the combined request did not hit the low-budget total row budget",
        )
    _observed_generation(run, combined, run.manifest.secondary)
    totals[COMBINED_BUDGET_SCOPE] = _require_row_budget_contract(
        run,
        combined,
        COMBINED_BUDGET_SCOPE,
        MARKETS_PLUS_STRUCTURE,
        cap,
    )
    _require_limited_combined(totals, cap)
    evidence = BudgetEvidence(
        scoped_scopes_complete=tuple(scoped_scopes) == SCOPED_BUDGET_SCOPES,
        combined_output_limit=True,
        effective_max_rows_total=cap["max_rows_total"],
        effective_max_rows_per_graph=cap["max_rows_per_graph"],
        packaged_max_rows_total=cap["packaged_max_rows_total"],
        returned_rows_by_scope=dict(totals),
        combined_chart_statuses=tuple(
            _chart_status(chart) for chart in combined.get("charts", ())
        ),
        recalculated_row_count=0,
    )
    run.steps.append(
        StepEvidence(
            "independent_budgets",
            "ok",
            "two scoped requests complete; the combined request is output-limited and carries "
            f"no rows ({totals[SCOPED_BUDGET_SCOPES[0]]} + "
            f"{totals[SCOPED_BUDGET_SCOPES[1]]} rows <= the effective cap {cap['max_rows_total']}, "
            f"the complete combined read is {cap['combined_complete_rows']} rows)",
        )
    )
    return evidence


def _attested_row_cap(manifest: ProbeManifest) -> dict[str, Any]:
    """The cap the manifest attests, refusing a capture bound to another configuration.

    The API reports no cap, so the manifest supplies the operator-attested
    effective pair and the probe checks the capture against it. Before any
    response is reconciled the capture's own configuration must agree with the
    attested one -- the cap its observed scoped totals certify is the effective
    total, and the scoped origin sits one row above it -- otherwise the capture
    was read under a different configuration and is refused rather than
    projected onto a cap it was not read under. The cap must also admit every
    scoped read and still limit the combined one.

    The per-graph bound is attested the same way but checked against *observed*
    data rather than against itself: an attestation is refused when it exceeds
    the configured pin or the largest per-chart count the scoped reads actually
    returned (``observed_chart_rows``). Without that bound a per-graph value
    could be copied into every block and never contradicted, which is exactly
    how an inflated attestation would slip through.

    ``combined_complete_rows`` is mandatory: it is the only proof that the
    combined read was limited, so an attestation that omits it is refused rather
    than defaulted to zero, which would silently neutralise that proof.

    The packaged defaults are retained separately and never reconciled.
    """
    evidence = manifest.attested_row_cap()
    effective = _row_cap(evidence, "effective")
    scoped = _row_cap(evidence, "scoped")
    configured = _row_cap(evidence, "configured")
    packaged = _row_cap(evidence, "recommended")
    totals = evidence.get("observed_scoped_totals") or {}
    larger = max((int(value) for value in totals.values()), default=0)
    if configured != effective:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"the capture is bound to a different effective row cap than the "
            f"configuration: the record attests a {effective['max_rows_total']}-row effective "
            f"cap with a {configured['max_rows_total']}-row configured cap and a "
            f"{scoped['max_rows_total']}-row scoped cap, which only a wider origin could "
            f"produce (the larger scoped total is {larger} rows)",
        )
    complete_rows = _required_complete_rows(evidence)
    # A cap must admit every scoped read, or the capture could not have completed
    # one; the combined read's own totals are checked after it is read, where the
    # response itself proves how the limit behaved.
    if effective["max_rows_total"] < larger:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"the attested effective cap {effective['max_rows_total']} cannot admit the "
            f"captured scopes: the larger scoped total is {larger}",
        )
    # The per-graph bound is bounded by the configured pin *and* by what the
    # scoped reads demonstrated: a chart can never return more rows than the
    # largest one the capture actually observed.
    observed_widest = _observed_widest_chart(evidence)
    for name, cap in (
        ("effective", effective),
        ("configured", configured),
        ("scoped", scoped),
    ):
        if cap["max_rows_per_graph"] > observed_widest:
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"the attested {name} max_rows_per_graph {cap['max_rows_per_graph']} exceeds "
                f"the widest chart the scoped evidence observed ({observed_widest} rows), "
                "so the per-graph bound that would produce the capture is narrower",
            )
    return {
        "max_rows_total": effective["max_rows_total"],
        "max_rows_per_graph": effective["max_rows_per_graph"],
        "configured_max_rows_total": configured["max_rows_total"],
        "scoped_max_rows_total": scoped["max_rows_total"],
        "packaged_max_rows_total": packaged["max_rows_total"],
        "packaged_max_rows_per_graph": packaged["max_rows_per_graph"],
        "combined_complete_rows": complete_rows,
    }


def _observed_widest_chart(evidence: Mapping[str, Any]) -> int:
    """The largest per-chart row count the scoped evidence actually returned.

    ``observed_chart_rows`` records each chart's returned rows from the scoped
    reads; the maximum is the widest chart the capture demonstrates, so no
    larger per-graph bound could have produced it. An attestation that omits the
    observation is refused: without it the per-graph bound cannot be checked
    against data independent of the value it attests.
    """
    rows = evidence.get("observed_chart_rows")
    if not isinstance(rows, Mapping) or not rows:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            "the manifest attests no observed_chart_rows, so the per-graph bound cannot "
            "be checked against the rows the scoped reads returned",
        )
    counts: list[int] = []
    for chart_id, value in rows.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"the observed row count for chart {chart_id} is not a row count",
            )
        counts.append(value)
    widest = max(counts)
    if widest <= 0:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            "the scoped evidence observed no returned rows, so no per-graph bound is proven",
        )
    return widest


def _required_complete_rows(evidence: Mapping[str, Any]) -> int:
    """The complete combined-row count, refused when absent rather than defaulted."""
    complete = evidence.get("combined_complete_rows")
    if isinstance(complete, bool) or not isinstance(complete, int) or complete <= 0:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            "the manifest attests no combined_complete_rows, so the proof that the combined "
            "read was limited cannot run",
        )
    return complete


def _row_cap(evidence: Mapping[str, Any], name: str) -> dict[str, int]:
    """One ``total``/``per_graph`` cap pair from the attested evidence."""
    block = evidence.get(name)
    if not isinstance(block, Mapping):
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT, f"the manifest attests no {name} row cap"
        )
    caps: dict[str, int] = {}
    for key in ("max_rows_total", "max_rows_per_graph"):
        value = block.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"the manifest's {name} row cap carries no usable {key}",
            )
        caps[key] = value
    return caps


def _require_row_budget_contract(
    run: _Run | None,
    payload: Any,
    name: str,
    chart_ids: tuple[str, ...],
    cap: Mapping[str, Any],
) -> int:
    """Reconcile one budget response against the effective cap; return its total.

    This is the check the probe lacked (task 081). For the response to be one
    the current service can produce, all of these must hold:

    * the charts are well-formed results with integer row counts;
    * ``total_returned_rows`` is exactly the sum of the charts' returned rows --
      no chart is counted without being returned, and none is returned without
      being counted;
    * an output-limited chart carries no returned rows and no payload, because it
      consumes nothing and the service refuses it before fetching;
    * every chart returns no more than the effective per-graph cap;
    * the total is no greater than the effective total cap;
    * ``output_limit_reached`` says exactly whether some chart is limited.

    A response failing any clause is refused with a typed verdict naming that
    clause: the service genuinely exceeding its cap is a defect to report, never
    a budget to certify.
    """
    if not isinstance(payload, dict):
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT, f"{name}: response is not a JSON object"
        )
    charts = payload.get("charts")
    if not isinstance(charts, list) or not charts:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT, f"{name}: the response carries no charts"
        )
    returned: dict[str, int] = {}
    for chart in charts:
        if not isinstance(chart, dict):
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT, f"{name}: a chart result is not an object"
            )
        chart_id = chart.get("chart_id")
        if not isinstance(chart_id, str) or chart_id in returned:
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"{name}: a chart result carries no chart_id or repeats one",
            )
        _chart_status(chart, name)
        rows = chart.get("returned_row_count")
        if isinstance(rows, bool) or not isinstance(rows, int) or rows < 0:
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"{name}: chart {chart_id} carries no usable returned_row_count",
            )
        returned[chart_id] = rows
    if sorted(returned) != sorted(chart_ids):
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"{name}: answered {len(returned)} charts, expected exactly the "
            f"{len(chart_ids)} requested",
        )
    total = payload.get("total_returned_rows")
    if isinstance(total, bool) or not isinstance(total, int):
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT, f"{name}: total_returned_rows is not an integer"
        )
    summed = sum(returned.values())
    if total != summed:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"{name}: total_returned_rows is {total} but the charts return {summed}; "
            f"{abs(total - summed)} rows are counted without being returned",
        )
    for chart in charts:
        status = _chart_status(chart)
        rows = returned[chart["chart_id"]]
        if status == OUTPUT_LIMIT_STATUS and (rows or _carries_payload(chart)):
            raise _ProbeRefusal(
                ROW_BUDGET_VERDICT,
                f"{name}: limited chart {chart['chart_id']} carries {rows} rows; a chart "
                "the service refuses with OUTPUT_LIMIT returns no rows and consumes nothing",
            )
    over_graph = {
        chart_id: rows
        for chart_id, rows in returned.items()
        if rows > cap["max_rows_per_graph"]
    }
    if over_graph:
        widest = max(over_graph, key=over_graph.__getitem__)
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"{name}: chart {widest} returns {over_graph[widest]} rows above the effective "
            f"max_rows_per_graph {cap['max_rows_per_graph']}",
        )
    if total > cap["max_rows_total"]:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"{name}: returned {total} rows above the effective max_rows_total "
            f"{cap['max_rows_total']}",
        )
    limited = OUTPUT_LIMIT_STATUS in [_chart_status(chart) for chart in charts]
    if bool(payload.get("output_limit_reached")) != limited:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"{name}: output_limit_reached is {bool(payload.get('output_limit_reached'))!r} "
            f"but {'a chart is' if limited else 'no chart is'} output-limited",
        )
    return total


def _require_limited_combined(
    totals: Mapping[str, int],
    cap: Mapping[str, Any],
) -> None:
    """The combined read must be limited *and* strictly below the complete read.

    A combined read whose returned rows already cover what every chart returns
    tripped nothing worth certifying, and one whose returned rows are covered by
    a single scoped read does not prove that the scoped requests were kept whole.
    """
    combined_total = totals[COMBINED_BUDGET_SCOPE]
    complete = cap["combined_complete_rows"]
    if combined_total >= complete:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"the combined read returned {combined_total} of a complete {complete}-row set; "
            "the read was not limited",
        )
    scoped_total = sum(
        total for scope, total in totals.items() if scope != COMBINED_BUDGET_SCOPE
    )
    if combined_total >= scoped_total:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"the combined read returned {combined_total} rows, no more than the "
            f"{scoped_total} rows the scoped reads already returned; the scopes are not "
            "independently bounded",
        )


def _chart_status(chart: Mapping[str, Any], name: str = "") -> str:
    """One chart's status, refusing a status the result model does not define."""
    raw = chart.get("status")
    status = raw if isinstance(raw, str) else getattr(raw, "value", None)
    if not isinstance(status, str) or status not in CHART_STATUSES:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"{name}: chart {chart.get('chart_id')!r} carries the unknown status {raw!r}",
        )
    return _ROW_STATUSES.get(status, status)


def _carries_payload(chart: Mapping[str, Any]) -> bool:
    """Whether a chart carries any payload a limited chart must not have.

    The keys are the row-bearing payload fields of the production chart result;
    a limited chart returns none of them (:class:`ChartResult` enforces the same
    rule). ``entity_scope`` is envelope metadata, never a chart payload.
    """
    return any(
        chart.get(key)
        for key in (
            "rows",
            "comparisons",
            "annotations",
            "scatter_points",
            "scatter_summaries",
        )
    )


def _require_constant_context(
    run: _Run,
    scoped_bodies: Sequence[dict[str, Any]],
    combined_body: dict[str, Any],
) -> None:
    """The combined request must differ from every scoped one by ``chart_ids`` only.

    Any other difference (category, audience, measure, profile year, generation,
    scope) would mean the combined request was limited for a different reason
    than the two scoped requests completed, which proves nothing about budgets.
    """
    for scoped in scoped_bodies:
        context = {key: value for key, value in scoped.items() if key != "chart_ids"}
        combined_context = {
            key: value for key, value in combined_body.items() if key != "chart_ids"
        }
        if context != combined_context:
            raise _ProbeRefusal(
                "invalid_response",
                "the combined request changed its filter context; only chart_ids may differ",
            )


def _require_scoped_chart_set(
    run: _Run,
    payload: Any,
    chart_ids: tuple[str, ...],
    name: str,
) -> None:
    """A scoped answer must carry exactly the requested charts and usable rows.

    An empty ``charts`` list, a missing chart or an extra one is an
    empty-looking success: it would let the budget check "pass" without reading
    the data it was meant to read.
    """
    if not isinstance(payload, dict):
        raise _ProbeRefusal(
            "invalid_response", f"{name}: response is not a JSON object"
        )
    charts = payload.get("charts")
    if not isinstance(charts, list) or not charts:
        raise _ProbeRefusal(
            "invalid_response", f"{name}: the scoped response carries no charts"
        )
    returned = [chart.get("chart_id") for chart in charts]
    if sorted(returned) != sorted(chart_ids):
        raise _ProbeRefusal(
            "invalid_response",
            f"{name}: answered {len(returned)} charts, expected exactly the "
            f"{len(chart_ids)} requested",
        )
    for chart in charts:
        if chart.get("status") not in {"complete", "empty"}:
            raise _ProbeRefusal(
                "invalid_response",
                f"{name}: chart {chart.get('chart_id')} returned {chart.get('status')!r}",
            )
        rows = chart.get("returned_row_count", 0)
        if not isinstance(rows, int) or rows <= 0:
            raise _ProbeRefusal(
                "invalid_response",
                f"{name}: chart {chart.get('chart_id')} returned no usable rows",
            )
    run.steps.append(
        StepEvidence(name, "ok", f"{len(returned)} scoped charts with usable rows")
    )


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
    run: _Run,
    verdict: str,
    detail: str,
    *,
    chart_ids: tuple[str, ...] = (),
    generation: Mapping[str, Any] | None = None,
    centres: Mapping[str, float] | None = None,
    budget: BudgetEvidence | None = None,
    extra_chart_count: int = 0,
    published_revision: int | None = None,
) -> ProbeReport:
    report = ProbeReport(
        verdict=verdict,
        detail=detail,
        steps=tuple(run.steps),
        chart_ids=chart_ids,
        generation=dict(generation or {}),
        centres=dict(centres or {}),
        budget=budget,
        published_revision=published_revision,
    )
    _emit(
        logging.INFO,
        f"DV2 probe verdict={verdict} steps={len(report.steps)} "
        f"charts={len(report.chart_ids) + extra_chart_count} detail={detail}",
    )
    return report


# --- Callable entry point for a live run -------------------------------------


class _HttpxTransport:
    """The one bounded HTTPX transport both isolated origins share.

    The adapter is created once per run and owns exactly one ``httpx.Client``:

    * ``follow_redirects`` is off, so a redirect answer stays a status verdict and
      the probe never chases a location it was not configured to reach;
    * ``trust_env`` is off, so ``HTTP(S)_PROXY`` and the other inherited proxy
      settings of the host environment never route an isolated-origin request;
    * the per-request timeout travels with every call and is the probe's own
      remaining budget, never an unbounded wait.

    A failing exchange is re-raised as a :class:`ProbeTransportFailure` whose
    evidence is the failure class and the operation. That way the installed
    HTTPX exception classes (``ConnectError``, ``ReadTimeout`` and their
    siblings are not built-in exceptions) never escape the adapter.
    """

    def __init__(self) -> None:
        import httpx

        self._client = httpx.Client(
            follow_redirects=False,
            trust_env=False,
            timeout=MAX_REQUEST_TIMEOUT,
        )

    def fetch(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str],
        json_body: Any = None,
        files: Any = None,
        timeout: float,
        operation: str = "unknown",
    ) -> tuple[int, Any]:
        """One exchange; returns ``(status, decoded_json)`` or raises the typed failure."""
        import httpx

        try:
            response = self._client.request(
                method,
                url,
                headers=headers,
                json=json_body,
                files=files,
                timeout=timeout,
            )
        except (httpx.RequestError, OSError) as exc:
            raise ProbeTransportFailure(
                f"transport error: {type(exc).__name__} during {operation}"
            ) from exc
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, {}

    def close(self) -> None:
        """Release the single connection pool when the run ends."""
        self._client.close()


def probe_from_environment(
    environment: Mapping[str, str],
    *,
    manifest_path: Path,
    csv_path: Path,
) -> ProbeReport:
    """Build the injected collaborators from their real implementations and run.

    The CLI and any agent call this function; it is the parity anchor that keeps
    the live run identical to the unit-tested one apart from the transport and
    clock. No credential is accepted from the caller. One :class:`_HttpxTransport`
    serves both approved origins and is closed however the run ends.
    """
    import time

    class _TimeClock:
        def monotonic(self) -> float:
            return time.monotonic()

        def sleep(self, seconds: float) -> None:
            time.sleep(seconds)

    target = ProbeTarget.from_environment(environment)
    manifest = load_manifest(manifest_path)
    csv_bytes = Path(csv_path).read_bytes()
    transport = _HttpxTransport()
    try:
        return run_probe(
            target=target,
            client=transport,
            clock=_TimeClock(),
            manifest=manifest,
            csv_bytes=csv_bytes,
            csv_name=Path(csv_path).name,
            timeout_seconds=120.0,
        )
    finally:
        transport.close()


__all__ = [
    "BudgetEvidence",
    "ExpectedGeneration",
    "ProbeConfigurationError",
    "ProbeManifest",
    "ProbeReport",
    "ProbeTarget",
    "ProbeTransportFailure",
    "StepEvidence",
    "load_manifest",
    "load_manifest_bytes",
    "mark_probe_generation",
    "parse_batch_status",
    "parse_publication",
    "probe_from_environment",
    "require_fixture_digest",
    "run_probe",
    "scoped_run_command",
    "serialize_report",
]


def scoped_run_command(
    *,
    base_url: str,
    dashboard_id: UUID,
    manifest_path: Path,
    csv_path: Path,
    timeout_seconds: float,
    python: str = sys.executable,
) -> list[str]:
    """The exact command an operator runs against one owned isolated target.

    Only identifiers and paths reach the command line: both origins' credentials
    stay in the process environment (``MKOBI_DV2_USERNAME`` / ``MKOBI_DV2_PASSWORD``
    for the primary API and ``MKOBI_DV2_LOW_BUDGET_USERNAME`` /
    ``MKOBI_DV2_LOW_BUDGET_PASSWORD`` for the second one), so a shared shell
    history or process listing never carries a secret. The dashboard UUID is the
    run's owned target; the manifest and CSV are the fixture this run verifies.
    The second-origin variables are documented in this module's docstring.
    """
    return [
        python,
        "-m",
        __name__,
        "--base-url",
        base_url,
        "--dashboard-id",
        str(dashboard_id),
        "--manifest",
        str(manifest_path),
        "--csv",
        str(csv_path),
        "--timeout",
        f"{timeout_seconds:g}",
    ]


def _main(argv: Sequence[str] | None = None) -> int:
    """Run one probe from the command line and print its sanitized verdict."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Headless DV2 probe against one owned, isolated dashboard target.",
    )
    parser.add_argument("--base-url", required=True, help="isolated API base URL")
    parser.add_argument(
        "--dashboard-id", required=True, help="the dashboard this run owns"
    )
    parser.add_argument(
        "--manifest", required=True, type=Path, help="fixture manifest JSON"
    )
    parser.add_argument("--csv", required=True, type=Path, help="fixture CSV bytes")
    parser.add_argument(
        "--timeout", type=float, default=120.0, help="bounded run deadline"
    )
    arguments = parser.parse_args(argv)
    environment = dict(os.environ)
    environment[ENV_BASE_URL] = arguments.base_url
    environment[ENV_DASHBOARD_ID] = arguments.dashboard_id
    report = probe_from_environment(
        environment,
        manifest_path=arguments.manifest,
        csv_path=arguments.csv,
    )
    sys.stdout.write(serialize_report(report) + "\n")
    return 0 if report.verdict == "completed" else 1


def mark_probe_generation(
    manifest_bytes: bytes,
    generation: ExpectedGeneration,
    *,
    secondary_generation: ExpectedGeneration | None = None,
    v1_generation: ExpectedGeneration | None = None,
) -> bytes:
    """Return manifest bytes bound to the roles' generations (used before the probe).

    The 002 manifest describes the data; the generations are properties of the
    dashboards that published it, so they are bound here rather than guessed. The
    binding format is owned by the fixture module, so the handoff writes the same
    bytes this wrapper produces. ``secondary_generation`` and ``v1_generation``
    are recorded only when supplied, so a single-role manifest keeps its old bytes.
    """
    return fixture.bind_generation(
        manifest_bytes,
        generation.request_payload(),
        secondary_generation=(
            None
            if secondary_generation is None
            else secondary_generation.request_payload()
        ),
        v1_generation=None
        if v1_generation is None
        else v1_generation.request_payload(),
    )


# --- Independent-budget recheck (task 077) -----------------------------------


def recheck_independent_budgets(
    *,
    target: ProbeTarget,
    client: ProbeHttpClient,
    clock: ProbeClock,
    manifest: ProbeManifest,
    timeout_seconds: float = MAX_REQUEST_TIMEOUT,
) -> ProbeReport:
    """Drive only the independent-budget step and return its synthetic verdict.

    This is the calibration entry point (task 077). It issues exactly the three
    requests :func:`_probe_independent_budgets` sends — the market scope, the
    structure scope and the combined scope — through the same builders
    (:func:`_budget_body` / :func:`_filter_context`), the same chart-set check and
    the same ``output_limit_reached`` requirement. It performs no login,
    provisioning or publication, so a captured answer can be rechecked offline
    against a synthetic client without touching a live target.
    """
    deadline = clock.monotonic() + timeout_seconds
    run = _Run(
        target=target,
        client=client,
        clock=clock,
        manifest=manifest,
        csv_bytes=b"",
        csv_name=BATCH_MEMBER_FILENAME,
        timeout_seconds=timeout_seconds,
        deadline=deadline,
    )
    try:
        budget = _probe_independent_budgets(run)
    except _ProbeDeadline:
        _emit(logging.WARNING, "Budget recheck reached its deadline")
        return _report(run, "deadline_expired", "budget recheck deadline expired")
    except _ProbeRefusal as exc:
        _emit(logging.WARNING, f"Budget recheck refused: {exc.detail}")
        return _report(run, exc.verdict, exc.detail)
    return _report(
        run,
        "completed",
        "independent budgets rechecked",
        budget=budget,
        chart_ids=(*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS),
    )


def _filter_context_from(manifest: ProbeManifest, category: str) -> dict[str, Any]:
    """The shared filter context of one budget request, without a run.

    :func:`_filter_context` reads it from a :class:`_Run`; this exposes the same
    body for callers that hold the manifest only, such as the calibration, so the
    expected context is never re-derived in a second place. The budget requests
    are read-only on the *secondary* (low-budget) origin, so they carry the
    secondary's own generation, never the primary's (task 078).
    """
    return {
        "measure": manifest.measure,
        "audience": manifest.audience,
        "profile_year": manifest.geometry_year,
        "entity_scope": {
            "dimension_mode": "brand",
            "category_ids": [category],
            "entity_ids": [],
        },
        "expected_generation": manifest.secondary.request_payload(),
    }


def _budget_body_from(
    manifest: ProbeManifest,
    chart_ids: tuple[str, ...],
    category: str,
) -> dict[str, Any]:
    """One independent-budget request body built from the manifest alone.

    :func:`_budget_body` needs a :class:`_Run`; this is the same body for callers
    that only hold the manifest (the calibration), so both places send exactly one
    shape and the recheck never compares a test-side copy against itself.
    """
    return {"chart_ids": list(chart_ids), **_filter_context_from(manifest, category)}


class _SystemClock:
    """Monotonic real time for an operator-owned calibration recheck."""

    def monotonic(self) -> float:
        import time

        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        import time

        time.sleep(seconds)


def system_clock() -> ProbeClock:
    """The real clock an operator recheck uses."""
    return _SystemClock()


def live_recheck_client() -> Any:
    """The real bounded transport an operator recheck uses (one client, closed later)."""
    return _HttpxTransport()


# --- Recorded row-budget reconciliation (task 081) ---------------------------
#
# A capture can only be judged against the configuration it was read under. The
# 079 completion record reports 45 combined rows under a calibrated 42-row cap;
# these helpers reconcile that shape without a live target, so the decision
# between a cap mismatch and a service defect is produced by the same code the
# live probe runs rather than by hand.


@dataclass(frozen=True)
class RecordedBudgetReconciliation:
    """The verdict of one recorded capture reconciled against one attested cap."""

    verdict: str
    detail: str
    effective_max_rows_total: int
    configured_max_rows_total: int
    effective_max_rows_per_graph: int
    combined_total: int
    scoped_totals: Mapping[str, int]


def reconcile_recorded_budget(
    responses: Sequence[Any],
    *,
    effective_max_rows_total: int | None = None,
    configured_max_rows_total: int | None = None,
    effective_max_rows_per_graph: int | None = None,
    calibrated_budget: Mapping[str, Any] | None = None,
) -> RecordedBudgetReconciliation:
    """Reconcile recorded market/structure/combined responses against a recorded cap.

    The responses and the cap are recorded evidence, never a live capture. Omitted
    values are read from ``calibrated_budget`` -- a sanitized record's
    ``calibrated_budget`` block -- through
    :func:`tests.dashboard_packages.theiss_v2_live_fixture.dashboard_row_evidence_from_record`.
    ``configured_max_rows_total`` defaults to the effective total, as it does only
    when the capture and the configuration agree; suppliable separately so a
    mismatched record can be stated explicitly. A record that cannot attest a cap
    yields a refusal, never a pass.
    """
    evidence: dict[str, Any] | None = None
    scoped_totals: dict[str, int] = {}
    recorded_totals: dict[str, int] = {}
    if calibrated_budget is not None:
        record = dict(calibrated_budget)
        try:
            projected = fixture.dashboard_row_evidence_from_record(record)
        except fixture.RowBudgetRefused as exc:
            return RecordedBudgetReconciliation(
                verdict=ROW_BUDGET_VERDICT,
                detail=f"the record attests no cap: {exc}",
                effective_max_rows_total=0,
                configured_max_rows_total=0,
                effective_max_rows_per_graph=0,
                combined_total=0,
                scoped_totals={},
            )
        evidence = projected
        recorded_totals = {
            str(name): int(value)
            for name, value in (projected.get("observed_scoped_totals") or {}).items()
        }
        scoped_totals = dict(recorded_totals)
    if effective_max_rows_total is not None:
        # The caller states the cap the record was read under; that statement is
        # the attestation, so it replaces the projection's cap blocks and keeps
        # only what the record itself observed.
        configured = (
            effective_max_rows_total
            if configured_max_rows_total is None
            else configured_max_rows_total
        )
        recorded = evidence or {}
        per_graph = (
            effective_max_rows_per_graph
            or (recorded.get("effective") or {}).get("max_rows_per_graph")
            or 0
        )
        evidence = {
            "recommended": recorded.get("recommended")
            or {
                "max_rows_total": HANDBOOK_PACKAGED_MAX_ROWS_TOTAL,
                "max_rows_per_graph": HANDBOOK_PACKAGED_MAX_ROWS_PER_GRAPH,
            },
            "scoped": {
                "max_rows_total": max(effective_max_rows_total, configured) + 1,
                "max_rows_per_graph": per_graph,
            },
            "effective": {
                "max_rows_total": effective_max_rows_total,
                "max_rows_per_graph": per_graph,
            },
            "configured": {
                "max_rows_total": configured,
                "max_rows_per_graph": per_graph,
            },
            "observed_scoped_totals": recorded.get("observed_scoped_totals") or {},
            "observed_chart_rows": recorded.get("observed_chart_rows") or {},
            "combined_complete_rows": recorded.get("combined_complete_rows"),
        }
        scoped_totals = dict(recorded_totals)
    cap = _reconciled_cap(evidence)
    if isinstance(cap, RecordedBudgetReconciliation):
        # The attested cap itself was refused; report it with the record's scopes.
        return RecordedBudgetReconciliation(
            verdict=cap.verdict,
            detail=cap.detail,
            effective_max_rows_total=cap.effective_max_rows_total,
            configured_max_rows_total=cap.configured_max_rows_total,
            effective_max_rows_per_graph=cap.effective_max_rows_per_graph,
            combined_total=0,
            scoped_totals=scoped_totals,
        )
    names = (*SCOPED_BUDGET_SCOPES, COMBINED_BUDGET_SCOPE)
    if len(responses) != len(names):
        return RecordedBudgetReconciliation(
            verdict=ROW_BUDGET_VERDICT,
            detail=f"the record carries {len(responses)} responses, expected {len(names)}",
            effective_max_rows_total=cap["max_rows_total"],
            configured_max_rows_total=cap["configured_max_rows_total"],
            effective_max_rows_per_graph=cap["max_rows_per_graph"],
            combined_total=0,
            scoped_totals={},
        )
    if scoped_totals:
        # A record that states its scoped totals must state the complete combined
        # read they were derived against; without it the capture cannot certify.
        complete = (evidence or {}).get("combined_complete_rows")
        if not isinstance(complete, int) or isinstance(complete, bool):
            return RecordedBudgetReconciliation(
                verdict=ROW_BUDGET_VERDICT,
                detail="the record attests no complete combined read to bound the captured "
                "scoped totals",
                effective_max_rows_total=cap["max_rows_total"],
                configured_max_rows_total=cap["configured_max_rows_total"],
                effective_max_rows_per_graph=cap["max_rows_per_graph"],
                combined_total=0,
                scoped_totals=scoped_totals,
            )
    try:
        cap = _require_scoped_totals(cap, scoped_totals)
        totals = {
            name: _require_row_budget_contract(None, payload, name, chart_ids, cap)
            for name, payload, chart_ids in zip(
                names,
                responses,
                (MARKET_CHART_IDS, STRUCTURE_CHART_IDS, MARKETS_PLUS_STRUCTURE),
                strict=True,
            )
        }
        _require_limited_combined(totals, cap)
    except _ProbeRefusal as exc:
        return RecordedBudgetReconciliation(
            verdict=exc.verdict,
            detail=exc.detail,
            effective_max_rows_total=cap["max_rows_total"],
            configured_max_rows_total=cap["configured_max_rows_total"],
            effective_max_rows_per_graph=cap["max_rows_per_graph"],
            combined_total=0,
            scoped_totals=scoped_totals,
        )
    return RecordedBudgetReconciliation(
        verdict="completed",
        detail="the recorded responses satisfy the effective cap",
        effective_max_rows_total=cap["max_rows_total"],
        configured_max_rows_total=cap["configured_max_rows_total"],
        effective_max_rows_per_graph=cap["max_rows_per_graph"],
        combined_total=totals[COMBINED_BUDGET_SCOPE],
        scoped_totals={name: totals[name] for name in SCOPED_BUDGET_SCOPES},
    )


def _reconciled_cap(evidence: Mapping[str, Any] | None) -> Any:
    """The attested caps of a recorded reconciliation, or a refusal naming the gap."""
    try:
        return _attested_row_cap(
            ProbeManifest(
                generation=ExpectedGeneration(None, 0, 0, ""),
                audience="",
                measure="",
                category="",
                geometry_category="",
                geometry_year=0,
                paging_category="",
                paging_total_count=0,
                paging_page_limit=0,
                expected_option_values=(),
                search_cases={},
                expected_centres={},
                csv_sha256="",
                row_evidence=dict(evidence) if evidence is not None else None,
            )
        )
    except _ProbeRefusal as exc:
        return RecordedBudgetReconciliation(
            verdict=exc.verdict,
            detail=exc.detail,
            effective_max_rows_total=0,
            configured_max_rows_total=0,
            effective_max_rows_per_graph=0,
            combined_total=0,
            scoped_totals={},
        )


def _require_scoped_totals(
    cap: dict[str, Any],
    scoped_totals: Mapping[str, int],
) -> dict[str, Any]:
    """Refuse a recorded capture whose scoped totals are not the ones it certifies."""
    declared = tuple(sorted(scoped_totals))
    # A record names its scopes plainly (``market``/``structure``); the probe's
    # own request names carry the ``budget_scope_`` prefix.
    if declared != tuple(
        sorted(_SCOPE_LABEL_PREFIX.sub("", scope) for scope in SCOPED_BUDGET_SCOPES)
    ):
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"the record attests the scopes {', '.join(declared)}, expected "
            f"{', '.join(_SCOPE_LABEL_PREFIX.sub('', scope) for scope in SCOPED_BUDGET_SCOPES)}",
        )
    summed = sum(scoped_totals.values())
    if cap["combined_complete_rows"] != summed:
        raise _ProbeRefusal(
            ROW_BUDGET_VERDICT,
            f"the record's scoped totals sum to {summed}, but its complete combined read "
            f"is {cap['combined_complete_rows']} rows",
        )
    return cap


# The packaged defaults, for a recorded reconciliation that supplies a cap
# without a calibrated block: they are recorded as ``recommended`` and never
# reconciled.
HANDBOOK_PACKAGED_MAX_ROWS_TOTAL = 20_000
HANDBOOK_PACKAGED_MAX_ROWS_PER_GRAPH = 2_000


# The operator entry point stays the last statement in the module: running the
# file as __main__ executes only what follows, so every definition the probe
# reaches must already be bound above this guard (task 079).
if __name__ == "__main__":  # pragma: no cover - the operator's entry point
    raise SystemExit(_main())
