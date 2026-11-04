---
id: theiss-resumption-contract-audit-2026-11-04
domain: code-context
tags: [theiss, audit, contracts, resumption]
related:
  - theiss-b06-current-interface-audit-2026-10-29.md
  - theiss-b06-selected-design-2026-10-29.md
  - theiss-handoff-repair-verification.md
---

# Theiss resumption contract audit

## Purpose

Narrow static audit on 2026-11-04 of changes after accepted commit `0176b6b0`, current HEAD `0927b54c`, new agent reference recipes, and the pending B06 task's auth corrections. Only this report is changed. Updated AGENTS.md, auditor permissions, structure/reference documentation and existing B06 audit/research were read. This does not repeat accepted producer mathematics/lifecycle validation or replace independent preimplementation validation.

## Current architecture and change impact

Existing HTTP adapters delegate managed mutations to `IngestionBatchService`, conditional lifecycle transitions to `IngestionBatchRepository`, and preparation/atomic publication to the worker. Managed query API delegates closed request validation and complete-generation comparison to its existing models/service. Frontend B05 source remains the accepted managed host/controller/converter/renderer architecture; B06 is still planned.

The twelve commits in `0176b6b0..0927b54c` add agent documentation, inventory generation/guards and parity tests. The complete production diff changes only router OpenAPI tags in `api/routes/dashboard_queries.py::router` and `api/routes/ingestion_batches.py::router`, adding `dashboards` while preserving their existing tags. No behavioral C/query/frontend change in that range invalidates the prior accepted source contracts. Existing `.codex` edits, untracked problem/ZIP files and other planning work are outside this audit.

## Findings

| Anchor | Severity / type | Evidence and actual consequence | Required outcome / benefit / effort / priority |
|---|---|---|---|
| RESUME-DOC-01 | MEDIUM / correctness / [DOC-UPDATE] | `agent-verification-playbook.md` Recipe 8, lines 381–385, says a nonoverlapping queued batch should call Load. `db/repositories/ingestion_batch_repo.py::confirm_load` only accepts `AWAITING_CONFIRMATION` with the exact observed tuple. `workers/ingestion_batch_worker.py::publish_prepared` publishes nonoverlap automatically. Following the recipe produces HTTP 400. | Correct the recipe to poll after finalize, acknowledge only an actual overlap warning, and preserve cancellation/refusal semantics below. Prevents an agent from making an invalid mutation; small; recommended high priority before using the recipe. |
| RESUME-DOC-02 | MEDIUM / correctness / [DOC-UPDATE] | Recipe 9's rebind example at line 413 omits `published_revision`; its default is null, so an already published dataset fails complete-generation comparison. Lines 423–424 say to send the response generation wholesale, but that response contains extra fields forbidden by the closed expected-generation request model. The two errors respectively cause 409 and 422. | Show the exact four-field request projection below, including nullable publication revision. Prevents endless false conflicts/validation failure; small; recommended high priority. |
| RESUME-DOC-03 | MEDIUM / correctness / [DOC-UPDATE] | Recipe 9, lines 420–422, says to omit `chart_ids` to avoid chart calculation. `DashboardPackageQueryRequest` explicitly defines omitted/null as all charts and `[]` as no charts. Omitting it without audience produces 422; with audience it performs chart work. | State `chart_ids: []` for options-only requests. Prevents accidental analytical work and failed discovery; trivial; recommended high priority. |

These are documentation defects; the source behavior is coherent with the previously accepted producer/query contract. No production repair is requested by these findings. The recipe's historical 35-call smoke only includes representative cancel/options-only calls; it does not establish the incorrect nonoverlap Load or rebind prose.

## Exact current contracts for the documentation correction

### Managed batch Load and Cancel

- Finalize returns 202 with `queued`; the worker prepares members and publishes automatically when no date overlap requires confirmation.
- Only `awaiting_confirmation` enables Load. Submit the latest observed `{generation, warning_revision}`; never hardcode 1/0. `confirm_load` additionally requires a live batch with dashboard/uploader identities. Acceptance increments generation, returns 202/`queued`, invalidates prepared outputs and schedules the new generation; another changed publication can require another warning.
- Invalid/stale lifecycle transitions raise `ErrorCode.INVALID_TRANSITION`, HTTP 400. A missing required request field is a separate model-validation error, HTTP 422.
- Cancel is allowed for live `admitting`, `queued`, `preparing` and `awaiting_confirmation`; it is conditionally fenced against the current observed generation/state/execution token/lease. `publishing` and terminal `completed`/`failed`/`cancelled`/`expired` are refused; expired lifetime is refused. Success returns 200/`cancelled`.
- Source anchors: `services/ingestion_batch_service.py::{require_transition,finalize,load,cancel}`, `db/repositories/ingestion_batch_repo.py::{confirm_load,_terminal,_live}`, `workers/ingestion_batch_worker.py::publish_prepared`; existing `test_batch_api.py::test_http_load_serializes_current_warning_generation` asserts exact tuple, refusal and increment.

### Managed query expected generation and option discovery

Backend type is **`ExpectedGeneration`** (`models/dashboard_query.py`), with exactly:

```json
{
  "published_revision": 1,
  "reset_epoch": 0,
  "definition_revision": 1,
  "fingerprint": "<exact response fingerprint>"
}
```

Use the response's actual nullable `published_revision` (null means no publication), not a fabricated first revision. Project these four named fields from `response.generation`; do not send `dashboard_id`, `package_key`, `schema_version`, `version` or `data_contract_fingerprint`. The containing closed model forbids extras. `_compare_generation` compares all four and raises HTTP 409 `DASHBOARD_PACKAGE_GENERATION_CONFLICT` when they differ.

Options-only request:

```json
{
  "chart_ids": [],
  "options": [{"control_id": "<declared control id>", "offset": 0, "limit": 100}]
}
```

`limit` is 1–200 inclusive. Each returned `OptionPage` contains `control_id`, `total_count`, `offset`, `limit`, `values` and nullable **`validity`**; that object contains `control_id`, `valid`, `invalid`. There is no `selected_validity` field. Omitted `chart_ids` requests all charts and requires audience; `[]` requests no charts. Source anchors: `models/dashboard_query.py::{QueryContract,ExpectedGeneration,DashboardPackageQueryRequest,QueryOptionControl,OptionPage,SelectedValueValidity,DashboardQueryGeneration}` and `services/dashboard_query_service.py::_compare_generation`.

## B06 readiness after auth corrections

The pending canonical YAML now explicitly covers the previous bounded auth objections:

- Synchronous session revision revocation and prefix-only cleanup before an arbitrary logout handler can hang; controller/barrier/debounce authority checks prevent late resurrection.
- A memory-only captured old credential for one bounded, no-refresh logout request, preserving backend Bearer authentication without adopting a newer token.
- Revision-fenced delayed logout token/identity/storage cleanup, including newer same-actor records.
- Revision-fenced Axios refresh ownership, queue replay, Authorization assignment and identity/login publishers; an old login response cannot publish after logout, while initial fresh-runtime cookie bootstrap stays supported.
- One bounded built-in logout HTTP slot orders normal login dispatch after logout HTTP settlement. The plan explicitly preserves residual Set-Cookie/server-outcome uncertainty after timeout/abort and does not claim browser rollback from adapter tests.

These requirements target concrete existing seams: `shared/auth/{tokenStore,actions}`, `shared/api/{axiosInstance,axiosRequestConfig}`, `features/auth/{api/authApi,model/useAuth}`. They avoid a new workflow registry or producer protocol. No additional blocking source-contract discrepancy was identified in this narrow audit. **Ready for formal independent Validator review, not implementation GO.** B05 actual browser/overall acceptance, formal B06 high-risk GO and all B06 implementation/runtime checks remain outstanding. The YAML explicitly supersedes the research note's older finally-only cleanup paragraph.

## Verification limits

Read-only Git/source/document inspection and `docker compose ... ps` only. Test PostgreSQL/Redis were already running and healthy; no service start was necessary. No direct database access, HTTP mutation, fixture creation, browser action or test execution occurred. This report supplies source evidence, not runtime acceptance. No existing files or Git state were modified.
