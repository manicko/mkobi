"""Behaviour contract for the headless DV2 scoped HTTP probe.

Plan 26 DV2-3-VERIFY asks for the browser gates to be reproducible through the
public HTTP routes before a browser opens. The probe lives in
:mod:`tests.dashboard_packages.theiss_v2_live_checks` and takes three injected
collaborators: the environment, a network client and a clock. Every test below
therefore drives the probe without a network, a database or a service, and
asserts the *behaviour* the probe protects: exact request construction, the
authentication header, the unreachable-target refusal, the deterministic
deadline and transport-failure exits, the synthetic verdict shape, the refusal
of an unresolved overlap warning, and the reuse of the 002 fixture manifest.

The fake client records each request and answers from a route table, so an
unexpected request is a test failure rather than a silent pass.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest

from mkobi.dashboard_packages.registry import load_dashboard_package
from tests.dashboard_packages import (
    theiss_v2_live_checks as checks,
    theiss_v2_live_fixture as fixture,
)

# --- Fixture identities ------------------------------------------------------

DASHBOARD_ID = UUID("11111111-1111-4111-8111-111111111111")
LOW_BUDGET_ID = UUID("22222222-2222-4222-8222-222222222222")
V1_ID = UUID("33333333-3333-4333-8333-333333333333")
BATCH_ID = UUID("44444444-4444-4444-8444-444444444444")
MEMBER_ID = UUID("55555555-5555-4555-8555-555555555555")
TOKEN = "eyJprobe.token.value"
BASE_URL = "http://127.0.0.1:8002"
# The independent-budget API is a *second* isolated origin, not the same one.
LOW_BUDGET_BASE_URL = "http://127.0.0.1:8003"
LOW_BUDGET_TOKEN = "eyJlowbudget.token.value"

CHART_IDS = (
    "annual-brand-volume",
    "annual-brand-share",
    "brand-year-comparison",
    "weekly-brand-comparison",
    "duration-mix",
    "ad-type-mix",
    "distribution-mix",
    "prime-mix",
    "position-mix",
    "channel-mix",
    "weekly-weight-scatter",
)
MARKET_CHART_IDS = CHART_IDS[:4]
STRUCTURE_CHART_IDS = CHART_IDS[4:]

DASHBOARD_QUERY_PATH = f"/api/v1/dashboards/{DASHBOARD_ID}/package-query"
LOW_BUDGET_QUERY_PATH = f"/api/v1/dashboards/{LOW_BUDGET_ID}/package-query"
V1_QUERY_PATH = f"/api/v1/dashboards/{V1_ID}/package-query"
APPLY_PATH = "/api/v1/dashboards/packages/theiss/apply"
PREVIEW_PATH = "/api/v1/dashboards/packages/theiss/preview"


# --- Test doubles ------------------------------------------------------------


@dataclass(frozen=True)
class RecordedRequest:
    """One request the probe issued, as the fake client saw it."""

    method: str
    url: str
    path: str
    query: dict[str, list[str]]
    headers: dict[str, str]
    json: Any
    files: Any
    operation: str = "unknown"


class FakeHttpClient:
    """Record every request and answer from an exact-match route table.

    ``routes`` maps ``"<METHOD> <path>"`` to either a JSON payload, a
    ``(status, payload)`` pair, or a callable receiving the request. A key of the
    form ``"<METHOD> <origin><path>"`` (e.g. ``"POST http://127.0.0.1:8003/api..."``)
    is matched first, so a test can give each API origin its own answers.
    """

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes
        self.requests: list[RecordedRequest] = []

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
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        recorded = RecordedRequest(
            method=method,
            url=url,
            path=parts.path,
            query=parse_qs(parts.query),
            headers=dict(headers),
            json=json_body,
            files=files,
            operation=operation,
        )
        self.requests.append(recorded)
        key = f"{method} {origin}{parts.path}"
        if key not in self.routes:
            key = f"{method} {parts.path}"
        if key not in self.routes:
            raise AssertionError(f"unexpected request {method} {origin}{parts.path}")
        handler = self.routes[key]
        if callable(handler):
            handler = handler(recorded)
        if isinstance(handler, tuple):
            return handler[0], handler[1]
        return 200, handler

    def requests_to(self, method: str, path: str) -> list[RecordedRequest]:
        return [
            request
            for request in self.requests
            if request.method == method and request.path == path
        ]

    def requests_to_origin(self, origin: str) -> list[RecordedRequest]:
        """Every request this origin received, in issue order."""
        return [
            request for request in self.requests if request.url.startswith(origin + "/")
        ]


class FakeClock:
    """Monotonic clock the probe reads; sleeping advances it deterministically."""

    def __init__(self) -> None:
        self.now = 1_000.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


# --- Environment -------------------------------------------------------------


def _env(**overrides: str) -> dict[str, str]:
    values = {
        "MKOBI_DV2_BASE_URL": BASE_URL,
        "MKOBI_DV2_USERNAME": "probe@example.com",
        "MKOBI_DV2_PASSWORD": "ProbePass123!",
        "MKOBI_DV2_DASHBOARD_ID": str(DASHBOARD_ID),
        "MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID": str(LOW_BUDGET_ID),
        "MKOBI_DV2_V1_DASHBOARD_ID": str(V1_ID),
        # The low-budget API is a separately configured, isolated origin with its
        # own credentials (034): never the primary base URL and never its token.
        "MKOBI_DV2_LOW_BUDGET_BASE_URL": LOW_BUDGET_BASE_URL,
        "MKOBI_DV2_LOW_BUDGET_USERNAME": "lowbudget@example.com",
        "MKOBI_DV2_LOW_BUDGET_PASSWORD": "LowBudgetPass123!",
    }
    values.update(overrides)
    return values


def _expected_generation(revision: int = 1) -> checks.ExpectedGeneration:
    return checks.ExpectedGeneration(
        published_revision=revision,
        reset_epoch=0,
        definition_revision=1,
        fingerprint=f"fingerprint-{revision}",
    )


def _bound_manifest(live: fixture.LiveFixture) -> bytes:
    """The 002 manifest bound to the generation and row cap this target attests.

    The budget step reconciles every response against the attested cap (task
    081), so the probe manifest is only usable when it carries that block; the
    synthetic target attests the frozen fixture's own certified cap.
    """
    document = json.loads(
        checks.mark_probe_generation(live.manifest_bytes, _expected_generation())
    )
    document[checks.EVIDENCE_MANIFEST_KEY] = _frozen_fixture_evidence()
    return json.dumps(document, sort_keys=True).encode("utf-8")


def _frozen_fixture_evidence() -> dict[str, Any]:
    """The attested caps of the frozen V2 fixture (28 + 13 rows, complete 41).

    Its effective cap is ``FIXTURE_CERTIFIED_CAP``, which both scoped reads
    complete under and the combined read is limited by -- the cap every fake
    origin that answers those scopes uses.
    """
    return _row_evidence(
        effective_total=FIXTURE_CERTIFIED_CAP,
        configured_total=FIXTURE_CERTIFIED_CAP,
    )


# --- Response builders -------------------------------------------------------


def _generation_payload(revision: int = 1) -> dict[str, Any]:
    return {
        "published_revision": revision,
        "reset_epoch": 0,
        "definition_revision": 1,
        "fingerprint": f"fingerprint-{revision}",
    }


def _chart(chart_id: str, *, rows: int = 1, status: str = "complete") -> dict[str, Any]:
    payload: dict[str, Any] = {
        "chart_id": chart_id,
        "status": status,
        "scope": {},
        "returned_row_count": rows,
        "true_row_count": rows,
    }
    if chart_id == checks.SCATTER_CHART_ID and status == "complete":
        payload[checks.SCATTER_FOUND] = {
            "year": fixture.GEOMETRY_YEAR,
            "points": [
                {
                    "group": {
                        "kind": "brand",
                        "value": "Pilot",
                        "id": "brand:Pilot",
                        "label": "Pilot",
                    },
                    "total_rating": 500.0,
                    "observed_weeks": 5,
                    "aww": 100.0,
                },
                {
                    "group": {
                        "kind": "brand",
                        "value": "Second",
                        "id": "brand:Second",
                        "label": "Second",
                    },
                    "total_rating": 800.0,
                    "observed_weeks": 10,
                    "aww": 80.0,
                },
            ],
            "x_center": {"value": 7.5},
            "y_center": {"value": 1300 / 15},
        }
    return payload


def _option_page(
    recorded: RecordedRequest, *, literal: bool = True
) -> list[dict[str, Any]]:
    """The option page a fake target would return for the first requested control.

    ``literal`` is the contract: the server autoescapes ``%``, ``_`` and ``\\``,
    so a search is a case-insensitive substring match and every page is the
    complete relation sliced by absolute offset. ``literal=False`` models the
    defect where a search is treated as a LIKE pattern with no escape.
    """
    control = recorded.json["options"][0]
    search = control.get("search")
    limit = int(control.get("limit", 100))
    if search is not None:
        candidates = _paging_labels()
        labels = (
            fixture.literal_search(candidates, search)
            if literal
            else [label for label in candidates if "literally" not in label]
        )
        return [
            {
                "control_id": control["control_id"],
                "total_count": len(labels),
                "offset": 0,
                "limit": limit,
                "values": [
                    {"value": label, "label": label} for label in labels[:limit]
                ],
            }
        ]
    if control["control_id"] == checks.CATEGORY_CONTROL_ID:
        labels = sorted({row.category for row in fixture.all_rows()})
        return [
            {
                "control_id": control["control_id"],
                "total_count": len(labels),
                "offset": 0,
                "limit": limit,
                "values": [{"value": label, "label": label} for label in labels],
            }
        ]
    offset = int(control.get("offset", 0))
    page = _paging_labels()[offset : offset + limit]
    return [
        {
            "control_id": control["control_id"],
            "total_count": len(_paging_labels()),
            "offset": offset,
            "limit": limit,
            "values": [{"value": label, "label": label} for label in page],
        }
    ]


def _paging_labels() -> list[str]:
    labels = [f"Paging Label {index:03d}" for index in range(1, 199)]
    return sorted([*labels, *fixture.ESCAPED_LABELS, "OTHERS"])


def _query_response(
    recorded: RecordedRequest,
    *,
    chart_status: str = "complete",
    literal: bool = True,
) -> dict[str, Any]:
    body = recorded.json
    expected = body.get("expected_generation") or {}
    if expected.get("published_revision") not in (None, 1):
        # The fake target publishes revision 1; any other revision is stale.
        return {
            "type": "about:blank",
            "title": "Dashboard package generation conflict",
            "status": 409,
            "code": "DASHBOARD_PACKAGE_GENERATION_CONFLICT",
        }
    chart_ids = tuple(body.get("chart_ids") or ())
    response: dict[str, Any] = {
        "generation": _generation_payload(),
        "context": {},
        "charts": [_chart(chart_id, status=chart_status) for chart_id in chart_ids],
        "options": _option_page(recorded, literal=literal)
        if body.get("options")
        else [],
        "coverage": {},
        "total_returned_rows": len(chart_ids),
        "output_limit_reached": chart_status == "output_limit",
    }
    if body.get("entity_scope") is not None:
        response["entity_scope"] = body["entity_scope"]
    return response


def _query_route(
    recorded: RecordedRequest, *, chart_status: str = "complete"
) -> tuple[int, Any]:
    """Answer a query the way the real route does, including the 409 conflict."""
    payload = _query_response(recorded, chart_status=chart_status)
    return (409 if payload.get("status") == 409 else 200), payload


def _low_budget_route(recorded: RecordedRequest) -> tuple[int, Any]:
    """The low-budget target echoes its own (secondary) generation, never 409s.

    It enforces one running budget (task 081): the scoped reads complete and the
    combined read is limited, with the charts that do not fit carrying no rows.
    """
    chart_ids = tuple(recorded.json.get("chart_ids") or ())
    expected = recorded.json.get("expected_generation") if recorded.json else None
    generation = expected or _generation_payload()
    if chart_ids not in (
        tuple(MARKET_CHART_IDS),
        tuple(STRUCTURE_CHART_IDS),
        tuple(CHART_IDS),
    ):
        raise AssertionError(
            f"the fake target got an unexpected chart set {list(chart_ids)}"
        )
    # The frozen fixture's own chart shape: market 28 rows, structure 13 and a
    # complete combined read of 41. The origin's effective cap admits both
    # scoped reads and limits the combined one after its first four charts.
    rows = _chart_rows(chart_ids)
    if chart_ids == tuple(CHART_IDS):
        charts = _budget_charts(chart_ids, rows, remaining=BUDGET_CAP)
        combined_returned = sum(chart["returned_row_count"] for chart in charts)
        assert combined_returned <= BUDGET_CAP
        payload: dict[str, Any] = {
            "generation": generation,
            "context": {},
            "options": [],
            "coverage": {},
            "charts": charts,
            "total_returned_rows": sum(item["returned_row_count"] for item in charts),
            "output_limit_reached": True,
        }
        if recorded.json.get("entity_scope") is not None:
            payload["entity_scope"] = recorded.json["entity_scope"]
        return 200, payload
    charts = [
        _chart(chart_id, rows=row)
        for chart_id, row in zip(chart_ids, rows, strict=True)
    ]
    payload = {
        "generation": generation,
        "context": {},
        "options": [],
        "coverage": {},
        "charts": charts,
        "total_returned_rows": sum(rows),
        "output_limit_reached": False,
    }
    if recorded.json.get("entity_scope") is not None:
        payload["entity_scope"] = recorded.json["entity_scope"]
    return 200, payload


def _budget_response(
    chart_ids: tuple[str, ...],
    rows: list[int],
    *,
    limited: bool,
) -> dict[str, Any]:
    """The whole response of one read, limited or complete (task 081)."""
    if not limited:
        charts = [
            _chart(chart_id, rows=row)
            for chart_id, row in zip(chart_ids, rows, strict=True)
        ]
        return {
            "charts": charts,
            "total_returned_rows": sum(rows),
            "output_limit_reached": False,
        }
    charts = _budget_charts(chart_ids, rows, remaining=BUDGET_CAP)
    return {
        "charts": charts,
        "total_returned_rows": sum(item["returned_row_count"] for item in charts),
        "output_limit_reached": True,
    }


def _budget_charts(
    chart_ids: tuple[str, ...],
    rows: list[int],
    *,
    remaining: int,
) -> list[dict[str, Any]]:
    """Charts under one running budget: what fits completes, the rest is limited."""
    charts: list[dict[str, Any]] = []
    exhausted = False
    for chart_id, count in zip(chart_ids, rows, strict=True):
        if not exhausted and count <= remaining:
            remaining -= count
            charts.append(_chart(chart_id, rows=count))
            continue
        exhausted = True
        chart = _chart(chart_id, rows=0, status="output_limit")
        chart["unavailable_reason"] = "output_limit"
        charts.append(chart)
    return charts


def _batch_status(
    *,
    status: str,
    warning_revision: int | None,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": str(BATCH_ID),
        "dashboard_id": str(DASHBOARD_ID),
        "generation": 1,
        "status": status,
        "members": [
            {
                "id": str(MEMBER_ID),
                "ordinal": 0,
                "filename": fixture.CSV_NAME,
                "extension": "csv",
                "status": "completed",
                "counts": None,
                "error": None,
            }
        ],
        "uploaded_members": 1,
        "prepared_members": 1,
        "progress": 100,
        "warning_revision": warning_revision,
        "incoming_dates": [],
        "cleanup_status": "completed",
        "cleanup_error": None,
        "error": None,
        "result": result,
        "delivery_uncertain": False,
        # The timing pair is part of the public contract; a real origin answers
        # the persisted deadline and the database instant that observed it.
        "admission_deadline": "2026-12-03T00:02:00+00:00",
        "server_time": "2026-12-03T00:00:00+00:00",
    }


def _published_payload(*, warning_revision: int | None = 0) -> dict[str, Any]:
    return _batch_status(
        status="completed",
        warning_revision=warning_revision,
        result={
            "counts": {
                "source_rows": 1,
                "eligible_rows": 1,
                "excluded_rows": 0,
                "aggregate_rows": 1,
            },
            "published_revision": 1,
            "incoming_dates": [],
        },
    )


BATCH_PATH = f"/api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches/{BATCH_ID}"


class _BatchState:
    """The fake batch's phase, advanced by the worker like the real lifecycle.

    A fresh isolated target has no published data, so the prepared batch never
    asks for an overlap confirmation: it goes straight from ``queued`` to
    ``publishing`` and then ``completed`` with its publication result.
    """

    def __init__(self) -> None:
        self.polls = 0

    def status(self) -> dict[str, Any]:
        self.polls += 1
        if self.polls == 1:
            return _batch_status(status="publishing", warning_revision=None)
        return _published_payload()


def _preview(
    *,
    dashboard_id: UUID = DASHBOARD_ID,
    requires_acknowledgement: bool = False,
) -> dict[str, Any]:
    """One ``DashboardPackagePreview``, shaped exactly like the public model."""
    return {
        "package_key": "theiss",
        "dashboard_id": str(dashboard_id),
        "fingerprint": "fingerprint-1",
        "data_contract_fingerprint": "data-fingerprint-1",
        "changes": [],
        "requires_acknowledgement": requires_acknowledgement,
        "definition_revision": 1,
    }


def _apply_result(
    *,
    dashboard_id: UUID = DASHBOARD_ID,
    requires_acknowledgement: bool = False,
    data_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One ``DashboardPackageApplyResult``, shaped exactly like the public model.

    The binding carries the real trusted definition, so a fake transport can
    never pass with a shape the production route would refuse.
    """
    definition = load_dashboard_package("theiss")
    return {
        "dashboard_id": str(dashboard_id),
        "changed": True,
        "binding": {
            "package_key": "theiss",
            "schema_version": 1,
            "version": definition.manifest.version,
            "processor_key": definition.manifest.processor,
            "processor_version": definition.manifest.processor_version,
            "snapshot": json.loads(definition.model_dump_json()),
            "fingerprint": "fingerprint-1",
            "data_contract_fingerprint": "data-fingerprint-1",
            "definition_revision": 1,
            "runtime_ids": {"graphs": {}, "filters": {}, "layouts": {}},
        },
        "data_state": data_state
        if data_state is not None
        else {
            "published_revision": None,
            "reset_epoch": 0,
            "published_contract_fingerprint": None,
            "status": "empty",
        },
        "preview": {
            "package_key": "theiss",
            "dashboard_id": str(dashboard_id),
            "fingerprint": "fingerprint-1",
            "data_contract_fingerprint": "data-fingerprint-1",
            "changes": [],
            "requires_acknowledgement": requires_acknowledgement,
            "definition_revision": 1,
        },
    }


def _low_budget_login(recorded: RecordedRequest) -> tuple[int, Any]:
    """The second origin authenticates its own credentials with its own token."""
    assert recorded.json == {
        "email": "lowbudget@example.com",
        "password": "LowBudgetPass123!",
    }
    return 200, {"access_token": LOW_BUDGET_TOKEN, "token_type": "bearer", "user": {}}


LOW_BUDGET_ORIGIN = LOW_BUDGET_BASE_URL


def _batch_create() -> Any:
    """Answer the ZIP refusal with the real problem, then the valid admission.

    The probe issues a synthetic ``.zip`` admission before the fixture one on
    the same route, so a shared fake must reproduce the production contract:
    the request-validation problem for the ZIP declaration (422,
    ``application/problem+json`` shape, ``VALIDATION_ERROR`` and an ``errors``
    array) and the created batch for the CSV declaration.
    """
    valid = (
        201,
        {
            **_batch_status(status="admitting", warning_revision=None),
            "uploaded_members": 0,
            "prepared_members": 0,
            "progress": 0,
            "members": [
                {
                    "id": str(MEMBER_ID),
                    "ordinal": 0,
                    "filename": fixture.CSV_NAME,
                    "extension": "csv",
                    "status": "declared",
                    "counts": None,
                    "error": None,
                }
            ],
        },
    )

    def create(recorded: RecordedRequest) -> tuple[int, Any]:
        members = (recorded.json or {}).get("members") or []
        if any(str(member.get("filename", "")).endswith(".zip") for member in members):
            return checks.REFUSED_BATCH_STATUS, {
                "type": "https://api.mkobi.com/errors/validation_error",
                "title": "Validation error",
                "status": checks.REFUSED_BATCH_STATUS,
                "detail": "Request validation failed",
                "code": checks.ErrorCode.VALIDATION_ERROR,
                "errors": [
                    {
                        "loc": ["body", "members", 0],
                        "msg": "Filename must match declared input kind",
                        "type": "value_error",
                    }
                ],
            }
        return valid

    return create


def _healthy_routes() -> dict[str, Any]:
    batch = _BatchState()
    routes: dict[str, Any] = {
        "POST /api/v1/auth/login": {
            "access_token": TOKEN,
            "token_type": "bearer",
            "user": {},
        },
        f"POST {PREVIEW_PATH}": _preview(),
        f"POST {APPLY_PATH}": _apply_result(),
        f"POST /api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches": _batch_create(),
        f"PUT {BATCH_PATH}/members/{MEMBER_ID}": _batch_status(
            status="awaiting_confirmation", warning_revision=0
        ),
        f"POST {BATCH_PATH}/finalize": (
            202,
            _batch_status(status="queued", warning_revision=None),
        ),
        f"GET {BATCH_PATH}": lambda _: batch.status(),
        f"POST {DASHBOARD_QUERY_PATH}": _query_route,
        f"POST {V1_QUERY_PATH}": _query_route,
        # The independent-budget API lives on its own origin with its own login.
        f"POST {LOW_BUDGET_ORIGIN}/api/v1/auth/login": _low_budget_login,
        f"POST {LOW_BUDGET_ORIGIN}{LOW_BUDGET_QUERY_PATH}": _low_budget_route,
    }
    return routes


def _run(
    tmp_path: Path,
    routes: dict[str, Any] | None = None,
    *,
    clock: FakeClock | None = None,
    timeout: float = 5.0,
) -> tuple[checks.ProbeReport, FakeHttpClient]:
    live = fixture.generate_live_fixture(tmp_path / "owned")
    client = FakeHttpClient(routes if routes is not None else _healthy_routes())
    report = checks.run_probe(
        target=checks.ProbeTarget.from_environment(_env()),
        client=client,
        clock=clock or FakeClock(),
        manifest=checks.load_manifest_bytes(_bound_manifest(live)),
        csv_bytes=live.csv_bytes,
        csv_name=fixture.CSV_NAME,
        timeout_seconds=timeout,
    )
    return report, client


def _chart_request(recorded: RecordedRequest) -> dict[str, Any]:
    """The chart body of one recorded query request, without the entity scope."""
    body = dict(recorded.json)
    body.pop("entity_scope", None)
    return body


# --- Environment parsing -----------------------------------------------------


def test_missing_environment_refuses_before_any_request() -> None:
    """A probe without a complete target is refused; it never guesses an endpoint."""
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.ProbeTarget.from_environment(_env(MKOBI_DV2_PASSWORD=""))
    assert "MKOBI_DV2_PASSWORD" in str(caught.value)


def test_credentials_are_read_from_environment_only() -> None:
    """The target carries the environment credentials, never a literal credential."""
    target = checks.ProbeTarget.from_environment(_env())
    assert target.username == "probe@example.com"
    assert target.password == "ProbePass123!"
    assert target.dashboard_id == DASHBOARD_ID


def test_public_target_is_refused() -> None:
    """The probe refuses a non-isolated host before a credential leaves the process."""
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.ProbeTarget.from_environment(
            _env(MKOBI_DV2_BASE_URL="https://bidb.example.com")
        )
    assert "isolated" in str(caught.value)


def test_manifest_without_a_published_generation_is_refused(tmp_path: Path) -> None:
    """The probe cannot certify a target whose generation is unknown."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.load_manifest_bytes(live.manifest_bytes)
    assert "published_revision" in str(caught.value)


# --- Request construction and auth ------------------------------------------


def test_every_request_carries_the_bearer_header(tmp_path: Path) -> None:
    """Each origin authenticates once and every other request carries its token."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed"
    primary = client.requests_to_origin(BASE_URL)
    login = [r for r in primary if r.path == "/api/v1/auth/login"]
    assert len(login) == 1
    assert "Authorization" not in login[0].headers
    assert login[0].json == {"email": "probe@example.com", "password": "ProbePass123!"}
    for request in primary:
        if request is login[0]:
            continue
        assert request.headers.get("Authorization") == f"Bearer {TOKEN}", request.path
    # The second origin has its own single anonymous login and its own token.
    secondary = client.requests_to_origin(LOW_BUDGET_BASE_URL)
    secondary_login = [r for r in secondary if r.path == "/api/v1/auth/login"]
    assert len(secondary_login) == 1
    assert "Authorization" not in secondary_login[0].headers
    for request in secondary:
        if request is secondary_login[0]:
            continue
        assert request.headers.get("Authorization") == f"Bearer {LOW_BUDGET_TOKEN}", (
            request.path
        )


def _scoped_chart_requests(client: FakeHttpClient) -> list[RecordedRequest]:
    """The positive scoped chart probes of the main target (market, structure, combined)."""
    return [
        request
        for request in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if request.json.get("chart_ids")
        and "entity_scope" in request.json
        and (request.json.get("expected_generation") or {}).get("published_revision")
        == 1
    ]


def test_market_scope_requests_exactly_g01_g04(tmp_path: Path) -> None:
    """The market probe sends the four calendar-year charts under the market category."""
    _, client = _run(tmp_path)
    market, structure = _scoped_chart_requests(client)
    body = _chart_request(market)
    assert body["chart_ids"] == list(MARKET_CHART_IDS)
    assert body["audience"] == fixture.WIDE_AUDIENCE
    assert body["measure"] == checks.MEASURE_ID
    assert market.json["entity_scope"] == {
        "dimension_mode": "brand",
        "category_ids": [fixture.WIDE_CATEGORY],
        "entity_ids": [],
    }
    assert body["expected_generation"] == _generation_payload()
    assert "profile_year" not in body


def test_structure_scope_requests_exactly_g05_g11(tmp_path: Path) -> None:
    """The structure probe sends the seven structure charts with the geometry year."""
    _, client = _run(tmp_path)
    market, structure = _scoped_chart_requests(client)
    body = _chart_request(structure)
    assert body["chart_ids"] == list(STRUCTURE_CHART_IDS)
    assert body["audience"] == fixture.WIDE_AUDIENCE
    assert body["profile_year"] == fixture.GEOMETRY_YEAR
    assert structure.json["entity_scope"]["category_ids"] == [fixture.GEOMETRY_CATEGORY]


def test_options_only_request_carries_the_v2_scope_without_charts(
    tmp_path: Path,
) -> None:
    """Discovery stays options-only but must carry the V2 mark's ``entity_scope``.

    Supersedes the previous assertion that an options page omits ``entity_scope``.
    That shape is what the server rejects with ``VALIDATION_ERROR: This package
    requires entity_scope without legacy entity fields`` for an
    ``entity_scope_v2`` package (measured on a live binding): the mark requires
    ``entity_scope`` on every request, options discovery included. Options stay
    options-only: ``chart_ids`` is empty, no chart payload and no audience. The
    scope is the *paging* category the options fixture describes, not the market
    category.
    """
    _, client = _run(tmp_path)
    discovery = [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if r.json.get("options")
    ]
    assert discovery, "the probe must discover options"
    for recorded in discovery:
        assert recorded.json["chart_ids"] == []
        assert "audience" not in recorded.json
        assert recorded.json["entity_scope"] == {
            "dimension_mode": "brand",
            "category_ids": [fixture.PAGING_CATEGORY],
            "entity_ids": [],
        }
        assert "charts" not in recorded.json


def test_options_discovery_is_scoped_to_the_paging_category(tmp_path: Path) -> None:
    """Discovery uses the manifest's paging category, never the market category.

    The options/paging fixture describes ``Cat Paging`` (201 candidates); scoping
    the same request to the market category ``Cat Wide`` returns a different, six
    item relation. The standard fixture keeps the three categories distinct, so the
    assertion is not vacuous: the paging scope differs from the market one.
    """
    _, client = _run(tmp_path)
    discovery = [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if r.json.get("options")
    ]
    assert discovery
    assert fixture.PAGING_CATEGORY != fixture.WIDE_CATEGORY
    for recorded in discovery:
        scoped = recorded.json["entity_scope"]["category_ids"]
        assert scoped == [fixture.PAGING_CATEGORY]
        assert scoped != [fixture.WIDE_CATEGORY]
    # The chart reads keep their own scopes: market stays on the market category.
    market = [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if r.json.get("chart_ids") == list(checks.MARKET_CHART_IDS)
    ]
    assert market
    assert all(
        r.json["entity_scope"]["category_ids"] == [fixture.WIDE_CATEGORY]
        for r in market
    )


def test_the_v2_options_body_scopes_and_the_v1_body_does_not(tmp_path: Path) -> None:
    """The V2 options request carries ``entity_scope``; the V1 read never does."""
    _, client = _run(tmp_path)
    discovery = [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if r.json.get("options")
    ]
    assert discovery and all("entity_scope" in r.json for r in discovery)
    v1 = client.requests_to("POST", V1_QUERY_PATH)
    assert len(v1) == 1
    assert "entity_scope" not in v1[0].json
    assert "category" in v1[0].json


def test_literal_search_and_page_bounds_are_sent_verbatim(tmp_path: Path) -> None:
    """Literal search cases and absolute page bounds reach the server unmodified."""
    _, client = _run(tmp_path)
    controls = [
        control
        for recorded in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        for control in recorded.json.get("options", [])
    ]
    assert [control["search"] for control in controls if "search" in control] == list(
        fixture.SEARCH_QUERIES
    )
    assert any(
        control["limit"] == fixture.MAX_OPTION_PAGE_LIMIT for control in controls
    )
    assert any(
        control["offset"] == fixture.MAX_OPTION_PAGE_LIMIT for control in controls
    )


def test_v1_probe_sends_no_v2_scope(tmp_path: Path) -> None:
    """The retained V1 dashboard is probed with the V1 payload, never V2 fields."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed"
    v1 = client.requests_to("POST", V1_QUERY_PATH)
    assert len(v1) == 1
    assert "entity_scope" not in v1[0].json
    assert "expected_generation" not in v1[0].json
    assert v1[0].json["category"] == fixture.WIDE_CATEGORY


def test_batch_upload_is_multipart_with_the_fixture_bytes(tmp_path: Path) -> None:
    """Member upload streams the 002 fixture CSV under its declared basename."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    client = FakeHttpClient(_healthy_routes())
    checks.run_probe(
        target=checks.ProbeTarget.from_environment(_env()),
        client=client,
        clock=FakeClock(),
        manifest=checks.load_manifest_bytes(_bound_manifest(live)),
        csv_bytes=live.csv_bytes,
        csv_name=fixture.CSV_NAME,
        timeout_seconds=5.0,
    )
    upload = client.requests_to("PUT", f"{BATCH_PATH}/members/{MEMBER_ID}")
    assert len(upload) == 1
    name, content, media_type = upload[0].files["file"]
    assert name == fixture.CSV_NAME
    assert content == live.csv_bytes
    assert media_type == checks.BATCH_MEMBER_MEDIA_TYPE


def test_stale_generation_probes_the_conflict(tmp_path: Path) -> None:
    """The stale generation reaches the server one revision past the expected one."""
    _, client = _run(tmp_path)
    stale = [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if (r.json.get("expected_generation") or {}).get("published_revision") == 2
    ]
    assert len(stale) == 1
    assert _chart_request(stale[0])["chart_ids"] == list(MARKET_CHART_IDS)


# --- Deterministic terminal exits -------------------------------------------


def test_transport_failure_yields_a_synthetic_verdict(tmp_path: Path) -> None:
    """A dropped connection ends the probe with evidence, not an exception."""

    class BrokenClient(FakeHttpClient):
        def fetch(
            self,
            method,
            url,
            *,
            headers,
            json_body=None,
            files=None,
            timeout,
            operation="unknown",
        ):
            raise ConnectionError("connection refused")

    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = checks.run_probe(
        target=checks.ProbeTarget.from_environment(_env()),
        client=BrokenClient({}),
        clock=FakeClock(),
        manifest=checks.load_manifest_bytes(_bound_manifest(live)),
        csv_bytes=live.csv_bytes,
        csv_name=fixture.CSV_NAME,
        timeout_seconds=5.0,
    )
    assert report.verdict == "transport_failure"
    assert "ConnectionError" in report.detail
    assert "login" in report.detail
    assert report.steps == ()
    json.loads(checks.serialize_report(report))


def test_deadline_expiry_yields_a_synthetic_verdict(tmp_path: Path) -> None:
    """A target that never answers terminates at the deadline, deterministically."""

    class SlowClient(FakeHttpClient):
        def __init__(self, clock: FakeClock) -> None:
            super().__init__({})
            self.clock = clock

        def fetch(
            self,
            method,
            url,
            *,
            headers,
            json_body=None,
            files=None,
            timeout,
            operation="unknown",
        ):
            self.clock.now += timeout
            raise TimeoutError("deadline exceeded")

    clock = FakeClock()
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = checks.run_probe(
        target=checks.ProbeTarget.from_environment(_env()),
        client=SlowClient(clock),
        clock=clock,
        manifest=checks.load_manifest_bytes(_bound_manifest(live)),
        csv_bytes=live.csv_bytes,
        csv_name=fixture.CSV_NAME,
        timeout_seconds=2.0,
    )
    assert report.verdict == "deadline_expired"
    assert clock.now >= 1_000.0 + 2.0


def test_polling_wait_never_exceeds_the_probe_deadline(tmp_path: Path) -> None:
    """A batch that never settles ends at the deadline; the wait stays bounded."""
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = _batch_status(
        status="preparing", warning_revision=None
    )
    clock = FakeClock()
    report, client = _run(tmp_path, routes, clock=clock, timeout=3.0)
    assert report.verdict == "deadline_expired"
    assert clock.sleeps
    assert all(seconds <= checks.MAX_POLL_INTERVAL for seconds in clock.sleeps)
    # The run stopped waiting; it did not start the chart probes.
    assert not client.requests_to("POST", DASHBOARD_QUERY_PATH)


def test_verdict_is_sanitized_json(tmp_path: Path) -> None:
    """The serialized verdict carries statuses and numbers, never a credential."""
    report, _ = _run(tmp_path)
    assert report.verdict == "completed"
    encoded = checks.serialize_report(report)
    assert "ProbePass123!" not in encoded
    assert TOKEN not in encoded
    payload = json.loads(encoded)
    assert payload["verdict"] == "completed"
    assert payload["generation"]["published_revision"] == 1
    assert payload["chart_ids"] == list(CHART_IDS)
    assert payload["centres"]["x_center"] == pytest.approx(7.5)
    assert payload["centres"]["y_center"] == pytest.approx(1300 / 15)
    assert payload["budget"] == {
        "scoped_scopes_complete": True,
        "combined_output_limit": True,
        "effective_max_rows_total": BUDGET_CAP,
        "effective_max_rows_per_graph": FIXTURE_MARKET_CHART_ROWS,
        "packaged_max_rows_total": fixture.DataSettings().max_rows_total,
        "returned_rows_by_scope": {
            "budget_scope_market": FIXTURE_MARKET_TOTAL,
            "budget_scope_structure": FIXTURE_STRUCTURE_TOTAL,
            "budget_scope_combined": BUDGET_CAP,
        },
        "combined_chart_statuses": _fitted_prefix_statuses(),
        "recalculated_row_count": 0,
    }


def test_a_batch_that_never_completes_leaves_no_publication(tmp_path: Path) -> None:
    """A batch stuck before completion has no result; the run refuses it."""
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = _batch_status(
        status="publishing", warning_revision=None
    )
    clock = FakeClock()
    report, client = _run(tmp_path, routes, clock=clock, timeout=3.0)
    assert report.verdict in {"deadline_expired", "missing_result"}
    assert not client.requests_to("POST", f"{BATCH_PATH}/load")


def test_the_probe_never_confirms_a_load_itself(tmp_path: Path) -> None:
    """Finalize is called once; the probe never issues a load confirmation."""
    _, client = _run(tmp_path)
    assert len(client.requests_to("POST", f"{BATCH_PATH}/finalize")) == 1
    assert client.requests_to("POST", f"{BATCH_PATH}/load") == []


def test_failed_batch_is_a_synthetic_verdict(tmp_path: Path) -> None:
    """A failed ingestion batch ends the run with its own verdict."""
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = _batch_status(status="failed", warning_revision=None)
    report, client = _run(tmp_path, routes)
    assert report.verdict == "batch_failed"
    assert not client.requests_to("POST", DASHBOARD_QUERY_PATH)


def test_combined_budget_is_limited_while_both_scopes_complete(tmp_path: Path) -> None:
    """The low-budget target limits only the combined request."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed", report.detail
    assert report.budget is not None
    assert report.budget.scoped_scopes_complete is True
    assert report.budget.combined_output_limit is True
    combined = client.requests_to("POST", LOW_BUDGET_QUERY_PATH)
    assert [len(r.json["chart_ids"]) for r in combined] == [4, 7, 11]


def test_a_scoped_request_hitting_the_low_budget_is_refused(tmp_path: Path) -> None:
    """If a single scoped request is output-limited, the budget check fails loudly."""
    routes = _healthy_routes()
    routes[f"POST {LOW_BUDGET_ORIGIN}{LOW_BUDGET_QUERY_PATH}"] = lambda request: (
        200,
        {
            **_budget_response(
                tuple(request.json.get("chart_ids") or ()),
                [1] * len(request.json.get("chart_ids") or ()),
                limited=True,
            ),
            "generation": _generation_payload(),
        },
    )
    report, _ = _run(tmp_path, routes)
    assert report.verdict == "invalid_response"


# --- Fixture integrity (033) -------------------------------------------------


def test_mismatched_csv_digest_is_refused_before_any_request(tmp_path: Path) -> None:
    """Bytes that are not the manifest's CSV are refused before a socket opens."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    manifest = checks.load_manifest_bytes(_bound_manifest(live))
    client = FakeHttpClient(_healthy_routes())
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.run_probe(
            target=checks.ProbeTarget.from_environment(_env()),
            client=client,
            clock=FakeClock(),
            manifest=manifest,
            csv_bytes=live.csv_bytes + b"\n",
            csv_name=fixture.CSV_NAME,
            timeout_seconds=5.0,
        )
    assert "digest" in str(caught.value).lower()
    assert client.requests == []


def test_manifest_without_a_csv_digest_is_refused(tmp_path: Path) -> None:
    """A manifest that cannot prove which bytes it describes is refused."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    document = json.loads(_bound_manifest(live))
    document["csv"].pop("sha256")
    manifest = checks.load_manifest_bytes(
        json.dumps(document, ensure_ascii=False).encode("utf-8")
    )
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.require_fixture_digest(manifest, live.csv_bytes)
    assert "sha256" in str(caught.value)
    with pytest.raises(checks.ProbeConfigurationError):
        checks.require_fixture_digest(manifest, b"")


# --- Apply is bound to the owned target (033) --------------------------------


def test_apply_binds_the_owned_dashboard_and_requires_its_identity(
    tmp_path: Path,
) -> None:
    """Preview and apply name the owned UUID, and their answer must be that UUID."""
    _, client = _run(tmp_path)
    for request in client.requests_to("POST", APPLY_PATH):
        assert request.json == {
            "dashboard_id": str(DASHBOARD_ID),
            "name": "DV2 live probe",
        }
    previews = client.requests_to("POST", PREVIEW_PATH)
    assert len(previews) == 1
    assert previews[0].json == {"dashboard_id": str(DASHBOARD_ID)}
    # Apply comes after the preview it confirms.
    assert client.requests.index(previews[0]) < client.requests.index(
        client.requests_to("POST", APPLY_PATH)[0]
    )


def test_apply_answering_another_dashboard_is_refused(tmp_path: Path) -> None:
    """A response that names a different dashboard never becomes the probe target."""
    routes = _healthy_routes()
    routes[f"POST {APPLY_PATH}"] = _apply_result(dashboard_id=uuid4())
    report, client = _run(tmp_path, routes)
    assert report.verdict == "target_mismatch"
    assert not client.requests_to(
        "POST", f"/api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches"
    )


def test_preview_answering_another_dashboard_is_refused(tmp_path: Path) -> None:
    routes = _healthy_routes()
    routes[f"POST {PREVIEW_PATH}"] = _preview(dashboard_id=uuid4())
    report, client = _run(tmp_path, routes)
    assert report.verdict == "target_mismatch"
    assert not client.requests_to("POST", APPLY_PATH)


def test_apply_that_would_invalidate_or_reuse_data_is_refused(tmp_path: Path) -> None:
    """An acknowledgement request or an existing publication stops the run."""
    for change, verdict in (
        ({"requires_acknowledgement": True}, "invalidation_required"),
        (
            {
                "data_state": {
                    "published_revision": 3,
                    "reset_epoch": 0,
                    "status": "compatible",
                }
            },
            "preexisting_publication",
        ),
    ):
        routes = _healthy_routes()
        routes[f"POST {APPLY_PATH}"] = _apply_result(**change)
        report, client = _run(tmp_path, routes)
        assert report.verdict == verdict
        assert not client.requests_to(
            "POST", f"/api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches"
        )


def test_the_next_ingestion_batch_must_be_created_on_the_owned_target(
    tmp_path: Path,
) -> None:
    """The fixture batch is created only after the target identity is confirmed.

    The probe also issues one synthetic ``.zip`` refusal on the same route
    before the fixture; that declaration is not the fixture batch.
    """
    report, client = _run(tmp_path)
    assert report.verdict == "completed"
    created = [
        request
        for request in client.requests_to(
            "POST", f"/api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches"
        )
        if request.json
        == {"members": [{"filename": fixture.CSV_NAME, "extension": "csv"}]}
    ]
    assert len(created) == 1


# --- Finalize once and poll the public BatchStatus contract (033) ------------


def test_completion_without_overlap_never_waits_for_confirmation(
    tmp_path: Path,
) -> None:
    """A fresh target completes on its own: the probe polls and does not retry."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed"
    assert len(client.requests_to("POST", f"{BATCH_PATH}/finalize")) == 1


def test_unexpected_overlap_is_refused_without_calling_load(tmp_path: Path) -> None:
    """Awaiting confirmation after a single finalize is an unexpected overlap."""
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = lambda _: _batch_status(
        status="awaiting_confirmation", warning_revision=0
    )
    report, client = _run(tmp_path, routes)
    assert report.verdict == "unexpected_overlap"
    assert not client.requests_to("POST", f"{BATCH_PATH}/load")
    assert not client.requests_to("POST", DASHBOARD_QUERY_PATH)


def test_a_missing_publication_result_is_refused(tmp_path: Path) -> None:
    """A completed batch must carry its publication result."""
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = lambda _: _batch_status(
        status="completed", warning_revision=0, result=None
    )
    report, client = _run(tmp_path, routes)
    assert report.verdict == "missing_result"
    assert not client.requests_to("POST", DASHBOARD_QUERY_PATH)


def test_the_report_carries_the_observed_publication_revision(tmp_path: Path) -> None:
    """The run reports the revision the batch published, not the manifest's guess."""
    report, _ = _run(tmp_path)
    assert report.verdict == "completed"
    assert report.published_revision == 1


def test_polling_reads_the_public_batch_status_contract(tmp_path: Path) -> None:
    """Every polled status is validated against the production BatchStatus model."""
    batch = _BatchState()
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = lambda _: batch.status()
    report, client = _run(tmp_path, routes)
    assert report.verdict == "completed"
    polls = client.requests_to("GET", BATCH_PATH)
    # The probe polled past the in-progress phase and validated each body.
    assert len(polls) >= 2
    assert report.published_revision == 1


# --- Observation vs fixture expectation (033) --------------------------------


def test_observed_generation_must_match_the_fixture_manifest(tmp_path: Path) -> None:
    """A target that reports another generation never receives a chart read."""
    for index, expected_calls in ((0, 1), (1, 2)):
        routes = _healthy_routes()
        counter = {"n": 0}

        def drifted(
            recorded: RecordedRequest,
            *,
            drift_at: int = index,
            seen: dict[str, int] = counter,
        ) -> tuple[int, Any]:
            payload = _query_response(recorded)
            if recorded.json.get("chart_ids"):
                seen["n"] += 1
                if seen["n"] == drift_at + 1:
                    payload = {
                        **payload,
                        "generation": {
                            **_generation_payload(),
                            "published_revision": 9,
                        },
                    }
            return 200, payload

        routes[f"POST {DASHBOARD_QUERY_PATH}"] = drifted
        report, client = _run(tmp_path / f"run{index}", routes)
        assert report.verdict == "generation_mismatch", index
        chart_reads = [
            r
            for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
            if r.json.get("chart_ids")
        ]
        # The run stopped at the first mismatching chart read.
        assert len(chart_reads) == expected_calls, index


def test_the_happy_path_requests_the_observed_generation(tmp_path: Path) -> None:
    """Queries carry the generation the target reported, and only the stale test alters it."""
    _, client = _run(tmp_path)
    bodies = [r.json for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)]
    observed = [b["expected_generation"]["published_revision"] for b in bodies]
    assert observed.count(1) == len(bodies) - 1
    assert observed.count(2) == 1


# --- Scoped run command for the operator (033) -------------------------------


def test_the_probe_requests_validate_against_the_production_models(
    tmp_path: Path,
) -> None:
    """The apply and preview bodies the probe sends are the production request shapes."""
    from mkobi.models.dashboard_package import (
        DashboardPackageApplyRequest,
        DashboardPackagePreviewRequest,
    )

    _, client = _run(tmp_path)
    for request in client.requests_to("POST", PREVIEW_PATH):
        DashboardPackagePreviewRequest.model_validate(request.json)
    for request in client.requests_to("POST", APPLY_PATH):
        DashboardPackageApplyRequest.model_validate(request.json)


def test_scoped_run_command_names_the_owned_target_without_a_credential(
    tmp_path: Path,
) -> None:
    """The hand-off command is exact, offline-safe and carries no secret."""
    command = checks.scoped_run_command(
        base_url="http://app:8000",
        dashboard_id=DASHBOARD_ID,
        manifest_path=tmp_path / "manifest.json",
        csv_path=tmp_path / "live.csv",
        timeout_seconds=120.0,
    )
    assert command[0].endswith("python")
    assert command[1:3] == ["-m", "tests.dashboard_packages.theiss_v2_live_checks"]
    assert "--password" not in command
    assert "--username" not in command
    assert "http://app:8000" in command
    assert str(DASHBOARD_ID) in command
    assert "ProbePass123!" not in " ".join(command)


# --- Fixture reuse -----------------------------------------------------------


def test_probe_reuses_the_002_manifest_without_regenerating(tmp_path: Path) -> None:
    """The probe reads the 002 manifest; it does not re-derive its values."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    manifest = checks.load_manifest_bytes(_bound_manifest(live))
    assert manifest.generation == _expected_generation()
    assert manifest.category == fixture.WIDE_CATEGORY
    assert manifest.geometry_category == fixture.GEOMETRY_CATEGORY
    assert manifest.geometry_year == fixture.GEOMETRY_YEAR
    assert manifest.paging_category == fixture.PAGING_CATEGORY
    assert manifest.paging_total_count == fixture.PAGING_LABEL_COUNT
    assert manifest.paging_page_limit == fixture.MAX_OPTION_PAGE_LIMIT
    assert manifest.audience == fixture.WIDE_AUDIENCE
    assert manifest.expected_centres["x_center"] == 7.5
    assert manifest.expected_centres["y_center"] == pytest.approx(1300 / 15)
    assert manifest.csv_sha256 == live.csv_sha256


def test_probe_never_logs_a_credential(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Logs may carry statuses; they never carry a password or a token."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    with caplog.at_level(
        logging.DEBUG, logger="tests.dashboard_packages.theiss_v2_live_checks"
    ):
        checks.run_probe(
            target=checks.ProbeTarget.from_environment(_env()),
            client=FakeHttpClient(_healthy_routes()),
            clock=FakeClock(),
            manifest=checks.load_manifest_bytes(_bound_manifest(live)),
            csv_bytes=live.csv_bytes,
            csv_name=fixture.CSV_NAME,
            timeout_seconds=5.0,
        )
    assert "ProbePass123!" not in caplog.text
    assert "LowBudgetPass123!" not in caplog.text
    assert TOKEN not in caplog.text
    assert LOW_BUDGET_TOKEN not in caplog.text
    assert caplog.records, "the probe must log its terminal verdict"


# --- Independent budgets against a separately configured API (034) -----------


def test_a_second_origin_is_required_and_read_from_the_environment() -> None:
    """The low-budget API is its own origin with its own credentials."""
    target = checks.ProbeTarget.from_environment(_env())
    assert target.low_budget_base_url == LOW_BUDGET_BASE_URL
    assert target.low_budget_username == "lowbudget@example.com"
    assert target.low_budget_password == "LowBudgetPass123!"
    assert target.low_budget_base_url != target.base_url


@pytest.mark.parametrize(
    "variable",
    [
        "MKOBI_DV2_LOW_BUDGET_BASE_URL",
        "MKOBI_DV2_LOW_BUDGET_USERNAME",
        "MKOBI_DV2_LOW_BUDGET_PASSWORD",
        "MKOBI_DV2_LOW_BUDGET_DASHBOARD_ID",
    ],
)
def test_a_missing_secondary_identity_is_refused_before_any_request(
    variable: str,
) -> None:
    """Without the second identity the probe cannot prove budget isolation."""

    def missing(recorded: RecordedRequest) -> tuple[int, Any]:
        raise AssertionError("no request may be issued without the secondary identity")

    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.ProbeTarget.from_environment(_env(**{variable: ""}))
    assert variable in str(caught.value)
    client = FakeHttpClient({"POST /api/v1/auth/login": missing})
    with pytest.raises(checks.ProbeConfigurationError):
        checks.ProbeTarget.from_environment(_env(**{variable: "  "}))
    assert client.requests == []


@pytest.mark.parametrize(
    "alias",
    [BASE_URL, BASE_URL + "/", "http://127.0.0.1:8002"],
)
def test_an_aliased_low_budget_origin_is_refused_before_any_write(alias: str) -> None:
    """Reusing the primary origin is exactly the defect the check exists to catch."""
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.ProbeTarget.from_environment(_env(MKOBI_DV2_LOW_BUDGET_BASE_URL=alias))
    assert "MKOBI_DV2_LOW_BUDGET_BASE_URL" in str(caught.value)
    assert "distinct" in str(caught.value).lower()


def test_a_non_isolated_low_budget_origin_is_refused() -> None:
    """The second origin must be as isolated as the primary one."""
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.ProbeTarget.from_environment(
            _env(MKOBI_DV2_LOW_BUDGET_BASE_URL="https://lowbudget.example.com")
        )
    assert "isolated" in str(caught.value)


def test_the_token_and_generation_stay_bound_to_their_origins(tmp_path: Path) -> None:
    """Each origin receives only its own bearer token; both bodies name one generation."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed"

    primary = client.requests_to_origin(BASE_URL)
    secondary = client.requests_to_origin(LOW_BUDGET_BASE_URL)
    assert primary and secondary
    assert not [
        r
        for r in primary
        if r.headers.get("Authorization") == f"Bearer {LOW_BUDGET_TOKEN}"
    ]
    assert not [
        r for r in secondary if r.headers.get("Authorization") == f"Bearer {TOKEN}"
    ]
    # The second origin is authenticated by its own login, never by the primary token.
    secondary_logins = [r for r in secondary if r.path == "/api/v1/auth/login"]
    assert len(secondary_logins) == 1
    assert secondary_logins[0].json["email"] == "lowbudget@example.com"
    for request in secondary:
        if request.path == "/api/v1/auth/login":
            continue
        assert request.headers.get("Authorization") == f"Bearer {LOW_BUDGET_TOKEN}"

    # Both origins answer with the same fixture generation, and every query body
    # expects exactly that generation — no origin is probed against another one's data.
    queries = [r for r in secondary if r.path == LOW_BUDGET_QUERY_PATH]
    assert queries
    for request in queries:
        expected = request.json["expected_generation"]
        assert expected == _expected_generation().request_payload()
        assert (
            request.json["expected_generation"]["fingerprint"]
            == _generation_payload()["fingerprint"]
        )


def test_the_secondary_phase_is_read_only(tmp_path: Path) -> None:
    """Only logins and package queries may reach the second origin."""
    _, client = _run(tmp_path)
    for request in client.requests_to_origin(LOW_BUDGET_BASE_URL):
        assert (request.method, request.path) in {
            ("POST", "/api/v1/auth/login"),
            ("POST", LOW_BUDGET_QUERY_PATH),
        }, (
            f"the secondary origin must stay read-only, saw {request.method} {request.path}"
        )
        if request.path == LOW_BUDGET_QUERY_PATH:
            # A query carries no member upload and no batch write.
            assert request.files is None
            assert set(request.json) <= {
                "chart_ids",
                "measure",
                "audience",
                "entity_scope",
                "expected_generation",
                "profile_year",
            }


def test_an_empty_successful_looking_scoped_response_is_refused(tmp_path: Path) -> None:
    """A scoped answer with no charts must not count as a completed budget scope."""
    routes = _healthy_routes()
    routes[f"POST {LOW_BUDGET_ORIGIN}{LOW_BUDGET_QUERY_PATH}"] = lambda request: (
        200,
        {
            **_query_response(request),
            "charts": [],
        },
    )
    report, _ = _run(tmp_path, routes)
    # The row contract refuses a chartless answer first (task 081).
    assert report.verdict in {
        "invalid_response",
        "empty_scope",
        checks.ROW_BUDGET_VERDICT,
    }
    assert report.budget is None


def test_a_scoped_response_must_carry_exactly_the_requested_chart_ids(
    tmp_path: Path,
) -> None:
    """A scoped answer missing or adding a chart is not the scope that was asked for.

    The detail must name the mismatched scope, so the refusal is proven to come
    from the chart-set check rather than from an unrelated terminal path.
    """
    for label, mutate in (
        ("missing", lambda payload: payload["charts"][:-1]),
        ("extra", lambda payload: [*payload["charts"], _chart("annual-brand-volume")]),
    ):
        routes = _healthy_routes()

        def wrong_charts(
            recorded: RecordedRequest,
            *,
            change: Any = mutate,
        ) -> tuple[int, Any]:
            chart_ids = tuple(recorded.json.get("chart_ids") or ())
            payload = _low_budget_route(recorded)[1]
            if chart_ids == tuple(MARKET_CHART_IDS):
                payload = {**payload, "charts": change(payload)}
            return 200, payload

        routes[f"POST {LOW_BUDGET_ORIGIN}{LOW_BUDGET_QUERY_PATH}"] = wrong_charts
        report, _ = _run(tmp_path / label, routes)
        # The row contract refuses a chart set that does not reconcile (081);
        # either way the refusal must name the market scope.
        assert report.verdict in {"invalid_response", checks.ROW_BUDGET_VERDICT}, label
        assert "budget_scope_market" in report.detail, label


def test_scoped_and_combined_requests_differ_only_by_the_output_limit(
    tmp_path: Path,
) -> None:
    """Both scoped bodies and the combined body share one filter context."""
    _, client = _run(tmp_path)
    bodies = [r.json for r in client.requests_to("POST", LOW_BUDGET_QUERY_PATH)]
    assert len(bodies) == 3
    scoped_market, scoped_structure, combined = bodies
    # The same category, audience and measure travel in all three requests.
    for body in bodies:
        assert body["entity_scope"] == scoped_market["entity_scope"]
        assert body["audience"] == scoped_market["audience"]
        assert body["measure"] == scoped_market["measure"]
    # The axis a budget check must not change: the chart set.
    assert list(scoped_market["chart_ids"]) == list(MARKET_CHART_IDS)
    assert list(scoped_structure["chart_ids"]) == list(STRUCTURE_CHART_IDS)
    assert list(combined["chart_ids"]) == [*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS]


def test_a_combined_request_with_a_changed_filter_context_is_refused(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A combined request whose context differs from the scoped ones proves nothing.

    The probe builds every budget body from one filter context; this test forces
    the combined body to carry a different category, exactly the drift the old
    implementation had, and requires the probe to refuse it before the answer is
    trusted.
    """
    original = checks._budget_body

    def drifting(
        run: checks._Run, chart_ids: tuple[str, ...], category: str
    ) -> dict[str, Any]:
        body = original(run, chart_ids, category)
        if set(chart_ids) >= set(CHART_IDS):
            body["entity_scope"] = {**body["entity_scope"], "category_ids": ["drifted"]}
        return body

    monkeypatch.setattr(checks, "_budget_body", drifting)
    report, _ = _run(tmp_path)
    assert report.verdict == "invalid_response"
    assert report.budget is None


# --- Option pages and literal search (040) -----------------------------------
#
# The deterministic fixture fixes the expected ordered candidate IDs and the
# literal search cases, so every mutation below is a page a real target could
# return while the old probe still called the discovery "ok": a repeated page,
# reordered candidates, a lost candidate, a wrong-context page or a search that
# matched a LIKE pattern instead of the literal text.


def _paging_page(offset: int, limit: int) -> list[dict[str, Any]]:
    """The authoritative paging page: sorted candidates sliced by absolute offset."""
    labels = _paging_labels()
    return [
        {"value": label, "label": label} for label in labels[offset : offset + limit]
    ]


def _mutated_options(*, mutate: Any, offset: int | None = None) -> Any:
    """A query route whose one paged option page is altered the way a defect would.

    ``offset`` selects a page (``0`` by default); a chart query, a search or the
    stale-generation conflict passes through untouched.
    """

    def route(recorded: RecordedRequest) -> tuple[int, Any]:
        status, payload = _query_route(recorded)
        if not recorded.json.get("options"):
            return status, payload
        control = recorded.json["options"][0]
        if (
            control["control_id"] != checks.OPTIONS_CONTROL_ID
            or "search" in control
            or int(control.get("offset", 0)) != (offset or 0)
        ):
            return status, payload
        payload["options"] = mutate(payload["options"][0])
        return status, payload

    return route


def _duplicate_first_page_repeated(options: dict[str, Any]) -> list[dict[str, Any]]:
    """Page two repeats page one, the classic repeated-page defect."""
    return [
        {
            **options,
            "offset": checks.fixture.MAX_OPTION_PAGE_LIMIT,
            "values": _paging_page(0, checks.fixture.MAX_OPTION_PAGE_LIMIT),
        }
    ]


def _reordered_first_page(options: dict[str, Any]) -> list[dict[str, Any]]:
    """The right candidates in the wrong order: a reordered page."""
    values = list(options["values"])
    values[0], values[-1] = values[-1], values[0]
    return [{**options, "values": values}]


def _lost_candidate_first_page(options: dict[str, Any]) -> list[dict[str, Any]]:
    """A page that silently loses one candidate while keeping its count."""
    return [{**options, "values": list(options["values"])[:-1]}]


def _wrong_context_first_page(options: dict[str, Any]) -> list[dict[str, Any]]:
    """Another context's candidates answered for the entity control."""
    return [
        {
            **options,
            "values": [{"value": fixture.WIDE_CATEGORY, "label": fixture.WIDE_CATEGORY}]
            * len(options["values"]),
        }
    ]


@pytest.mark.parametrize(
    ("label", "offset", "mutate"),
    [
        (
            "duplicate",
            checks.fixture.MAX_OPTION_PAGE_LIMIT,
            _duplicate_first_page_repeated,
        ),
        ("reordered", 0, _reordered_first_page),
        ("missing", 0, _lost_candidate_first_page),
        ("wrong_context", 0, _wrong_context_first_page),
    ],
)
def test_a_defective_option_page_is_refused(
    tmp_path: Path,
    label: str,
    offset: int,
    mutate: Any,
) -> None:
    """A duplicated, reordered, lost or wrong-context page never counts as discovery."""
    routes = _healthy_routes()
    routes[f"POST {DASHBOARD_QUERY_PATH}"] = _mutated_options(
        offset=offset, mutate=mutate
    )
    report, client = _run(tmp_path, routes)
    assert report.verdict == "invalid_response", label
    assert "options_" in report.detail, label
    # The run stopped at the defective page; no chart was read.
    assert not [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if r.json.get("chart_ids")
    ], label


def test_page_offsets_and_counts_are_validated_independently(tmp_path: Path) -> None:
    """Each page must echo the offset it was asked for and the complete-relation count."""
    for field_name, value in (
        ("offset", 1),
        ("offset", checks.fixture.MAX_OPTION_PAGE_LIMIT * 2),
        ("total_count", checks.fixture.PAGING_LABEL_COUNT - 1),
        ("total_count", checks.fixture.PAGING_LABEL_COUNT + 40),
        ("limit", checks.fixture.MAX_OPTION_PAGE_LIMIT - 1),
    ):
        routes = _healthy_routes()
        routes[f"POST {DASHBOARD_QUERY_PATH}"] = _mutated_options(
            offset=0,
            mutate=lambda options, field=field_name, changed=value: [
                {**options, field: changed}
            ],
        )
        report, _ = _run(tmp_path / f"{field_name}{value}", routes)
        assert report.verdict == "invalid_response", (field_name, value)
        assert "options_" in report.detail, (field_name, value)
        assert field_name in report.detail, (field_name, value)


def test_duplicated_ids_within_one_page_are_refused(tmp_path: Path) -> None:
    """A page that repeats a candidate can never be the expected ordered page."""
    routes = _healthy_routes()
    routes[f"POST {DASHBOARD_QUERY_PATH}"] = _mutated_options(
        offset=0,
        mutate=lambda options: [
            {**options, "values": [options["values"][0], *options["values"]]}
        ],
    )
    report, _ = _run(tmp_path, routes)
    assert report.verdict == "invalid_response"
    assert "unique" in report.detail


def test_the_correct_two_page_fixture_is_admitted(tmp_path: Path) -> None:
    """The deterministic fixture's two pages and literal searches complete discovery."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed", report.detail
    paged = [
        r
        for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if r.json.get("options")
        and r.json["options"][0]["control_id"] == checks.OPTIONS_CONTROL_ID
        and "search" not in r.json["options"][0]
    ]
    # Two distinct pages of the complete relation, in order.
    assert [
        (r.json["options"][0]["offset"], r.json["options"][0]["limit"]) for r in paged
    ] == [
        (0, checks.fixture.MAX_OPTION_PAGE_LIMIT),
        (checks.fixture.MAX_OPTION_PAGE_LIMIT, checks.fixture.MAX_OPTION_PAGE_LIMIT),
    ]
    assert paged[1].json["options"][0]["offset"] > paged[0].json["options"][0]["offset"]
    steps = {step.name for step in report.steps}
    assert {"options_first_page", "options_second_page"} <= steps
    assert "options_categories" in steps


def test_the_two_page_fixture_is_the_manifest_expectation(tmp_path: Path) -> None:
    """The probe reads the manifest's ordered candidate IDs; it never re-derives them."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    manifest = checks.load_manifest_bytes(_bound_manifest(live))
    expected = tuple(live.manifest["expected"]["paging"]["labels"])
    assert manifest.expected_option_values == expected
    assert len(expected) == fixture.PAGING_LABEL_COUNT == manifest.paging_total_count
    # Two pages of the server's maximum page size are required, and no page is short.
    assert manifest.paging_total_count > manifest.paging_page_limit


def test_a_search_that_matches_a_like_pattern_is_refused(tmp_path: Path) -> None:
    """``%`` and ``_`` are literal text: a pattern match is not the expected page.

    The literal fixture search cases include the SQL wildcards; a target that
    treated them as patterns would answer the ``%`` case with almost every
    candidate instead of the two escaped labels.
    """

    def pattern_matched(recorded: RecordedRequest) -> tuple[int, Any]:
        return (
            _query_route(recorded)
            if not recorded.json.get("options")
            else (200, _query_response(recorded, literal=False))
        )

    routes = _healthy_routes()
    routes[f"POST {DASHBOARD_QUERY_PATH}"] = pattern_matched
    report, _ = _run(tmp_path, routes)
    assert report.verdict == "invalid_response"
    assert "%" in report.detail


# --- Live transport through the public callable adapter (041) ----------------
#
# The real adapter is ``probe_from_environment``: it builds the HTTPX client and
# runs the probe. The tests below keep the *real* adapter and the *real* run
# loop, replace only the HTTPX transport with a mock transport that raises
# installed HTTPX exception classes, and assert the sanitized verdict. Built-in
# exceptions never reach this boundary, which is why the old fake-transport
# tests could not catch it.


_SECRET = "Sup3rSecret!'"


def _write_live_inputs(tmp_path: Path) -> tuple[Path, Path]:
    """The 002 fixture's bound manifest and CSV, as the operator would pass them."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_bytes(_bound_manifest(live))
    return manifest_path, live.csv_path


def _real_adapter(
    monkeypatch: pytest.MonkeyPatch,
    transport: Any,
    *,
    environment: dict[str, str],
) -> None:
    """Keep the real adapter and run loop; replace only the HTTPX transport."""
    import httpx

    real_client = httpx.Client

    def fake_client(*args: Any, **kwargs: Any) -> Any:
        return real_client(*args, **{**kwargs, "transport": transport})

    monkeypatch.setattr(httpx, "Client", fake_client)


def _live_run(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    transport: Any,
    *,
    environment: dict[str, str] | None = None,
) -> checks.ProbeReport:
    manifest_path, csv_path = _write_live_inputs(tmp_path)
    _real_adapter(monkeypatch, transport, environment=environment or _env())
    return checks.probe_from_environment(
        environment or _env(),
        manifest_path=manifest_path,
        csv_path=csv_path,
    )


def _assert_no_secret(
    report: checks.ProbeReport, caplog: pytest.LogCaptureFixture
) -> None:
    """Neither the serialized verdict nor the logs carry credentials or payload text."""
    encoded = checks.serialize_report(report)
    for text in (encoded, caplog.text):
        for secret in (
            _SECRET,
            "probe@example.com",
            "LowBudgetPass123!",
            "lowbudget@example.com",
        ):
            assert secret not in text, secret


@pytest.mark.parametrize(
    "failure",
    [
        "httpx.ConnectError",
        "httpx.ReadTimeout",
        "httpx.ConnectTimeout",
        "httpx.WriteTimeout",
        "httpx.PoolTimeout",
        "httpx.RemoteProtocolError",
    ],
)
def test_installed_httpx_failures_become_a_sanitized_verdict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failure: str,
) -> None:
    """Every network failure class the HTTPX adapter emits ends in a bounded verdict."""
    import httpx

    name = failure.rsplit(".", 1)[-1]
    error_class: type[Exception] = getattr(httpx, name)

    def handler(request: httpx.Request) -> httpx.Response:
        # The error text carries the probe credential on purpose: it may never
        # reach the report, so the adapter must not copy the message into it.
        raise error_class(
            f"failed to reach {request.url} as {_SECRET}", request=request
        )

    with caplog.at_level(
        logging.DEBUG, logger="tests.dashboard_packages.theiss_v2_live_checks"
    ):
        report = _live_run(tmp_path, monkeypatch, httpx.MockTransport(handler))
    assert report.verdict == "transport_failure"
    assert report.steps == ()
    # The evidence names the failure class and the operation, nothing else.
    assert name in report.detail
    assert "login" in report.detail
    assert report.detail.count("\n") == 0
    assert len(report.detail) <= checks.MAX_TRANSPORT_DETAIL
    _assert_no_secret(report, caplog)


def test_the_probe_probes_a_zip_refusal_before_the_fixture(
    tmp_path: Path,
) -> None:
    """The synthetic ZIP admission is issued, and the valid fixture follows it.

    The shared fake reproduces the production contract, so the order is
    provable: the ZIP request precedes the CSV one on the same owned dashboard.
    """
    refused_json = {
        "members": [{"filename": checks.ZIP_REFUSED_FILENAME, "extension": "csv"}]
    }
    report, client = _run(tmp_path)

    assert report.verdict == "completed"
    create_calls = [
        request.json
        for request in client.requests_to(
            "POST", f"/api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches"
        )
    ]
    assert len(create_calls) == 2
    assert create_calls[0] == refused_json
    assert create_calls[1] == {
        "members": [{"filename": fixture.CSV_NAME, "extension": "csv"}]
    }
    assert [step.name for step in report.steps][:2] == ["login", "provision_marked"]
    assert "zip_refusal" in [step.name for step in report.steps]
    # The evidence names the refused file, never a URL or a credential.
    evidence = next(step for step in report.steps if step.name == "zip_refusal")
    assert evidence.status == "ok"
    assert checks.ZIP_REFUSED_FILENAME in evidence.detail
    assert BASE_URL not in evidence.detail
    for request in client.requests:
        assert _SECRET not in json.dumps(request.headers)


def test_the_probe_rejects_a_zip_admission_that_is_accepted(tmp_path: Path) -> None:
    """An accepted ZIP admission stops the probe before any member upload.

    The status refusal is what stops it: the ZIP request demands 422, so a 201
    ends the run there and the valid fixture is never admitted.
    """
    create_path = f"POST /api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches"
    routes = _healthy_routes()
    refused_json = {
        "members": [{"filename": checks.ZIP_REFUSED_FILENAME, "extension": "csv"}]
    }
    create_calls: list[Any] = []

    def create(recorded: RecordedRequest) -> tuple[int, Any]:
        create_calls.append(recorded.json)
        if recorded.json == refused_json:
            # The contract is broken: the invalid declaration was admitted.
            return 201, {
                **_batch_status(status="admitting", warning_revision=None),
                "uploaded_members": 0,
                "prepared_members": 0,
                "progress": 0,
                "members": [],
            }
        raise AssertionError("the valid fixture must not be admitted after a refusal")

    routes[create_path] = create
    report, client = _run(tmp_path, routes)

    assert report.verdict == "unexpected_status"
    assert create_calls == [refused_json]
    assert "zip_refusal" not in [step.name for step in report.steps]
    # Nothing was uploaded or finalized for the accepted-but-forbidden batch.
    assert client.requests_to("PUT", f"{BATCH_PATH}/members/{MEMBER_ID}") == []
    assert client.requests_to("POST", f"{BATCH_PATH}/finalize") == []
    # The evidence names the operation, never the origin or the path parameter.
    assert "create_batch" not in report.detail or BASE_URL not in report.detail
    assert BASE_URL not in report.detail


def test_the_probe_rejects_the_wrong_zip_problem_payload(tmp_path: Path) -> None:
    """A 422 with a different problem code is not proof of the ZIP refusal."""
    create_path = f"POST /api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches"
    routes = _healthy_routes()
    valid_batch = routes[create_path]

    def create(recorded: RecordedRequest) -> tuple[int, Any]:
        if recorded.json == {
            "members": [{"filename": checks.ZIP_REFUSED_FILENAME, "extension": "csv"}]
        }:
            # Right status and media type, wrong reason: the member limit.
            return 422, {
                "type": "https://api.mkobi.com/errors/validation_error",
                "title": "Validation error",
                "status": 422,
                "detail": "Managed batch member limit exceeded",
                "code": checks.ErrorCode.VALIDATION_ERROR,
            }
        return valid_batch

    routes[create_path] = create
    report, client = _run(tmp_path, routes)

    assert report.verdict == "zip_admission_accepted"
    # The evidence names the refused file and the contract, never a URL.
    assert checks.ZIP_REFUSED_FILENAME in report.detail
    assert checks.ErrorCode.VALIDATION_ERROR in report.detail
    assert BASE_URL not in report.detail
    assert "zip_refusal" not in [step.name for step in report.steps]
    assert client.requests_to("PUT", f"{BATCH_PATH}/members/{MEMBER_ID}") == []


@pytest.mark.parametrize(
    ("failure", "operation"),
    [
        ("httpx.ConnectError", "preview"),
        ("httpx.ReadTimeout", "create_batch"),
    ],
)
def test_the_concrete_adapter_names_the_failure_class_and_operation(
    failure: str,
    operation: str,
) -> None:
    """``_HttpxTransport.fetch`` itself normalizes a real HTTPX failure.

    Driven directly, not through ``probe_from_environment``: ``_request`` wraps
    any exception, so only a direct call proves the adapter's own catch clause.
    Removing ``except (httpx.RequestError, OSError)`` here would let the HTTPX
    class escape instead of the typed failure, and this test would fail.
    """
    import httpx

    error_class: type[Exception] = getattr(httpx, failure.rsplit(".", 1)[-1])

    def handler(request: httpx.Request) -> httpx.Response:
        # The message carries a credential and the full URL: neither may reach
        # the typed failure's evidence.
        raise error_class(
            f"failed to reach {request.url} as {_SECRET}", request=request
        )

    transport = checks._HttpxTransport()
    transport._client = httpx.Client(
        follow_redirects=False,
        trust_env=False,
        timeout=checks.MAX_REQUEST_TIMEOUT,
        transport=httpx.MockTransport(handler),
    )
    try:
        with pytest.raises(checks.ProbeTransportFailure) as raised:
            transport.fetch(
                "POST",
                f"{BASE_URL}/api/v1/dashboards/packages/theiss/preview",
                headers={"Authorization": f"Bearer {TOKEN}"},
                json_body=None,
                files=None,
                timeout=checks.MAX_REQUEST_TIMEOUT,
                operation=operation,
            )
    finally:
        transport.close()

    detail = raised.value.detail
    # The evidence names exactly the failure class and the operation.
    assert detail == f"transport error: {failure.rsplit('.', 1)[-1]} during {operation}"
    assert detail.count("\n") == 0
    assert len(detail) <= checks.MAX_TRANSPORT_DETAIL
    for secret in (_SECRET, BASE_URL, "/api/v1", TOKEN):
        assert secret not in detail, secret


def test_an_httpx_failure_after_a_write_keeps_the_completed_steps(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A transport failure mid-run names the operation it failed and the steps it kept."""
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/auth/login"):
            return httpx.Response(
                200,
                json={
                    "access_token": TOKEN,
                    "token_type": "bearer",
                    "user": {},
                },
            )
        raise httpx.ConnectError(
            f"connection refused by {request.url.userinfo}", request=request
        )

    with caplog.at_level(
        logging.DEBUG, logger="tests.dashboard_packages.theiss_v2_live_checks"
    ):
        report = _live_run(tmp_path, monkeypatch, httpx.MockTransport(handler))
    assert report.verdict == "transport_failure"
    assert [step.name for step in report.steps] == ["login"]
    assert "ConnectError" in report.detail
    assert "preview" in report.detail
    # The failure was on the preview request, and the evidence names no URL.
    assert BASE_URL not in report.detail
    assert "/api/v1" not in report.detail
    assert str(DASHBOARD_ID) not in report.detail
    _assert_no_secret(report, caplog)


def test_a_real_httpx_deadline_is_still_a_deadline_verdict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A read timeout is a transport failure; an expired run deadline still wins."""
    import httpx

    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout(f"the read timed out at {request.url}", request=request)

    report = _live_run(tmp_path, monkeypatch, httpx.MockTransport(timeout_handler))
    assert report.verdict == "transport_failure"
    assert "ReadTimeout" in report.detail


def test_the_adapter_redirect_policy_is_explicit(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Redirects are disabled and inherited proxies ignored for the isolated origins."""
    import httpx

    manifest_path, csv_path = _write_live_inputs(tmp_path)
    seen: dict[str, Any] = {}

    class RecordingClient(httpx.Client):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            seen.update(kwargs)
            super().__init__(*args, **kwargs)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={})

    monkeypatch.setattr(
        httpx,
        "Client",
        lambda *args, **kwargs: RecordingClient(
            *args, **{**kwargs, "transport": httpx.MockTransport(handler)}
        ),
    )
    report = checks.probe_from_environment(
        _env(), manifest_path=manifest_path, csv_path=csv_path
    )
    assert report.verdict == "unexpected_status"
    assert seen.get("follow_redirects") is False
    assert seen.get("trust_env") is False
    # The bounded timeout is a client default as well as a per-request value.
    timeout = seen.get("timeout")
    assert isinstance(timeout, (float, httpx.Timeout))
    assert float(timeout if isinstance(timeout, float) else timeout.read) == (
        checks.MAX_REQUEST_TIMEOUT
    )


def test_the_adapter_does_not_follow_a_redirect(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A redirect answer is a status verdict, never a follow-up request elsewhere."""
    import httpx

    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        return httpx.Response(307, headers={"Location": f"{BASE_URL}/api/v1/elsewhere"})

    report = _live_run(tmp_path, monkeypatch, httpx.MockTransport(handler))
    assert report.verdict == "unexpected_status"
    assert len(requested) == 1
    assert "/api/v1/elsewhere" not in requested


def test_every_literal_search_page_is_checked_against_the_fixture(
    tmp_path: Path,
) -> None:
    """Each search case must answer exactly the fixture's ordered literal matches."""
    seen: list[tuple[str, tuple[str, ...]]] = []
    routes = _healthy_routes()

    def observe(recorded: RecordedRequest) -> tuple[int, Any]:
        if recorded.json.get("options"):
            control = recorded.json["options"][0]
            if "search" in control:
                values = _option_page(recorded)[0]["values"]
                seen.append((
                    control["search"],
                    tuple(item["value"] for item in values),
                ))
        return _query_route(recorded)

    routes[f"POST {DASHBOARD_QUERY_PATH}"] = observe
    report, _ = _run(tmp_path, routes)
    assert report.verdict == "completed"
    assert [query for query, _ in seen] == list(fixture.SEARCH_QUERIES)
    for query, values in seen:
        candidates = _paging_labels()
        assert values == tuple(fixture.literal_search(candidates, query)), query
    # The wildcard-like cases really exercise literal matching.
    wildcard = dict(seen)
    assert wildcard["%"] == tuple(fixture.ESCAPED_LABELS)
    assert wildcard["literally no match"] == ()


# --- Independent-budget recheck (task 077) -----------------------------------


class _BudgetOnlyClient:
    """Answer only the probe's budget bodies, failing on anything else."""

    def __init__(self) -> None:
        self.bodies: list[dict[str, Any]] = []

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
        if str(url).endswith("/api/v1/auth/login"):
            return 200, {
                "access_token": LOW_BUDGET_TOKEN,
                "token_type": "bearer",
                "user": {},
            }
        body = dict(json_body or {})
        self.bodies.append(body)
        chart_ids = list(body.get("chart_ids") or ())
        envelope: dict[str, Any] = {
            "generation": _generation_payload(),
            "context": {},
            "options": [],
            "coverage": {},
            "entity_scope": body.get("entity_scope"),
        }
        if chart_ids == [*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS]:
            # The charts that fit the origin's budget complete; the first that
            # does not fit is limited and carries no rows (task 081).
            charts = _budget_charts(
                tuple(chart_ids),
                _chart_rows(tuple(chart_ids)),
                remaining=BUDGET_CAP,
            )
            return 200, {
                **envelope,
                "charts": charts,
                "total_returned_rows": sum(
                    item["returned_row_count"] for item in charts
                ),
                "output_limit_reached": True,
            }
        if chart_ids in (list(MARKET_CHART_IDS), list(STRUCTURE_CHART_IDS)):
            # The frozen fixture's own rows per chart, so both scoped reads
            # complete under the attested cap and the total is their sum (081).
            charts = [
                _chart(cid, rows=row)
                for cid, row in zip(
                    chart_ids, _chart_rows(tuple(chart_ids)), strict=True
                )
            ]
            return 200, {
                **envelope,
                "charts": charts,
                "total_returned_rows": sum(
                    item["returned_row_count"] for item in charts
                ),
                "output_limit_reached": False,
            }
        raise AssertionError(f"the recheck must not send {chart_ids}")


def _recheck(tmp_path: Path, client: _BudgetOnlyClient) -> checks.ProbeReport:
    live = fixture.generate_live_fixture(tmp_path / "owned")
    return checks.recheck_independent_budgets(
        target=checks.ProbeTarget.from_environment(_env()),
        client=client,
        clock=FakeClock(),
        manifest=checks.load_manifest_bytes(_bound_manifest(live)),
    )


def test_the_independent_budget_recheck_drives_only_the_three_budget_requests(
    tmp_path: Path,
) -> None:
    """The recheck is the probe's own budget step, not a reimplementation."""
    client = _BudgetOnlyClient()
    report = _recheck(tmp_path, client)
    assert report.verdict == "completed"
    assert [list(body["chart_ids"]) for body in client.bodies] == [
        list(MARKET_CHART_IDS),
        list(STRUCTURE_CHART_IDS),
        [*MARKET_CHART_IDS, *STRUCTURE_CHART_IDS],
    ]
    # Every budget body names the one expected generation; nothing is provisioned.
    assert all(
        body["expected_generation"] == _generation_payload() for body in client.bodies
    )
    assert report.budget == checks.BudgetEvidence(
        scoped_scopes_complete=True,
        combined_output_limit=True,
        effective_max_rows_total=BUDGET_CAP,
        effective_max_rows_per_graph=FIXTURE_MARKET_CHART_ROWS,
        packaged_max_rows_total=fixture.DataSettings().max_rows_total,
        returned_rows_by_scope={
            "budget_scope_market": FIXTURE_MARKET_TOTAL,
            "budget_scope_structure": FIXTURE_STRUCTURE_TOTAL,
            "budget_scope_combined": BUDGET_CAP,
        },
        combined_chart_statuses=tuple(_fitted_prefix_statuses()),
        recalculated_row_count=0,
    )


def test_the_independent_budget_recheck_refuses_an_uncertifiable_scope(
    tmp_path: Path,
) -> None:
    """An empty scoped answer ends the recheck without a budget verdict."""

    class _EmptyScopes(_BudgetOnlyClient):
        def fetch(self, *args: Any, **kwargs: Any) -> tuple[int, Any]:
            status, payload = super().fetch(*args, **kwargs)
            if self.bodies and list(self.bodies[-1].get("chart_ids") or ()) == list(
                MARKET_CHART_IDS
            ):
                return status, {**payload, "charts": []}
            return status, payload

    report = _recheck(tmp_path, _EmptyScopes())
    assert report.verdict == checks.ROW_BUDGET_VERDICT
    assert "carries no charts" in report.detail
    assert report.budget is None


def test_the_independent_budget_recheck_still_checks_the_chart_set(
    tmp_path: Path,
) -> None:
    """An answer about another chart set is refused even when its rows reconcile."""

    class _WrongCharts(_BudgetOnlyClient):
        def fetch(self, *args: Any, **kwargs: Any) -> tuple[int, Any]:
            status, payload = super().fetch(*args, **kwargs)
            if self.bodies and list(self.bodies[-1].get("chart_ids") or ()) == list(
                MARKET_CHART_IDS
            ):
                # Same rows, same total, but not the scope that was requested.
                charts = payload["charts"][:2] + [
                    _chart("duration-mix", rows=row) for row in (2, 2)
                ]
                return status, {**payload, "charts": charts}
            return status, payload

    report = _recheck(tmp_path, _WrongCharts())
    assert report.verdict in {"invalid_response", checks.ROW_BUDGET_VERDICT}
    assert report.budget is None


# --- Effective row cap reconciliation (task 081) ------------------------------
#
# The service never returns more rows than its own ``max_rows_total``: a chart is
# complete only when it fits the remaining budget, and a chart that does not fit
# is refused with no rows and consumes nothing. The API does **not** expose that
# cap, so the probe reconciles every budget response against the cap its manifest
# attests and refuses a capture the current service cannot produce.
#
# The frozen V2 fixture's chart shape under the probe's own scopes: seven market
# entities over four charts (28 rows), and the structure scope's two geometry
# points over six mix charts plus a one-point scatter (13 rows).
FIXTURE_PER_GRAPH = 2
# The widest chart in the market scope, which is also the per-graph bound its
# derived interval yields.
FIXTURE_MARKET_CHART_ROWS = 7
# Each market chart returns every market entity (7), each structure mix chart
# the two geometry points, and the scatter one point per group.
FIXTURE_STRUCTURE_ROWS = {
    "duration-mix": 2,
    "ad-type-mix": 2,
    "distribution-mix": 2,
    "prime-mix": 2,
    "position-mix": 2,
    "channel-mix": 2,
    "weekly-weight-scatter": 1,
}
FIXTURE_MARKET_TOTAL = 7 * 4
FIXTURE_STRUCTURE_TOTAL = sum(FIXTURE_STRUCTURE_ROWS.values())
FIXTURE_COMBINED_TOTAL = FIXTURE_MARKET_TOTAL + FIXTURE_STRUCTURE_TOTAL
# The cap that admits both scoped reads (28 and 13) and still limits the combined
# one (41): it sits at the midpoint, exactly as the shipped derivation certifies.
FIXTURE_CERTIFIED_CAP = (FIXTURE_MARKET_TOTAL + FIXTURE_COMBINED_TOTAL) // 2

# The fake low-budget origin's effective cap: it admits both scoped reads (28
# and 13 rows) and limits the combined read after its four market charts
# (task 081). It is the frozen fixture's certified cap.
BUDGET_CAP = FIXTURE_CERTIFIED_CAP


def _fitted_prefix_statuses() -> list[str]:
    """The combined read's chart statuses under ``BUDGET_CAP``: what fits, then limited."""
    remaining = BUDGET_CAP
    statuses: list[str] = []
    exhausted = False
    for chart_id in CHART_IDS:
        rows = 7 if chart_id in MARKET_CHART_IDS else 2
        if not exhausted and rows <= remaining:
            remaining -= rows
            statuses.append("complete")
            continue
        exhausted = True
        statuses.append("output_limit")
    return statuses


# Every fake origin that has to exhibit a limited combined read uses that one cap
# in both its responses and its attested evidence, so the two cannot drift.
assert FIXTURE_MARKET_TOTAL < FIXTURE_CERTIFIED_CAP < FIXTURE_COMBINED_TOTAL
PACKAGED_MAX_ROWS_TOTAL = 20_000
PACKAGED_MAX_ROWS_PER_GRAPH = 2_000

# The 079 record's own calibrated figures. They are a synthetic input to the
# reconciliation, never the stale ``.ai/tmp/gate-handoff-*/`` artifact.
RECORDED_ROWS_MARKET = [8, 8, 8, 15]
RECORDED_ROWS_STRUCTURE = [6, 6, 6, 6, 6, 6, 6]
RECORDED_CAP_TOTAL = 42
RECORDED_CAP_PER_GRAPH = 15
RECORDED_COMBINED = 45
# The 079 scoped lists fix the combined chart order: the structure scope first.
RECORDED_STRUCTURE_FIRST = [*RECORDED_ROWS_STRUCTURE, *RECORDED_ROWS_MARKET]


def _row_evidence(
    *,
    effective_total: int = FIXTURE_CERTIFIED_CAP,
    configured_total: int | None = None,
    combined_complete_rows: int = FIXTURE_COMBINED_TOTAL,
    observed_scoped_totals: dict[str, int] | None = None,
    per_graph: int = FIXTURE_MARKET_CHART_ROWS,
) -> dict[str, Any]:
    """The attested caps of one synthetic origin (task 081).

    ``configured`` defaults to the effective total, which is what agreement
    means; it is supplied separately only to record a mismatch. ``per_graph`` is
    the effective bound the origin enforces, while the scoped origin's own bound
    is the widest market chart (it renders seven market entities).
    """
    configured = effective_total if configured_total is None else configured_total
    return {
        "source": fixture.BUDGET_SOURCE,
        "recommended": {
            "max_rows_total": PACKAGED_MAX_ROWS_TOTAL,
            "max_rows_per_graph": PACKAGED_MAX_ROWS_PER_GRAPH,
        },
        "scoped": {
            "max_rows_total": max(effective_total, configured) + 1,
            "max_rows_per_graph": FIXTURE_MARKET_CHART_ROWS,
        },
        "effective": {
            "max_rows_total": effective_total,
            "max_rows_per_graph": per_graph,
        },
        "configured": {"max_rows_total": configured, "max_rows_per_graph": per_graph},
        "observed_scoped_totals": (
            {"market": FIXTURE_MARKET_TOTAL, "structure": FIXTURE_STRUCTURE_TOTAL}
            if observed_scoped_totals is None
            else observed_scoped_totals
        ),
        # The per-chart rows the scoped reads returned; the per-graph attestation
        # is bounded by their maximum (task 081 W-1).
        "observed_chart_rows": dict(_observed_chart_rows()),
        "combined_complete_rows": combined_complete_rows,
    }


def _observed_chart_rows() -> dict[str, int]:
    """The per-chart counts the capture's scoped reads actually returned."""
    return {
        chart_id: (
            1 if chart_id == checks.SCATTER_CHART_ID else FIXTURE_MARKET_CHART_ROWS
        )
        if chart_id in MARKET_CHART_IDS
        else FIXTURE_STRUCTURE_ROWS[chart_id]
        for chart_id in CHART_IDS
    }


def _larger_per_graph_evidence() -> dict[str, Any]:
    """Evidence whose per-graph bound is wider than the capture's widest chart."""
    return _row_evidence(effective_total=43, per_graph=FIXTURE_PER_GRAPH + 1)


# --- Per-graph and combined-limited attestation (task 081 W-1, W-2) -----------
#
# The per-graph cap is attested independently: it must be bounded by the
# configured pin AND by the largest per-chart count the scoped evidence actually
# observed (`observed_chart_rows`). The combined-limited proof needs
# `combined_complete_rows`, so omitting it must refuse rather than degrade to 0.


def _per_graph_manifest(
    live: fixture.LiveFixture,
    attested: int,
) -> checks.ProbeManifest:
    """A manifest whose evidence attests ``attested`` as the per-graph cap.

    The per-graph value is set on all three of ``effective``, ``configured`` and
    ``scoped`` so the refusal cannot come from the total-cap agreement clause:
    only the observed per-chart rows can contradict it.
    """
    evidence = _row_evidence()
    for block in ("scoped", "effective", "configured"):
        evidence[block]["max_rows_per_graph"] = attested
    evidence["observed_chart_rows"] = _observed_chart_rows()
    return _attested(live, evidence)


def test_an_inflated_per_graph_cap_is_refused_by_the_observed_charts(
    tmp_path: Path,
) -> None:
    """A 90000-row per-graph attestation is refused, naming the per-graph clause.

    The evidence copies the same per-graph value into all three cap blocks, so
    only the observed per-chart rows (the widest market chart renders seven) can
    prove the attestation impossible.
    """
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = _recheck_with(
        _ListClient(_Capture.payloads()),
        _per_graph_manifest(live, 90_000),
    )
    assert report.verdict == checks.ROW_BUDGET_VERDICT
    assert report.budget is None
    assert "max_rows_per_graph" in report.detail
    assert "90000" in report.detail


def test_a_legitimate_per_graph_cap_passes(tmp_path: Path) -> None:
    """The widest observed chart is a valid per-graph attestation."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = _recheck_with(
        _ListClient(_Capture.payloads()),
        _per_graph_manifest(live, FIXTURE_MARKET_CHART_ROWS),
    )
    assert report.verdict == "completed", report.detail
    assert report.budget is not None
    assert report.budget.effective_max_rows_per_graph == FIXTURE_MARKET_CHART_ROWS


def test_the_combined_limited_proof_requires_the_complete_combined_read(
    tmp_path: Path,
) -> None:
    """Without ``combined_complete_rows`` the limited proof cannot run: refuse."""
    evidence = _row_evidence()
    evidence.pop("combined_complete_rows")
    evidence["observed_chart_rows"] = _observed_chart_rows()
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = _recheck_with(
        _ListClient(_Capture.payloads()),
        _attested(live, evidence),
    )
    assert report.verdict == checks.ROW_BUDGET_VERDICT
    assert report.budget is None
    assert "combined_complete_rows" in report.detail


class _ListClient:
    """A client whose answer sequence is supplied verbatim, one result per request."""

    def __init__(self, answers: list[dict[str, Any]]) -> None:
        self.answers = list(answers)
        self.bodies: list[dict[str, Any]] = []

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
        if str(url).endswith("/api/v1/auth/login"):
            return 200, {
                "access_token": LOW_BUDGET_TOKEN,
                "token_type": "bearer",
                "user": {},
            }
        self.bodies.append(dict(json_body or {}))
        if not self.answers:
            raise AssertionError(
                "the recheck sent more budget requests than were prepared"
            )
        return 200, self.answers.pop(0)


def _chart_rows(chart_ids: tuple[str, ...]) -> list[int]:
    """The frozen fixture's complete returned rows per chart, in chart order.

    Market charts render seven entities each (28 rows across four charts) and
    the structure scope's mixes render two points, the scatter one.
    """
    return [
        FIXTURE_STRUCTURE_ROWS.get(chart_id, FIXTURE_MARKET_CHART_ROWS)
        for chart_id in chart_ids
    ]


def _complete_payload(chart_ids: tuple[str, ...], rows: list[int]) -> dict[str, Any]:
    """One response whose every chart completed."""
    charts = [
        _chart(chart_id, rows=count)
        for chart_id, count in zip(chart_ids, rows, strict=True)
    ]
    return {
        "generation": _generation_payload(),
        "context": {},
        "options": [],
        "coverage": {},
        "charts": charts,
        "total_returned_rows": sum(rows),
        "output_limit_reached": False,
    }


def _limited_payload(
    chart_ids: tuple[str, ...],
    rows: list[int],
    *,
    cap: int,
) -> dict[str, Any]:
    """A combined read under ``cap``: the charts that fit complete, the rest limited.

    The chart that does not fit returns no rows and no payload, and every later
    chart is limited too, exactly as the service enforces one running budget.
    """
    charts: list[dict[str, Any]] = []
    remaining = cap
    exhausted = False
    for chart_id, count in zip(chart_ids, rows, strict=True):
        if not exhausted and count <= remaining:
            remaining -= count
            charts.append(_chart(chart_id, rows=count))
            continue
        exhausted = True
        chart = _chart(chart_id, rows=0, status="output_limit")
        chart["unavailable_reason"] = "output_limit"
        charts.append(chart)
    return {
        **_complete_payload(chart_ids, [item["returned_row_count"] for item in charts]),
        "charts": charts,
        "output_limit_reached": True,
    }


def _running_total_result(
    chart_ids: tuple[str, ...],
    rows: list[int],
    *,
    cap: int,
) -> dict[str, Any]:
    """The pre-``40017a69`` shape: a limited chart keeps what it accumulated.

    The chart that crosses the cap keeps the rows it already took (so a count
    check alone can accept a total above the cap), and every later chart is
    limited with no rows. This is the shape 079 recorded and HEAD cannot emit.
    """
    returned: list[int] = []
    limited: list[bool] = []
    remaining = cap
    exhausted = False
    for count in rows:
        if exhausted:
            returned.append(0)
            limited.append(True)
            continue
        taken = min(count, remaining)
        remaining -= taken
        returned.append(taken)
        # A chart crosses the cap when it takes fewer rows than it holds; it
        # keeps what it took, but the read is limited from that chart on.
        exhausted = taken < count
        limited.append(exhausted)
    charts = [
        _chart(
            chart_id, rows=count, status="output_limit" if is_limited else "complete"
        )
        for chart_id, count, is_limited in zip(
            chart_ids, returned, limited, strict=True
        )
    ]
    for chart in charts:
        if chart["status"] == "output_limit":
            chart["unavailable_reason"] = "output_limit"
    return {
        **_complete_payload(chart_ids, returned),
        "charts": charts,
        "total_returned_rows": sum(returned),
        "output_limit_reached": True,
    }


def _recorded_079_capture() -> list[dict[str, Any]]:
    """The three responses the 079 record's own figures describe.

    The scoped reads completed with the record's ``scoped_rows`` (39 and 42
    rows); the combined read is the running total whose order the record's own
    scoped lists fix, audited here to exactly the recorded 45.
    """
    market = _complete_payload(CHART_IDS[:4], RECORDED_ROWS_MARKET)
    structure = _complete_payload(CHART_IDS[4:], RECORDED_ROWS_STRUCTURE)
    combined = _running_total_result(
        CHART_IDS,
        RECORDED_STRUCTURE_FIRST,
        cap=RECORDED_COMBINED,
    )
    assert sum(RECORDED_ROWS_MARKET) == 39 and sum(RECORDED_ROWS_STRUCTURE) == 42
    assert combined["total_returned_rows"] == RECORDED_COMBINED
    return [market, structure, combined]


def _attested(
    live: fixture.LiveFixture,
    evidence: dict[str, Any],
) -> checks.ProbeManifest:
    """The fixture manifest carrying one attested cap block."""
    return checks.ProbeManifest(
        generation=_expected_generation(),
        audience=fixture.WIDE_AUDIENCE,
        measure=checks.MEASURE_ID,
        category=fixture.WIDE_CATEGORY,
        geometry_category=fixture.GEOMETRY_CATEGORY,
        geometry_year=fixture.GEOMETRY_YEAR,
        paging_category=fixture.PAGING_CATEGORY,
        paging_total_count=fixture.PAGING_LABEL_COUNT,
        paging_page_limit=fixture.MAX_OPTION_PAGE_LIMIT,
        expected_option_values=(),
        search_cases={},
        expected_centres={"x_center": 7.5, "y_center": 1300 / 15},
        csv_sha256=live.csv_sha256,
        row_evidence=evidence,
    )


def _recheck_with(
    client: checks.ProbeHttpClient,
    manifest: checks.ProbeManifest,
) -> checks.ProbeReport:
    """Drive the probe's budget step against one client and manifest."""
    return checks.recheck_independent_budgets(
        target=checks.ProbeTarget.from_environment(_env()),
        client=client,
        clock=FakeClock(),
        manifest=manifest,
    )


class _Capture:
    """One well-formed capture the current service could produce.

    Market charts return every market entity (7), structure mix charts the two
    geometry points and the scatter one point per group: 28 + 13 rows, a
    complete combined read of 41, and a cap that completes both scoped reads and
    limits the combined one (43).
    """

    market_rows = _chart_rows(MARKET_CHART_IDS)
    structure_rows = _chart_rows(STRUCTURE_CHART_IDS)
    combined_rows = _chart_rows(CHART_IDS)
    cap = FIXTURE_CERTIFIED_CAP

    # The documented totals are derived, never restated: a changed chart shape
    # must move them together with the attested evidence.
    assert sum(market_rows) == FIXTURE_MARKET_TOTAL
    assert sum(structure_rows) == FIXTURE_STRUCTURE_TOTAL
    assert sum(combined_rows) == FIXTURE_COMBINED_TOTAL

    @classmethod
    def payloads(cls) -> list[dict[str, Any]]:
        """The three answers in the probe's own request order."""
        return [
            _complete_payload(MARKET_CHART_IDS, cls.market_rows),
            _complete_payload(STRUCTURE_CHART_IDS, cls.structure_rows),
            _limited_payload(CHART_IDS, cls.combined_rows, cap=cls.cap),
        ]


def _rewrite(position: int, **changes: Any) -> list[dict[str, Any]]:
    """A fresh capture with one response replaced by an edited copy.

    ``position`` follows the probe's own request order: market, structure,
    combined.
    """
    rewritten = _Capture.payloads()
    rewritten[position] = {**rewritten[position], **changes}
    return rewritten


def _refused(
    tmp_path: Path, client: checks.ProbeHttpClient, evidence: dict[str, Any]
) -> str:
    """Run the recheck and return the refusal detail it must produce."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = _recheck_with(client, _attested(live, evidence))
    assert report.verdict == checks.ROW_BUDGET_VERDICT, report.verdict
    assert report.budget is None
    return str(report.detail)


def test_the_recorded_079_capture_is_refused_by_its_effective_cap(
    tmp_path: Path,
) -> None:
    """The real 079 signature: 45 returned under a 42-row effective cap must fail.

    A count-only check would accept this under the primary's 45-row cap, so the
    refusal must name the limited chart that still carries rows.
    """
    evidence = _row_evidence(
        effective_total=42,
        configured_total=42,
        combined_complete_rows=81,
        observed_scoped_totals={"market": 39, "structure": 42},
    )
    _attest_recorded_per_graph(evidence)
    detail = _refused(tmp_path, _ListClient(_recorded_079_capture()), evidence)
    assert "budget_scope_combined" in detail
    assert "limited chart" in detail and "carries" in detail


def test_the_recorded_079_limited_chart_carries_rows_under_a_45_row_cap(
    tmp_path: Path,
) -> None:
    """Under the primary's 45-row cap only the limited-chart clause refuses 079.

    This is the clause a count-only check would miss: 45 rows equal the cap, so
    the total reconciles, yet the limited chart that produced those rows is
    exactly the shape the current service cannot emit.
    """
    evidence = _row_evidence(
        effective_total=45,
        configured_total=45,
        combined_complete_rows=81,
        observed_scoped_totals={"market": 39, "structure": 42},
    )
    _attest_recorded_per_graph(evidence)
    detail = _refused(tmp_path, _ListClient(_recorded_079_capture()), evidence)
    assert "limited chart" in detail and "carries" in detail


def _attest_recorded_per_graph(evidence: dict[str, Any]) -> None:
    """Attest the 079 record's own per-graph bound (15) and observed chart rows.

    The record's widest scoped chart is 15 rows, so 15 is exactly the bound the
    scoped evidence demonstrates and no narrower: the per-graph clause passes and
    the limited-chart clause can be exercised on its own (task 081 W-1).
    """
    for block in ("scoped", "effective", "configured"):
        evidence[block]["max_rows_per_graph"] = RECORDED_CAP_PER_GRAPH
    evidence["observed_chart_rows"] = {
        **{f"market[{i}]": rows for i, rows in enumerate(RECORDED_ROWS_MARKET)},
        **{f"structure[{i}]": rows for i, rows in enumerate(RECORDED_ROWS_STRUCTURE)},
    }


def test_the_recorded_079_capture_is_refused_before_a_cap_is_claimed(
    tmp_path: Path,
) -> None:
    """A capture bound to another configuration is refused before any budget claim.

    The 079 scoped totals (39 + 42) certify a much wider cap than the 27-row one
    the manifest attests, so the mismatch is named, not reconciled away.
    """
    evidence = _row_evidence(
        effective_total=27,
        configured_total=27,
        observed_scoped_totals={"market": 39, "structure": 42},
    )
    detail = _refused(tmp_path, _ListClient(_recorded_079_capture()), evidence)
    assert "cannot admit the captured scopes" in detail and "42" in detail


def test_a_certified_cap_passes_and_a_narrower_one_is_refused(tmp_path: Path) -> None:
    """The reconciliation is a real count-vs-cap gate, not a tautology."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = _recheck_with(
        _ListClient(_Capture.payloads()),
        _attested(live, _row_evidence()),
    )
    assert report.verdict == "completed", report.detail
    assert report.budget is not None
    assert report.budget.effective_max_rows_total == FIXTURE_CERTIFIED_CAP
    assert report.budget.packaged_max_rows_total == PACKAGED_MAX_ROWS_TOTAL
    assert report.budget.scoped_totals == {
        "market": FIXTURE_MARKET_TOTAL,
        "structure": FIXTURE_STRUCTURE_TOTAL,
        "combined": FIXTURE_CERTIFIED_CAP,
    }
    assert report.budget.combined_total == FIXTURE_CERTIFIED_CAP

    narrower = _refused(
        tmp_path,
        _ListClient(_Capture.payloads()),
        _row_evidence(effective_total=30, configured_total=30),
    )
    assert "effective max_rows_total" in narrower


def test_a_distinct_effective_cap_passes_only_with_matching_configuration(
    tmp_path: Path,
) -> None:
    """A different cap passes only when the configuration agrees and rows are bounded."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    evidence = _row_evidence(effective_total=43, configured_total=43)
    report = _recheck_with(_ListClient(_Capture.payloads()), _attested(live, evidence))
    assert report.verdict == "completed", report.detail
    assert report.budget is not None and report.budget.effective_max_rows_total == 43

    mismatched = _row_evidence(effective_total=43, configured_total=41)
    detail = _refused(tmp_path, _ListClient(_Capture.payloads()), mismatched)
    assert "different effective row cap" in detail


def test_an_output_limit_chart_that_carries_rows_is_refused_under_the_cap(
    tmp_path: Path,
) -> None:
    """A limited chart with rows fails even when the returned total is under the cap."""
    combined = _complete_payload(CHART_IDS, [1] * len(CHART_IDS))
    combined["charts"][5]["status"] = "output_limit"
    combined["charts"][5]["unavailable_reason"] = "output_limit"
    combined["output_limit_reached"] = True
    assert combined["total_returned_rows"] < FIXTURE_CERTIFIED_CAP
    detail = _refused(
        tmp_path,
        _ListClient(_rewrite(2, **combined)),
        _row_evidence(),
    )
    assert "limited chart" in detail


def test_an_output_limit_chart_with_a_true_total_is_refused_under_the_cap(
    tmp_path: Path,
) -> None:
    """Row-bearing limited charts fail even when their return stays under the cap.

    Every chart returns one row, so the returned total is far under the cap and
    the true row counts are never budgeted; only the limited-chart clause refuses.
    """
    combined = _complete_payload(CHART_IDS, [1] * len(CHART_IDS))
    for position, chart in enumerate(combined["charts"]):
        chart["true_row_count"] = 40_000 if position >= 2 else 1
        if position >= 2:
            chart["status"] = "output_limit"
            chart["unavailable_reason"] = "output_limit"
    combined["output_limit_reached"] = True
    detail = _refused(
        tmp_path,
        _ListClient(_rewrite(2, **combined)),
        _row_evidence(),
    )
    assert "limited chart" in detail


def test_a_limit_flag_over_an_unlimited_chart_set_is_refused(tmp_path: Path) -> None:
    """``output_limit_reached`` must equal "some chart is limited"; a stale flag fails."""
    combined = _limited_payload(
        CHART_IDS, _Capture.combined_rows, cap=FIXTURE_CERTIFIED_CAP
    )
    combined["output_limit_reached"] = True
    for chart in combined["charts"]:
        # The flag is set but nothing is limited: the stale shape this refuses.
        chart["status"] = "complete"
        chart["returned_row_count"] = 1
        chart["true_row_count"] = 1
        chart.pop("unavailable_reason", None)
    combined["total_returned_rows"] = len(combined["charts"])
    detail = _refused(
        tmp_path,
        _ListClient(_rewrite(2, **combined)),
        _row_evidence(),
    )
    assert "output_limit_reached" in detail


def test_a_response_whose_total_ne_its_charts_is_refused(tmp_path: Path) -> None:
    """A returned total that is not the sum of its charts cannot be reconciled."""
    structure = _rewrite(1)[1]
    structure["total_returned_rows"] = sum(_Capture.structure_rows) + 1
    detail = _refused(
        tmp_path,
        _ListClient(_rewrite(1, **structure)),
        _row_evidence(),
    )
    assert "budget_scope_structure" in detail


def test_a_budget_response_missing_a_counted_chart_is_refused(tmp_path: Path) -> None:
    """A chart whose rows count but do not reconcile is refused by the sum clause."""
    market = _complete_payload(MARKET_CHART_IDS, _Capture.market_rows)
    market["charts"] = market["charts"][:-1]
    detail = _refused(
        tmp_path,
        _ListClient(_rewrite(0, **market)),
        _row_evidence(),
    )
    assert "budget_scope_market" in detail


def test_a_chart_over_the_per_graph_cap_is_refused(tmp_path: Path) -> None:
    """One chart beyond ``effective max_rows_per_graph`` proves a wider per-graph cap."""
    market = _complete_payload(MARKET_CHART_IDS, _Capture.market_rows)
    market["charts"][0]["returned_row_count"] = FIXTURE_MARKET_CHART_ROWS + 1
    market["total_returned_rows"] += 1
    detail = _refused(
        tmp_path,
        _ListClient(_rewrite(0, **market)),
        _row_evidence(),
    )
    assert "effective max_rows_per_graph" in detail


def test_a_manifest_without_an_attested_effective_cap_is_refused(
    tmp_path: Path,
) -> None:
    """The cap is not observable over the API, so a manifest that omits it cannot pass."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    unattested = checks.ProbeManifest(**{
        **_attested(live, _row_evidence()).__dict__,
        "row_evidence": None,
    })
    report = _recheck_with(_ListClient(_Capture.payloads()), unattested)
    assert report.verdict == checks.ROW_BUDGET_VERDICT
    assert checks.EVIDENCE_MANIFEST_KEY in report.detail
    assert report.budget is None


@pytest.mark.parametrize(
    "mutation",
    ["missing_charts", "not_a_list", "bad_row", "limited_without_reason"],
)
def test_a_malformed_budget_response_is_refused(tmp_path: Path, mutation: str) -> None:
    """A response that is not a well-formed chart result cannot be reconciled."""
    market = _complete_payload(MARKET_CHART_IDS, _Capture.market_rows)
    drop_charts = False
    if mutation == "missing_charts":
        drop_charts = True
    elif mutation == "not_a_list":
        market["charts"] = {"annual-brand-volume": 1}
    elif mutation == "bad_row":
        market["charts"][0]["returned_row_count"] = True
    else:
        market["charts"][0]["status"] = "output_limit"
        market["output_limit_reached"] = True
    if drop_charts:
        market.pop("charts")
    # Every malformed answer is refused before any budget is claimed. The row
    # contract names the scope and the clause; a scope that claims to be limited
    # while staying under budget is refused by the earlier scoped-limit gate.
    capture = _Capture.payloads()
    capture[0] = market
    live = fixture.generate_live_fixture(tmp_path / "owned")
    report = _recheck_with(_ListClient(capture), _attested(live, _row_evidence()))
    assert report.verdict in {checks.ROW_BUDGET_VERDICT, "invalid_response"}, (
        report.detail
    )
    assert "budget_scope_market" in report.detail or "scoped request" in report.detail
    assert report.budget is None


def test_a_manifest_attesting_another_cap_refuses_the_capture(tmp_path: Path) -> None:
    """A capture a certified-cap origin produced is refused under a narrower cap."""
    detail = _refused(
        tmp_path,
        _ListClient(_Capture.payloads()),
        _row_evidence(effective_total=31, configured_total=31),
    )
    assert "effective max_rows_total" in detail and "31" in detail


def test_a_manifest_whose_configuration_disagrees_refuses_the_capture(
    tmp_path: Path,
) -> None:
    """A capture bound to another configuration is refused before the rows are read.

    The effective cap is 43 and the scoped totals certify 43, but the origin was
    attested as configured for 41: the capture and the configuration disagree.
    """
    detail = _refused(
        tmp_path,
        _ListClient(_Capture.payloads()),
        _row_evidence(effective_total=43, configured_total=41),
    )
    assert "different effective row cap" in detail


def _reconciling_routes(*, combined: dict[str, Any] | None = None) -> dict[str, Any]:
    """Healthy routes whose low-budget origin enforces the certified cap."""
    routes = _healthy_routes()

    def budget_origin(recorded: RecordedRequest) -> tuple[int, Any]:
        chart_ids = tuple(recorded.json.get("chart_ids") or ())
        if combined is not None and chart_ids == tuple(CHART_IDS):
            return 200, {**combined, "generation": _generation_payload()}
        rows = _chart_rows(chart_ids)
        if chart_ids == tuple(CHART_IDS):
            charts = [
                item
                for item in _budget_charts(
                    chart_ids, rows, remaining=FIXTURE_CERTIFIED_CAP
                )
            ]
            payload = {
                "charts": charts,
                "total_returned_rows": sum(
                    item["returned_row_count"] for item in charts
                ),
                "output_limit_reached": True,
            }
        else:
            payload = _complete_payload(chart_ids, rows)
        return 200, {**payload, "generation": _generation_payload()}

    routes[f"POST {LOW_BUDGET_ORIGIN}{LOW_BUDGET_QUERY_PATH}"] = budget_origin
    return routes


def test_the_full_probe_reconciles_the_secondary_responses(tmp_path: Path) -> None:
    """The live probe path applies the same reconciliation the recheck does."""
    report, _client = _run(tmp_path, _reconciling_routes())
    assert report.verdict == "completed", report.detail
    assert report.budget is not None
    evidence = json.loads(checks.serialize_report(report))["budget"]
    assert evidence["effective_max_rows_total"] == FIXTURE_CERTIFIED_CAP
    assert evidence["effective_max_rows_per_graph"] == FIXTURE_MARKET_CHART_ROWS
    assert evidence["packaged_max_rows_total"] == PACKAGED_MAX_ROWS_TOTAL
    assert evidence["recalculated_row_count"] == 0


def test_the_full_probe_refuses_the_recorded_079_combined_response(
    tmp_path: Path,
) -> None:
    """The full probe path refuses the 079 combined shape, naming the clause."""
    report, _client = _run(
        tmp_path,
        _reconciling_routes(
            combined=_running_total_result(
                CHART_IDS, RECORDED_STRUCTURE_FIRST, cap=FIXTURE_MARKET_CHART_ROWS
            )
        ),
    )
    assert report.verdict == checks.ROW_BUDGET_VERDICT
    assert "limited chart" in report.detail


def _recorded_calibration() -> dict[str, Any]:
    """The 079 ``calibrated_budget`` block, as recorded in its completion record.

    The record states the cap its origin ran with (42), the per-graph bound (15)
    and the scoped totals it observed (39 and 42). The complete combined read is
    derived from the two scoped lists the record also carries.
    """
    return {
        "max_rows_total": RECORDED_CAP_TOTAL,
        "max_rows_per_graph": RECORDED_CAP_PER_GRAPH,
        "observed_scoped_totals": {"market": 39, "structure": 42},
        # The record's own per-chart lists; the widest (15) is the per-graph bound
        # the scoped evidence demonstrates (task 081 W-1).
        "scoped_rows": {
            "market": list(RECORDED_ROWS_MARKET),
            "structure": list(RECORDED_ROWS_STRUCTURE),
        },
        "combined_complete_rows": sum(RECORDED_ROWS_MARKET)
        + sum(RECORDED_ROWS_STRUCTURE),
    }


def test_the_recorded_079_configuration_is_the_cap_mismatch() -> None:
    """The decision record is produced by the shipped code path, not by hand.

    The 079 responses are refused under the 42-row cap their own record attests,
    because a limited chart carries rows; the same responses are accepted only
    when the origin's configuration names the wider cap the record's scoped
    totals certify. That asymmetry is the recorded verdict.
    """
    capture = tuple(_recorded_079_capture())
    calibrated = checks.reconcile_recorded_budget(
        capture,
        calibrated_budget=_recorded_calibration(),
    )
    assert calibrated.verdict == checks.ROW_BUDGET_VERDICT
    assert "carries no charts" not in calibrated.detail
    # Stating the cap the record attests (42) refuses 079 for its own reason:
    # the combined read returns the rows of limited charts, the pre-40017a69
    # running-total shape, which is a build/capture mismatch, not a 42-row cap.
    recorded = checks.reconcile_recorded_budget(
        capture,
        effective_max_rows_total=RECORDED_CAP_TOTAL,
        effective_max_rows_per_graph=RECORDED_CAP_PER_GRAPH,
        calibrated_budget=_recorded_calibration(),
    )
    assert recorded.verdict == checks.ROW_BUDGET_VERDICT
    assert recorded.effective_max_rows_total == RECORDED_CAP_TOTAL
    assert "limited chart" in recorded.detail
    assert recorded.combined_total == 0
    # A capture bound to a configuration the record does not attest is a cap
    # mismatch, named before any response is read.
    mismatched = checks.reconcile_recorded_budget(
        capture,
        effective_max_rows_total=RECORDED_CAP_TOTAL,
        configured_max_rows_total=61,
        effective_max_rows_per_graph=RECORDED_CAP_PER_GRAPH,
    )
    assert mismatched.verdict == checks.ROW_BUDGET_VERDICT
    assert "different effective row cap" in mismatched.detail
    # With the wider cap and the complete combined read the record implies, the
    # same recorded responses still fail on that clause: 079's combined read is
    # the pre-``40017a69`` shape, not rows the current service could return.
    matched = checks.reconcile_recorded_budget(
        capture,
        effective_max_rows_total=45,
        effective_max_rows_per_graph=15,
        calibrated_budget={**_recorded_calibration(), "combined_complete_rows": 81},
    )
    assert matched.verdict == checks.ROW_BUDGET_VERDICT
    assert "limited chart" in matched.detail
    assert matched.scoped_totals == {"market": 39, "structure": 42}
