# Plan 87 — Dashboard chart performance: unblocked execution plan

**Batch id:** 87 · **Date:** 2026-12-07

**Worktree:** `C:\py_dev\mkobi\.worktrees\sunny-panda` · branch `worktree/mkobi-sunny-panda-c04fd528`.

**Baseline:** the merge commit of `feat/react` into this worktree — recorded as `<merge-commit>` and filled in
when the merge commit exists. Planning-time observation (read-only, committed refs and the merge index only):
`HEAD` = `6789f228` (batch-86 tip, which is the pre-merge parent), `MERGE_HEAD` = `6f0a6b78`
(`feat/react` at the point the merge started), and the `feat/react` ref now resolves to `a9fd9075`.
Every finding below was read from `git show HEAD:<path>` and `git show 6f0a6b78:<path>`; where the merge
index already holds a reconciled file it is cited as "merge index". The plan does not depend on the
worktree's unresolved merge decisions.

**Successor relationship:** this plan owns exactly the set plan 86 left in its blocked register (B25–B31)
plus the two designs' newly surfaced defects and the deferred couplings that are now closed. Plan 86 is
**not edited** by this plan (see A.5 rule 11).

---

## A. Header

### A.1 Original request (verbatim)

> `@implement-plan-multiagent C:\py_dev\mkobi\.ai\plans\postaudit\dashboard-chart-performance`

### A.2 Scope (product owner)

Continue the previously blocked set of batch 86 — B25, B26, B27, B28, B29, B30, B31 and the deferred
couplings — now that plans 03/04/05/07/10/12/14 have landed on `feat/react`. The upstream integration
merge landed as `1a0e4497` (tree `d6ccd0e2`), with the full gate green.

No product behaviour is chosen here. Every rule below quotes the authorizing sentence from plan 11,
plan 13, plan 16, plan 05 DP-201/DP-205/DP-206/DP-207, plan 07, plan 10 OPS-025, the plan-86 signed
decisions (B09-D), or the two signed design records. Items the plans leave open are marked
**TECHNICAL CHOICE** and are already adjudicated in section B; none is left to the implementor.

### A.3 Inputs

| Source | Role |
| --- | --- |
| [86-dashboard-chart-performance-execution.md](86-dashboard-chart-performance-execution.md) | completed batch plan: B01–B24 shipped, B09-D signed, §D blocked register, §D.1 unblocking assessment, §H.1/§H.2 residuals (read-only) |
| [.ai/tmp/unblocked-after-feat-react.md](../tmp/unblocked-after-feat-react.md) | independent unblock audit of B25–B31 against landed `feat/react` code |
| [.ai/tmp/design-cht015-runtime.md](../tmp/design-cht015-runtime.md) | CHT-015 runtime/readiness/projection design; D1–D10 pinned; GO-WITH-CHANGES for B27/B28, GO for B29, split for B30 |
| [.ai/tmp/design-perf204-admission.md](../tmp/design-perf204-admission.md) | PERF-204 admission design; refusal seats, one Lua permit protocol, client/OpenAPI blockers; go-with-changes |
| [11-performance-remediation-plan.md](postaudit/dashboard-chart-performance/11-performance-remediation-plan.md) | PERF-201, PERF-203, PERF-204, PERF-206, PERF-209 |
| [13-client-tier-remediation-plan.md](postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md) | FE-006 |
| [16-chart-presentation-contract-remediation-plan.md](postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md) | CHT-013, CHT-014, CHT-015 (projection, runtime, readiness) |
| [AGENTS.md](../../AGENTS.md) | production code is king; tests follow production; layering, typing, docs currency |
| [configuration-management-standard.md](../../docs/06-backend/configuration-management-standard.md) | setting authority, derived values, inventory/contract synchronization |
| [.ai/tasks/templates/task_template.yaml](../tasks/templates/task_template.yaml) | structure of the per-block task definitions in section C |

### A.4 What this plan does *not* re-open

Batch-86 blocks B01–B24 are shipped and validated (`849d1b69`, re-validated `f9ca0d9d`, residuals closed
in `4ec738e9`). They are inputs, not work items. The only batch-86 code this plan edits is what the two
designs require (section B) and what section C names.

### A.5 Execution rules (binding for the Tech Lead)

1. **One implementor at a time.** Blocks execute in section C order. Blocks touching a common module are
   serialized by their `depends_on` edges; never run two blocks against the same file in parallel.
2. **One scoped conventional commit per block.** Commit subject = the `commit scope` column of C.1. A block
   that cannot land atomically is reported back, not split silently.
3. **No history rewrite.** No `rebase -i`, no `commit --amend` of landed blocks, no force-push, no squash.
4. **Only explicit paths are staged.** Never `git add -A` / `git add .`. Stage the files named by the
   block's `files` list plus its declared generated artifacts. A block must not stage plan files as part of
   a code or test commit.
5. **Baseline first.** The merge baseline is `1a0e4497` (tree `d6ccd0e2`); U01 and U02 run against it
   before any other block, because they are the cheapest way to detect a merge regression in `api/deps`,
   the generated contract and the metadata read family.
6. **Readiness is not a blocker.** No external plan remains open (section C says so per block). A newly
   discovered external dependency is a new planning input: report it, do not improvise.
7. **Tests follow production behaviour (AGENTS rule 2).** Where an existing test pins superseded behaviour,
   the block corrects the test in the same commit and records the one-line reason. Production code is never
   distorted to keep a stale assertion.
8. **No new abstraction beyond the design-sanctioned surfaces.** The only additions permitted are:
   an extension of `services/effective_filters.py` (resolver alias, readiness predicate),
   an extension of `core/task_queue.py` (permit protocol, derived depth, refusal constructor),
   an extension of `queue_exporter.py` (three additive series),
   the availability member on `EffectiveFilterDefinition`, the `QueueSettings` settings group, the
   `{v: 2, cleared, values}` storage envelope, and the two error codes named in B.2/B.3. No new module,
   no new service, no second Redis accessor, no second depth definition, no in-process metrics endpoint.
9. **No line-number anchors.** Every target is a module, class, function, component, route, protocol,
   setting key, error code or Redis key family.
10. **No migration.** No block authors DDL or an index. A schema need discovered during execution stops the
    block and is handed to plan 14; PERF-203's digest index stays deferred (B.3, F.1).
11. **Plan 86 is preserved as the historical record.** No block edits it; §H.2 follow-ups are closed here
    instead of retro-edited there. The only plan-86 change after its validation is the merge-time
    unblocking assessment in §D.1 (commit `d6ccd0e2`), authored by the Tech Lead, not by a block.

---

## B. Signed design decisions

Sources are the two design records, each reviewed against committed code. A decision is binding for the
named blocks; it supersedes any conflicting sentence in plan 86's blocked-register text. Deviations from a
plan-86 block text are listed explicitly, because in each case the landed code contradicts the assumption.

### B.1 CHT-015 — effective-filter runtime consumption and readiness (blocks U03, U05, U06, U07)

Source: `.ai/tmp/design-cht015-runtime.md` §2. Verdicts: B27 GO-WITH-CHANGES, B28 GO-WITH-CHANGES,
B29 GO, B30 GO-WITH-CHANGES (split).

| # | Ratified decision | Authority (quoted) |
| --- | --- | --- |
| D1 | **One publication seam.** The effective definition set is resolved **once per publication, inside the transaction that already publishes rows, options, revision and completion**, and is handed to the storage and option writers as prepared definitions. U05 adds no transaction, no commit, no retry path, no second read of `dashboards.config`. | Plan 16: *"Capture the definitions for each rebuild under the existing dashboard write guard, and publish rows and options together using plan 05's lifecycle boundary."* Landed seams: `workers/data_worker.py::_store_aggregates` (caller's transaction under `acquire_dashboard_rebuild_lock`) and `workers/ingestion_batch_worker.py::publish_prepared` (one `db.commit()`, `db.rollback()` on `BaseException`). |
| D2 | **The resolver owns the canonical field; `field` is the only key** for stored `dims` key, `dashboard_filter_values.filter_name` option key, `GET /dashboards/{id}/filter-values?filter_name=`, repository predicate and aggregate request key. `name` survives only as display text. `canonical_filter_fields` is retired as a rule (provably `{}` on its only reachable call site); the `year → date` alias in `rebuild_options` is **not** folded into the resolver. | Plan 16: *"The storage dimension, option key, UI value key and repository predicate must share the same canonical field."* Decision text: *"For legacy filters, put one effective-definition resolver in the backend dashboard/filter service boundary."* |
| D3 | **Managed packages keep their own identity; the resolver is fenced out of them.** Package-bound key mapping is unchanged: stored dimension `control.field` except `year → date`; option key `owned_name(dashboard_id, control.id)` → `pkg.<dashboard>.<control id>`; predicate from `DashboardPackageQueryRequest`. `dashboard_service._effective_filters` keeps its early `None` return. | Plan 16: *"Dashboards built from managed packages continue to use the package binding and managed filter types."* and *"Keep … the bound-filter endpoint's existing contract."* |
| D4 | **Submitted keys are canonicalised with one alias, then permissive:** exact `field` match; else a bound `name` that resolves to **exactly one** field; else pass through unchanged. The bound-filter read is issued **only** when a submitted key is unresolved after the exact match, so an unfiltered or fully declared request pays nothing. | Plan 16: *"Continue accepting an old bound-name key when it resolves unambiguously to that field."* |
| D5 | **Cutover: no rewrite, no dual-key read; readiness is the gate.** Unfiltered reads unchanged; a filtered read on a field the stored rows lack is refused with the named conflict (D6) rather than returning a silently empty chart; filtered access is restored by re-running the existing processing/rebuild entry point. | Plan 16: *"No rewriting of stored definitions is required."* and *"For historical dashboards without rebuild inputs, preserve unfiltered access, record the unresolved field and let operators re-upload before activating it."* |
| D6 | **One new named RFC 9457 conflict:** `ErrorCode.DASHBOARD_FILTER_DIMENSION_UNAVAILABLE`, HTTP **409**, title *"Filter dimension unavailable pending rebuild"*, `details` = `dashboard_id`, `field`, `declared_type`, `state ∈ {dimension_absent, generation_mixed}`, `remedy`, and `submitted_key` when it differed from `field`. One code for both states, discriminated by `state`, because both have the same remedy and the same client behaviour. | Plan 16 step 4: *"Add a dashboard-scoped readiness check at the shared filter boundary so a request that selects a declared but unavailable dimension returns a named RFC 9457 conflict and the UI marks the control unavailable pending rebuild."* Plus the `6f0a6b78` ruling: *"Two answers for one condition is one too many."* |
| D7 | **Readiness source: published vocabulary first, one aggregate probe only on silence, computed per request, never cached.** Order: ≥1 `dashboard_filter_values` row for (`dashboard_id`, `field`) → ready (one `idx_dashboard_filter_values_lookup` seek); else one statement answering `has_rows` and `key_present` → no rows ⇒ *no-data*; rows but no key ⇒ *unavailable* `dimension_absent`; rows and key ⇒ *ready* (all-null vocabulary). The readiness rule is **published on the dashboard detail read and enforced at the aggregate boundary from one rule**. It returns immediately for a package-bound dashboard (explicit fence, because `validate_filter_values` runs before the route's package refusal). | Plan 16: *"Distinguish zero rows, a missing dimension, a legitimate JSON null value and a valid filter with zero matches."*, *"Keep enabled controls and data reads within plan 11's read budgets with grouped lookup/checks and a real-PostgreSQL plan check."*, *"Re-run readiness when config/bindings change or after replacement."*, *"the unfiltered chart remains readable and the declared filter receives the named unavailable/rebuild state, including for direct API clients."* |
| D8 | **Frontend consumes `field`, derived from the generated schema, and treats null/default distinctly.** `shared/types/api.types.ts` gains `DashboardEffectiveFilters = components['schemas']['EffectiveFilters']` (B08 policy `a380fc23`); `FilterDetail` is re-shaped to carry `field`, display name, `type`, `multi`, `source`, `options: {label,value}[]`, `default`, `origins`, `filterId`; server-side option normalisation is trusted; `effective_filters: null` means "no standalone control set" and must **not** fall back to `config.filters`. | Plan 16: *"Normalize scalar historical options and existing `{label, value}` entries into one labeled option model with stable selection keys and the declared filter type."* Design §7: *"The UI must therefore treat `null` as \"no standalone control set\" and **not** fall back to `config.filters`."* |
| D9 | **First request is gated on the projection and on a derived seed.** `useAggregatedData` gains `enabled = detailReady && seeded`; `seed = (validRestored ∩ definitions) ∪ (defaults of remaining ready definitions)`, per dashboard id, computed with `useMemo`, passed as the initial request value, never persisted until the user changes something. `default === []` is an explicit clear; `default === null` means no default declared. | Plan 16: *"gate the first cold aggregate query on the detail projection and initialized filter state. Reuse a valid cached detail projection on warm navigation"* and acceptance *"it never issues a preliminary unfiltered request for a dashboard with active defaults"*. |
| D10 | **Reset persists an explicit cleared state; dynamic options are queried only for data-backed controls.** Storage entry becomes `{v: 2, cleared: boolean, values: {...}}`: absent ⇒ seed fresh defaults; `cleared: true` ⇒ never resurrect defaults on reload; `cleared: false` ⇒ restore valid `values`. Reset writes `cleared: true` and no longer removes the key. `useFilterValues` gains `enabled: source === 'data'`. | Plan 16: *"Reset clears selections and keeps the dashboard unfiltered in the current view; persist the explicit cleared state so reload cannot resurrect defaults unintentionally. For a deliberate no-restore navigation seed fresh defaults."* and *"query dynamic choices only for data-backed controls"*. |

Corrections to plan 86's blocked-block text, all evidence-backed:

- Plan 86 anchored B27 on `data_worker._store_aggregates` **and** implied the function was the whole
  publication boundary. It is the **legacy** half; the managed half is
  `ingestion_batch_worker.publish_prepared`/`rebuild_options`/`store_prepared`. D1 keeps both untouched
  structurally and changes only *which* definitions the legacy half captures.
- `services/managed_dashboard_guard.canonical_filter_fields` is not the canonical-identity consumer; it is
  provably dead (only call site runs after `ManagedDashboardGuard.legacy_upload` has refused every
  package-bound dashboard). D2 retires it and records the reversal of its docstring claim in the U05
  commit message.
- B28 does **not** need a plan-14 index. `?` reaches `idx_aggregated_data_dims_gin`, the composite
  `(dashboard_id, graph_id)` bounds a chart probe, and `->>` reaches nothing (already documented in
  `docs/09-database/indexes.md`). No migration is authored.
- B30 is one block here, not two, because U06 publishes the readiness member before U07 starts; the
  audit's D-B30-1 split becomes a `depends_on` edge instead of a second block.

### B.2 PERF-204 — admission queue pressure (block U04)

Source: `.ai/tmp/design-perf204-admission.md` §2. Verdict: go-with-changes.

| # | Ratified decision | Authority (quoted) |
| --- | --- | --- |
| P1 | **Refusal seats.** Legacy: inside `services/file_processing.py::process_upload_with_session`, after `validate_file` succeeds and **before** `log_repo.create_log(status=STARTED)` — no row, no `QUEUED`, no move, no job. Managed: inside `IngestionBatchService.finalize` before `require_transition(await self.repo.accept_admission(...))`, and inside `IngestionBatchService.load` before `require_transition(await self.repo.confirm_load(...))`, both **after** `managed_target(...)` so authorization, existence, the 409 package state and the deadline keep precedence. | Plan 11 step 4: *"put a shared queue policy in `core/task_queue.py` and apply it in the legacy admission service and managed `IngestionBatchService.finalize/load` before the respective durable acceptance transitions."* Plan 05 DP-201: *"[11] adds capacity refusal before the acceptance commit after this lifecycle contract is in place."* |
| P2 | **`_deliver` is untouched.** It converts every `AppException` into `payload.model_copy(update={"delivery_uncertain": True})` on an answered success, so a refusal raised there can be neither a 503 nor "no durable transition". `delivery_uncertain` keeps its documented "committed, broker answer lost" meaning. | Plan 11 step 4 (503 + `Retry-After`, no durable transition) versus the landed `_deliver` contract. |
| P3 | **One Lua permit protocol in `core/task_queue.py`, next to `DEFAULT_QUEUE_NAME`**, as a single `EVAL` that (1) prunes expired permits with a Redis-server-clock cut-off, (2) reads `LLEN` of the real queue list plus live permits, (3) compares `waiting + permits` against the derived depth, (4) on refusal increments the refusal counter and returns the retry interval, (5) on admission mints a token with a deadline. The key comes from the cached `rq.Queue` (as `queue_exporter` already does), never a hand-written `"default"`. Reuse plan 07's *shape* (one atomic decision, one Retry-After source), never `ATOMIC_RATE_LIMIT_SCRIPT` itself. | Plan 11 step 4: *"Use a short-lived Redis admission permit … Count existing waiting work and outstanding permits atomically"*; plan 86 §5 ruling on the two plan-07 forms. |
| P4 | **Token-keyed release in `finally`.** Release is `ZREM` of the minted token and reports whether it was still present; a permit that already expired was pruned by the next admission, so a late release is a no-op and never frees another slot. The `finally` encloses **both** the durable transition and the delivery attempt, so all three endings (confirmed delivery, definite refusal/rollback, ambiguous delivery) release. Permit identity is the gate attempt, not `batch_id`, `generation` or `job_id`. | Plan 11 step 4: *"token-checked release/recovery, and convert a permit to queued work on confirmed delivery"*. |
| P5 | **Fail closed on an unverifiable broker, with no setting.** No `fail_open` switch, no reuse of `rate_limiter_fail_closed`. The refusal call inherits the pinned `RedisSettings` socket bounds and the `_NO_RETRY` policy `get_rq_queue` already applies, so a wedged socket is bounded by the same deadline the caller's transaction uses. | Plan 11 step 4: *"On a full or unverifiable queue return `UPLOAD_QUEUE_UNAVAILABLE` as a stable RFC 9457 HTTP 503 with `Retry-After` and no durable transition."* |
| P6 | **`UPLOAD_QUEUE_UNAVAILABLE` is added** to `ErrorCode` and to **both** maps (`_ERROR_CODE_STATUS_MAP` → 503, `_ERROR_CODE_TITLE_MAP` → *"Upload queue unavailable"*), RFC 9457 type `…/errors/upload_queue_unavailable`, finite `Retry-After = max(1, min(permit_wait, queue.retry_after_seconds))` derived by the same script that decided, so header and deadline cannot disagree. `SERVICE_UNAVAILABLE` is rejected: it carries no retry promise. | Plan 11 step 4 names the code verbatim; plan 05 B09 reserved it: *"Merge coordination with plan 11 `PERF-204` (`UPLOAD_QUEUE_UNAVAILABLE`) on the same two maps"*. |
| P7 | **One 503 declaration per route.** FastAPI `responses` is keyed by status, so `upload_file_endpoint` keeps its single 503 entry with a description naming both codes, and `finalize_batch`/`load_batch` gain one shared retryable-503 entry (verified absent today: only `upload_member` declares 503). A second `503:` key silently overwrites and is forbidden. | Landed `api/schemas/responses.py` (`error_503`, `error_503_storage_unavailable`) and the route decorators. |
| P8 | **Only API intake is gated.** `IngestionBatchReconciler._deliver`/`_redeliver` → `revoke_and_redeliver`, `services/file_processing.py::enqueue_processing_job`, the worker, `await_confirmation` and `status`/`cancel`/`clear` call no gate; a test must prove each still works at a full queue. Plan 86's `files` list naming `enqueue_processing_job` as a U04 target is **stale**; it must stay unchanged. | Plan 11 step 4: *"Count only new intake at this gate. A retry of already-admitted work follows idempotent delivery/reconciliation."* |
| P9 | **Depth is derived, not enumerated**, by the pure `admission_depth = max(1, floor(waiting_budget_seconds / delivery_deadline_seconds))` with `delivery_deadline_seconds = managed_batch.job_timeout_seconds`; the script refuses iff `waiting + permits >= depth`, so the admitted intake envelope is `waiting + permits <= depth`, and the one running job that has already been dequeued is not observable by the script — at most `depth + 1` units are admitted, and the `+1` is stated, not hidden. New `QueueSettings` group: `queue.waiting_budget_seconds` (default 3600), `queue.permit_ttl_seconds` (default 60, must exceed the statement + lock + socket bounds), `queue.retry_after_seconds` (default 30, `ge=1`), each with `setting_field_metadata(...)`. Shipped default ⇒ depth 4. **TECHNICAL CHOICE** (plan silent on the numbers); the per-tier value stays the operator's. | Plan 11 step 4: *"Use the configured delivery deadlines, one active worker and supported waiting budget to choose per-tier depths."*; plan 86 B26 out_of_scope: deployment-specific depths are the operator's. |
| P10 | **Counters go into plan 10's exporter, never a second surface.** `queue_exporter` gains `mkobi_rq_queue_admission_permits` (`ZCOUNT now..+inf`), `mkobi_rq_queue_admission_limit` (derived depth) and `mkobi_rq_queue_admission_refusals_total`; `mkobi_rq_queue_depth` keeps its exact "jobs waiting" meaning; on a failed scrape the new series are **absent**, never zero; `/health/detailed` gains nothing. | Plan 11 step 4: *"Emit queue-depth, permit and refusal counters for [plan 10]."* Plan 10 owns OPS-025; audit §4.2: *"B26 must not introduce a second depth definition."* |
| P11 | **Client definite-refusal class.** `classifyIngestionBatchError` gains a retryable kind keyed on status 503 **and** code `UPLOAD_QUEUE_UNAVAILABLE`; `isDefiniteRefusal` treats that answered, documented refusal as definitive for the write fence (additive class, never a blanket "5xx is definite"); the retained batch replays the same `finalize` identity or the same (`generation`, `warning_revision`) tuple, never a re-`create`/re-`PUT`. | Plan 11 step 4: *"Update upload clients to display the retryable state and retain staged managed members for retry."* |

### B.3 Two defects the designs surfaced, and where they are fixed

| # | Defect | Evidence at planning time | Fixed by |
| --- | --- | --- | --- |
| E1 | **Upload completion does not invalidate the dashboard detail.** Once readiness is published per definition on the detail read, a rebuild leaves stale availability pinned in the client cache — a direct contradiction of *"Re-run readiness when config/bindings change or after replacement."* | `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx` `UploadModal.onUploadComplete` calls `invalidateAggregatedData(id)` and `invalidateFilterValues(id)`; `useInvalidateDashboard().invalidateDashboard` exists and is not called. | **U06** (design §7 gap 2; test `DashboardView.upload-invalidation.test.tsx`). |
| E2 | **`FilterField` drops a numeric zero.** `value={(value as string) || ''}` turns `0` into the empty string, so a legitimate zero selection never survives the control. | `frontend/src/features/dashboards/ui/DashboardFilters.tsx::FilterField`, select branch. | **U07** (design D8: *"Numeric zero must survive"*; T-B29-4). |

### B.4 Deferred couplings — dispositions

| Coupling | Disposition | Owner |
| --- | --- | --- |
| B03 canonical-dims bound vs plan 05 DP-205 `render_dimension_scalar` | **Closed; reconciliation duty.** The merge index already carries DP-205-aligned module prose and re-derived spellings in `tests/test_storage_manager.py`; U08 certifies and completes it (prose, fixtures, census doc) and records the closure. | U08 |
| PERF-209 Nginx `log_format` + exporter | **Cleared by plan 10** (OPS-025, `mkobi_redacted`). Record as owned-and-cleared; no work item. | U08 (bookkeeping) |
| PERF-206 pool/worker sizing | **Cleared by plan 10** (`DatabaseSettings.pool_size`/`max_overflow`/`pool_timeout`/`pool_recycle`/`application_name` with `validate_pool_size_not_unbounded`). Only operator values and measured high-water remain, supplied by B11/B23 evidence. Record as owned-and-cleared. | U08 (bookkeeping) |
| PERF-205 lease renewal mid-tick | **Cleared.** B01 removed the reason plan 03 deferred DF5 (the sweep no longer blocks the loop). U08 re-opens the long-tick lease test. | U08 |
| PERF-203 digest index / persisted dimension type | **Still deferred, no evidence.** Plan 14 did not add `(dashboard_id, graph_id, id)`; B18's D7 measurement is the only trigger and does not yet justify it. No block authors it. | U08 (bookkeeping) |

---

## C. Block table and per-block task definitions

### C.1 Block table

IDs are fixed by the source mapping (U01..U09 correspond to the old B31, B25, B29, B26, B27, B28, B30 and
the two closure sets). The `#` column is the **execution sequence**, which is dependency-first:
U01 → U02 → U04 → U05 → U03 → U06 → U07 → U08 → U09. "External blockers" is an external plan; `none`
means landable on `<merge-commit>` with only the stated intra-plan edges. `depends_on` uses task ids.

| ID | # | Title | Owning findings | Depends on | External blockers | Risk | Agents | Commit scope |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| U01 | 1 | Identity classification sign-off | 13 / FE-006 verification (old B31) | — | **none** (plans 12/04/15 landed) | medium | validator, test-engineer | `test(auth)` |
| U02 | 2 | Joint metadata query-slope regression | 11 / PERF-201 + plan 03 TXN-201 (old B25) | — | **none** (plan 03 landed) | medium | test-engineer, validator | `test(repositories)` |
| U04 | 3 | Admission queue pressure | 11 / PERF-204 (old B26) | — | **none** (plan 05 landed) | **high** | implementor, test-engineer | `feat(ingestion)` |
| U05 | 4 | Effective-filter runtime consumption | 16 / CHT-015 runtime (old B27) | — | **none** (publication boundary landed) | **high** | implementor, test-engineer | `feat(charts)` |
| U03 | 5 | Filter projection consumption | 16 / CHT-013 (old B29) | U05 | **none** | medium | implementor, test-engineer | `feat(dashboards)` |
| U06 | 6 | Readiness, the new 409, upload-completion invalidation | 16 / CHT-015 readiness (old B28) + defect E1 | U05, U03 | **none**; plan 14 *not* required (design §6) | medium | implementor, test-engineer | `feat(charts)` |
| U07 | 7 | Defaults, initialization, unavailable controls, numeric zero | 16 / CHT-014 + CHT-015 UI (old B30) + defect E2 | U03, U06 | **none** (readiness landed as U06) | **high** | implementor, test-engineer | `feat(dashboards)` |
| U08 | 8 | Closure items: DP-205 reconciliation, long-tick lease test, plan-10/14 bookkeeping | 11 / PERF-203, PERF-205, PERF-206, PERF-209; plan 03 DF5 | U05 | **none** | low | implementor, test-engineer, docs-specialist | `fix(perf)` |
| U09 | 9 | Deterministic list ordering and pagination, per-block evidence | plan 86 §H.2 R1, R3 | U08 | **none** | low-medium | implementor, test-engineer, docs-specialist | `fix(pagination)` |

Sequencing rationale, stated so it is not mistaken for a mirror of plan 86's blocked list:

- **U01 and U02 first**, because they are pure verification and they surface a merge regression in
  `api/deps`, the generated contract and the metadata read family before new behaviour is layered on top.
- **U04 is free to move** — it shares no file with the chart chain and is the largest surface, so it starts
  as soon as U01/U02 give a clean contract baseline.
- **U03 sits after U05, not before.** Design D8 makes `EffectiveFilterDefinition.field` the selection key,
  while pre-U05 binding-only rows are stored under the filter *name* (audit §3: the stored key is
  `Filter.name` when no declaration exists). Landing the key switch first would silently empty filtered
  charts for those dashboards — the exact failure D5 exists to prevent. The alternative (land on `name`,
  re-key later) was rejected because it costs a second pass over `FilterDetail`, `DashboardFilters` and
  their tests.
- **U06 after U05** because the readiness predicate answers for the canonical field, and after U03 because
  both edit `UnmanagedDashboardView.tsx` (projection assembly vs upload-completion invalidation).
- **U07 last among the UI blocks** because it needs the readiness member (U06) and the normalized
  projection (U03), and it owns the two most revision-prone suites.
- **U08 after U05** only for file serialization in `tests/test_data_worker.py` (the six `_store_aggregates`
  sequence tests the merge already re-derived).
- **U09 last**, because its evidence half documents the blocks it follows; its code half (list ordering)
  touches no file any other block touches.

### C.2 Per-block task definitions

#### U01 — Identity classification sign-off

```yaml
id: u01_fe_006_sign_off
title: Identity classification sign-off
type: verification
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/13-client-tier-remediation-plan.md
source_section: Decision text — server authorization/authentication ownership and re-verification (old B31)
priority: high
depends_on: []
external_blockers: []   # plans 12, 04, 15 landed: api.deps 503 gate, logout 503 + expiring cookie, VITE_DEV_SESSION_TOKEN_STORAGE
description: >
  Re-verify the landed terminal/transient identity classification against the merged
  server contract. This is a sign-off, not a redesign: batch-86 B22 shipped
  shared/auth/identityFailure.ts::classifyIdentityFailure with SUPERSEDED / TERMINAL /
  TRANSIENT, and the landed server answers those cases explicitly.
goals:
  - transient and terminal failures remain distinguishable against the merged server contract
  - a reload with the default memory-only storage and a live refresh cookie behaves as documented
  - a genuine 401 clears only the current session
  - the 403 PERMISSION_DENIED case is recorded as a documented bound, not silently reclassified
files:
  - path: frontend/src/shared/auth/identityFailure.ts
    targets: [{type: function, name: classifyIdentityFailure}, {type: constant, name: TERMINAL_CODES}, {type: constant, name: TRANSIENT_CODES}]
    semantic_anchors: [{type: type_alias, name: IdentityFailureKind}]
  - path: frontend/src/shared/api/axiosInstance.ts
    targets: [{type: function, name: refreshAccess}]
    semantic_anchors: [{type: call, name: classifyIdentityFailure}]
  - path: frontend/src/features/auth/model/useAuth.ts
    targets: [{type: function, name: loadIdentity}]
    semantic_anchors: []
  - path: frontend/src/shared/components/ProtectedRoute.tsx
    targets: [{type: component, name: ProtectedRoute}]
    semantic_anchors: []
  - path: src/mkobi/api/deps.py
    targets: [{type: function, name: get_current_user_dependency}]
    semantic_anchors: [{type: constant, name: _AUTH_GATE_AVAILABILITY_ERRORS}, {type: constant, name: _PASSWORD_CHANGE_EXEMPT_PATHS}]
  - path: frontend/src/features/auth/model/__tests__/useAuth.test.tsx
    targets: [{type: test, name: boot failure and retry}]
    semantic_anchors: []
  - path: frontend/src/shared/components/ProtectedRoute.test.tsx
    targets: [{type: test, name: boot failure vs signed out}]
    semantic_anchors: []
  - path: frontend/src/shared/api/__tests__/axiosInstance.test.ts
    targets: [{type: test, name: refresh classification}]
    semantic_anchors: []
changes:
  - action: verify_integrated_contract
    description: >
      Re-run the auth and identity suites against the merged contract and the plan-15
      storage opt-in. Confirm: TERMINAL_CODES covers AUTHENTICATION_FAILED,
      TOKEN_REVOKED, INVALID_TOKEN plus any 401; TRANSIENT_CODES covers
      SERVICE_UNAVAILABLE and RATE_LIMIT_EXCEEDED plus transport faults; single-flight
      refresh, one same-session replay and the revision/cancellation guards hold.
  - action: add_vocabulary_regression
    description: >
      Add a contract assertion beside the existing parity tests that every ErrorCode
      mapped to 503 in utils/exceptions.py is either classified or deliberately
      documented, and that no identity classification assumes a code the merged
      vocabulary no longer contains (INSUFFICIENT_STORAGE was retired upstream;
      UPLOAD_QUEUE_UNAVAILABLE and DASHBOARD_FILTER_DIMENSION_UNAVAILABLE arrive in
      U04/U06). The assertion must fail on an unclassified 503, not on a new 409.
  - action: record_403_bound
    description: >
      Record decision D-B31-1 as taken: PERMISSION_DENIED (403) falls into the
      "any other status -> TRANSIENT" arm and is kept as a documented bound, because
      /auth/me, /auth/refresh, /auth/logout and /auth/change-password are the
      enumerated _PASSWORD_CHANGE_EXEMPT_PATHS, so the bound cannot loop on the
      identity read. Do not add a third identity kind in this block.
acceptance_criteria:
  - transient (503/429/transport) and terminal (401 and the three terminal codes) failures remain distinguishable against the merged server contract
  - reload with the default memory-only storage plus a live refresh cookie recovers without clearing the session
  - a genuine 401 clears only the current session
  - the 403 bound is documented with the exemption list and cannot loop on the identity read
  - no production code is changed; a discovered defect is reported as a new finding, not fixed here
tests_to_run:
  - npm --prefix frontend run test -- src/features/auth src/shared/auth/__tests__/identityFailure.test.ts src/shared/components/ProtectedRoute.test.tsx src/shared/api/__tests__/axiosInstance.test.ts
  - npm --prefix frontend run check
out_of_scope:
  - server authentication/authorization contract changes (plans 04/12)
  - reclassifying 403 PERMISSION_DENIED as a third kind
  - the development-only credential-storage opt-in (plan 15)
```

#### U02 — Joint metadata query-slope regression

```yaml
id: u02_perf_201_joint_verification
title: Joint metadata query-slope regression
type: verification
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Acceptance criteria — metadata/status suites with plan 03 counterparts (old B25)
priority: medium
depends_on: []
external_blockers: []   # plan 03 TXN-201 landed: user_repo._identity_select + api.deps.IdentitySessionFactory
description: >
  PERF-201 and plan 03's identity path are one guard family. Extend the existing
  joint suite so one run proves a flat statement count and an empty aggregate
  identity map for the five metadata repositories *and* the plan-03 read shapes,
  instrumenting the auth gate's own session rather than only the request session.
goals:
  - one acceptance run covering the five metadata repositories and the plan 03 user/session counterparts
  - statement count and identity-map contents stay flat as aggregate rows grow
  - zero aggregate entities materialized for every metadata/status read
files:
  - path: tests/test_aggregated_read_path.py
    targets:
      - {type: class, name: TestDashboardMetadataReads}
      - {type: class, name: _StatementCounter}
      - {type: function, name: _assert_compatibility_projection}
      - {type: function, name: _assert_aggregate_select}
      - {type: function, name: _assert_binding_projection}
    semantic_anchors: [{type: function, name: ManagedDashboardGuard.authorize}, {type: function, name: read_dashboard_config}, {type: method, name: UserRepository._identity_select}]
  - path: tests/test_repositories.py
    targets: [{type: class, name: metadata read suites}]
    semantic_anchors: []
  - path: tests/test_registration_flow.py
    targets: [{type: test, name: registration metadata read}]
    semantic_anchors: []
changes:
  - action: extend_joint_slope
    description: >
      Add the plan-03 counterparts to the same run: user_repo._identity_select,
      ManagedDashboardGuard.authorize, managed_dashboard_guard.read_dashboard_config
      and the registration-request metadata read. Keep the 1-row and many-row
      fixture classes and assert a flat statement count plus an empty aggregate
      identity map for the whole family.
  - action: instrument_gate_session
    description: >
      The auth gate opens its own short-lived session through
      api.deps.IdentitySessionFactory, so a counter bound to the request session
      silently misses the identity read. Instrument the gate's session, or assert at
      the engine level, and state which of the two the suite uses. Do not widen an
      existing pin to accommodate a new statement (AGENTS rule 2 cuts both ways:
      the new read is measured, not the old assertion relaxed).
  - action: keep_b02_ceiling
    description: >
      Preserve batch-86 B02's measured delete-path statement ceiling as a separate
      assertion; the joint slope suite is additive and must not absorb it.
acceptance_criteria:
  - statement count and identity-map contents stay flat as aggregate rows grow for the full family
  - zero aggregate entities are materialized for every metadata/status read, including the identity gate's read
  - layout, filter, settings, log-dashboard-name and registration DTOs match prior wire behaviour
  - the suite fails if the gate's identity read is unmetered (an explicit assertion, not a comment)
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregated_read_path.py tests/test_repositories.py tests/test_processing_logs.py tests/test_layouts.py tests/test_registration_flow.py
out_of_scope:
  - plan 03 repository changes
  - re-measuring B18's aggregate read budget (U06 owns the admission-side counts)
  - changing DTO shapes or response signatures
```

#### U04 — Admission queue pressure

```yaml
id: u04_perf_204_queue_pressure
title: Admission queue pressure
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/11-performance-remediation-plan.md
source_section: Implementation sequence — step 4 (PERF-204 queue pressure) (old B26), binding decisions B.2 P1-P11
priority: high
depends_on: []
external_blockers: []   # plan 05 acceptance lifecycle landed: accept_admission, confirm_load, ensure_batch_delivery
description: >
  Intake is unbounded, so waiting work grows without limit behind one consumer. Refuse
  new intake before anything is durable, using one atomic Redis decision over the real
  shared queue list plus a token-keyed permit set, and surface one retryable 503. The
  refusal must be raised in the two service methods, never in _deliver, never after the
  commit, and never in enqueue_processing_job.
goals:
  - one atomic admission decision per intake, in core/task_queue.py, next to DEFAULT_QUEUE_NAME
  - a refusal leaves no processing log, no QUEUED row, no batch transition and no artifact change
  - a full or unverifiable queue returns one stable RFC 9457 503 with a finite Retry-After
  - recovery paths stay ungated and provably work at a full queue
  - the client can retry instead of stranding the lane as uncertain
files:
  - path: src/mkobi/core/task_queue.py
    targets:
      - {type: constant, name: ADMISSION_KEY_PREFIX}
      - {type: constant, name: QUEUE_ADMISSION_SCRIPT}
      - {type: function, name: admission_permit_key}
      - {type: function, name: admission_refusal_key}
      - {type: function, name: admission_depth}
      - {type: class, name: QueueAdmission}
      - {type: function, name: queue_unavailable_error}
      - {type: class, name: AdmissionPermit}
      - {type: function, name: admit_intake}
    semantic_anchors: [{type: constant, name: DEFAULT_QUEUE_NAME}, {type: function, name: get_rq_queue}, {type: constant, name: _NO_RETRY}]
  - path: src/mkobi/services/file_processing.py
    targets: [{type: function, name: process_upload_with_session}]
    semantic_anchors: [{type: call, name: validate_file}, {type: call, name: create_log}, {type: function, name: _deliver_committed_upload}]
  - path: src/mkobi/services/ingestion_batch_service.py
    targets: [{type: method, name: finalize}, {type: method, name: load}, {type: method, name: managed_target}]
    semantic_anchors: [{type: call, name: accept_admission}, {type: call, name: confirm_load}, {type: method, name: _deliver}]
  - path: src/mkobi/db/repositories/ingestion_batch_repo.py
    targets: [{type: method, name: accept_admission}, {type: method, name: confirm_load}, {type: method, name: revoke_and_redeliver}]
    semantic_anchors: []   # read-only: the gate sits before these, never inside them
  - path: src/mkobi/models/enums.py
    targets: [{type: enum_member, name: ErrorCode.UPLOAD_QUEUE_UNAVAILABLE}]
    semantic_anchors: []
  - path: src/mkobi/utils/exceptions.py
    targets: [{type: mapping, name: _ERROR_CODE_STATUS_MAP}, {type: mapping, name: _ERROR_CODE_TITLE_MAP}]
    semantic_anchors: [{type: constant, name: HTTP_503_SERVICE_UNAVAILABLE}]
  - path: src/mkobi/api/schemas/responses.py
    targets: [{type: constant, name: error_503_storage_unavailable}, {type: constant, name: error_503}]
    semantic_anchors: []
  - path: src/mkobi/api/routes/upload.py
    targets: [{type: function, name: upload_file_endpoint}]
    semantic_anchors: [{type: property, name: responses[503]}]
  - path: src/mkobi/api/routes/ingestion_batches.py
    targets: [{type: function, name: finalize_batch}, {type: function, name: load_batch}]
    semantic_anchors: [{type: function, name: upload_member}]
  - path: src/mkobi/config.py
    targets: [{type: class, name: QueueSettings}]
    semantic_anchors: [{type: call, name: setting_field_metadata}, {type: config_key, name: managed_batch.job_timeout_seconds}]
  - path: src/mkobi/queue_exporter.py
    targets:
      - {type: function, name: collect_snapshot}
      - {type: function, name: render_prometheus}
    semantic_anchors: [{type: constant, name: CONFIGURED_QUEUE_NAMES}, {type: literal, name: "mkobi_rq_queue_depth"}]
  - path: frontend/src/features/upload/api/ingestionBatchApi.ts
    targets: [{type: function, name: classifyIngestionBatchError}]
    semantic_anchors: []
  - path: frontend/src/features/upload/model/useManagedBatchController.ts
    targets: [{type: function, name: isDefiniteRefusal}, {type: function, name: settleWriteFailure}, {type: function, name: markUncertain}]
    semantic_anchors: []
  - path: frontend/src/shared/types/enums.ts
    targets: [{type: type_alias, name: ErrorCode}]
    semantic_anchors: []
  - path: frontend/src/shared/api/errorMessages.ts
    targets: [{type: mapping, name: error sentences}]
    semantic_anchors: []
  - path: frontend/src/features/upload/model/errorMessages.ts
    targets: [{type: mapping, name: upload feature sentences}]
    semantic_anchors: []
  - path: .ai/context/openapi.json
    targets: [{type: module, name: regenerated contract}]
    semantic_anchors: []
  - path: frontend/src/shared/api/generated/api.ts
    targets: [{type: module, name: regenerated client}]
    semantic_anchors: []
  - path: docker/docker-compose.yml
    targets: [{type: service_env, name: app and worker QUEUE__ projection}]
    semantic_anchors: []
  - path: .env.example
    targets: [{type: config_key, name: QUEUE__WAITING_BUDGET_SECONDS}]
    semantic_anchors: []
  - path: docs/08-security/error-format.md
    targets: [{type: section, name: error catalogue}]
    semantic_anchors: []
  - path: docs/03-processing/processing-api.md
    targets: [{type: section, name: error table}]
    semantic_anchors: []
  - path: docs/10-deployment/deployment.md
    targets: [{type: section, name: queue metrics and admission envelope}]
    semantic_anchors: []
  - path: docs/99-reference/error-handling-guide.md
    targets: [{type: section, name: retry guidance}]
    semantic_anchors: []
changes:
  - action: permit_protocol
    description: >
      Implement P3/P4/P5 in core/task_queue.py only: one EVAL over the real queue key
      from the cached rq.Queue, a sorted-set permit family derived from
      DEFAULT_QUEUE_NAME, a monotone refusal counter in Redis, prune-then-read-then-
      admit, a token minted per gate attempt, and a context manager that releases in
      finally. Reuse get_rq_queue's transport bounds and _NO_RETRY; block the event
      loop only through asyncio.to_thread, exactly as enqueue_job does.
  - action: derived_depth_and_settings
    description: >
      Add pure admission_depth plus the QueueSettings group (waiting_budget_seconds,
      permit_ttl_seconds, retry_after_seconds) with setting_field_metadata, truthful
      consumers and the derived-limit relation asserted (retry_after x 3 <=
      admission_timeout_seconds; shipped defaults 30 x 3 <= 120). Project the keys
      through compose and .env.example; regenerate the settings catalog.
  - action: refusal_constructor
    description: >
      queue_unavailable_error is the single construction site for the code, the 503
      status and the finite Retry-After, path-free and content-free. Import-time
      vocabulary guard must still pass (both maps complete).
  - action: legacy_gate
    description: >
      In process_upload_with_session, acquire the permit after validate_file succeeds
      and before create_log(STARTED), and release in a finally that encloses the
      commit, the move and the delivery attempt. Leave enqueue_processing_job and
      _deliver_committed_upload unchanged.
  - action: managed_gates
    description: >
      In finalize, gate after managed_target and before the accept_admission
      transition; in load, gate after managed_target and before confirm_load. Both
      share the same code, status and header. Never gate inside _deliver, never gate
      create/upload_member, never gate the reconciler, the worker or await_confirmation.
  - action: refusal_contract
    description: >
      Add the code to ErrorCode and both maps; declare one 503 per route (extend the
      single upload_file_endpoint entry to name both codes; add one shared retryable
      503 entry to finalize_batch and load_batch); regenerate openapi.json and the
      generated TS; update the three hand mirrors and their parity/totality tests and
      the four documents.
  - action: exporter_series
    description: >
      Add the three additive series to queue_exporter with ZCOUNT semantics for
      permits, unchanged depth meaning, and absence (never zero) on a failed scrape.
      /health/detailed gains nothing.
  - action: client_class
    description: >
      Add the retryable kind for 503 + UPLOAD_QUEUE_UNAVAILABLE, make that answered
      refusal a definite refusal for the write fence, keep the retained intent and the
      replayed (generation, warning_revision) tuple, and render the retry sentence on
      the legacy upload surface. Never re-create or re-PUT to escape a 503.
  - action: tests
    description: >
      Cover the depth boundary and floor, nearly-full/full decisions, permit identity,
      expiry recovery, late-release no-op, Retry-After agreement, one-answer
      construction, and queue-key agreement. Behaviour: refusal before acceptance
      creates no row and no artifact, retry after drain succeeds exactly once,
      unverifiable Redis refuses identically, and the recovery paths (settlement sweep,
      reconciler redelivery, worker) still work at a full queue. Managed: refused
      finalize leaves ADMITTING/generation 1/job id and staged bytes intact; refused
      load keeps generation, warning_revision and prepared_references; a retried
      finalize delivers one job; delivery_uncertain keeps its §P2 meaning. Frontend:
      the four classifier/controller cases. Burst across processes: exactly the limit
      admitted, depth + permits never above it. Exporter: permit gauge, refusal
      monotonicity, absent series on failure, depth excluding permits.
acceptance_criteria:
  - full, nearly full and unverifiable Redis return the documented retry behaviour before anything durable exists
  - a refusal leaves no processing log, no QUEUED transition, no generation bump and no artifact change
  - burst tests across processes stay within the derived envelope (waiting + permits + at most 1 running)
  - retry after drain succeeds without losing managed members, duplicating delivery or stranding a legacy row
  - existing managed recovery, the legacy settlement sweep and enqueue_processing_job continue at a full queue
  - the client shows a retryable state and can retry a refused finalize/load without an uncertainty dead end
  - exactly one 503 declaration per route; openapi.json, generated TS, enums, error sentences and the documents agree
  - queue depth keeps its meaning and the new series are absent (not zero) on a failed scrape
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_task_queue.py tests/test_rq_worker.py tests/test_legacy_delivery_acceptance.py tests/test_legacy_delivery_claim.py tests/test_legacy_delivery_settlement.py
  - .\Makefile.ps1 test-select tests/dashboard_packages/test_batch_api.py tests/dashboard_packages/test_batch_transport.py tests/dashboard_packages/test_batch_recovery.py
  - .\Makefile.ps1 test-select tests/test_queue_exporter.py tests/test_openapi.py tests/test_config.py tests/test_error_code_vocabulary_guards.py
  - .\Makefile.ps1 config-check --contracts
  - .\Makefile.ps1 migration-check
  - npm --prefix frontend run test -- src/features/upload
  - npm --prefix frontend run check
  - npm --prefix frontend run lint
out_of_scope:
  - plan 05's post-commit legacy lifecycle (the compensated FILE_PROCESSING_ERROR path stays as a recorded exemption, F.2)
  - deployment-specific per-tier depths (operator decision)
  - a second consumer replica (single-consumer deployment contract)
  - any in-process metrics endpoint, a new health component, or an alert rule
```

#### U05 — Effective-filter runtime consumption

```yaml
id: u05_cht_015_runtime_consumption
title: Effective-filter runtime consumption
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 3 (consumers) and step 4 (rollout) (old B27), binding decisions B.1 D1-D5
priority: high
depends_on: []
external_blockers: []   # plan 05 publication boundary landed in both halves
description: >
  Make the existing resolver the single owner of the canonical field on the standalone
  path, so the stored dimension, the option key, the submitted key and the repository
  predicate name one string, and retire the two rival rules. Managed packages keep
  their own identity unchanged.
goals:
  - store, option, submitted and predicate keys share one canonical field for standalone dashboards
  - rows and options are still captured under the existing write guard, in one transaction
  - the dead canonical_filter_fields rule is retired, with the reversal recorded
  - managed option keys and dims keys are byte-identical to before
files:
  - path: src/mkobi/services/effective_filters.py
    targets: [{type: function, name: resolve_effective_filters}]
    semantic_anchors: [{type: function, name: _canonical_field}, {type: function, name: normalize_options}]
  - path: src/mkobi/services/aggregation_service.py
    targets: [{type: method, name: aggregate_for_dashboard}, {type: method, name: extract_filter_values}]
    semantic_anchors: [{type: local, name: dashboard_filter_dim_names}, {type: parameter, name: canonical_fields}]
  - path: src/mkobi/workers/data_worker.py
    targets: [{type: function, name: _store_aggregates}]
    semantic_anchors: [{type: call, name: extract_filter_values}, {type: call, name: save_filter_values}, {type: call, name: clear_dashboard_values}]
  - path: src/mkobi/services/managed_dashboard_guard.py
    targets: [{type: function, name: canonical_filter_fields}]
    semantic_anchors: [{type: function, name: package_binding}, {type: method, name: ManagedDashboardGuard.legacy_upload}]
  - path: src/mkobi/services/data_service.py
    targets: [{type: method, name: validate_filter_values}]
    semantic_anchors: [{type: function, name: _declared_filter_types}]
  - path: src/mkobi/api/routes/data.py
    targets: [{type: function, name: get_aggregated_data_endpoint}]
    semantic_anchors: [{type: call, name: validate_filter_values}, {type: call, name: refuse_managed_legacy_read}]
  - path: src/mkobi/services/dashboard_service.py
    targets: [{type: method, name: _effective_filters}]
    semantic_anchors: [{type: function, name: package_binding}]
  - path: src/mkobi/db/repositories/dashboard_filter_repo.py
    targets: [{type: method, name: get_bound_filter_definitions}]
    semantic_anchors: []
  - path: tests/test_data_worker.py
    targets: [{type: class, name: TestStoreAggregates}, {type: class, name: TestFilterVocabularyRebuild}, {type: class, name: TestAppendMeasureContract}]
    semantic_anchors: []
  - path: tests/test_aggregation_service.py
    targets: [{type: module, name: aggregation field-list coverage}]
    semantic_anchors: []
  - path: tests/dashboard_packages/test_package_data_boundaries.py
    targets: [{type: module, name: canonical_filter_fields expectation}]
    semantic_anchors: []
  - path: tests/dashboard_packages/test_batch_publication.py
    targets: [{type: module, name: managed option-key parity}]
    semantic_anchors: []
changes:
  - action: canonical_alias
    description: >
      Extend resolve_effective_filters with the D4 submitted-key resolution: exact
      field, else a bound name that maps to exactly one field, else unchanged. Expose
      it so DataService can call it, and issue the bound-filter read only when a
      submitted key is unresolved after the exact match.
  - action: field_list_contract
    description: >
      Change aggregate_for_dashboard's filter parameter from a bound-filter list plus
      a name->field map to the ordered, deduplicated effective field list, keeping the
      existing "only group by columns present in the frame" rule, so a declaration-only
      field enters every chart's group-by. extract_filter_values keys by field and reads
      dims[field]; a field absent from the frame yields no key, never an empty list.
  - action: legacy_consumer
    description: >
      In _store_aggregates resolve the effective definitions once, inside the caller's
      transaction, from the config declarations plus one dashboard-scoped
      get_bound_filter_definitions read; pass the field list to aggregation and the
      option writer. Do not commit, do not re-read dashboards.config, do not reorder the
      landed guards (empty-selection guards before both clears, vocabulary cleared before
      the has-filters guard, one DISTINCT source for both modes).
  - action: retire_dead_rule
    description: >
      Retire managed_dashboard_guard.canonical_filter_fields and its import in
      data_worker; replace the boundary it protected with the managed parity test. The
      commit message must record the deliberate reversal of its docstring claim
      ("legacy config.field has no global new interpretation").
  - action: managed_fence
    description: >
      Keep dashboard_service._effective_filters returning None for a package-bound
      dashboard and leave rebuild_options, owned_name, store_prepared and
      publish_prepared structurally untouched. The year -> date alias stays in the
      managed worker; do not fold it into the resolver and do not delegate it to
      dashboard_query_repo in this block (F.1 risk 6).
  - action: canonicalise_submitted
    description: >
      Apply the alias in DataService.validate_filter_values before the predicate is
      built, keeping the permissive arms (no filters key; undeclared key) and the
      existing 422 range/multiselect refusals unchanged. Keys are never passed through
      render_dimension_scalar; only values are.
  - action: tests
    description: >
      Cover: publish a legacy upload where a bound filter's name differs from its
      config.field and assert the stored dims key, the dashboard_filter_values key and
      GET /dashboards/{id}/filter-values?filter_name=<field> all name the field and that
      string is accepted as the request key; extract_filter_values field-keying; a
      declaration-only field entering the group-by; the alias (exact, unambiguous,
      ambiguous, unknown); the full API round trip including a filter-only field absent
      from the axes; managed parity (option keys, dims keys, legacy upload still 403);
      and merge re-derivation (numeric values still match through
      render_dimension_scalar, null arm untouched). Re-derive the six
      _store_aggregates sequence tests against the merged module; never widen them.
acceptance_criteria:
  - after publication the UI can display, select and round-trip the same field a non-browser caller can submit
  - stored rows carry the canonical field key, including for charts whose grouping does not contain it
  - canonical_filter_fields no longer exists on the call path and the reversal is recorded
  - managed option keys, dims keys and the package-bound legacy refusal are unchanged
  - authorization and the bounded aggregate statement count are preserved
  - an old bound-name key still works when it resolves unambiguously, and an ambiguous one is never guessed
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_data_worker.py tests/test_aggregation_service.py tests/test_filter_values_consistency.py tests/test_dashboards_filters_api.py tests/test_accessible_dashboard_filter.py
  - .\Makefile.ps1 test-select tests/dashboard_packages
  - .\Makefile.ps1 config-check --contracts
out_of_scope:
  - the publication boundary itself (plan 05)
  - readiness, the 409 and the availability member (U06)
  - frontend projection consumption (U03) and defaults (U07)
  - any rewrite of stored filter rows or their definitions
  - the managed year -> date alias delegation (needs its own parity proof)
```

#### U03 — Filter projection consumption

```yaml
id: u03_cht_013_projection_consumption
title: Filter projection consumption
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 5 (filter UI and initialization) — projection half (old B29), binding decision B.1 D8
priority: medium
depends_on: [u05_cht_015_runtime_consumption]
external_blockers: []   # projection on the wire (B10 landed); generated component present
description: >
  The client adapter still rebuilds a partial filter shape from config.filters and drops
  options and default. Derive the projection type from the generated schema and map it
  into one normalized control model whose selection key is the canonical field.
goals:
  - no hand mirror of the generated projection type
  - static scalar and labeled options survive the adapter with one value semantics
  - defaults reach the controls
  - a null projection means "no standalone control set", never a config.filters fallback
files:
  - path: frontend/src/shared/types/api.types.ts
    targets: [{type: type_alias, name: DashboardEffectiveFilters}, {type: interface, name: FilterDetail}, {type: interface, name: FilterConfig}]
    semantic_anchors: [{type: reference, name: "components['schemas']['EffectiveFilters']"}]
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: local, name: filterDetails}]
    semantic_anchors: [{type: hook, name: useMemo}, {type: property, name: dashboard.config.filters}]
  - path: frontend/src/features/dashboards/ui/DashboardFilters.tsx
    targets: [{type: component, name: FilterField}, {type: interface, name: FilterFieldProps}]
    semantic_anchors: [{type: field, name: config.options}, {type: field, name: config.source}]
  - path: frontend/src/features/dashboards/__tests__/DashboardView.test.tsx
    targets: [{type: test, name: projection-driven controls}]
    semantic_anchors: []
  - path: frontend/src/shared/types/__tests__/apiDtoContract.test.ts
    targets: [{type: test, name: generated-schema parity}]
    semantic_anchors: [{type: reference, name: expectTypeOf}]
changes:
  - action: derive_type
    description: >
      Add DashboardEffectiveFilters (and the nested aliases it needs) from
      components['schemas']['EffectiveFilters'], set DashboardDetail.effective_filters
      to it or null, and add an expectTypeOf parity test in the B08 pattern. Never
      hand-write the shape and never reuse the unrelated generated FilterConfig.
  - action: reshape_control_model
    description: >
      Re-shape FilterDetail to carry field (selection key), display name, type, multi,
      source, options as {label, value}[], default, origins and filterId; map the
      delivered projection 1:1 and re-normalize nothing (the server already deduped).
      FilterConfig stops being the control model.
  - action: submission_key
    description: >
      Key each control and the aggregate request on the definition's field, which is the
      key U05 made canonical and the alias made backward-compatible. Local filter state
      and the request payload therefore carry field, not name.
  - action: conflicts_and_null
    description: >
      Map EffectiveFilters.conflicts into the control set: a blocking conflict
      (filter_type_not_evaluable, conflicting_declarations, conflicting_bindings)
      publishes no definition and renders no control; duplicate_bindings renders both
      control and advisory. effective_filters null renders no standalone control set and
      must not fall back to dashboard.config.filters.
acceptance_criteria:
  - static scalar and labeled options render the same value semantics with stable selection keys
  - defaults and options from the projection reach the controls
  - no hand-written mirror of the generated projection type exists
  - a null projection renders no standalone control set and does not reconstruct one from config
  - a filter-only field absent from the graph axes is still present as a control
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/DashboardView.test.tsx src/features/dashboards/__tests__/filter-persistence.test.tsx src/features/dashboards/__tests__/filter-range-removal.test.tsx src/shared/types/__tests__
  - npm --prefix frontend run check
  - npm --prefix frontend run lint
out_of_scope:
  - the backend projection and readiness (B10, U05, U06)
  - first-request gating, reset semantics, unavailable-control rendering and the numeric-zero operand fix (U07)
  - managed filter controls and managed package bindings
```

#### U06 — Readiness, the new 409, and upload-completion invalidation

```yaml
id: u06_cht_015_readiness
title: Readiness, the new 409, and upload-completion invalidation
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 4 (existing filters and rollout) (old B28) plus design §7 gap 2; binding decisions B.1 D5-D7, B.3 E1
priority: medium
depends_on: [u05_cht_015_runtime_consumption, u03_cht_013_projection_consumption]
external_blockers: []   # no plan-14 index required (design §6)
description: >
  A request selecting a declared but unavailable dimension must get a named RFC 9457
  conflict instead of a blank chart, the detail read must publish the same verdict so the
  UI can mark the control before submitting, and a rebuild must invalidate the cached
  detail. One rule, two surfaces, no cache and no schema change.
goals:
  - the four states stay distinguishable: zero rows, missing dimension, JSON null, zero-match filter
  - unfiltered access is unchanged for every historical dashboard
  - the detail projection's availability equals what the aggregate boundary enforces
  - readiness is re-derived per request, so a rebuild needs no invalidation protocol on the server
  - a package-bound dashboard never receives the dimension refusal
files:
  - path: src/mkobi/services/effective_filters.py
    targets: [{type: function, name: filter_readiness}]
    semantic_anchors: [{type: function, name: resolve_effective_filters}]
  - path: src/mkobi/models/dashboard.py
    targets: [{type: class, name: EffectiveFilterDefinition}, {type: class, name: EffectiveFilters}]
    semantic_anchors: [{type: field, name: EffectiveFilterDefinition.default}]
  - path: src/mkobi/services/dashboard_service.py
    targets: [{type: method, name: _effective_filters}, {type: method, name: _dashboard_to_read}]
    semantic_anchors: [{type: function, name: package_binding}]
  - path: src/mkobi/services/data_service.py
    targets: [{type: method, name: validate_filter_values}]
    semantic_anchors: [{type: method, name: dashboard_config}, {type: function, name: _declared_filter_types}]
  - path: src/mkobi/db/repositories/dashboard_filter_values_repo.py
    targets: [{type: method, name: has_values_for}]
    semantic_anchors: [{type: method, name: get_filter_values}, {type: index, name: idx_dashboard_filter_values_lookup}]
  - path: src/mkobi/db/repositories/aggregated_data_repo.py
    targets: [{type: method, name: dimension_presence}]
    semantic_anchors: [{type: method, name: _dashboard_filter_conditions}, {type: method, name: _graph_filter_conditions}]
  - path: src/mkobi/models/enums.py
    targets: [{type: enum_member, name: ErrorCode.DASHBOARD_FILTER_DIMENSION_UNAVAILABLE}]
    semantic_anchors: []
  - path: src/mkobi/utils/exceptions.py
    targets: [{type: mapping, name: _ERROR_CODE_STATUS_MAP}, {type: mapping, name: _ERROR_CODE_TITLE_MAP}]
    semantic_anchors: [{type: constant, name: HTTP_409_CONFLICT}]
  - path: src/mkobi/api/routes/data.py
    targets: [{type: function, name: get_aggregated_data_endpoint}]
    semantic_anchors: [{type: call, name: validate_filter_values}, {type: call, name: refuse_managed_legacy_read}]
  - path: .ai/context/openapi.json
    targets: [{type: module, name: regenerated contract}]
    semantic_anchors: []
  - path: frontend/src/shared/api/generated/api.ts
    targets: [{type: module, name: regenerated client}]
    semantic_anchors: []
  - path: frontend/src/shared/types/enums.ts
    targets: [{type: type_alias, name: ErrorCode}]
    semantic_anchors: []
  - path: frontend/src/shared/api/errorMessages.ts
    targets: [{type: mapping, name: error sentences}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: property, name: UploadModal.onUploadComplete}]
    semantic_anchors: [{type: call, name: invalidateAggregatedData}, {type: call, name: invalidateFilterValues}, {type: call, name: useInvalidateDashboard}]
  - path: src/mkobi/api/schemas/responses.py
    targets: [{type: constant, name: error_409}]
    semantic_anchors: []   # reuse the generic entry unless the route's convention is a code-specific one
  - path: docs/02-dashboards/dashboards-api.md
    targets: [{type: section, name: effective filters and the dimension-unavailable refusal}]
    semantic_anchors: []
  - path: docs/08-security/error-format.md
    targets: [{type: section, name: error catalogue}]
    semantic_anchors: []
  - path: tests/test_aggregated_read_path.py
    targets: [{type: class, name: TestAggregateReadStatementCount}]
    semantic_anchors: [{type: class, name: _StatementCounter}]
  - path: tests/test_accessible_dashboard_filter.py
    targets: [{type: module, name: readiness states}]
    semantic_anchors: []
  - path: tests/test_filter_values_consistency.py
    targets: [{type: module, name: vocabulary readiness}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/__tests__/DashboardView.upload-invalidation.test.tsx
    targets: [{type: test, name: upload completion invalidation}]
    semantic_anchors: []
changes:
  - action: readiness_predicate
    description: >
      Implement D7 in effective_filters: a pure verdict function plus two bounded probes.
      Vocabulary first (one indexed seek); on silence one statement answering has_rows
      and key_present; never cache. Where a mixed generation is knowable (a bound filter
      whose name differs from its field, both keys present in dims), report
      generation_mixed. Return immediately and do nothing for a package-bound dashboard.
  - action: publish_availability
    description: >
      Add availability (ready | unavailable | no_data) plus an optional
      unavailable_reason to EffectiveFilterDefinition and populate it in
      dashboard_service._effective_filters for the standalone path only. Assemble on top
      of the landed permission/scalar config path; do not re-read dashboards.config and do
      not disturb include_effective_filters=False callers.
  - action: enforce_at_admission
    description: >
      Add the refusal as step 3 of validate_filter_values, after the permissive arms and
      the existing 422 refusals, before the route's package refusal, and skip it entirely
      when package_binding(config) is not None. Unfiltered requests return before any
      readiness work. Payload per D6, denied detail free of row counts and limits.
  - action: statement_budget
    description: >
      A filtered request adds one grouped vocabulary statement for all submitted fields; the
      degraded path adds one aggregate presence probe per silent field; the aggregate page
      statement count is unchanged; unfiltered adds none. Add the admission-side counts beside
      B18's read pins; never widen an existing assertion.
  - action: contract_and_invalidation
    description: >
      Register the 409 in both maps and the aggregate route's declaration (reusing the
      generic error_409 entry unless the route already carries a code-specific 409),
      regenerate openapi.json and the generated TS, update the hand mirrors and their
      parity tests, and add the detail invalidation to UploadModal.onUploadComplete (E1)
      so a rebuild cannot leave stale availability cached.
  - action: tests
    description: >
      Nine readiness cases plus the plan-check record: canonical key absent -> 409
      dimension_absent while unfiltered stays 200; rebuilt data with an unmatched value ->
      200 empty; no rows -> 200 empty; all-null vocabulary -> ready and a concrete value
      -> 200 empty; mixed generation -> 409 generation_mixed; detail availability equals
      the enforced outcome; the statement budget; a real-PostgreSQL plan record for both
      probe arms (access path, not latency); and the code present in every mirror. Add
      the upload-completion detail-invalidation assertion.
acceptance_criteria:
  - an old generation missing the required dimension keeps the unfiltered chart readable and returns the named 409, including for direct API clients
  - on rebuilt data a legitimate value with no matches returns an ordinary empty result
  - zero rows, a missing dimension, a JSON null and a zero-match filter remain four distinct answers
  - the detail projection's availability and the aggregate boundary's answer are derived from one rule and agree
  - a package-bound dashboard still answers the package refusal and never the dimension refusal
  - authorization and the bounded statement counts are preserved; the admission-side count is added, not widened
  - the new code is in every mirror and the parity tests pass; no migration and no index are authored
  - upload completion invalidates the dashboard detail alongside aggregated data and filter values
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_aggregated_read_path.py tests/test_accessible_dashboard_filter.py tests/test_filter_values_consistency.py tests/test_dashboards_filters_api.py tests/test_dashboards_api.py tests/test_openapi.py tests/test_error_code_vocabulary_guards.py
  - .\Makefile.ps1 config-check --contracts
  - .\Makefile.ps1 migration-check
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/DashboardView.upload-invalidation.test.tsx src/shared/api/__tests__
  - npm --prefix frontend run check
out_of_scope:
  - any schema change (a discovered need stops the block for plan 14)
  - frontend unavailable-control rendering, defaults and gating (U07)
  - rewriting stored rows or definitions
```

#### U07 — Defaults, initialization, unavailable controls, numeric zero

```yaml
id: u07_cht_014_defaults_and_gating
title: Defaults, initialization, unavailable controls and numeric zero
type: implementation
status: pending
source_reference: .ai/plans/postaudit/dashboard-chart-performance/16-chart-presentation-contract-remediation-plan.md
source_section: Implementation sequence — step 5 (initialization and gating) (old B30); binding decisions B.1 D9-D10, B.3 E2
priority: high
depends_on: [u03_cht_013_projection_consumption, u06_cht_015_readiness]
external_blockers: []   # readiness member published by U06
description: >
  The standalone path ignores defaults and issues a preliminary unfiltered request, reset
  removes the storage key instead of recording an explicit clear, an unavailable declared
  field is invisible, and a numeric zero selection is dropped by the control. Fix all
  four from the served projection, with no client-side derivation of policy.
goals:
  - the first chart request already carries defaults or valid saved overrides
  - no preliminary unfiltered request for a dashboard with active defaults
  - reset persists an explicit cleared state that survives reload
  - an unavailable declared dimension renders a marked control and contributes no key
  - dynamic options are queried only for data-backed controls
  - a numeric zero survives as a selection value
files:
  - path: frontend/src/features/dashboards/api/dashboardApi.ts
    targets: [{type: function, name: useAggregatedData}, {type: function, name: useDashboard}, {type: function, name: useFilterValues}]
    semantic_anchors: [{type: constant, name: dashboardDetailQueryKey}, {type: constant, name: filterValuesQueryKey}]
  - path: frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx
    targets: [{type: function, name: loadPersistedFilters}, {type: function, name: shouldPreserveFilters}, {type: component, name: UnmanagedDashboardView}]
    semantic_anchors: [{type: hook, name: useMemo}, {type: function, name: handleResetFilters}]
  - path: frontend/src/features/dashboards/ui/DashboardFilters.tsx
    targets: [{type: component, name: FilterField}, {type: component, name: DashboardFilters}]
    semantic_anchors: [{type: constant, name: debounce interval}, {type: property, name: value fallback}]
  - path: frontend/src/features/dashboards/__tests__/filter-persistence.test.tsx
    targets: [{type: test, name: reset clears filter values from sessionStorage on explicit reset}]
    semantic_anchors: [{type: literal, name: "dashboard-filters-<dashboardId>"}]
  - path: frontend/src/features/dashboards/__tests__/filter-range-removal.test.tsx
    targets: [{type: module, name: removed range control}]
    semantic_anchors: []
  - path: frontend/src/features/dashboards/__tests__/DashboardView.test.tsx
    targets: [{type: module, name: first-request and reset coverage}]
    semantic_anchors: []
changes:
  - action: storage_envelope
    description: >
      Replace the raw session entry with {v: 2, cleared: boolean, values: {...}} per
      dashboard id. Absent means "no restore requested"; cleared: true means the user
      reset; cleared: false restores valid values only. Keep the per-id key shape. A stale
      key for another dashboard id is ignored.
  - action: derived_seed
    description: >
      Derive the applied filter value with useMemo from (dashboardId, projection,
      restored): valid restored entries intersected with the definitions, then defaults of
      the remaining ready definitions, then nothing for unavailable/unsupported
      definitions. default === [] is an explicit clear and is never replaced; default ===
      null is "no default declared". Never persist the seed until the user changes
      something; never reconcile inside an effect.
  - action: first_request_gate
    description: >
      Add enabled = detailReady && seeded to useAggregatedData, where detailReady is true
      as soon as React Query has a detail (synchronously from cache on warm navigation).
      No preliminary unfiltered request. Query dynamic choices only when the control's
      source is 'data' by adding enabled to useFilterValues.
  - action: reset_semantics
    description: >
      Reset writes cleared: true, keeps the chart unfiltered and no longer removes the key,
      so a reload cannot resurrect a default. Revise the pinned filter-persistence
      expectation to the explicit-cleared-state contract and record the reason (plan 16
      requires the distinction; the old expectation asserted removal).
  - action: unavailable_control_and_zero
    description: >
      Render a definition whose availability is unavailable as a disabled control carrying
      the unavailable-pending-rebuild text, excluded from the request payload while the
      chart keeps serving rows; keep draft/apply/debounce aligned with the first-request
      value. Fix the value fallback so 0 and '' survive (null/undefined test, not a
      truthiness test) and normalize operands once to the closed wire union.
  - action: tests
    description: >
      Cover: one aggregated request carrying the default and zero unfiltered requests; a
      valid restored value beating a default and an invalid one falling back; warm
      navigation reusing the cached detail without an extra detail request; reset
      persisting cleared: true with the key present; a deliberate no-restore navigation
      seeding fresh defaults; a stale key for another id ignored; an unavailable field
      contributing no key while the chart renders; a data-backed control querying options
      and a static one issuing zero requests; numeric zero and empty string surviving; and
      the managed filter suite unchanged.
acceptance_criteria:
  - the very first chart request carries defaults or valid saved overrides
  - no preliminary unfiltered request is issued for a dashboard with active defaults
  - reset, separate dashboard ids, explicit no-restore navigation and stale keys behave as specified, and reload cannot resurrect a default
  - an unavailable declared dimension is marked, contributes no key, and the chart stays readable
  - a data-backed control queries options; a static-option control issues none
  - a numeric zero and an empty string survive as selection values
  - managed package filters behave exactly as before
tests_to_run:
  - npm --prefix frontend run test -- src/features/dashboards/__tests__/filter-persistence.test.tsx src/features/dashboards/__tests__/filter-range-removal.test.tsx src/features/dashboards/__tests__/DashboardView.test.tsx src/features/dashboards/__tests__/DashboardView.upload-invalidation.test.tsx src/features/dashboards/__tests__/ManagedDashboardFilters.test.tsx
  - npm --prefix frontend run check
  - npm --prefix frontend run lint
  - npm --prefix frontend run build
out_of_scope:
  - backend readiness and projection work (U05/U06)
  - managed filter defaults (already implemented)
  - any client-side derivation of a default or availability the server did not publish
```

#### U08 — Closure items

```yaml
id: u08_closure_items
title: Closure items — DP-205 reconciliation, long-tick lease test, plan-10/14 bookkeeping
type: implementation
status: pending
source_reference: .ai/plans/86-dashboard-chart-performance-execution.md
source_section: §4 deferred couplings and §D.1 unblocking assessment (read-only source)
priority: low
depends_on: [u05_cht_015_runtime_consumption]
external_blockers: []   # plan 05 DP-205, plan 03 TXN-205 and plan 10 all landed
description: >
  Close the four deferred couplings whose blockers are gone. Three are reconciliation
  or verification duties created by the merge; one is a documented non-action. The batch-86
  B03 prose and fixtures were written against a str() canonicalisation that DP-205 replaced;
  the merge index already shows DP-205-aligned prose and re-derived spellings, so this block
  certifies and completes the work rather than starting it.
goals:
  - B03's measured canonicalisation, prose and fixtures state DP-205's rule
  - plan 03's deferred DF5 long-tick lease acceptance exists as a real test
  - PERF-209 and PERF-206 are recorded as owned-and-cleared by plan 10
  - PERF-203's digest index stays deferred, with the absence of evidence recorded
files:
  - path: src/mkobi/data/storage/manager.py
    targets: [{type: constant, name: MAX_CANONICAL_DIMS_BYTES}, {type: function, name: _canonicalize_dims}, {type: function, name: _canonicalize_dim_scalar}, {type: function, name: _canonical_dims_text}, {type: function, name: _enforce_dims_byte_budget}, {type: class, name: DimensionWidthExceededError}]
    semantic_anchors: [{type: function, name: render_dimension_scalar}]
  - path: tests/test_storage_manager.py
    targets: [{type: module, name: canonical spelling fixtures}]
    semantic_anchors: [{type: function, name: render_dimension_scalar}]
  - path: docs/09-database/schema-processing.md
    targets: [{type: section, name: dimension width census}]
    semantic_anchors: []
  - path: tests/test_data_worker.py
    targets: [{type: class, name: TestReconcilerLeaseRenewalThroughoutTick}]
    semantic_anchors: [{type: function, name: _sweep_stale_temp_files_off_loop}, {type: function, name: _renew_lease_while_holder}]
changes:
  - action: certify_dp205_reconciliation
    description: >
      Verify one canonicalizer (render_dimension_scalar), one byte measurement over its
      output, and prose that describes DP-205 rather than str(). Re-derive every fixture
      that pins a rendered spelling (int, float, bool, signed zero, non-finite, integral
      float within +/-2**53, non-numeric text) and the byte-budget neighbours above and
      below the limit. Where the merge already did this, record the evidence; do not
      re-edit settled text.
  - action: reopen_df5
    description: >
      Re-open plan 03's deferred acceptance as a real test in
      TestReconcilerLeaseRenewalThroughoutTick: a tick longer than the lease TTL
      *including* the filesystem sweep, with the sweep blocked, proves renewal still runs
      and the lease stays effective until the offloaded thread exits (B01 removed the
      reason it was vacuous). Do not change lease semantics.
  - action: record_cleared_ownership
    description: >
      Record in this plan's section F that PERF-209's Nginx log_format and exporter are
      shipped by plan 10 (OPS-025, mkobi_redacted, queue-metrics) and PERF-206's pool
      envelope is owned by plan 10 (DatabaseSettings with validate_pool_size_not_unbounded),
      so no B26/B11 work item remains beyond the operator's values and the measured
      evidence already recorded in B23. No code change.
  - action: record_index_deferral
    description: >
      Record that PERF-203's digest index / persisted dimension type stays deferred: plan 14
      added only ix_ingestion_paging and not (dashboard_id, graph_id, id), and no
      measurement yet justifies the cutover. No migration, no index, no DDL.
acceptance_criteria:
  - every pinned canonical spelling matches render_dimension_scalar and the byte budget is measured over its output
  - module prose contains no false claim about str() or about a JSON-string-only leaf rule
  - the long-tick lease test exists, is not skipped, and fails if the sweep blocks renewal
  - PERF-209, PERF-206 and PERF-203 dispositions are recorded with their owner and evidence
  - no DDL, no migration, no index, and no lease-semantics change is introduced
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_storage_manager.py tests/test_storage_set_based_write.py tests/test_aggregate_row_caps.py tests/test_data_worker.py
  - .\Makefile.ps1 migration-check
out_of_scope:
  - PERF-203's digest column and index (plan 14, needs the D7 measurement)
  - plan 03 lease renewal semantics (TXN-205)
  - editing plan 86 (rule A.5.11)
```

#### U09 — Deterministic list ordering, pagination, per-block evidence

```yaml
id: u09_deterministic_listing
title: Deterministic list ordering and pagination, per-block evidence
type: implementation
status: pending
source_reference: .ai/plans/86-dashboard-chart-performance-execution.md
source_section: §H.2 residual follow-ups R1 and R3 (read-only source)
priority: low
depends_on: [u08_closure_items]
external_blockers: []
description: >
  Batch-86's list assertions were made page-independent up to MAX_LIST_LIMIT but not
  ordering-independent, because the dashboard and processing-log lists paginate without a
  total order. Give both families a deterministic order so offset paging cannot repeat or
  skip a record, and record per-block command evidence for this plan (R1) in section G
  rather than retro-editing plan 86.
goals:
  - a total order on every paginated list the batch-86 suites assert against
  - walking pages returns each record exactly once
  - per-block command references exist for U01-U09
files:
  - path: src/mkobi/db/repositories/dashboard_repo.py
    targets: [{type: method, name: get_by_user}, {type: method, name: get_all}]
    semantic_anchors: [{type: call, name: offset}, {type: call, name: limit}]
  - path: src/mkobi/db/repositories/processing_log_repo.py
    targets: [{type: method, name: get_by_dashboard}, {type: method, name: get_filtered}, {type: method, name: get_latest_by_dashboard}]
    semantic_anchors: [{type: column, name: ProcessingLog.started_at}, {type: column, name: ProcessingLog.id}]
  - path: src/mkobi/models/list_pagination.py
    targets: [{type: constant, name: MAX_LIST_LIMIT}, {type: function, name: list_skip_query}]
    semantic_anchors: []   # read-only: the shared skip/limit contract is unchanged
  - path: tests/test_dashboards_api.py
    targets: [{type: module, name: list page assertions}]
    semantic_anchors: [{type: constant, name: MAX_LIST_LIMIT}]
  - path: tests/test_processing_logs.py
    targets: [{type: module, name: log list ordering}]
    semantic_anchors: []
changes:
  - action: total_order
    description: >
      Add a deterministic total order to both list families: an explicit ORDER BY on the
      existing user-visible key plus the primary key as the tiebreak (created_at/name for
      dashboards, started_at descending plus id for processing logs). Do not add a new
      query parameter and do not change the shared skip/limit contract.
  - action: paging_evidence
    description: >
      Add a test that walks pages of size N over fixtures with duplicate sort keys and
      asserts every record appears exactly once and in the same order on a repeat run.
      The existing page-independence assertions stay; this test makes ordering the
      contract instead of an accident.
  - action: record_block_evidence
    description: >
      Record one row per executed block in section G with the exact command and its
      result reference (log path or summary line), closing R1 for this plan. Plan 86 is
      not edited.
acceptance_criteria:
  - every paginated list the batch-86 suites assert against has a total order with a primary-key tiebreak
  - walking pages with duplicate sort keys yields each record exactly once, stably across runs
  - no new query parameter, no contract change and no index is introduced
  - section G carries a command reference per executed block
tests_to_run:
  - .\Makefile.ps1 test-select tests/test_dashboards_api.py tests/test_processing_logs.py tests/test_collection_route_bounds.py
out_of_scope:
  - keyset/cursor pagination (a contract change, not required by R3)
  - any index addition (plan 14 owns DDL)
  - editing plan 86
```

---

## D. Integration constraints — the merged tree's semantic hotspots

Each block declares the hotspot it touches and the rule that keeps the hotspot from regressing. Hotspots
are the paths both branches edited (plan 86 §6 of the unblock audit), not merely textual conflicts.

| # | Hotspot | Blocks | How the block avoids regressing it |
| --- | --- | --- | --- |
| H1 | `workers/data_worker.py` — `_store_aggregates` publication ordering plus the reconciler loop | U02 (reads only), U05, U08 | U05 changes only *which* definitions are captured and preserves the landed ordering (empty-selection guards before both clears, vocabulary cleared before the has-filters guard, one DISTINCT source, `clear_dashboard_values` before append extraction). It adds no commit and no second config read. U08 adds a test in `TestReconcilerLeaseRenewalThroughoutTick` and changes no loop code. U02 meters statements without editing the worker. |
| H2 | `data/storage/manager.py` — canonical dims and the byte budget | U05 (keys only), U08 | U05 changes dims *keys*, never values, and never routes a key through `render_dimension_scalar`. U08 keeps one canonicalizer (`render_dimension_scalar`), one measurement over its output, and prose that matches; the conflict target `((dims)::text)` and all DDL stay untouched. |
| H3 | `db/repositories/aggregated_data_repo.py` — identity predicate versus B18's bounded SQL | U02, U05, U06 | U05 canonicalises submitted *keys* before the predicate and leaves `_render_filter_value` and the null arm intact. U06 adds a presence probe beside the page statement and asserts the page count is unchanged; it never widens a statement pin. U02 instruments rather than relaxes. |
| H4 | `services/dashboard_service.py` + `models/dashboard.py` — projection versus effective permission and scalar config | U03, U05, U06 | U06 assembles availability on top of the landed permission/scalar path, does not re-read config and preserves `include_effective_filters=False` callers. U05 keeps `_effective_filters` returning `None` for a package-bound dashboard. U03 treats `null` as "no control set" and never rebuilds one from `config.filters`. |
| H5 | `app.py` — middleware order and lifespan state | none (U04 must not add middleware) | U04 registers nothing. The admission gate lives in the service methods, not in middleware; `RequestBodyAdmissionMiddleware` order and the `RequestDurationMiddleware` outermost claim are untouched. |
| H6 | `db/repositories/registration_request_repo.py` — raiseload versus `ON CONFLICT DO NOTHING` and `RegistrationTransition` | U02 | U02 reads and meters the registration metadata read; it does not edit the repository, so the `_metadata_only` raiseload and the conflict-tolerant insert semantics both survive verbatim. |
| H7 | Error-code vocabulary and its hand mirrors | U01, U04, U06 | Each code is added once, in its owning block, through the full mirror set (`utils/exceptions.py` maps, `.ai/context/openapi.json`, generated `api.ts`, `shared/types/enums.ts`, `shared/api/errorMessages.ts`, upload feature sentences, enum-parity tests), then regenerated — never hand-merged. `INSUFFICIENT_STORAGE`/507 must not be reintroduced. U01 adds only an assertion, not a code. |

Cross-cutting rules that apply to every block:

- **No file is edited by two blocks without an edge.** The table plus `depends_on` covers
  `UnmanagedDashboardView.tsx` (U03 → U06 → U07), `data_service.py` (U05 → U06),
  `effective_filters.py` (U05 → U06) and `tests/test_data_worker.py` (U05 → U08).
- **Generated artifacts are rebuilt after the last code block that changes them** (U06 for the OpenAPI
  document and the generated client; U04 for its own), and the drift check must be clean in each
  producing commit.
- **Settings metadata is authoritative at the owner.** U04's `QueueSettings` entries carry
  `setting_field_metadata(...)`; the catalog is regenerated; no batch-86 setting is reintroduced upstream
  removed.

---

## E. Verification strategy

### E.1 Command vocabulary

| Lane | Command | Scope |
| --- | --- | --- |
| Backend (authoritative) | `.\Makefile.ps1 test-select <pytest paths>` | the one-shot `test-app` container; the Windows host cannot import `libmagic` |
| Contract drift | `.\Makefile.ps1 config-check --contracts` | re-exports `.ai/context/openapi.json` in the pinned image and checks the generated TS |
| Generated TS | `.\Makefile.ps1 api-inventory` then `npm --prefix frontend run generate` | only U04 and U06 (contract-changing blocks) |
| Migrations | `.\Makefile.ps1 migration-check` | after any model-touching block (U04, U06, U08) |
| Frontend types/lint/build | `npm --prefix frontend run check` / `run lint` / `run build` | per block as listed |
| Frontend tests | `npm --prefix frontend run test -- <paths>` | targeted Vitest suites |
| Aggregate gate | `.\Makefile.ps1 check` | lint + typecheck + fe-lint + fe-test + migration-check |
| Full gate | `.\Makefile.ps1 test-all` | final validator pass only |

### E.2 Per-block verification emphasis

| Block | Commands (in addition to its `tests_to_run`) | Emphasis |
| --- | --- | --- |
| U01 | `npm --prefix frontend run check` | the classifier against the merged vocabulary, not against mocks of an old contract |
| U02 | — | flat statement count and empty aggregate identity map, with the gate's own session metered |
| U04 | `config-check --contracts`, `migration-check`, `npm --prefix frontend run lint` | refusal before durability; one 503 per route; permits and depth never disagree |
| U05 | `config-check --contracts`, `test-select tests/dashboard_packages` | key agreement across storage, options, wire and predicate; managed parity |
| U03 | `npm --prefix frontend run check`, `run lint` | generated-type derivation and no `config.filters` fallback |
| U06 | `config-check --contracts`, `migration-check` | four distinguishable states; one rule behind two surfaces; unchanged page statement count |
| U07 | `npm --prefix frontend run check`, `run lint`, `run build` | exactly one first request, with the default already applied |
| U08 | `migration-check` | canonical spelling parity and a non-skipped long-tick test |
| U09 | — | page walk over duplicate sort keys: each record exactly once |

### E.3 Final validator pass criteria

The validator runs after U09 (or after the highest executed block if one is reported back) and must
confirm, with evidence recorded in section G:

1. `<merge-commit>` is recorded in the header and U01/U02 were executed against it.
2. Every executed block's acceptance criteria are evidenced in section G with the exact command and its
   result reference.
3. `.\Makefile.ps1 check` is green on the final commit.
4. `.\Makefile.ps1 config-check --contracts` is clean: the committed OpenAPI document and generated TS
   match the live application.
5. `.\Makefile.ps1 config-check --offline` is clean (U04 adds a settings group and a catalog entry).
6. `.\Makefile.ps1 migration-check` is clean and no migration was authored by any block.
7. **Every previously shipped batch-86 behaviour still passes after the merge.** Concretely, re-run and
   report: `tests/test_aggregated_read_path.py` (B02 metadata pins, B18 `TestAggregateReadStatementCount`
   and the row-cap/truncation cases), `tests/test_storage_manager.py` and `tests/test_storage_set_based_write.py`
   (B03), `tests/test_aggregate_row_caps.py` (B18), `tests/test_filter_values_consistency.py` and
   `tests/test_accessible_dashboard_filter.py` (B10/B27 acceptance), `tests/test_graphs.py`,
   `tests/test_graph_service.py`, `tests/dashboard_packages` (B18 ceiling and package parity),
   `tests/test_openapi.py` and `tests/test_error_code_vocabulary_guards.py` (B06/B10/B18 codes),
   `npm --prefix frontend run test -- src/features/dashboards src/features/admin src/features/upload
   src/shared`, and `npm --prefix frontend run build`.
8. Each behaviour-vs-test correction is recorded with a one-line reason proving production behaviour was
   authoritative (expected set: the reset/cleared-state expectation, the `canonical_filter_fields`
   boundary test, the re-derived `_store_aggregates` sequence tests, and any fixture whose canonical
   spelling changed).
9. Commit hygiene: one scoped conventional commit per block, only declared paths staged, no history
   rewrite, no block staged `.ai/plans/86-dashboard-chart-performance-execution.md`, worktree clean.
10. No new abstraction exists beyond A.5 rule 8. The reviewer checks for: no new module, no second Redis
    reader, no second depth definition, no in-process metrics endpoint, no new health component, no
    client-side derivation of a default or an availability the server did not publish.
11. Documentation currency: the dashboards API guide (canonical key, availability, the 409), the error
    catalogue (both new codes), the processing error table and retry guidance, the deployment queue
    metrics and envelope, and the dimension-width census all describe the shipped behaviour.
12. The validator verdict is recorded at the end of section G; a rejection returns the named block to
    rework rather than weakening a test.

---

## F. Risks and open technical decisions

**No product decision remains open.** The plans and the two design records adjudicated behaviour; section B
is the signed set. What remains is technical risk and documented bounds.

### F.1 Risks and documented bounds

| # | Risk / bound | Mitigation or disposition |
| --- | --- | --- |
| 1 | **Evidence base drift.** The designs were written against `feat/react` at `6f0a6b78`, and the ref has since advanced to `a9fd9075` (docs/tooling only). | The merge landed as `1a0e4497` from `6f0a6b78`; U01/U02 ran first against it, no anchor moved, and the one-commit delta contains no code. |
| 2 | **Append-mode mixed generations are undetectable for declaration-only renames.** A key-existence probe cannot see rows under an old name when the new field is also present unless the old key is knowable (a bound filter whose name differs from its field). | D5 reports `generation_mixed` exactly where the old key is knowable; the rest is covered only by plan 16 step 4's rollout census. Recorded as a bound, not a hole. |
| 3 | **The null identity is not selectable on the wire.** `FilterValue` excludes `None`. | Readiness can observe and distinguish an all-null field; submission of `None` is out of scope. The documentation must not claim otherwise. |
| 4 | **Cardinality growth from declaration-only fields.** Including a declared field in every chart's group-by multiplies rows per plotted point. | B18's per-chart allocation bounds the read and `rows_truncated` reports the truth; U05's acceptance records the observed effect as rollout evidence instead of silently accepting it. |
| 5 | **Managed storage alias divergence.** `rebuild_options` uses `substr(date,1,4)` while `dashboard_query_repo` uses `extract(year, ...)`. | U05 changes neither and does not delegate; a parity test pins both vocabularies for the same control so a later delegation cannot silently change behaviour. |
| 6 | **`rebuild_options` hard-fails** ("Imported option has no retained base") when a mapped field is not a dimension of any chart, while the projection publishes declaration-only fields. | Compatible only because the resolver is fenced out of managed dashboards (D3). Any future reuse of the resolver on the managed path re-opens it; U05's fence is explicit, not incidental. |
| 7 | **Statement budget drift.** Readiness adds one grouped vocabulary statement per request and one aggregate presence probe per vocabulary-silent field. | U06 adds an admission-side count beside B18's read pins (2 aggregate statements) and never widens them; a regression shows as a failed assertion, not as a re-baseline. |
| 8 | **Readiness on a read path.** The negative branch scans the dashboard's rows, so a genuinely absent field makes every detail read pay that scan until a rebuild. | Accepted because the alternative (learn by failing a chart) contradicts plan 16; the normal path stays one indexed seek. Record it if a monitoring signal appears. |
| 9 | **Admission envelope is `waiting + permits <= depth`**, plus one running job (the single worker's in-flight job leaves the list on dequeue), so the worst case is `depth + 1` units. | Stated in the deployment docs (corrected after validation); the derived depth does not reserve the running slot, so the bound is explicit. |
| 10 | **Ungated recovery can transiently exceed the envelope** by one unit per recovering batch, and a mass recovery can overshoot. | Plan 11 mandates ungated recovery; the envelope is an intake bound, not a hard ceiling. `recovery_candidates_per_tick` is the only limiter. |
| 11 | **`admission_timeout_seconds` (120 s) versus the waiting budget (3600 s).** A refused `finalize` is retryable only inside the admission window. | U04 asserts `admission_timeout_seconds >= 3 × queue.retry_after_seconds` for the shipped defaults and documents the relation. |
| 12 | **Redis is now on the acceptance hot path twice**, and a fail-closed gate makes upload availability track Redis availability. | Plan 11's rule and strictly better than a committed row with a failed enqueue; recorded as an operator-facing consequence in the deployment docs. |
| 13 | **`Retry-After` honesty.** The interval is finite and derived; it is not a promise. | Worded like the `UPLOAD_STORAGE_UNAVAILABLE` precedent so the two retryable upload codes read consistently. |
| 14 | **Two answers remain for one condition on the legacy post-commit path.** `enqueue_processing_job` still classifies a definite refusal as `FILE_PROCESSING_ERROR` (500) after compensating the row. | Recorded exemption (D-B26-2 / plan 86 out_of_scope: plan 05's post-commit lifecycle). The docs must say so explicitly, or the next reader calls it a defect. |
| 15 | **403 `PERMISSION_DENIED` falls into "any other status → TRANSIENT".** | U01 records it as a documented bound with the `_PASSWORD_CHANGE_EXEMPT_PATHS` argument; no third identity kind is added. |
| 16 | **PERF-203's digest index / persisted dimension type** remains deferred. Plan 14 added only `ix_ingestion_paging`; `(dashboard_id, graph_id, id)` was not built and no measurement justifies it. | U08 records the non-action. B18's D7 measurement is the only legitimate trigger, and it is a separate plan-14 request. |
| 17 | **Plan-86 A.4 rule 8 is amended, not repealed.** U04 adds a settings group and a Redis key family but no module; design §9.2 item 8 explains why module constants would contradict the operator's per-tier decision. | A.5 rule 8 states the sanctioned list; the validator's E.3 item 10 checks it. |
| 18 | **Hand-mirror merge hazard.** `INSUFFICIENT_STORAGE`/507 were retired upstream and `UPLOAD_STORAGE_UNAVAILABLE` was added; batch 86 added `DASHBOARD_CHART_LIMIT_*`. | Every mirror is regenerated once per producing block (U04, U06); no mirror is hand-merged; the vocabulary guard and the enum-parity tests are the gate. |
| 19 | **PERF-209's edge half and PERF-206 are owned by plan 10.** The Nginx `log_format mkobi_redacted` (now `$loggable_uri` via the upstream map), the `queue-metrics` exporter and the pool envelope (`DatabaseSettings.validate_pool_size_not_unbounded`) shipped on `feat/react`. | U08 records the ownership; no B11/B26 work item remains beyond the operator's values and the B23 measured evidence, which plan 10 consumes. |
| 20 | **PERF-203's digest index stays deferred with no evidence.** Plan 14 added only `ix_ingestion_paging`. | U08 records the non-action; B18's D7 measurement is the only legitimate trigger and any cutover is a separate plan-14 request. |

### F.2 Technical decisions taken (no product impact)

Recorded so an implementor does not re-open them: the 409 code name and status (D6); the per-definition
availability member and the no-cache readiness policy (D7); the `{v: 2, cleared, values}` envelope
(D10); the conditional bound-filter read (D4); the permit protocol shape, the derived-depth formula and the
three shipped setting defaults (P3/P9); the 503 title string and the `Retry-After` derivation (P6); the
client retryable-kind keying on status + code (P11); and the deterministic ordering key choice in U09.

---

## G. Progress log

One row per attempted block. A block reported back is recorded with its evidence, not with a commit.
Evidence must include the command and its result, closing plan 86 §H.2 R1 for this plan.

| Block | Status | Commit | Command evidence | Date |
| --- | --- | --- | --- | --- |
| U01 | done | `5e51621d`, `ff7eee01` | Verdict PASS; classifier suite 11/11; auth/identity suites 7 files / 72 tests; vocabulary assertion fails on a new 503 and passes on a new 409 (both proven by injection); 403 bound documented in both guides; `check` + `lint` clean | 2026-12-08 |
| U02 | done | `e929c33e` | `test-select` five metadata suites → 162 passed; gate session metered separately (request 0 / gate 1); eight reads flat at 1 statement, 1 vs 40 rows; B02 ceiling 25 untouched | 2026-12-08 |
| U04 | done | `40d0e04a` | Lua permit protocol + fail-closed refusal; seats legacy/managed leave nothing durable; depth 4 from 3600 s / 900 s; 503 `UPLOAD_QUEUE_UNAVAILABLE` with bounded Retry-After; client definite-refusal fix; exporter series; vocabulary bound updated; lanes 133 / 112 / 481 passed; `check`, config-check clean | 2026-12-08 |
| U05 | done | `b127c643` | One canonical field end to end (dims key, option key, submitted key, predicate); resolved once per publication in the caller transaction; `canonical_filter_fields` retired with the reversal recorded; managed keys byte-identical and legacy upload still 403; lane 206 passed, packages 1765 passed, `check` clean | 2026-12-08 |
| U03 | done | `556b2228` | Projection type derived from `components['schemas']['EffectiveFilters']` with parity test; control model keyed on `field`; conflicts split into notice vs advisory; null projection renders no panel and never falls back to `config.filters`; 2164 frontend tests pass | 2026-12-08 |
| U06 | done | `93053129` | One readiness rule with two bounded probes; detail availability and aggregate 409 proven to agree; `DASHBOARD_FILTER_DIMENSION_UNAVAILABLE` (409, `dimension_absent`/`generation_mixed`) with statement budget added not widened; upload completion invalidates the detail; no migration/index; 209 backend and 138 frontend tests | 2026-12-08 |
| U07 | done | `bf30eb9c` | Envelope `{v:2, cleared, values}`; derived seed (restored ∩ ready → defaults, `[]` is explicit clear); gated first request carries defaults with zero unfiltered requests; reset persists `cleared: true`; unavailable control disabled and contributes no key; numeric zero and empty string survive; 2174 frontend tests | 2026-12-08 |
| U08 | done | `a2dff6ef` | DP-205 certified: one `render_dimension_scalar`, byte budget measured over its output, five spelling fixtures re-derived and the census doc's false `str()`/mirror claims corrected; long-tick lease test re-opened (not skipped, proven to fail against an inline sweep); 228 tests, migration-check clean | 2026-12-08 |
| U09 | done | `08a9c73e`, `c41bec18` | Total order `(created_at, id)` for both dashboard list arms and `(started_at DESC, id DESC)` for the three log reads; duplicate-key paging walks each record exactly once and repeats identically, with a negative control proving the tiebreak is load-bearing; 103 + 188 tests. `08a9c73e` stored CRLF blobs for three files and `c41bec18` normalises them to LF — the combined diff is the block | 2026-12-08 |

### G.1 Cross-block findings

| # | Finding | Raised by | Disposition |
| --- | --- | --- | --- |
| G1 | U01's 503-vocabulary assertion is armed: U04 adds a 503 code (`UPLOAD_QUEUE_UNAVAILABLE`), which makes the assertion red until it is added to `TRANSIENT_BY_STATUS_ONLY` (not `TRANSIENT_CODES`) in the same commit; U06's new 409 must not touch it | U01 | Recorded in U04's task note; not an unrelated parity break |
| G2 | Deployment docs stated the envelope as `waiting + permits + 1 <= depth`, while the script enforces `waiting + permits <= depth` plus one running job | final validation F1 | Corrected in docs (`ff4ce6c3`) and §F risk 9; no code change |
| G3 | Readiness performed one vocabulary seek per submitted field, not the grouped check plan 16 asked for | final validation F2 | One grouped `filter_name IN (...)` statement per request plus a presence probe per silent field; pins prove one seek for two controls (`825ecfaa`) |
| G4 | The test harness set the queue waiting budget with `setdefault`, so an ambient value could defeat isolation | final validation F3 | Assigned unconditionally (`957393ce`); dedicated admission fixtures still pin `3600 / 900 => 4` and the refusal boundaries |

### G.2 Collateral paths and behaviour-vs-test corrections

Paths touched by a block but not declared in its §C.2 `files` list (all reviewed; none is unrelated):

| Block | Collateral path | Why |
| --- | --- | --- |
| U03 | `frontend/src/features/dashboards/api/dashboardApi.ts`; `__tests__/DashboardView.test.tsx`, `__tests__/dashboardApi.queryKey.test.tsx`, `__tests__/filter-persistence.test.tsx`, `__tests__/filter-range-removal.test.tsx` | the hook signature and the fixtures that hand-built the old config-derived shape |
| U04 | `tests/conftest.py` | test-tier waiting-budget isolation (see G4) |
| U06 | `src/mkobi/interfaces/repository_interfaces.py`, `src/mkobi/api/schemas/responses.py` | the two probe protocols and the route's 409 declaration |
| U07 | `frontend/src/shared/types/api.types.ts` | the typed filter-state/value union used by the sealed operand contract |

Behaviour-vs-test corrections (AGENTS rule 2 — production authoritative, reason recorded):

| Block | Correction | Reason |
| --- | --- | --- |
| U06 | detail-read pin moved 4 → 6 statements; `_assert_metadata_only` call replaced by per-statement shape checks | the projection now performs grouped vocabulary + presence probes; each statement is asserted by shape, and the exact total is narrower than a tolerance |
| U05 | `extract_filter_values` expectations follow the effective-field contract (absent field yields no key) | the canonical field list is the contract; downstream output is unchanged |
| U04 | two `broker_must_not_be_used` assertions removed | the admission gate legitimately opens the broker before acceptance; replaced by `enqueue_job`-must-not-run plus dedicated refusal tests |
| U04 | test-tier queue waiting budget override | ambient shared-queue residue would otherwise refuse unrelated intake suites; the dedicated admission fixtures still pin the real depth |

### G.3 Validator verdict

**Validator verdict (initial):** PASS-WITH-FINDINGS at `0b78272a` — gates green (`check` passed; `test-all`
4691 passed / 132 skipped / 1 deselected in 1622.71 s; `config-check` both modes clean). Findings: the
deployment envelope sentence contradicted the enforced rule (F1), readiness ran one vocabulary seek per
submitted field although plan 16 asked for grouped checks (F2), `tests/conftest.py` set the test-tier queue
budget with `setdefault` (F3), and record-keeping gaps (F4/F5).

**Remediation:** F2 → `825ecfaa` (one grouped vocabulary statement + presence probes only for silent fields,
two discriminating pins); F3 → `957393ce` (unconditional assignment); F1 → `ff4ce6c3` (docs) and §F.1 risk 9
here; record-keeping → §G.2 and the U09 row here.

**Re-validation at `97680cf0`:** PASS-WITH-FINDINGS, `test-all` 4693 passed / 132 skipped / 1 deselected in
1627.98 s (the +2 are the new pins), `check` and `config-check` clean. Residuals were documentation-only and
are closed in this section: P9 restated to the enforced envelope, the probe-prose sites corrected, and the
collateral paths/corrections recorded. **Batch verdict: PASS after remediation.**
