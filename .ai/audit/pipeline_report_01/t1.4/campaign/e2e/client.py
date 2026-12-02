"""Headless end-to-end client for the managed-import pipeline.

Drives the production HTTP contract only: login, package apply, batch create,
member upload, finalize, status poll, the managed ``package-query`` read and the
legacy ``data/aggregated`` read. It measures with its own clock, from outside the
production code, and writes ``client.json`` into ``E2E_OUT``.

It asserts nothing about timings. Every artifact it writes is reachable from the
repository: the runner and this file live under
``.ai/audit/pipeline_report_01/t1.4/campaign/e2e/``.
"""

import json
import os
import time
from pathlib import Path

import httpx

BASE = os.environ["E2E_BASE_URL"].rstrip("/")
MEMBERS = [item for item in os.environ["E2E_MEMBERS"].split(",") if item]
OUT = Path(os.environ["E2E_OUT"])
EMAIL = os.environ["ADMIN_USERNAME"]
PASSWORD = os.environ["ADMIN_PASSWORD"]
POLL_DEADLINE = float(os.environ.get("E2E_POLL_DEADLINE", "2400"))
POLL_INTERVAL = float(os.environ.get("E2E_POLL_INTERVAL", "2"))
READ_TIMEOUT = float(os.environ.get("E2E_READ_TIMEOUT", "600"))

marks: dict[str, float] = {}


def mark(name: str) -> None:
    marks[name] = time.perf_counter()


def expect(response: httpx.Response, label: str) -> httpx.Response:
    if response.status_code >= 400:
        raise SystemExit(f"{label} failed: {response.status_code} {response.text[:800]}")
    return response


def phases() -> dict[str, float]:
    ordered = ["start", *[k for k in marks if k != "start"], "end"]
    pairs = [
        (ordered[i], ordered[i + 1])
        for i in range(len(ordered) - 1)
        if ordered[i + 1] in marks and ordered[i] in marks
    ]
    return {
        f"{earlier}->{later}": round(marks[later] - marks[earlier], 3)
        for earlier, later in pairs
    }


document: dict[str, object] = {"members": [Path(item).name for item in MEMBERS]}
client = httpx.Client(base_url=BASE, timeout=httpx.Timeout(180.0, connect=30.0))

# One login per session: the harness authenticates once and passes the token in
# `E2E_ACCESS_TOKEN`, so an A/B of six runs makes one login rather than six. The
# app rate-limits logins, and a 429 mid-campaign invalidates a repetition. A 401
# is still handled by the poll loop below as a *refresh*, which is the only
# re-authentication this client performs.
SESSION_TOKEN = os.environ.get("E2E_ACCESS_TOKEN", "").strip()

mark("start")
if SESSION_TOKEN:
    headers = {"Authorization": f"Bearer {SESSION_TOKEN}"}
    mark("logged_in")
else:
    login = expect(
        client.post("/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}),
        "login",
    )
    token = login.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    mark("logged_in")

APPLY_BODY: dict[str, object] = {}
applied = expect(
    client.post(
        "/api/v1/dashboards/packages/theiss/apply",
        json={"name": f"E2E {os.environ['E2E_RUN_TAG']}"},
        headers=headers,
    ),
    "package apply",
)
APPLY_BODY = applied.json()
dashboard_id = APPLY_BODY["dashboard_id"]
mark("package_applied")

created = expect(
    client.post(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches",
        json={
            "members": [
                {"filename": f"member{index}.csv.gz", "extension": "csv.gz"}
                for index in range(len(MEMBERS))
            ]
        },
        headers=headers,
    ),
    "batch create",
)
batch = created.json()
batch_id = batch["id"]
member_ids = [member["id"] for member in batch["members"]]
mark("batch_created")

uploads = []
for index, (member_id, path) in enumerate(zip(member_ids, MEMBERS, strict=True)):
    payload = Path(path).read_bytes()
    upload = expect(
        client.put(
            f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}"
            f"/members/{member_id}",
            files={"file": (f"member{index}.csv.gz", payload, "application/gzip")},
            headers=headers,
        ),
        f"upload {index}",
    )
    uploads.append(
        {
            "member": index,
            "bytes": len(payload),
            "state": upload.json()["members"][index]["status"],
        }
    )
mark("members_uploaded")

expect(
    client.post(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/finalize",
        headers=headers,
    ),
    "finalize",
)
mark("finalized")

first_seen: dict[str, float] = {}
final_status = None
deadline = time.perf_counter() + POLL_DEADLINE
polls = 0
reauthentications = 0
first_401_seconds: float | None = None
while time.perf_counter() < deadline:
    polls += 1
    status = client.get(
        f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}",
        headers=headers,
    )
    if status.status_code == 401:
        # The access token lives 15 minutes, which is shorter than a publication
        # window at this scale. A headless client must re-authenticate mid-batch;
        # that is recorded, not hidden.
        if first_401_seconds is None:
            first_401_seconds = round(time.perf_counter() - marks["logged_in"], 3)
        reauthentications += 1
        renewed = expect(
            client.post(
                "/api/v1/auth/login", json={"email": EMAIL, "password": PASSWORD}
            ),
            "re-login",
        )
        headers["Authorization"] = f"Bearer {renewed.json()['access_token']}"
        status = client.get(
            f"/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}",
            headers=headers,
        )
    payload = expect(status, "status").json()
    label = payload["status"]
    if label not in first_seen:
        first_seen[label] = round(time.perf_counter() - marks["finalized"], 3)
    if label in ("completed", "failed", "awaiting_confirmation", "cancelled"):
        final_status = payload
        break
    time.sleep(POLL_INTERVAL)
mark("status_settled")

# 1) The managed read path a UI calls: option discovery, then every chart.
managed: dict[str, object] = {}
started = time.perf_counter()


def post_query(body: dict[str, object], label: str) -> dict[str, object]:
    response = client.post(
        f"/api/v1/dashboards/{dashboard_id}/package-query",
        json=body,
        headers=headers,
        timeout=httpx.Timeout(READ_TIMEOUT),
    )
    entry: dict[str, object] = {
        "request": body,
        "http_status": response.status_code,
        "elapsed_s": round(time.perf_counter() - started, 3),
    }
    if response.status_code == 200:
        payload = response.json()
        entry["chart_count"] = len(payload.get("charts") or [])
        entry["chart_codes"] = [chart.get("code") for chart in payload.get("charts") or []]
        entry["option_pages"] = len(payload.get("options") or [])
        entry["total_returned_rows"] = payload.get("total_returned_rows")
        entry["output_limit_reached"] = payload.get("output_limit_reached")
        entry["generation"] = payload.get("generation")
        payload["_entry"] = entry
        return payload
    entry["body"] = response.text[:600]
    payload = {"_entry": entry}
    return payload


# ``audience`` is required for any chart query and this package requires
# ``entity_scope``. The identity of the charts and of the audience control comes
# from the frozen binding returned by the package apply, NOT from a discovery
# query: at 7.1 M rows the empty-request discovery exceeds the managed query's
# 30 s budget and returns 503, so a driver that depends on it can never verify the
# read at production scale. Discovery is kept only as a fallback.
SCOPE = {"dimension_mode": "brand"}


def _binding_facts(applied_body: dict[str, object]) -> dict[str, object]:
    """Chart ids, control ids and the published revision, read from the binding."""
    config = applied_body.get("config") or {}
    binding = (config.get("package_binding") or {}) if isinstance(config, dict) else {}
    runtime = (binding.get("runtime_ids") or {}) if isinstance(binding, dict) else {}
    snapshot = (binding.get("snapshot") or {}) if isinstance(binding, dict) else {}
    # ``runtime_ids.graphs`` maps chart id -> graph id; ``runtime_ids.charts`` is
    # the same set under another name on some packages. Take whichever exists.
    runtime_ids = runtime.get("graphs") or runtime.get("charts") or {}
    charts = sorted(runtime_ids.keys())
    filters = [
        {"id": item.get("id"), "field": item.get("field")}
        for item in (snapshot.get("filters") or [])
        if isinstance(item, dict)
    ]
    state = (config.get("package_data_state") or {}) if isinstance(config, dict) else {}
    return {
        "chart_ids": charts,
        "filters": filters,
        "published_revision": state.get("published_revision"),
        "binding_present": bool(binding),
    }


# The apply response carries no ``config``; the dashboard read does, and that is
# where the frozen binding (chart ids, control ids, published revision) lives.
try:
    dashboard_body = client.get(
        f"/api/v1/dashboards/{dashboard_id}", headers=headers
    ).json()
    if not isinstance(dashboard_body, dict):
        dashboard_body = {}
except Exception as exc:  # noqa: BLE001 - recorded, never fatal
    dashboard_body = {"_error": repr(exc)}
facts = _binding_facts(dashboard_body if dashboard_body.get("config") else APPLY_BODY)
audience_control = next(
    (
        item["id"]
        for item in facts["filters"]
        if isinstance(item, dict)
        and (
            str(item.get("field") or "").lower() == "audience"
            or "audience" in str(item.get("id") or "").lower()
        )
    ),
    None,
)
discovery: dict[str, object] = {}
controls: list[object] = [item.get("id") for item in facts["filters"]]
if not audience_control:
    # Fallback only: the empty-request discovery.
    discovery = post_query({"chart_ids": [], "entity_scope": SCOPE}, "discover")
    discovered = [
        item.get("control_id")
        for item in (discovery.get("context") or {}).get("controls", [])
    ]
    controls = controls or discovered
    audience_control = next(
        (control for control in discovered if control and "audience" in control.lower()),
        None,
    )
audience_values: list[str] = []
options_entry: dict[str, object] | None = None
if audience_control:
    page = post_query(
        {
            "chart_ids": [],
            "entity_scope": SCOPE,
            "options": [{"control_id": audience_control}],
        },
        "options",
    )
    options_entry = page.get("_entry")
    for option_page in page.get("options") or []:
        for value in option_page.get("values") or []:
            candidate = value.get("value")
            if isinstance(candidate, str):
                audience_values.append(candidate)
charts_payload: dict[str, object] = {}
chart_groups: list[dict[str, object]] = []
returned_codes: list[str] = []
if audience_values:
    audience = "Adults" if "Adults" in audience_values else audience_values[0]
    # At most four charts per request. The reference proof against the same image
    # (sequential-query-proof.json) served 11 charts as 4 + 7 in 16.888 s and
    # 22.431 s; one request for all 11 exceeds the managed query's 30 s budget and
    # returns 503 at 7.1 M rows. The grouping is therefore part of the contract,
    # not an optimisation.
    ids = list(facts["chart_ids"])
    for start in range(0, len(ids), 4):
        group = ids[start : start + 4]
        page = post_query(
            {
                "chart_ids": group,
                "audience": audience,
                "entity_scope": SCOPE,
            },
            f"charts[{start}:{start + len(group)}]",
        )
        entry = page.get("_entry") or {}
        chart_groups.append(
            {
                "chart_ids": group,
                "http_status": entry.get("http_status"),
                "elapsed_s": entry.get("elapsed_s"),
                "chart_count": entry.get("chart_count"),
                "generation": entry.get("generation"),
                "body": entry.get("body"),
            }
        )
        for code in entry.get("chart_codes") or []:
            if code:
                returned_codes.append(str(code))
        if start == 0:
            charts_payload = page
managed = {
    "option_controls": controls,
    "audience_control": audience_control,
    "audience_values": audience_values[:12],
    "chart_ids_requested": facts["chart_ids"],
    "binding_present": facts["binding_present"],
    "published_revision": facts["published_revision"],
    "discovery": discovery.get("_entry"),
    "options": options_entry,
    "chart_groups": chart_groups,
    "chart_codes_returned": returned_codes,
    "charts": charts_payload.get("_entry"),
}
mark("package_query")

# 2) The legacy unmanaged read: recorded because it is the endpoint that fails.
legacy: dict[str, object] = {}
started = time.perf_counter()
try:
    read = client.get(
        "/api/v1/data/aggregated",
        params={"dashboard_id": dashboard_id},
        headers=headers,
        timeout=httpx.Timeout(120),
    )
    legacy = {
        "http_status": read.status_code,
        "elapsed_s": round(time.perf_counter() - started, 3),
    }
    if read.status_code == 200:
        body = read.json()
        legacy.update({"total_rows": body.get("total_rows")})
    else:
        legacy["body"] = read.text[:400]
except httpx.HTTPError as exc:  # pragma: no cover - reported, never hidden
    legacy = {"error": repr(exc), "elapsed_s": round(time.perf_counter() - started, 3)}
mark("legacy_read")
mark("end")

document.update(
    {
        "run_tag": os.environ.get("E2E_RUN_TAG"),
        "dashboard_id": dashboard_id,
        "batch_id": batch_id,
        "uploads": uploads,
        "polls": polls,
        "reauthentications": reauthentications,
        "first_401_seconds_after_login": first_401_seconds,
        "status_first_seen_seconds_after_finalize": first_seen,
        "final_status": None if final_status is None else final_status["status"],
        "progress": None if final_status is None else final_status.get("progress"),
        "result": None if final_status is None else final_status.get("result"),
        "error": None if final_status is None else final_status.get("error"),
        "package_query": managed,
        "legacy_aggregated_read": legacy,
        "phases_seconds": phases(),
    }
)
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "client.json").write_text(json.dumps(document, indent=2, sort_keys=True))
print(
    json.dumps(
        {
            "final_status": document["final_status"],
            "aggregate_rows": (document["result"] or {}).get("counts", {}).get("aggregate_rows"),
            "package_query_charts": (managed.get("charts") or {}).get("chart_count"),
            "package_query_status": (managed.get("charts") or {}).get("http_status"),
            "legacy_status": legacy.get("http_status"),
            "phases_seconds": document["phases_seconds"],
        },
        indent=2,
    )
)
