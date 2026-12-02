# 191 — The legacy aggregate response for managed dashboards

**Type:** contract decision (research only; no production change authorised or made).
**Author:** DeepSeek V4.1 Flash, research subagent — 2026-12-01.
**Task:** `.ai/tasks/todo/191-decide-managed-coverage-legacy-response.yaml` (left in `todo/`, untouched).
**Source defect:** `.ai/research/189-dashboard-read-app-oom.md` §9.4; review `.ai/tmp/validate-189.md`.
**Predecessor:** task 190 (`1f93cbde`, closed by `d2de8fcc`) bounded the read path.

**Pinned revision:** `d2de8fcc449c0bca4b9455359dec217f2521072e` (working tree; `git status` clean for `src/`, `tests/`, `docs/`, `.ai/plans/` — see §9).
**Execution identity:** host interpreter `.venv\Scripts\python.exe` 3.14.0, SQLAlchemy 2.0.50, FastAPI 0.136.3, Pydantic 2.13. Database: `postgres:18-bookworm@sha256:3725f4e2…f6650` from `docker/docker-compose.test.yml:32`. No application image was built or run; the app was driven in-process through `httpx.ASGITransport` against the shipped `mkobi.main.app` (the method the playbook itself records at `docs/99-reference/agent-verification-playbook.md:940-947`).
**Scratch:** `.ai/tmp/191-evidence/{repro.py,run.log,result.json}` (gitignored). Nothing else was written.

---

## 0. Verdict in one paragraph

**Recommend option B: an explicit, typed refusal, `409 Conflict`, `application/problem+json`, new code
`DASHBOARD_PACKAGE_QUERY_REQUIRED`, raised after the access/filters/graph-ownership checks and before any
`aggregated_data` statement, whose `detail` and `details` name
`POST /api/v1/dashboards/{dashboard_id}/package-query`.** The legacy route already cannot serve a managed
dashboard — not because of a bug in one field, but because its whole response is a flat scalar projection of
retained aggregate rows, while a managed chart is a server-calculated result (folding, ratios, AWW, population)
that the legacy body has no field for. Option A would manufacture a 200 that looks renderable and is not, on the
largest datasets, for a caller no shipped client makes. The current 404 is also simply the wrong report: it says
"Requested data not found" for a dashboard that exists and is readable, and it is produced by catching a Pydantic
`ValidationError` in a generic `except ValueError`. The refusal costs at most one indexed `dashboards.config`
scalar read (that projection is already issued on this path), adds no rows, and preserves every pinned
access-control and cross-dashboard behaviour. The **strongest argument
against it** is in §6.

---

## 1. Reproduction

### 1.1 Fixture

Built from the shipped code paths, not hand-written schema:

1. Scratch database `bidb_test_191` created by `DatabaseStarter.recreate_test_database()` (drops/creates, then
   applies Alembic `000000000000 → …0003`).
2. One admin actor seeded, then the **real Theiss package applied** through
   `DashboardPackageService.apply("theiss", DashboardPackageApplyRequest(), db)` — the production activation
   path, not a fixture shortcut.

| Identity | Value |
| --- | --- |
| managed `dashboard_id` | `b70ec7de-35c6-4398-ba2d-a64af293dbb3` |
| `binding.package_key` | `theiss` |
| `binding.version` | `2.0.0` |
| `binding.processor_version` | `2` |
| `binding.definition_revision` | **`1`** (the "revision 1" the task names) |
| graphs provisioned | **11** (`bar` ×10, `scatter` ×1) |
| rows seeded | **33** (3 per graph) |
| rows carrying `__mkobi_coverage` | **33 / 33** |
| rows carrying ≥1 JSON `null` measure | **11** (one per graph) |

The seeded rows use the exact shapes `package_batch.aggregate_record` writes
(`src/mkobi/data/processing/package_batch.py:883-902`): `metrics` holds the declared measures (a real `float`
or JSON `null`) **plus** `metrics["__mkobi_coverage"] = _stored_coverage(...)`, whose shape was validated against
the production model `AggregateCoverage` (`src/mkobi/models/ingestion_batch.py:364-409`) on every row. Three row
kinds per graph: fully observed value, unobserved (`null`) measure, observed **zero** (`0.0`).

Controls:

| Control | Identity | Rows |
| --- | --- | --- |
| unmanaged dashboard | `97b18236-a5df-41ab-b4fd-2b81af8efea7` | 3 scalar rows, no reserved key |
| unmanaged dashboard with a `null` dimension | `0cda4489-623f-4783-a884-88e270a45d2d` | 1 row, `dims={"category": null}` |

### 1.2 Both legacy forms, exactly

Executed in-process against the real app with a real DB session and the authenticated actor's identity:

| # | Request | Status | Content-Type | Elapsed | Body |
| --- | --- | --- | --- | --- | --- |
| 1 | `GET /api/v1/data/aggregated?dashboard_id=<managed>` | **404** | `application/problem+json` | 0.067 s | `{"type":"https://api.mkobi.com/errors/not_found","title":"Resource not found","status":404,"detail":"Requested data not found","code":"NOT_FOUND","details":null}` |
| 2 | `GET …?dashboard_id=<managed>&graph_id=<own graph>` | **404** | `application/problem+json` | 0.058 s | identical body |
| 3 | `GET …?dashboard_id=<unmanaged control>` | 200 | `application/json` | 0.038 s | 384 B, 3 rows |
| 4 | `GET …?dashboard_id=<unmanaged>&graph_id=<own>` | 200 | `application/json` | 0.041 s | 384 B, 1 graph |
| 5 | `GET …?dashboard_id=<managed>&graph_id=<foreign graph>` | **404** | `application/problem+json` | 0.036 s | `code":"GRAPH_NOT_FOUND"` |
| 6 | `GET …?dashboard_id=<unmanaged null-dim>&` | **404** | `application/problem+json` | 0.050 s | `code":"NOT_FOUND"`, `detail":"Requested data not found"` |
| 7 | `GET …?dashboard_id=<managed>&graph_id=<random uuid>` | **404** | `application/problem+json` | 0.036 s | `code":"GRAPH_NOT_FOUND"` |

Rows 5 and 7 prove the legitimate graph errors already stay `GRAPH_NOT_FOUND`; row 6 is the finding in §1.4.

### 1.3 The exact validation failure and the code path that turns it into 404

Server log (`.ai/tmp/191-evidence/run.log`, warning from `mkobi.api.routes.data`), row 1:

```
Error getting data: 21 validation errors for GraphDataResponse
data.0.__mkobi_coverage.int    Input should be a valid integer [type=int_type,
    input_value={'pairs': {}, 'measures':…}}, 'eligible_facts': 1}, input_type=dict]
data.0.__mkobi_coverage.float  Input should be a valid number  [type=float_type, …]
data.0.__mkobi_coverage.str    Input should be a valid string  [type=string_type, …]
data.1.RtgPerSum.int           Input should be a valid integer [type=int_type, input_value=None, input_type=NoneType]
…
```

21 errors = 3 rows × 3 union branches for the coverage `dict`, plus 4 null measures × 3 branches in row 1. The
row-by-row probe (`.ai/tmp/191-evidence/run.log` STEP 5) isolates the two causes:

| Row shape | Response model |
| --- | --- |
| observed value + coverage object | **rejected** — `["data",0,"__mkobi_coverage",{int,float,str}]` `Input should be a valid …`, `input_type=dict` |
| `null` measure + coverage object | **rejected** — coverage, plus `["data",0,"RtgPerSum",{int,float,str}]` with `input_value=None` |
| observed **zero** + coverage object | **rejected** on coverage only — `0.0` is accepted by all three union branches |
| coverage removed, `null` measure kept | **rejected** — `["data",0,"RtgPerSum",…]`, `input_value=None` |
| coverage removed, no null | **accepted** |

Path:

1. `DataService.get_bounded_aggregated_data` builds `preview=[{**record.dims, **record.metrics}]` —
   the reserved key and any `null` are carried into the flat row (`src/mkobi/services/data_service.py:296-311`).
2. `_flatten_points` extends `data` with those dicts unchanged (`src/mkobi/api/routes/data.py:47-56`).
3. `GraphDataResponse.data` is `list[dict[str, int | float | str]]` — a closed scalar union
   (`src/mkobi/models/data.py:660`). A `dict` value and a `None` value both fail it.
4. The model is constructed **inside** the per-graph loop (`src/mkobi/api/routes/data.py:324-338`) and in the
   single-graph branch (`:272-290`). It raises `pydantic.ValidationError`.
5. `except ValueError` catches it (Pydantic's `ValidationError` subclasses `ValueError`) and raises
   `AppException(code=ErrorCode.NOT_FOUND, detail="Requested data not found")`
   (`src/mkobi/api/routes/data.py:356-361`).

Consequence for cost: the dashboard-wide form read **one** graph's bounded page (`count=3, limit=2000` in the
log) and one count before failing; the graph-specific form read its one bounded page. Neither reached the rest.

### 1.4 Correction to the stated cause

The task's phrasing — "rejects the internal `__mkobi_coverage` object **and nullable measures**" — is right but
too narrow in one direction and too narrow in another:

- **Wider than "measures":** the union rejects **any JSON `null` value in the merged row**, dimension or measure.
  Row 6 above is an *unmanaged* dashboard — no coverage object anywhere — whose only row has
  `dims={"category": null}`, and it answers the same 404 `NOT_FOUND`. The documented storage rule is exactly that
  a missing dimension value is stored as JSON `null` (`docs/03-processing/processing-api.md:464`), so this is a
  pre-existing defect independent of managed data, not a managed artefact. **Neither option in this task fixes
  it** (see §7, residual R1).
- **Narrower than "null measures" for managed rows:** the failure does **not** need a null at all. A managed row
  with every measure observed still fails on the reserved key alone. The null is a second, independent trigger.

So the defect is: *the legacy response model is a closed scalar projection, and the stored row is a
sparse JSONB object with one reserved nested key.* The managed writer guarantees both violations on every row
(`package_batch.py:898-901`: `metrics[COVERAGE_KEY] = _stored_coverage(...)` for **every** record).

### 1.5 What a *success* would have to look like, and what "truthful" means

Per row, the stored object is `dims` (7–8 keys: `date, audience, category, advertiser, brand, source_channel`,
plus a chart-specific key) + the four declared measures + `__mkobi_coverage`.

Coverage lives **only** in `metrics["__mkobi_coverage"]` (`COVERAGE_KEY`, `models/ingestion_batch.py:22`), and its
contract is (`models/ingestion_batch.py:364-384`):

| Field | Meaning |
| --- | --- |
| `eligible_facts: int \| null` | source facts behind the row; `null` = not stated (a row that predates coverage), never `0` |
| `measures[m].observed: int \| null` | facts that carried a numeric value for measure `m` |
| `pairs["<raw>__<standard>"].{joint_observed, raw_sum, standard_sum}` | joint observation and the sums reduced over jointly observed facts; sums withheld (`null`) when the joint count is missing |

Truthfulness rules a successful legacy row would have to honour:

1. **Observed zero is a value.** `0.0` with `observed > 0` is a real zero and must be emitted as `0.0`, never as
   `null`. The managed API states the rule: "a value that was unavailable is never reported as a zero"
   (`src/mkobi/models/dashboard_query.py:375-376`).
2. **Absent is `null`, and `null` is not zero.** An unobserved measure must stay `null` (or the row must carry
   its count), so a client can distinguish "0 impressions" from "no observation".
3. **Population is not recoverable from the value.** Dropping coverage keeps (1) and (2) but loses the
   denominator: no client can say "0 of 12 facts observed", because `eligible_facts`/`observed` are nowhere else
   in the legacy body. This is the substantive difference between "the row is honest" and "the payload is
   truthful": the managed chart result carries exactly that evidence as `metric_coverage`
   (`models/dashboard_query.py:389-418`), and the legacy schema has no field for it.
4. **The row is not the chart.** Managed rows are per published aggregate row; the managed service applies
   allowlisted filters, display-group folding, additive reductions and share/ratio/AWW/population arithmetic
   (`docs/02-dashboards/dashboards-managed-query-api.md:29-46`). The legacy route serialises the rows. A
   successful legacy body would therefore be a *plausible-looking* series that is not the managed chart.

---

## 2. The documented contract as it stands

### 2.1 The legacy endpoint

`docs/03-processing/processing-api.md:398-421`:

> **Get Aggregated Data** … **Path** `/api/v1/data/aggregated` … **Query params** `dashboard_id`, `graph_id`,
> `filters` …
> `graph_id` … The graph must belong to `dashboard_id`: a `graph_id` for another dashboard's graph is reported as
> `404 GRAPH_NOT_FOUND`, so access to one dashboard cannot read another's graph.

`docs/03-processing/processing-api.md:423-456`:

> The response is an `AggregatedDataResponse`: a **list of graphs**, each carrying its own rows, its served column
> names, its layout and its row counts, plus two dashboard-level counts. …
> **`data` rows are flat and merged.** A row is one dict holding the record's dimension keys and its metric keys
> **in the same object** … When a dimension and a measure share a name the metric value wins, because the merge is
> `{**dims, **metrics}`.

Row values are `int | float | str` (`src/mkobi/models/data.py:660`). **There is no coverage field anywhere in the
legacy schema, and no `null` in the row value union.** The documented 200 body is a scalar projection.

### 2.2 The 404 semantics that *are* documented

- `docs/03-processing/processing-api.md:420` — a foreign `graph_id` is `404 GRAPH_NOT_FOUND`.
- `docs/08-security/access-control.md:116` — the same rule, as an access-control property.
- The route's own docstring: "`AppException 404`: If dashboard or graph not found."
  (`src/mkobi/api/routes/data.py:151-157`).
- `docs/08-security/error-format.md` and `docs/11-guides/extend-filters.md:59` document 403/404/422 for this route.

**Nothing documents `404 NOT_FOUND "Requested data not found"` for a dashboard that exists.** That body is the
generic catch of a `ValueError`; it is an undocumented answer, and it collides with the documented
"dashboard or graph not found" reading.

### 2.3 Managed dashboards are documented to use another read

`docs/02-dashboards/dashboards-managed-query-api.md:22-25` (Purpose):

> The managed package-query surface for dashboards bound to a packaged definition … A dashboard with no
> `package_binding` uses the legacy aggregate read documented in [Dashboards API → Data Access
> Pattern](dashboards-api.md#data-access-pattern).

`docs/02-dashboards/dashboards-managed-query-api.md:40-46` (Endpoint):

> An activated `dashboard.config.package_binding` **selects this server-calculated API instead of the legacy
> `GET /data/aggregated` read**. … SQL applies allowlisted filters, display-group folding, and additive
> reductions; the service calculates shares, duration-family ratios, AWW, and population means from bounded,
> complete typed inputs.

`docs/02-dashboards/dashboards-api.md:500-507`:

> An activated `dashboard.config.package_binding` selects the server-calculated
> `POST /api/v1/dashboards/{dashboard_id}/package-query` API instead of the legacy `GET /data/aggregated` read.

`docs/02-dashboards/dashboards-api.md:608-611` (Data Access Pattern):

> **This section describes unmanaged dashboards**; managed packages use the
> [managed query contract](dashboards-managed-query-api.md).

`docs/99-reference/api-capability-inventory.md:295-299` lists `GET /api/v1/data/aggregated` as `DQ` with
`AggregatedDataResponse` and names its verifying tests (all unmanaged). The managed operation is listed
separately at `:233`.

**Reading of the documented contract:** "managed ⇒ package-query" is asserted in prose three times, but the
legacy endpoint's own contract never says what it *does* when asked for a managed dashboard. Today it answers an
undocumented 404 generated by a validation error. That gap is the thing task 191 must close, and closing it is
exactly "documented owner + status + body".

### 2.4 The client contract

`docs/02-dashboards/dashboards-api.md:642-645`:

> The dashboard view issues **one** request for the whole dashboard with `graph_id` **absent** — there is no
> per-graph fan-out (`DP-13-A`). The `graph_id` parameter remains accepted by the endpoint but the client never
> sends it; each chart reads its own graph out of the single bounded response.

`docs/07-frontend/pages.md:151`: "`dashboard_id`, `filters` (optional) — the client **omits** `graph_id`".

---

## 3. Actual callers

### 3.1 Shipped UI — the legacy route is mounted for unmanaged dashboards only

| File | Evidence |
| --- | --- |
| `frontend/src/features/dashboards/ui/DashboardView.tsx:13-20,43,54` | "The legacy aggregate/static-filter pipeline is therefore never mounted for a managed dashboard"; a present `package_binding` routes to `ManagedDashboardView`, otherwise `UnmanagedDashboardView`. |
| `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx:141` | `useAggregatedData(id || '', filters)` — **two arguments**; `graphId` is not passed. |
| `frontend/src/features/dashboards/api/dashboardApi.ts:156-164` | The only HTTP call site: `axios.get('/data/aggregated', { params })`. |
| `frontend/src/features/dashboards/api/dashboardApi.ts:226-245` | `useAggregatedData(dashboardId, filters?, graphId?)`. The third parameter exists but has **no production caller**. |
| `frontend/src/features/dashboards/__tests__/dashboardApi.queryKey.test.tsx:106` | The only `useAggregatedData(…, graphId)` call in the repo — a cache-key unit test. |
| `frontend/src/shared/types/api.types.ts:212-216` | `data: Data[]`, a react-plotly trace union; no coverage concept. |

**Conclusion:** the shipped UI calls the dashboard-wide form and only for unmanaged dashboards. It never sends
`graph_id`. No shipped UI path can observe either the 404 or a hypothetical 200 for a managed dashboard.

### 3.2 Tests and scripts

- Both request forms are exercised only by **unmanaged** fixtures:
  `tests/test_data_endpoint.py:19-101` (200 for both forms), `tests/test_aggregated_read_path.py:444-462`
  (graph form), `tests/test_aggregate_row_caps.py`, `tests/test_filter_payload_bounds.py`,
  `tests/test_collection_route_bounds.py:33`, `tests/test_e2e_upload.py:238,388`.
- Access/cross-dashboard behaviour is pinned: `tests/test_aggregated_read_path.py:921-1007` — legitimate pair is
  200, a graph of another dashboard is `404 GRAPH_NOT_FOUND`, a caller without access to the named dashboard is
  403 and **not** `GRAPH_NOT_FOUND`; `tests/test_refusal_code_normalisation.py:175-179` — 403
  `PERMISSION_DENIED`.
- **No test creates a managed dashboard and calls `/data/aggregated`.** A repo-wide search for
  `data/aggregated` finds no file under `tests/dashboard_packages/`; the only producers of `__mkobi_coverage`
  rows are `tests/dashboard_packages/query_fixtures.py:153-201`, and they feed the managed query service, not
  this route. So **no test pins the managed 404**; a refusal would not require deleting an assertion, only
  adding one.
- **No script calls the endpoint.** `.ai`, `Makefile.ps1`, `scripts/`, docs recipes: the only non-test, non-UI
  references are documentation (`docs/…`, §2). The verification playbook's step table
  (`docs/99-reference/agent-verification-playbook.md:364-370`) and its smoke record (`:949-963`) use a dashboard
  the driver itself created with `POST /dashboards/` — i.e. unmanaged.

### 3.3 Who could tolerate what

| Caller | Dashboard-wide | `graph_id` form | Tolerates coverage dropped? | Tolerates a refusal? |
| --- | --- | --- | --- | --- |
| Shipped UI (unmanaged view) | yes, unmanaged only | no | n/a (never sees managed rows) | yes — never reaches it |
| Sibling of the above for managed dashboards | no — `ManagedDashboardView` uses `POST …/package-query` | no | n/a | yes |
| pytest suite | yes, unmanaged only | yes, unmanaged only | n/a | yes (new test needed) |
| Repo scripts / Makefile / agent recipes | none found | none found | unknown | unknown |
| External consumer (if any) | unprovable from the repo | unprovable | **cannot** be answered honestly | gets a machine-readable remedy |

The repo contains no evidence of an external legacy consumer of managed data. It also cannot prove there is
none; §7 records that limit.

---

## 4. Option A — retain legacy support with a typed public scalar projection

### 4.1 What it must define

1. **Reserved key.** Drop `__mkobi_coverage` from every served row (`_flatten_points` or the service projection).
   It is the only key on a stored row that is not a dimension or a measure; its name is already reserved and
   internal (`COVERAGE_KEY`, `models/ingestion_batch.py:22`). Keeping it internal is the *only* defensible
   spelling: exposing the nested object would require a new public type and would ship internal bookkeeping on
   every row.
2. **Absent vs zero.** Widen the row value union to include `None` —
   `dict[str, int | float | str | None]` — so `null` survives as "not observed" while `0.0` stays a real zero
   (`models/data.py:660`). This is a **public schema change** for all callers, managed or not, and it must be
   applied to `AggregatedDataResponse`'s nested type and the OpenAPI document.
3. **Everything else unchanged:** per-graph `LIMIT max_rows_per_graph`, `max_rows_total` budget, `ORDER BY id`,
   `returned_rows/total_rows/rows_truncated`, `metrics`/`dimensions` first-seen unions, `layout`/`config`,
   `total_rows`/`truncated`.

### 4.2 Compatibility impact

| Consumer | Effect |
| --- | --- |
| Shipped UI (unmanaged) | none in behaviour; the generated type widens. `chartStates.ts:91-114` already treats `null` as absent (`isAbsentValue`) and `0` as present, so the render states stay coherent. |
| Shipped UI (managed) | none — it is not mounted. |
| Tests | none of the pinned bodies change (they contain no `null`), unless a test asserts the exact schema. |
| **Any new caller on a managed dashboard** | starts receiving **200 with raw retained rows**: no display-group folding, no share/ratio/AWW/population arithmetic, `null` measures, `layout` derived from `config["layout"]` (absent on managed graphs — their config has `metrics/orientation/title`, see `result.json`), so the unmanaged converter would fall back to "first served dimension" and draw *something*. |
| OpenAPI/inventory | one published type change; `docs/03-processing/processing-api.md` and `docs/02-dashboards/dashboards-api.md` must document `null` semantics and the dropped key. |

### 4.3 Cost of exposing a successful 20,000-row response (measured)

Response-model cost at a realistic managed row width (7 dims + 4 measures = 11 keys, 4.39 MB of JSON for
19,998 rows across 11 graphs), measured in-process with `tracemalloc`, three runs:

| Metric | Value |
| --- | --- |
| rows | 19,998 (the dashboard-wide budget spread evenly: 1,818 per graph × 11) |
| `GraphDataResponse` × 11 + `AggregatedDataResponse` + `model_dump_json()` | 0.187 s / 0.201 s / 0.196 s |
| one measurement inside the evidence harness (model already warm) | 1.49 s — not reproduced; treated as unexplained variance, not as the cost |
| payload | 4,391,041 B, **219.6 B/row** |
| traced peak (models + JSON string only) | 19.1 MiB |

This is a **lower bound** on the cost of option A's successful arm: it excludes the JSONB→dict construction of
20,000 rows, DB transfer, `JSONResponse` encoding and gzip, and it is CPU on the single event loop. For scale,
task 190 measured the *refused* managed path (one 2,000-row read, then the same 404) at ~0.59 s and 133 MiB anon
peak on the 571,683-row fixture; a successful 20,000-row response must read ten times that and validate 20,000
dicts. Option A therefore makes the largest datasets pay strictly more than the floor 190 established, on the
path 190 exists to bound.

### 4.4 Error semantics under A

- Legitimate missing graph → untouched (`404 GRAPH_NOT_FOUND`, `routes/data.py:213-238`).
- Foreign graph → untouched (`404 GRAPH_NOT_FOUND`).
- No access → untouched (403).
- Managed dashboard → **200**. That is the change, and it is the problem: a foreign graph must not become a
  success (it does not), but the *whole response* becomes a success that misstates the chart.

### 4.5 Why A is not merely "compatibility work"

Dropping coverage is not a lossless projection. It removes `eligible_facts` and `observed`, which are the only
place the payload can say how much of the source a value covers (§1.5). The managed contract exists precisely to
carry that evidence (`docs/02-dashboards/dashboards-managed-query-api.md:29-36`,
`src/mkobi/models/dashboard_query.py:365-418`). A is a *narrower* lie than a 500 but a lie all the same: a chart
that cannot be distinguished from a complete one.

---

## 5. Option B — explicit managed-dashboard refusal pointing at package-query

### 5.1 Contract

**Status:** `409 Conflict`.
**Media type:** `application/problem+json` (RFC 9457, existing handler).
**Error code (new `ErrorCode` member):** `DASHBOARD_PACKAGE_QUERY_REQUIRED`, title
`"Managed dashboard requires package query"`, status map `409`.

```json
{
  "type": "https://api.mkobi.com/errors/dashboard_package_query_required",
  "title": "Managed dashboard requires package query",
  "status": 409,
  "detail": "This dashboard is bound to a package; read it with POST /api/v1/dashboards/{dashboard_id}/package-query",
  "code": "DASHBOARD_PACKAGE_QUERY_REQUIRED",
  "details": {
    "use": {
      "method": "POST",
      "path": "/api/v1/dashboards/{dashboard_id}/package-query",
      "contract": "docs/02-dashboards/dashboards-managed-query-api.md"
    }
  }
}
```

`AppException` already carries a structured `details` dict (`src/mkobi/utils/exceptions.py:173-213`), so the
pointer is machine-readable, not only prose; `detail` is the human sentence.

**Where the check runs (this ordering is part of the contract, not an implementation detail):**

1. dashboard access check — unchanged, first (403);
2. `filters` shape + admissibility — unchanged (422), preserving the route's documented disclosure ordering
   (`routes/data.py:200-206`);
3. when `graph_id` is supplied: graph lookup + ownership — unchanged (`404 GRAPH_NOT_FOUND`), so existence and
   cross-dashboard disclosure answers are identical for managed and unmanaged dashboards;
4. **managed refusal (409)**, decided from `Dashboard.config` only;
5. any `aggregated_data` statement.

Detection must read **one scalar column**, `select(Dashboard.config).where(Dashboard.id == dashboard_id)` and
`package_binding(config) is not None` — the predicate the managed service itself uses
(`src/mkobi/services/dashboard_query_service.py:600`, `src/mkobi/services/managed_dashboard_guard.py:26-31`),
with the projection pattern already established by `ManagedDashboardGuard.readable`
(`managed_dashboard_guard.py:203-219`). Loading the `Dashboard` entity here would fire the `selectin` cascade that
189/190 removed; that must be forbidden in the task text.

**Position of the refusal vs access:** after the access check (so it is not an existence oracle) — same rule as
the existing graph-ownership check (`routes/data.py:220-238`).

### 5.2 Why 409 and not the alternatives

| Candidate | Argument for | Argument against |
| --- | --- | --- |
| **409** (chosen) | RFC 9110: "conflict with the current state of the target resource" — the dashboard *is* package-bound. The codebase's 409 family is exactly "the target's state makes this operation impossible, and the remedy is a different action" (`DASHBOARD_PACKAGE_GENERATION_CONFLICT`, `DASHBOARD_PACKAGE_DATA_INCOMPATIBLE`, `docs/08-security/error-format.md:160-173`). Distinguishable from 404 and 403 by status alone. Non-retryable, actionable. | The codebase's two closest precedents for refusing a managed dashboard on a legacy path use 403 (next row), so this introduces a different status for that situation. A client that treats 409 as "retry after refresh" may refetch once; the detail must say not to. |
| 404 with a distinct code | No new status. | The dashboard exists and the caller may read it. It would be indistinguishable from R1's real 404 *by status*, and it perpetuates "not found" for a resource that was found. |
| 403 `PERMISSION_DENIED` | Two existing precedents refuse a *managed* dashboard on a legacy path this way: `legacy_upload` ("Managed dashboard ingestion is not available through legacy uploads", `managed_dashboard_guard.py:221-232`) and `mutation` ("Use package apply to change managed definitions", `:159-167`). | The actor **does** hold VIEW; the operation is inapplicable, not unauthorised. The frontend's 403 handling surfaces permission messages, and a "re-authenticate/ask for access" remedy is wrong and loops. Both precedents are **write** paths, where "effective permission for this operation" is arguable; a read is not. |
| 422 `VALIDATION_ERROR` | The mirrored precedent: package-query refuses "No activated binding" with 422 (`docs/02-dashboards/dashboards-managed-query-api.md:358`). | 422 means the request entity is unprocessable. This request is well-formed; the target's state is the cause. 422 is already the documented answer for bad filters on this route and must stay unambiguous. |
| 410 Gone | "No longer available". | The *resource* is available; the endpoint is inapplicable. 410 would assert a resource history that does not exist. |

### 5.3 Compatibility impact

| Consumer | Effect |
| --- | --- |
| Shipped UI | none (managed view never calls this route; unmanaged view never gets 409). |
| Tests | none of the pinned 200/404/403 expectations change; 190's recorded AC3 expectation ("the existing 404") becomes historical evidence, not a live assertion (no test asserts it — §3.2). |
| External consumer | 404 → 409 with the same non-2xx family. Both fail today; 409 carries a code and a path. Nothing that worked stops working. |
| Error vocabulary | one new `ErrorCode`; `_ERROR_CODE_STATUS_MAP` and `_ERROR_CODE_TITLE_MAP` must gain it or the import-time guard fails (`tests/test_error_code_vocabulary_guards.py:34-42`). `docs/08-security/error-format.md` and `docs/11-guides/…`/`error-handling-guide.md` tables must list it. |
| OpenAPI | the endpoint gains a documented 409 response; no change to `AggregatedDataResponse`. |

### 5.4 Cost

- **No rows, ever.** On a managed dashboard the route stops before the first `aggregated_data` statement; the
  measured 0.067 / 0.058 s paths become access check + filters + (graph lookup) + one scalar config read.
- **The config read is already on this path — so the marginal cost can be zero.** `DataService` calls
  `self.guard.readable(dashboard_id, db)` before *every* bounded aggregate read (`data_service.py:296`), before
  the dashboard total count (`:319`) and before filter admissibility (`:357`), and `readable` already projects
  exactly `select(Dashboard.config)` (`managed_dashboard_guard.py:203-219`). So a dashboard-wide request on this
  route already issues **13 config reads for 11 graphs** (1 filters + 11 per-graph + 1 total). A route-level
  check placed before the loop refuses a managed dashboard after **at most one** of those reads and removes the
  rest on that path; for an unmanaged dashboard it adds one indexed scalar read. Do **not** fold the refusal
  into `readable` itself: that guard is shared by six other read paths (`data_service.py:253,319,357,440,458` and
  `filter_values_service.py:60`), so the refusal must be a distinct method/predicate. The implementation task
  must measure the unmanaged delta (a warm unmanaged dashboard-wide request is ~0.038 s in this fixture) and
  must not replace the projection with an entity load.
- No change to caps, response models, SQL shape of the read, or schema.

### 5.5 Error-semantics preservation (the acceptance-critical part)

| Case | Before | Under B | Distinguishable? |
| --- | --- | --- | --- |
| Managed dashboard, no `graph_id` | 404 `NOT_FOUND` (misdiagnosed) | **409** `DASHBOARD_PACKAGE_QUERY_REQUIRED` | yes, by status and code |
| Managed dashboard, own `graph_id` | 404 `NOT_FOUND` | **409** | yes |
| Managed dashboard, **foreign** `graph_id` | 404 `GRAPH_NOT_FOUND` | **404 `GRAPH_NOT_FOUND`** (ownership check precedes the refusal) | yes — never a success, never a 500 |
| Managed dashboard, **missing** `graph_id` | 404 `GRAPH_NOT_FOUND` | **404 `GRAPH_NOT_FOUND`** | yes |
| Caller without access | 403 | **403** (access check precedes) | yes |
| Unmanaged dashboard | 200 | **200**, byte-identical | unchanged |
| Unmanaged dashboard with a `null` value | 404 `NOT_FOUND` | **404 `NOT_FOUND`** (R1, §7) | still wrong, unchanged |

---

## 6. Recommendation

**Adopt option B, as specified in §5.**

- **HTTP status:** `409 Conflict`.
- **Body:** RFC 9457 `application/problem+json`:
  `type=https://api.mkobi.com/errors/dashboard_package_query_required`,
  `title="Managed dashboard requires package query"`, `code=DASHBOARD_PACKAGE_QUERY_REQUIRED`,
  `detail="This dashboard is bound to a package; read it with POST /api/v1/dashboards/{dashboard_id}/package-query"`,
  `details={"use": {"method": "POST", "path": "/api/v1/dashboards/{dashboard_id}/package-query", "contract": "docs/02-dashboards/dashboards-managed-query-api.md"}}`.
- **Schema:** no change to `AggregatedDataResponse` or `GraphDataResponse`; one new `ErrorCode` member plus its
  two map entries.
- **Documented owner:** **`docs/03-processing/processing-api.md` § Get Aggregated Data** owns this endpoint's
  request/response/error contract and must state the refusal, its status, its code and the replacement call.
  Two secondary documents must be updated in the same change, because they make the claim the refusal enforces:
  `docs/02-dashboards/dashboards-managed-query-api.md:40-46` ("selects … instead of the legacy read" — add "the
  legacy read answers `409 DASHBOARD_PACKAGE_QUERY_REQUIRED`") and `docs/02-dashboards/dashboards-api.md:500-507`
  (same sentence). `docs/08-security/error-format.md` gains the vocabulary row.

**Why this is the right contract, in one line:** the endpoint's documented success shape cannot express a managed
chart or its coverage, so the only truthful answers are "serve unmanaged data" or "refuse and name the read that
does serve it"; the current third answer — "not found", from a caught `ValidationError` — is neither, and B
replaces it with the second.

**Strongest argument against B.** *It removes the only fallback a legacy consumer could reach.* Today an external
caller that ignores the 404 can still not get data, so nothing is lost — but if such a caller exists and treats
the 404 as "transient", B changes a silent failure into an explicit one and forces it to adopt a POST body with
`audience`, `chart_ids` and (for V2 packages) `entity_scope`, which is not a mechanical migration. If that caller
is real and cannot migrate, the business may prefer A's wrong-but-present rows to a refusal. Two mitigations make
that risk cheap to accept: (i) the refusal's `details.use` gives the exact replacement call, which the 404 never
did; (ii) if such a caller appears, A can be added later as an explicit, separately documented mode without
touching B's default — whereas shipping A now makes the wrong answer the silent default for everyone. The second
strongest argument is the cost of knowing what the target is: at most one extra indexed `dashboards.config`
scalar read per legacy request, on a route that already issues 13 of them for a dashboard-wide request (§5.4). It
is cheap, it is already the shape this codebase uses to read package state, and it is the price of not answering
"not found" for a dashboard that was found.

---

## 7. Tests the eventual implementation must carry

Both legacy request forms, and the cases the task names. Fixtures stay small; no container is needed except the
shared test DB.

1. **Managed, dashboard-wide → 409.** Real package binding (`DashboardPackageService.apply("theiss", …)` or the
   accepted lifecycle helper). `GET /data/aggregated?dashboard_id=<managed>` → `409`, content-type
   `application/problem+json`, `code == "DASHBOARD_PACKAGE_QUERY_REQUIRED"`, `status == 409`,
   `type` ends `/dashboard_package_query_required`, `details.use.method == "POST"`,
   `details.use.path == "/api/v1/dashboards/{dashboard_id}/package-query"`.
2. **Managed, graph-specific → 409.** Same dashboard, its own `graph_id` → the same body.
3. **The refusal precedes every aggregate read.** With the `before_cursor_execute` statement capture pattern
   190 introduced, assert **zero** statements touching `aggregated_data` for both forms (this is the cost
   guarantee, and it must not be satisfied by a handler that reads first and refuses after).
4. **Valid unmanaged behaviour unchanged.** Dashboard-wide and `graph_id` forms on an unmanaged dashboard →
   200, deep-equal body to the pre-change capture (the 190 AC4/AC4b captures are reusable), and **no** 409.
5. **Legitimate missing graph stays distinguishable.** Managed dashboard + random `graph_id` →
   `404 GRAPH_NOT_FOUND`, not 409, not 500.
6. **Foreign graph stays distinguishable.** Managed dashboard + another dashboard's `graph_id` →
   `404 GRAPH_NOT_FOUND`, not 409, not 200, not 500 (extend `tests/test_aggregated_read_path.py:932-949` to a
   managed fixture).
7. **Access control precedes the refusal.** A caller without VIEW on the managed dashboard → `403`
   `PERMISSION_DENIED` (not 409), i.e. the refusal is not an existence/disposition oracle.
8. **Filters keep their documented precedence.** An unevaluable `filters` payload on a managed dashboard → `422`
   (the route's documented ordering), not 409.
9. **Unmanaged null-value behaviour is not silently changed.** Keep the current answer pinned with a comment
   naming R1, so a future fix changes it deliberately rather than by accident.
10. **Vocabulary.** `tests/test_error_code_vocabulary_guards.py` passes (both maps keyed); the code appears in
    `docs/08-security/error-format.md`.
11. **Managed null/zero semantics.** Two halves, because under B the legacy route answers before any row exists:
    (a) the managed fixture carries a `null`-measure row and an observed-`0.0` row (§1.1), and **both forms still
    answer 409 with the same body** — a row shape can never change the refusal into a 200 or a 500; (b) the
    absent-vs-zero rule is pinned where it is served, on `POST /dashboards/{id}/package-query`: a chart whose
    selected measure no fact observed reports `metric_coverage.available = false` with `observed = 0`, while an
    observed zero stays a numeric `0` and `available = true` (`src/mkobi/models/dashboard_query.py:365-386`; the
    existing `tests/dashboard_packages/` suite already covers the arithmetic — reuse it rather than re-deriving).
    This is the test that stops a later "just drop the key" change from silently re-introducing option A.

**If the lead instead selects option A**, the following become mandatory and are not covered by the tests above:
both forms on a populated managed fixture must return 200 **with `__mkobi_coverage` absent from every row**; a
`null` measure must round-trip as `null` (never `0`) and an observed `0.0` as `0.0`; the `data` union must be
declared as `int | float | str | None` in the model and in the OpenAPI; and the retained **190 memory and row-cap
checks must be re-run on the populated managed fixture** (the 20,000-row cap binding, anon peak and statement
shape), with coverage kept internal. Option A also requires a decision on R1 (null dimensions), because widening
the union for measures *does* fix R1's `dims` nulls as a side effect — a second public contract change that must
be documented rather than inherited.

### Residuals neither option in this task fixes (record them, do not fold them in)

- **R1 — a JSON `null` anywhere in a merged row still yields `404 NOT_FOUND`.** Proven on an *unmanaged*
  dashboard (§1.2 row 6, §1.4). It is a pre-existing contract defect of the scalar projection, caused by the
  documented `null`-for-missing-dimension storage rule (`docs/03-processing/processing-api.md:464`). It needs its
  own task and its own decision (widen the union, or omit null keys, or refuse by name). Choosing B leaves it
  exactly as it is; B's tests should pin the current answer so the future change is deliberate.
- **R2 — no managed refusal exists for the *reset* window in any form other than the binding.** `DELETE
  /api/v1/dashboards/{dashboard_id}/data` deletes the rows and keeps the binding
  (`src/mkobi/api/routes/ingestion_batches.py:103-109`; `src/mkobi/services/ingestion_batch_service.py:565-601`),
  so a managed dashboard with no data answers 409 under B — correct. A dashboard whose `config` lost
  `package_binding` while managed rows remain (no route does this today; a manual edit or a future unbind would)
  would fall back to the legacy path and still 404 through the scalar projection. Not reachable from the shipped
  API; state it so a future unbind path does not inherit it.
- **R3 — the route still has no server-side deadline or disconnect handling** (189 audit F3). Unchanged by B
  (B makes managed requests cheaper); still its own task.

---

## 8. Limits of the evidence

1. **One fixture, one scale.** One managed dashboard, 11 graphs, 33 rows. The failure is row-shape-driven and
   fires on the first row, so scale cannot change the verdict; but the latency figures (0.067 s / 0.058 s) are
   local and are not a production cost statement.
2. **Host process, not a container.** No application image was built. The app was imported from the working tree,
   driven in-process through `httpx.ASGITransport`, with `get_db_dependency` overridden to a real DB session and
   `get_current_user_dependency` overridden to a seeded admin. Uvicorn workers, nginx, gzip and the real auth
   chain were not exercised. The *access check did run* (log: "Dashboard access granted by admin bypass",
   `core/permissions.py:169-179`), but only its admin-bypass branch; 403 coverage rests on the existing tests.
3. **`libmagic` is absent on this Windows host**, so the harness installed an inert `magic` stand-in before
   importing `mkobi.api` (`magic/__init__.py` loads the library at import). Only the upload path uses it; the
   route under test never does. The container path with real libmagic was not exercised here.
4. **The coverage objects were built by the harness**, shape-validated through the production `AggregateCoverage`
   model, with `pairs: {}` (no duration families) whereas real rows carry pair objects. This makes the rows
   *simpler* than production; the failure is caused by the dict-valued key and the `null` values, neither of
   which depends on pair content. Real coverage objects would only add rejected keys.
5. **The 20,000-row cost is a model-only lower bound.** It measures `GraphDataResponse` construction plus
   `model_dump_json()` with 11-key rows; it excludes JSONB→dict construction, DB transfer, `JSONResponse`
   encoding and gzip. One earlier in-harness measurement of the same construction took 1.49 s and was not
   reproducible (three isolated runs: 0.187/0.201/0.196 s); the reproducible figure is reported as the cost and
   the outlier as unexplained variance, not as evidence.
6. **Caller evidence is repo-scoped.** The repo shows no shipped client, script or test that reads managed data
   through this endpoint; it cannot prove that no external consumer exists. §6 treats that as the main risk.
7. **The recommendation is not implemented**, so "no aggregate statement on the refused path" is a consequence of
   the specified ordering, not a measurement. Test 3 is what makes it a fact.
8. **R2 is reasoned from code**, not exercised: no route removes a binding, so the fallback case was not
   constructed.
9. **Docker state.** My only container was `mkobi-test-test-db-1`, created for this task; the named volumes
   `mkobi-test_test_postgres_data` / `…_test_redis_data` were not created by that command (Compose printed no
   volume creation) and were deliberately preserved; the scratch database was dropped explicitly. Verification
   in §9.

---

## 9. Reproduction, teardown, and non-interference

**Reproduce:**

```powershell
docker compose -f docker/docker-compose.test.yml up -d test-db
.\.venv\Scripts\python.exe .ai\tmp\191-evidence\repro.py *> .ai\tmp\191-evidence\run.log
```

The script creates and drops nothing outside its own database; it prints the `RESULT_JSON` block captured in
`.ai/tmp/191-evidence/result.json`. Every figure in §1 and §4.3 comes from that log.

**Teardown (verified):**

- `CREATE DATABASE bidb_test_191` → dropped explicitly; the postgres container then listed only `bidb_test`.
- `docker compose -f docker/docker-compose.test.yml down`: container
  `mkobi-test-test-db-1` **Removed**, network `mkobi-test_test_network` **Removed**.
- `docker ps -a` shows no `mkobi-test-*` container; `docker network ls` shows no `mkobi-test*` network.
  (`mkobi-082-review182-*`, `mkobi-app-1`, `qdrant` etc. belong to other agents and were left untouched.)
- Named test volumes preserved (`down` without `-v`).

**Non-interference:**

- `git rev-parse HEAD` = `d2de8fcc…` before and after; no commit, checkout, stash, reset or restore was run.
- `git status --porcelain` shows no change under `src/`, `tests/`, `docs/` or `.ai/plans/` attributable to this
  task (the pre-existing entries listed at session start are unchanged; the two untracked
  `tests/dashboard_packages/*` files were already there).
- `.ai/tasks/todo/191-…yaml` was not modified and not moved; `.ai/research/` gained only this file; the scratch
  lives in gitignored `.ai/tmp/191-evidence/`.

---

## 10. Recorded contract decision

**Decision of the Tech Lead / verification owner, dated 2026-12-01.** Recorded verbatim below. This section
**authorises a future implementation task**; **no code is written by task 191**, and production code, `tests/`,
`docs/` and `.ai/plans/*` remain read-only in this task.

### 10.1 Adopted: Option B

`GET /api/v1/data/aggregated` on a package-bound dashboard returns **`409 Conflict`** with
`application/problem+json` (RFC 9457), code **`DASHBOARD_PACKAGE_QUERY_REQUIRED`**, title
"Managed dashboard requires package query". The `detail` states the dashboard is package-bound and the legacy
projection cannot serve it; `details.use` names
`POST /api/v1/dashboards/{dashboard_id}/package-query` as the replacement.

### 10.2 Precedence, in order

Authentication/authorisation → filter validation (`422`) → graph lookup and ownership (`404 GRAPH_NOT_FOUND`,
identical for missing and foreign graphs so existence is not leaked) → package-binding refusal (`409`) → and only
then would any aggregate query run. For the refusal, **no `aggregated_data` statement may be issued at all**.

### 10.3 Binding detection

Binding is decided from **one scalar `Dashboard.config` read** via `package_binding(config) is not None`; no
entity load, and no dependency on the 190 loader options (which stay as they are).

### 10.4 Compatibility

Unmanaged behaviour is unchanged: both forms keep `200` with byte-identical bodies.

### 10.5 Documented owner

**`docs/03-processing/processing-api.md` § Get Aggregated Data**. The two managed-dashboard documents and
`docs/08-security/error-format.md` must be updated in the same change that implements this.

### 10.6 Mandatory tests for the implementing task

- Both legacy forms on a managed dashboard return the exact 409 problem+json schema.
- Both forms on an unmanaged dashboard remain 200 unchanged.
- Missing graph and foreign graph both return `404 GRAPH_NOT_FOUND` and never 409 or 200.
- Managed null/zero measure semantics are exercised through package-query and not through the legacy route.
- The 190 memory and row-cap checks are retained on a populated managed fixture.
- `__mkobi_coverage` stays internal.

### 10.7 Rationale, one line

The legacy projection is a flat scalar body with no field for a managed chart or its coverage, so a 200 would be
a silently wrong answer to every consumer, whereas the refusal is machine-actionable and affects no shipped
caller.

### 10.8 Explicitly out of scope for this decision

The pre-existing unmanaged `null`-dims `404` found in this research (residual **R1**, §1.2 row 6 / §1.4 / §7) is
**excluded from this decision**. It is recorded as its own follow-up task candidate, with the reproduction already
captured (an unmanaged dashboard whose only row has `dims={"category": null}` answers
`404 NOT_FOUND "Requested data not found"` through the same `except ValueError` mapping), and it is a **distinct
defect** from the managed-coverage rejection: it is not caused by `__mkobi_coverage`, it needs no package binding,
and it does not affect the 409 contract above.
