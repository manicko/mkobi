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
from uuid import UUID

import pytest

from tests.dashboard_packages import theiss_v2_live_checks as checks
from tests.dashboard_packages import theiss_v2_live_fixture as fixture

# --- Fixture identities ------------------------------------------------------

DASHBOARD_ID = UUID("11111111-1111-4111-8111-111111111111")
LOW_BUDGET_ID = UUID("22222222-2222-4222-8222-222222222222")
V1_ID = UUID("33333333-3333-4333-8333-333333333333")
BATCH_ID = UUID("44444444-4444-4444-8444-444444444444")
MEMBER_ID = UUID("55555555-5555-4555-8555-555555555555")
TOKEN = "eyJprobe.token.value"
BASE_URL = "http://127.0.0.1:8002"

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


class FakeHttpClient:
    """Record every request and answer from an exact-match route table.

    ``routes`` maps ``"<METHOD> <path>"`` to either a JSON payload, a
    ``(status, payload)`` pair, or a callable receiving the request.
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
    ) -> tuple[int, Any]:
        parts = urlsplit(url)
        recorded = RecordedRequest(
            method=method,
            url=url,
            path=parts.path,
            query=parse_qs(parts.query),
            headers=dict(headers),
            json=json_body,
            files=files,
        )
        self.requests.append(recorded)
        key = f"{method} {parts.path}"
        if key not in self.routes:
            raise AssertionError(f"unexpected request {key}")
        handler = self.routes[key]
        if callable(handler):
            handler = handler(recorded)
        if isinstance(handler, tuple):
            return handler[0], handler[1]
        return 200, handler

    def requests_to(self, method: str, path: str) -> list[RecordedRequest]:
        return [request for request in self.requests if request.method == method and request.path == path]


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
    }
    values.update(overrides)
    return values


def _expected_generation(revision: int = 1) -> checks.ExpectedGeneration:
    return checks.ExpectedGeneration(
        published_revision=revision, reset_epoch=0, definition_revision=1,
        fingerprint=f"fingerprint-{revision}",
    )


def _bound_manifest(live: fixture.LiveFixture) -> bytes:
    """The 002 manifest bound to the generation this fake target publishes."""
    return checks.mark_probe_generation(live.manifest_bytes, _expected_generation())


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
                {"group": {"kind": "brand", "value": "Pilot", "id": "brand:Pilot", "label": "Pilot"},
                 "total_rating": 500.0, "observed_weeks": 5, "aww": 100.0},
                {"group": {"kind": "brand", "value": "Second", "id": "brand:Second", "label": "Second"},
                 "total_rating": 800.0, "observed_weeks": 10, "aww": 80.0},
            ],
            "x_center": {"value": 7.5},
            "y_center": {"value": 1300 / 15},
        }
    return payload


def _option_page(recorded: RecordedRequest) -> list[dict[str, Any]]:
    """The option page a fake target would return for the first requested control."""
    control = recorded.json["options"][0]
    search = control.get("search")
    if search is not None:
        labels = fixture.literal_search(_paging_labels(), search)
        limit = int(control.get("limit", 100))
        return [{
            "control_id": control["control_id"], "total_count": len(labels),
            "offset": 0, "limit": limit,
            "values": [{"value": label, "label": label} for label in labels[:limit]],
        }]
    if control["control_id"] == checks.CATEGORY_CONTROL_ID:
        labels = sorted({row.category for row in fixture.all_rows()})
        return [{
            "control_id": control["control_id"], "total_count": len(labels),
            "offset": 0, "limit": int(control.get("limit", 100)),
            "values": [{"value": label, "label": label} for label in labels],
        }]
    labels = _paging_labels()
    offset = int(control.get("offset", 0))
    limit = int(control.get("limit", 100))
    page = labels[offset:offset + limit]
    return [{
        "control_id": control["control_id"], "total_count": len(labels),
        "offset": offset, "limit": limit,
        "values": [{"value": label, "label": label} for label in page],
    }]


def _paging_labels() -> list[str]:
    labels = [f"Paging Label {index:03d}" for index in range(1, 199)]
    return sorted([*labels, *fixture.ESCAPED_LABELS, "OTHERS"])


def _query_response(recorded: RecordedRequest, *, chart_status: str = "complete") -> dict[str, Any]:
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
        "options": _option_page(recorded) if body.get("options") else [],
        "coverage": {},
        "total_returned_rows": len(chart_ids),
        "output_limit_reached": chart_status == "output_limit",
    }
    if body.get("entity_scope") is not None:
        response["entity_scope"] = body["entity_scope"]
    return response


def _query_route(recorded: RecordedRequest, *, chart_status: str = "complete") -> tuple[int, Any]:
    """Answer a query the way the real route does, including the 409 conflict."""
    payload = _query_response(recorded, chart_status=chart_status)
    return (409 if payload.get("status") == 409 else 200), payload


def _low_budget_route(recorded: RecordedRequest) -> tuple[int, Any]:
    """The low-budget target: two scopes of different categories still fit."""
    # The combined body carries the market category only, so the chart set alone
    # decides which response the budget produces.
    return _query_route(recorded, chart_status="output_limit"
                        if len(recorded.json.get("chart_ids") or ()) == len(CHART_IDS) else "complete")


def _batch_status(
    *, status: str, warning_revision: int | None, result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "id": str(BATCH_ID), "dashboard_id": str(DASHBOARD_ID), "generation": 1,
        "status": status,
        "members": [{
            "id": str(MEMBER_ID), "ordinal": 0, "filename": fixture.CSV_NAME,
            "extension": "csv", "status": "completed", "counts": None, "error": None,
        }],
        "uploaded_members": 1, "prepared_members": 1, "progress": 100,
        "warning_revision": warning_revision, "incoming_dates": [],
        "cleanup_status": "completed", "cleanup_error": None, "error": None,
        "result": result, "delivery_uncertain": False,
    }


def _published_payload(*, warning_revision: int | None = 0) -> dict[str, Any]:
    return _batch_status(
        status="completed", warning_revision=warning_revision,
        result={"counts": {"source_rows": 1, "eligible_rows": 1,
                           "excluded_rows": 0, "aggregate_rows": 1},
                "published_revision": 1, "incoming_dates": []},
    )


BATCH_PATH = f"/api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches/{BATCH_ID}"


class _BatchState:
    """The fake batch's phase, advanced by the load call like the real lifecycle."""

    def __init__(self, *, phase: str = "awaiting_confirmation") -> None:
        self.phase = phase

    def status(self) -> dict[str, Any]:
        if self.phase == "awaiting_confirmation":
            return _batch_status(status="awaiting_confirmation", warning_revision=0)
        return _published_payload()

    def load(self, _: RecordedRequest) -> tuple[int, Any]:
        self.phase = "completed"
        return 202, self.status()


def _healthy_routes() -> dict[str, Any]:
    batch = _BatchState()
    routes: dict[str, Any] = {
        "POST /api/v1/auth/login": {"access_token": TOKEN, "token_type": "bearer", "user": {}},
        "POST /api/v1/dashboards/packages/theiss/apply": {
            "dashboard_id": str(DASHBOARD_ID), "definition_revision": 1,
            "published_revision": None, "reset_epoch": 0,
            "fingerprint": "fingerprint-1", "data_contract_fingerprint": "data-fingerprint-1",
        },
        f"POST /api/v1/dashboards/{DASHBOARD_ID}/ingestion-batches": (201, {
            **_batch_status(status="admitting", warning_revision=None),
            "uploaded_members": 0, "prepared_members": 0, "progress": 0,
            "members": [{
                "id": str(MEMBER_ID), "ordinal": 0, "filename": fixture.CSV_NAME,
                "extension": "csv", "status": "declared", "counts": None, "error": None,
            }],
        }),
        f"PUT {BATCH_PATH}/members/{MEMBER_ID}": _batch_status(
            status="awaiting_confirmation", warning_revision=0),
        f"POST {BATCH_PATH}/finalize": (202, _batch_status(
            status="awaiting_confirmation", warning_revision=0)),
        f"POST {BATCH_PATH}/load": batch.load,
        f"GET {BATCH_PATH}": lambda _: batch.status(),
        f"POST {DASHBOARD_QUERY_PATH}": _query_route,
        f"POST {LOW_BUDGET_QUERY_PATH}": _low_budget_route,
        f"POST {V1_QUERY_PATH}": _query_route,
    }
    return routes


def _run(
    tmp_path: Path, routes: dict[str, Any] | None = None, *,
    clock: FakeClock | None = None, timeout: float = 5.0,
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
        checks.ProbeTarget.from_environment(_env(MKOBI_DV2_BASE_URL="https://bidb.example.com"))
    assert "isolated" in str(caught.value)


def test_manifest_without_a_published_generation_is_refused(tmp_path: Path) -> None:
    """The probe cannot certify a target whose generation is unknown."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    with pytest.raises(checks.ProbeConfigurationError) as caught:
        checks.load_manifest_bytes(live.manifest_bytes)
    assert "published_revision" in str(caught.value)


# --- Request construction and auth ------------------------------------------


def test_every_request_carries_the_bearer_header(tmp_path: Path) -> None:
    """Public routes are authenticated; only the login request may be anonymous."""
    report, client = _run(tmp_path)
    assert report.verdict == "completed"
    login = client.requests_to("POST", "/api/v1/auth/login")
    assert len(login) == 1
    assert "Authorization" not in login[0].headers
    assert login[0].json == {"email": "probe@example.com", "password": "ProbePass123!"}
    for request in client.requests:
        if request is login[0]:
            continue
        assert request.headers.get("Authorization") == f"Bearer {TOKEN}", request.path


def _scoped_chart_requests(client: FakeHttpClient) -> list[RecordedRequest]:
    """The positive scoped chart probes of the main target (market, structure, combined)."""
    return [
        request for request in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if request.json.get("chart_ids")
        and "entity_scope" in request.json
        and (request.json.get("expected_generation") or {}).get("published_revision") == 1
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


def test_options_only_request_omits_audience_and_charts(tmp_path: Path) -> None:
    """Discovery is an options-only request: no charts and no audience."""
    _, client = _run(tmp_path)
    discovery = [r for r in client.requests_to("POST", DASHBOARD_QUERY_PATH) if r.json.get("options")]
    assert discovery, "the probe must discover options"
    for recorded in discovery:
        assert recorded.json["chart_ids"] == []
        assert "audience" not in recorded.json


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
    assert any(control["limit"] == fixture.MAX_OPTION_PAGE_LIMIT for control in controls)
    assert any(control["offset"] == fixture.MAX_OPTION_PAGE_LIMIT for control in controls)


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
        r for r in client.requests_to("POST", DASHBOARD_QUERY_PATH)
        if (r.json.get("expected_generation") or {}).get("published_revision") == 2
    ]
    assert len(stale) == 1
    assert _chart_request(stale[0])["chart_ids"] == list(MARKET_CHART_IDS)


# --- Deterministic terminal exits -------------------------------------------


def test_transport_failure_yields_a_synthetic_verdict(tmp_path: Path) -> None:
    """A dropped connection ends the probe with evidence, not an exception."""

    class BrokenClient(FakeHttpClient):
        def fetch(self, method, url, *, headers, json_body=None, files=None, timeout):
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
    assert "connection refused" in report.detail
    assert report.steps == ()
    json.loads(checks.serialize_report(report))


def test_deadline_expiry_yields_a_synthetic_verdict(tmp_path: Path) -> None:
    """A target that never answers terminates at the deadline, deterministically."""

    class SlowClient(FakeHttpClient):
        def __init__(self, clock: FakeClock) -> None:
            super().__init__({})
            self.clock = clock

        def fetch(self, method, url, *, headers, json_body=None, files=None, timeout):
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
    routes[f"GET {BATCH_PATH}"] = _batch_status(status="preparing", warning_revision=None)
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
        "scoped_scopes_complete": True, "combined_output_limit": True,
    }


def test_unresolved_overlap_warning_refuses_the_run(tmp_path: Path) -> None:
    """A load that leaves an unresolved overlap warning is refused, never ignored."""
    routes = _healthy_routes()
    routes[f"POST {BATCH_PATH}/load"] = (202, _published_payload(warning_revision=None))
    report, client = _run(tmp_path, routes)
    assert report.verdict == "overlap_unresolved"
    assert not client.requests_to("POST", DASHBOARD_QUERY_PATH)


def test_missing_finalize_warning_revision_refuses_the_load(tmp_path: Path) -> None:
    """A finalize without a resolved warning revision never reaches load."""
    routes = _healthy_routes()
    routes[f"POST {BATCH_PATH}/finalize"] = (202, _batch_status(
        status="awaiting_confirmation", warning_revision=None))
    report, client = _run(tmp_path, routes)
    assert report.verdict == "overlap_unresolved"
    assert not client.requests_to("POST", f"{BATCH_PATH}/load")


def test_failed_batch_is_a_synthetic_verdict(tmp_path: Path) -> None:
    """A failed ingestion batch ends the run with its own verdict."""
    routes = _healthy_routes()
    routes[f"GET {BATCH_PATH}"] = _batch_status(status="failed", warning_revision=None)
    report, client = _run(tmp_path, routes)
    assert report.verdict == "batch_failed"
    assert not client.requests_to("POST", DASHBOARD_QUERY_PATH)


def test_combined_budget_is_limited_while_both_scopes_complete(tmp_path: Path) -> None:
    """The low-budget target limits only the combined request."""
    def low_budget(recorded: RecordedRequest) -> tuple[int, Any]:
        combined = set(recorded.json.get("chart_ids") or ())
        if combined >= set(CHART_IDS):
            return 200, _query_response(recorded, chart_status="output_limit")
        return 200, _query_response(recorded)

    routes = _healthy_routes()
    routes[f"POST {LOW_BUDGET_QUERY_PATH}"] = low_budget
    report, client = _run(tmp_path, routes)
    assert report.verdict == "completed"
    assert report.budget == checks.BudgetEvidence(
        scoped_scopes_complete=True, combined_output_limit=True)
    combined = client.requests_to("POST", LOW_BUDGET_QUERY_PATH)
    assert [len(r.json["chart_ids"]) for r in combined] == [4, 7, 11]


def test_a_scoped_request_hitting_the_low_budget_is_refused(tmp_path: Path) -> None:
    """If a single scoped request is output-limited, the budget check fails loudly."""
    routes = _healthy_routes()
    routes[f"POST {LOW_BUDGET_QUERY_PATH}"] = lambda request: (
        200, _query_response(request, chart_status="output_limit"))
    report, _ = _run(tmp_path, routes)
    assert report.verdict == "invalid_response"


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
    tmp_path: Path, caplog: pytest.LogCaptureFixture,
) -> None:
    """Logs may carry statuses; they never carry a password or a token."""
    live = fixture.generate_live_fixture(tmp_path / "owned")
    with caplog.at_level(logging.DEBUG, logger="tests.dashboard_packages.theiss_v2_live_checks"):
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
    assert TOKEN not in caplog.text
    assert caplog.records, "the probe must log its terminal verdict"