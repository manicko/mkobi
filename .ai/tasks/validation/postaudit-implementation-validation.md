# Post-audit remediation — implementation validation

**Batch:** `postaudit` · **Date:** 2026-12-08 · **Owner:** Tech Lead
**Target:** `.ai/plans/postaudit/` — the nine live remediation plans (03, 04, 05, 06, 07, 12, 13, 15, 16).
**Pinned revision:** `d75ece1e6f804a08d395bd51dfb7dcdb3262d800` for every lane. Re-resolved at aggregation: `main` had advanced to `3c1cd1549f280218b491a5808784b4a095508569` (`13becdd7`, `3c1cd154`). Drift is confined to `.ai/plans/postaudit/{05,12}`, `.ai/tasks/todo/{287,288,289}`, `.env.example`, `frontend/src/features/upload/{ui,__tests__}/ManagedBatchUploadModal*`; no lane finding cites a symbol in that diff, so findings were re-based rather than re-run. U-12 and U-05 are judged against the **amended** plan text at `3c1cd154`, because the maintainer re-ruled both on 2026-12-08.
**Deliberately excluded:** plans 01, 02, 08, 09, 10, 11, 14 — consumed, files deleted, index in `.ai/plans/postaudit/README.md`.

## 1. Review contract

Nine units, one per plan, judged against the quoted **Acceptance criteria** and every "Fix here" row of its coverage table. Risk: U-13 `medium` (single layer, tested); every other unit `high` (cross-layer, published contracts, migrations, locks, capacity, publication boundaries). U-16 and U-15 were split by file cluster and rejoined here: client fragments to the client lanes, backend fragments to the backend lanes. Ten lanes ran in four waves on disjoint file sets; no lane mixed axes.

## 2. Unit verdicts

| Unit | Plan | Verdict | Blocking finding ids | Evidence |
| --- | --- | --- | --- | --- |
| U-03 | 03 db concurrency | **ACCEPTED WITH ADVISORIES** | — | static + runtime (lease 23 passed) |
| U-04 | 04 authentication | **REQUIRES REWORK** | R1 | static; runtime 154+129 passed |
| U-05 | 05 data pipeline | **REQUIRES REWORK** | R12 | static; runtime 189 passed |
| U-06 | 06 file artifacts | **REQUIRES REWORK** | R3, R8, R9 | static; U-06 modules not executed |
| U-07 | 07 external boundary | **ACCEPTED WITH ADVISORIES** | — | static; limiter/admission runtime 154 passed |
| U-12 | 12 authorization | **REQUIRES REWORK** | R5, R4 | static + runtime 154 passed |
| U-13 | 13 client tier | **REQUIRES REWORK** | R7 | static; frontend 1299 passed |
| U-15 | 15 security baseline | **ACCEPTED WITH ADVISORIES** | — | static + runtime 129 passed |
| U-16 | 16 chart contract | **REQUIRES REWORK** | R2 | static; frontend 1299 passed |

## 3. Findings — critical and major

| id | root | axis | unit | sev | claim | evidence | impact | correction | disposition | conf |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VI-postaudit-D2-01 | R3 | delivery | U-06 | **critical** | Plan 06 ART-201 criterion "cleanup covers configured roots and the supported transition path" is not met: uploads land in `<temp_dir>/users/<uuid>`, but the only reclaimer sweeps the legacy flat directory plus `platformdirs.user_cache_dir("mkobi")/uploads`. DP-201's deliberately retained ambiguous artefacts have no reclamation path. | `utils/file_utils.py:22-37` `_configured_users_root`; `services/file_cleanup.py:105-124` `cleanup_stale_temp_files`; docstring `workers/data_worker.py:1957` claims "walks both upload topologies". static, verified by the Tech Lead | Unbounded disk growth on the volume that also holds published generations; the published SPEC 3.54 row is false | Land task 283 before deploying the residence | reopen 283; amend with R3 | high |
| VI-postaudit-G282-02 | R3 | evidence | U-06 | major | The gate's own evidence repeats the gap: the sweeper still enumerates `platformdirs` while both writers use the configured root, so partials from a refused managed member can strand. | `gate-282` report; `utils/staging_capacity.py`, `api/routes/upload.py`. static | Joint release gate cannot pass while partials are unreclaimable | Same as R3 | reopen 283 | high |
| VI-postaudit-D1-01 | R1 | delivery | U-04 | major | Criterion "OpenAPI advertises POST body retrieval only" is unmet: `GET /admin/temp-passwords/{retrieval_token}` is still registered (`deprecated=True`), still in `openapi.json` and the generated client, and still asserted as 200 by four test files. Both plan-04 retirement prerequisites are satisfied (issuer-local store ships; SPA is POST-only). | `api/routes/admin.py:589-614`; `docs/SPEC.md:257` lists the retirement as deferred; `frontend/src/features/admin/api/adminApi.ts:108`. static | A credential-bearing handle-in-path surface survives in the advertised contract with no remaining blocker | Retire the route, its contract entry and its compatibility tests | task 287 (maintainer-authored) | high |
| VI-postaudit-E1-02 | R1 | evidence | U-04 | major | The same claim on the evidence axis: removal of the GET breaks four end-to-end proofs rather than converting them to a refusal test, and both generated artifacts publish the path. | `test_registration_flow.py:76`, `test_admin_user_management.py:1053`, `test_auth_api.py:382`, `test_force_password_change_backend.py:130`; `openapi.json`, `api-inventory.json`. static | The retirement is a test rewrite, not a deletion | Same as R1 | task 287 | high |
| VI-postaudit-Q3-01 | R7 | quality | U-13 | major | Dashboard and data caches are not session-scoped and sign-out removes only the identity query, so a second sign-in renders the previous account's dashboards, charts and filter vocabulary as fresh for up to five minutes. | `app/providers.tsx:10-17` (one 5-min `staleTime`), `useAuth.ts:135-140` and `:118` (`removeQueries` identity only), no `queryClient.clear()` in `frontend/src`; `dashboardApi.ts:45,271,286`. static, verified by the Tech Lead | Violates plan 13's "a changed session does not display old protected data"; cross-account disclosure on a shared workstation | Scope list/data keys by session authority or clear on session end | task 288 (maintainer-authored) | high |
| VI-postaudit-D3-01 | R2 | delivery | U-16 | major | Criterion "separate dashboard IDs" holds for the storage key but not the in-memory initial state: the restore snapshot and applied selection are read once per mount and the child is unkeyed, so a warm A→B navigation submits A's selection as B's first chart request and persists it under B's key. | `UnmanagedDashboardView.tsx:267,272,314-350`; `DashboardView.tsx:24,54`; `app/routes.tsx:91-95`. static, verified by the Tech Lead | One dashboard's selection displays and submits on another | Rebuild restore snapshot and selection per dashboard id | new task (planner) | high |
| VI-postaudit-Q3-02 | R2 | quality | U-16 | major | Same defect on the quality axis: the retained selection is also *sent* and persisted, not merely shown, and one control touch makes it survive reload under the next dashboard's key. | `UnmanagedDashboardView.tsx:322-350`; `writePersistedFilters` 197-210. static | Corrupts a second dashboard's saved state | Same as R2 | new task | high |
| VI-postaudit-E3-01 | R2 | evidence | U-16 | major | The criterion's only proof is a tautology: `filter-persistence.test.tsx:329-341` writes two storage keys with its own helper and reads them back, and every DashboardView suite hard-mocks `useParams` to one id, so the warm transition is never exercised. | `filter-persistence.test.tsx:11,329`; `DashboardView.test.tsx:19`. static | Proof is absent, not weak; the defect above passes the suite | Add a navigation test that changes the mocked route id | new task | high |
| VI-postaudit-Q1-02 | R4 | quality | U-12 | major | Plan 12 promises to "separate an unavailable dependency from an unexpected programming fault"; `_check_access_with_session` catches bare `Exception` and returns `False`, so pool exhaustion, connection loss and programming faults all become `403 PERMISSION_DENIED`. | `core/permissions.py:276-330`; `api/deps.py::get_current_user_dependency` maps the same outage to 503. static, verified by the Tech Lead | One request answers 503 from the gate and 403 from the access check; the client stops retrying and the masking bug never surfaces | Classify availability faults as the dependency-unavailable problem, programming faults to the 500 policy | task 289 (maintainer-authored) | high |
| VI-postaudit-Q1-01 | R5 | quality | U-12 | major | Active register row `DP-12-C` rules that all same-class 403s normalise to `PERMISSION_DENIED`, including the layouts role branch, and rejects splitting grant- from role-refusal; the three layout writes ship `INSUFFICIENT_PERMISSIONS` and no superseding row exists. | `docs/00-overview/decision-register.md:49`; `api/routes/layouts.py` via `deps.py::require_admin_role`. static | The surviving decision record states the opposite of the wire | Maintainer ruled the register authoritative; restore the code and the docs | new task (planner); plan 12 already amended | high |
| VI-postaudit-Q2-02 | R6 | quality | U-05 | major | At review, `P11-sub` required numeric `1` and `1.0` to stay distinct while the shared renderer used the same canonical spelling. | `utils/dimension_identity.py:92-93`, decision register `P11-sub` and `P11-sub-v2`. static | The original ruling and storage differed. | The maintainer superseded `P11-sub` on 2026-12-08. Numeric `1` and `1.0` share one category under `P11-sub-v2`. | closed by ruling, task 291 cancelled | high |
| VI-postaudit-D2-03 | R9 | delivery | U-06 | major | `VAL-06-017`'s joint release acceptance is undelivered: no container, >1 MiB rollover, spool-bound or constrained-volume evidence exists. | task 282 remains unrun; `gate-282` verdict BLOCKED. static | The one criterion that combines the residence and the parser spool has no evidence | Run the joint gate with plan 10/11 inputs | blocked 282 | high |
| VI-postaudit-G282-01 | R9 | evidence | U-06 | major | The gate's own `tests_to_run` names `tests/test_container_legacy_upload_residence.py`, which has never existed, and its X-3 prerequisite (plan 11 measurement) was deleted with the plan at acceptance. | `gate-282` report; task 282 text. static | The gate as written can never be dispatched by a reader | Amend 282 to name the missing test and the surviving measurement record | amend 282 | high |
| VI-postaudit-D2-07 | R10 | delivery | U-05, U-06 | major | The queue cannot distinguish delivered from open work: 26 owner tasks (259-284) are `pending`/`blocked` while plan 86 records B01-B15/B17 as accepted, and two blockers name prerequisites that have shipped. | plan 86 acceptance record; `283.blocked_by` X-1 satisfied by `workers/data_worker.py:1972`; `282.blocked_by` X-2 satisfied by `config.py:1096-1134`. static | Gate readiness is uncomputable and delivered work looks open | Close implemented tasks with landing revisions; refresh stale `blocked_by` | new task (planner) | high |
| VI-postaudit-D2-02 | R8 | delivery | U-06 | major | The "no `platformdirs` patch" claim surface is stale across eight documents, and `tests/conftest.py` keeps a session-wide mask that hides the R3 defect from the suite. | `processing-api.md:37,137`, `file-cleanup.md:126,149,329`, `data-flow.md:29`, `overview.md:53`, `architecture.md:481`, `schema-processing.md:33`, `docker.md:1163-1166`. static | Operators read the wrong reclamation base; the harness masks the gap | Correct the surface and regenerate the catalog | reopen 280 | high |
| VI-postaudit-D2-05 | R12 | delivery | U-05 | major | DP-205's inventory and guarded rebuild remain outstanding. The revised `P11-sub-v2` ruling defines which numeric categories share an identity. | task 266 `blocked`, `executor: Data owner`. static | Historical split numeric identities can still produce duplicate categories. | Inventory confirmed legacy numeric splits using authoritative field types. Rebuild recoverable dashboards and record the owner decision for any unrecoverable cases. | task 266 remains open | high |

## 4. Findings — minor and advisory

**Minor** (every one is owned by a task in §8, or is listed under **Advisory** below): `D2-06` reserve `ge=0` allows a silent ART-204 disable; `D2-04` DP-201 "real Redis/RQ" execution record was missing — **closed** by the run recorded in §6; `D1-03` `docs/SPEC.md:175` calls the single-issuer topology pending while `docker/Dockerfile:186` runs one Uvicorn process; `D1-04` residual `except ValueError → PERMISSION_DENIED` arm in `delete_user_admin_endpoint`; `D3-02`/`D3-03` `docs/07-frontend/auth-flow.md` still describes unconditional development `sessionStorage` and repeats a registration step; `D4-01` a chunked over-limit body is aborted mid-read, so "parser never entered" holds only for the declared-size arm; `D4-03` no `docs/SPEC.md` row records the plan 07 delivery; `Q1-03` two verdicts for one policy plus `str` role input; `Q1-04` port typed `Any` and a docstring citing a `mypy` override that does not exist; `Q1-05` the `55P03` mapping copied three times; `Q1-07` withdrawal-marker key written as a literal in three sites; `Q2-01` the admission classifier's typed arms are unreachable because `except AppException` wins first; `Q2-03` three mechanisms write one row type and the declared transition edge omits `QUEUED → FAILED`; `Q2-04` the measure-key formula exists twice; `Q2-05` legacy and managed paths derive different option sets from identical rows; `Q2-06` residence ownership claimed at a layer that cannot enforce it; `Q3-03` two definitions of authoritative failure disagree on 401; `Q3-04` Tailwind classes in an MUI-only app; `Q3-05` `LogViewer` prints raw transport text; `Q3-06` docs claim cross-tab sync for per-tab storage; `G282-04` `spool_parser_slots` is validated but never enforced; `E1-03` the revocation cutoffs' "real Redis" criterion is proven against `MockRedis` (conftest swaps both factories); `E1-07` a tautological test pins a `LIMIT 1` helper with no API caller; `E1-08` the dependency scan feeds self-authored SCA JSON; `E1-09` a registration E2E asserts `status_code in (200, 404)`; `E2-01` the named ART-203 regression does not pin the mutex lifetime and retirement contract; `G282-05` `blocked_by` names deleted plans.

**Advisory** (text only, no task): `D1-02` the second case-insensitive identity read is a documented transitional path; `D4-02` telemetry ceiling constant lacks the annotation its twin has; `D4-04` plans 15/16 link a pre-consolidation decision path — the rulings are present and `active` in the register; `Q1-06` the reactivation cutoff invariant lives in the route rather than the service transition; `Q1-08` the access-list endpoint publishes `list[dict[str, Any]]` as its `response_model`; `Q2-07` register row `D-05-J` names two symbols that do not exist; `Q2-08` `_to_graph_read` hand-builds fields despite `from_attributes=True`; `E3-02` plan 13's FE-010 citation overstates its file; `G271-01`/`G271-02` docstring and stub composition in the lifecycle proofs; `E1-01`/`E1-05`/`E1-06` **closed** by the Tech Lead runs in §6; `E3-03` **closed** — `npm run check` reports both generated modules current.

## 5. Axes and units not reviewed

- **U-06 evidence axis**: no U-06 module was executed (`staging_capacity`, `upload_capacity`, `file_utils`, `batch namespace cleanup`). Its verdict rests on delivery and quality lanes plus the gate lane; the missing run is R3-adjacent and is owned by task 282.
- **U-04 "real Redis"**: the revocation cutoffs are proven against `MockRedis` only (`E1-03`); plan 86 already records this as a binding evidence limitation with an owner.
- **Live constrained-volume acceptance** (plan 06 ART-204, plan 10 spool): not runnable in this session; `gate-282` is `BLOCKED` with the exact missing input.
- **`test-all`** (full suite with the 65 % coverage floor) and `config-check --offline/--contracts/--guarded` were not run; owner: the next CI run or the maintainer on a host with the toolchain.

## 6. Checks run

| # | Command | Result |
| --- | --- | --- |
| 1 | `.\Makefile.ps1 roadmap-check` (at the pin, before the rework tasks existed) | exit 0 — 0 fail, 2 warn (`done/187`, `done/251` carry `status: pending`) |
| 2 | `.\Makefile.ps1 test-up` | test stack healthy (project `mkobi-test-tidy-star-42983411`) |
| 3 | `.\Makefile.ps1 test-select tests/test_rate_limit_atomicity.py tests/test_request_body_admission.py tests/test_advisory_lock.py tests/test_user_service.py tests/test_refusal_code_normalisation.py tests/test_layouts.py tests/test_deps.py -q` | **154 passed** in 110.96 s |
| 4 | `.\Makefile.ps1 test-select tests/test_revocation_store_outage.py tests/api/test_temp_password_retrieval.py tests/core/test_temp_password_store.py tests/test_admin_user_management.py tests/test_permissions.py tests/test_dashboard_access.py tests/test_user_token_revocation_marker.py -q` | **129 passed** in 104.44 s |
| 5 | `.\Makefile.ps1 test-select tests/test_legacy_delivery_acceptance.py tests/test_legacy_delivery_claim.py tests/test_legacy_delivery_settlement.py tests/test_upload_api.py tests/test_task_queue.py tests/test_processing_logs.py -q` | **189 passed** in 82.86 s |
| 6 | `.\Makefile.ps1 test-select tests/test_data_worker.py -k "Lease" -q` | **23 passed**, 96 deselected |
| 7 | `.\Makefile.ps1 fe-test-fast dashboards` | **54 files, 1299 tests passed** in 364.33 s |
| 8 | `npm --prefix frontend run check` | generated `api.ts` and `constraints.ts` both current |
| 9 | `.\Makefile.ps1 roadmap-check` after the rework tasks were authored | **exit 1** — one FAIL: `docs/ROADMAP.md`'s generated Now block still records `PA-ING-05` at 15 tasks where the queue now computes 17 (new 291, 297). No invalid milestone reference and no schema failure was introduced by the authored tasks. Remedy: `.\Makefile.ps1 roadmap-render`, owned by tasks 293 and 299; not run here because regenerating a document is outside the review's write boundary. Two pre-existing warnings remain: `done/187` and `done/251` carry `status: pending`, and 12562 files under `.ai/tmp` are older than 14 days |

Every lane ran its own static reads at `d75ece1e`; the three evidence lanes could not execute commands (sandbox `permission.rejected: shell`), so the runs above are the session's only runtime evidence and are labelled `runtime` wherever cited.

## 7. Gates

| Gate | Owner | State | Missing input |
| --- | --- | --- | --- |
| `gate-271` — legacy delivery lifecycle verification | validator lane | **PASSED** | — (189/189 on PG + the queue's own Redis client; `G271-01`, `G271-02` advisory) |
| `gate-282` — joint ingestion release acceptance | Codex + plan 11 owner | **BLOCKED** | `tests/test_container_legacy_upload_residence.py` does not exist; the plan-11 measurement record was deleted at acceptance; a live constrained-volume non-root read-only stack is unavailable here |
| `IA-01` — identity and access remediation | implementer | **BLOCKED** | tasks 287 (R1), 289 (R4), and the layout-code restoration (R5) |
| `PA-ING-05` — ingestion correctness and typed boundaries | implementer + data owner | **BLOCKED** | task 266's inventory and repair of legacy numeric splits (R12), task 260 (Q2-01) |
| `PA-ING-06` — ingestion capacity, locks and residence | implementer | **BLOCKED** | critical R3 (283), R8 (280), R9 (282), `D2-06`, `G282-04`, R10 |
| Plans **07, 13, 16** — external boundary, client tier, chart contract | maintainer | **BLOCKED** | no `.ai/roadmap.yaml` entry names them: `id`, `title`, `track` and `accepts_when` must be proposed by a planner and accepted by the maintainer before any acceptance can be recorded |

`roadmap-check` passed at the pin while three delivered plan families had no milestone at all: it validates every task's `roadmap_milestone`, but it has no rule that a delivered plan needs an owning milestone, so the gap is invisible to CI. (Its current FAIL concerns only the generated Now block — see §6 row 9.)

## 8. Tasks

The maintainer's `P11-sub-v2` ruling on 2026-12-08 supersedes the original R6 dispatch. Task 291 is closed as cancelled. Task 265 records the shipped implementation. Task 266 remains responsible for repairing confirmed legacy numeric splits.

**Authored by the maintainer during this review:** `287` (R1), `288` (R7), `289` (R4).
**Created by the planner from this report:** `290` (R5 — restore `PERMISSION_DENIED` on the three layout role denials), `291` (R6 — integer and float dimension categories stay distinct under `P11-sub`), `292` (R2 — standalone filter state reset per dashboard id, with the navigation proof), `293` (R10 — reconcile the ingestion queue with plan 86's acceptance record), `294` (`D2-06` — positive staging reserve in guarded tiers), `295` (`G282-04` — enforce `spool_parser_slots` at admission), `296` (`Q1-04`, `Q1-05`, `Q1-07`, `Q1-03` — type the repository port, centralise the lock refusal, name the marker key, one verdict per request with a `UserRole`), `297` (`Q2-03`, `Q2-04`, `Q2-08` — converge the ingestion write-path mechanisms), `298` (`Q3-03`, `Q3-04`, `Q3-05` — client failure classification and surfaces), `299` (`D1-03`, `D3-02`, `D3-03`, `D4-03`, `Q2-07`, `Q3-06` — docs-specialist reconciliation), `300` (`D4-01`, `E1-07`, `E1-08`, `E1-09` — admission criterion and test-quality hygiene).
**Reopened or amended in place, id and dependencies kept:** `283` (+R3, +`G282-02`; the shipped X-1 half of its blocker removed, the unsatisfied X-7 half kept), `280` (+R8, +`Q2-06`), `282` (+R9, +`G282-01`, +`G282-05`), `266` (+R12, revised for the `P11-sub` ruling), `274` (+`D2-06`), `277` (+`E2-01`), `260` (+`Q2-01`), `289` (+`D1-04`).
**Left advisory, no task, with reason:** `Q1-06` (the reactivation cutoff lives in the route; moving it is a design change no plan asked for), `Q1-08` (untyped access-list `response_model`), `Q2-05` (legacy and managed option rules converge under CHT-015), `E1-03` (MockRedis limitation already recorded as binding in plan 86 with an owner), `E3-02` (plan citation overstates its file; the behaviour is covered), `G271-01`/`G271-02` (the prose claims in two passing proofs), `D4-02` (constant annotation), `D1-02` (documented transitional lookup), `D4-04` (stale plan link; the rulings are active in the register and the plan is deleted at acceptance).

## 9. Closure ledger

No prior consolidated validation report survives: `chore(retention)` `28ad617c` deleted 397 artifacts including every validation report and its `.ai/tasks/validation/` predecessors. The ledger therefore opens empty; earlier batch-86/87 findings survive only in commit messages and cannot be reconciled row by row.

- **Proved closed here:** `E1-01`, `E1-04`, `E1-05`, `E1-06`, `E3-03`, `D2-04` — by the eight executed checks in §6.
- **Closed by a superseding ruling:** `Q2-02` (R6) under `P11-sub-v2`.
- **Still open from before this review:** none provable (no prior report).
- **Newly opened:** every finding in §3 and §4.

## 10. Bounds accepted

None. The maintainer explicitly refused to accept R1, R7 and R4 as known bounds and directed rework for all three.

## 11. Task graph

```mermaid
flowchart LR
    T287["287 · identity impl · ready"] -.-> GIA["IA-01 · identity and access"]
    T289["289 · identity impl · ready"] -.-> GIA
    T290["290 · identity impl · pending"] -.-> GIA
    T296["296 · identity impl · pending"] -.-> GIA
    T289 --> T290
    T260["260 · implementor · ready"] -.-> G5["PA-ING-05 · correctness"]
    T297["297 · implementor · pending"] -.-> G5
    T266["266 · data owner · blocked"] -.-> G5
    T283["283 · implementor · blocked"] -.-> G6["PA-ING-06 · capacity"]
    T280["280 · implementor · blocked"] -.-> G6
    T274["274 · implementor · pending"] -.-> G6
    T277["277 · implementor · pending"] -.-> G6
    T282["282 · joint gate · blocked"] -.-> G6
    T293["293 · implementor · pending"] -.-> G6
    T294["294 · implementor · pending"] -.-> G6
    T295["295 · implementor · pending"] -.-> G6
    T283 --> T280
    T295 --> T293
    T288["288 · client impl · ready"]
    T292["292 · client impl · ready"]
    T298["298 · client impl · pending"]
    T299["299 · docs · pending"]
    T300["300 · implementor · pending"]
    GMIL["milestone for 07/13/16 · maintainer · blocked"] -.-> T292
    GMIL -.-> T298
    GMIL -.-> T299
    GMIL -.-> T300
    classDef ready fill:#dff5e1,stroke:#2e7d32
    classDef blocked fill:#fde7e7,stroke:#b71c1c
    classDef pending fill:#fff4d6,stroke:#a1740b
    class T287,T288,T289,T292,T260 ready
    class T266,T280,T282,T283,GMIL blocked
    class T274,T277,T290,T293,T294,T295,T296,T297,T298,T299,T300 pending
```

*Legend: green = ready to dispatch · red = blocked behind a named input · amber = pending with no recorded blocker. Solid arrows are task dependencies, dashed arrows point at a milestone gate or an external input. `IA-01`, `PA-ING-05` and `PA-ING-06` are acceptance gates, not tasks; their state lives in `.ai/roadmap.yaml`.*

## Ingestion queue resolution (2026-12-09)

**Scope:** the reported 279/283 cycle, the uncovered joint-gate test file (`G282-01`) and task 293's stale `files:` targets, on `feat/react`. Validated at `727916f9`. No milestone state was written and no milestone is accepted here.

**The defect.**

- **Cycle.** `.ai/tasks/done/279-resolve-upload-residence-under-configured-root_DONE.yaml` retained `status: blocked` and `blocked_by: ['283']`, while `.ai/tasks/todo/283-move-cleanup-sweep-to-configured-residence.yaml:10` declares `depends_on: ['279']`. Read as edges, 279 waited for 283 and 283 for 279. The true work edge is `283 -> 279`: 283 consumes `resolve_user_temp_dir` and `USERS_SEGMENT` from `src/mkobi/utils/file_utils.py:18,63,93`. `279.blocked_by` is a reachability statement ("the helper has no reclaiming consumer"), not a prerequisite; plan 88 D6 keeps it deliberately: "normalising 279 or 253 ... would also erase 279's `blocked_by: ['283']`, which is still the truthful statement of the helper's reachability ... audit-trail edits the maintainer owns."
- **G282-01.** `.ai/tasks/todo/282-validate-joint-ingestion-release.yaml:32` requires `tests/test_container_legacy_upload_residence.py`; `git log --all -- tests/test_container_legacy_upload_residence.py` is empty, so the file never existed. 282 delegates its delivery (`282:74-77`, "not a file this gate may stub") and 283 never claims it in `files:`/`tests_to_run:`. Once 279 closed, no open task owned it, so the joint gate was unsatisfiable for a reason no owner could act on.
- **293 stale targets.** Its `files:` named 25 `todo/` task paths; 22 had moved to `done/`, so its first change bullet read files it no longer named.
- **318 criterion 4 (first pass).** The original criterion required the module to pass "without any session-wide platformdirs mask". `tests/conftest.py:150-155` installs that mask for the whole session (`:137-140`, called unconditionally at `:214`), only 283 may replace it (`283:102`), and 318's named evidence — the `test-select` tail — is produced with the mask active. The clause was unprovable before 283 and duplicated 283's harness acceptance.
- **282 hidden dependency.** 282's pass criterion 4 requires the 318 artifact, but `depends_on` omitted 318, so the gate could be dispatched before its own required file existed.

**The resolution and its commits.**

| Commit | Change | Verified |
| --- | --- | --- |
| `ae0b4302` | Cherry-pick of `72552df5`: plan 88 plus six attributed task-record corrections (287, 288, 289, 290, 296, 299). | `git range-diff` reports the patch identical (`1: 72552df5 = 1: ae0b4302`, exit 0); no `status:` line changed. |
| `cbcc9574` | Cherry-pick of `3021c96b`: 279 verified and moved byte-identically to `done/`, `status: blocked` and `blocked_by: ['283']` kept under D6. | Blob `af40ae14011da81d769c39232cb32866008a5581` at `097213f5:todo/279-...`, `3021c96b^:todo/279-...`, `3021c96b:done/279-...` and `HEAD:done/279-...`; the commit's stat is a pure rename. |
| `a62439df` | Plan 87: four `279` placement claims superseded (D6, `3021c96b`, helper `ed58b13b`, no source change); authoritative direction `283 depends_on 279`. | 5 lines, one file; no status column, roadmap table or per-row state added; no contradictory residual count. |
| `3a211452` | New task 318 (G282-01); 293 `files:` corrected with an attributed amendment; Now block re-rendered (PA-ING-06 4 -> 5). | 293's 25 -> 22 done count verified; every replacement path exists; no criterion, `status`, `depends_on` or `blocked_by` changed. |
| `727916f9` | 318 criterion 4 split into four provable clauses; 282 gains `318` in `depends_on` and names it in the `files` note. | Exactly two files; `3a211452` unchanged (parent chain and reflog `commit`); subject names `318`, `282` and `PA-ING-06`. |

**Rework verification at `727916f9`.** Criterion 4 now reads (a) no session-wide mask added and `tests/conftest.py` untouched; (b) a per-test patch makes `platformdirs.user_cache_dir` raise and the module passes; (c) neither residence nor final path sits under the masked cache base; (d) a before/after snapshot of `platformdirs.user_cache_dir("mkobi", appauthor=False)` shows no new entry. All four are implementable with the harness as it stands: `platformdirs.user_cache_dir` is called only by the sweep (`src/mkobi/services/file_cleanup.py:77,119`) and by tests, never on the upload/worker read path, so the raising per-test patch cannot break the module; and the masked base (`TEST_RUN_ROOT/cache`) is created eagerly by `tests/conftest.py:146`, so the snapshot compares an existing directory and expects no new entry. `goals`, `changes`, `files.targets` (`test_platformdirs_user_cache_dir_is_never_called`, `test_residence_leaves_the_platformdirs_cache_base_untouched`) and `acceptance_evidence` agree with the four clauses; no part of 283's harness acceptance remains; `depends_on: []`, criteria 1/2/3/5/6 and the test-only scope are unchanged.

**Edge table.** 22 open tasks. `open` = `.ai/tasks/todo/`, `closed` = `.ai/tasks/done/`, `absent` = no task file (see residuals). A DFS over the 22 files finds no cycle. `727916f9` added exactly one edge, `282 -> 318`; no other edge was added or removed.

| Task | Status | `depends_on` -> target (state) |
| --- | --- | --- |
| 210 | blocked | 248 (closed), 234 (absent) |
| 216 | in_progress | 214 (absent), 215 (absent) |
| 252 | blocked | 208 (closed), 210 (open) |
| 266 | blocked | none (external input) |
| 280 | blocked | 279 (closed), 283 (open) |
| 282 | blocked | 271 (closed), 278 (closed), 279 (closed), 280 (open), 281 (closed), 318 (open) |
| 283 | blocked | 279 (closed) |
| 286 | pending | none |
| 287 | pending | none |
| 288 | pending | none |
| 289 | pending | none |
| 290 | pending | 289 (open) |
| 292 | pending | none |
| 293 | pending | 295 (closed) |
| 296 | pending | 289 (open) |
| 298 | pending | none |
| 299 | pending | none |
| 309 | pending | 308 (closed) |
| 314 | pending | 302 (closed) |
| 315 | pending | 306 (closed) |
| 316 | pending | 310 (closed) |
| 318 | pending | none |

```mermaid
flowchart LR
    T210["210 · Codex · blocked"]
    T216["216 · Codex · in_progress"]
    T252["252 · DeepSeek V4.1 Flash · blocked"]
    T266["266 · Data owner · blocked"]
    T280["280 · DeepSeek V4.1 Flash · blocked"]
    T282["282 · DeepSeek V4.1 Flash · blocked"]
    T283["283 · DeepSeek V4.1 Flash · blocked"]
    T286["286 · Operator for Desktop steps, agent for CLI steps · pending"]
    T287["287 · DeepSeek V4.1 Flash · pending"]
    T288["288 · DeepSeek V4.1 Flash · pending"]
    T289["289 · DeepSeek V4.1 Flash · pending"]
    T290["290 · DeepSeek V4.1 Flash · pending"]
    T292["292 · DeepSeek V4.1 Flash · pending"]
    T293["293 · Tech lead · pending"]
    T296["296 · DeepSeek V4.1 Flash · pending"]
    T298["298 · DeepSeek V4.1 Flash · pending"]
    T299["299 · DeepSeek V4.1 Flash · pending"]
    T309["309 · Codex · pending"]
    T314["314 · Codex · pending"]
    T315["315 · Codex · pending"]
    T316["316 · Codex · pending"]
    T318["318 · DeepSeek V4.1 Flash · pending"]

    T210 --> T252
    T283 --> T280
    T280 --> T282
    T318 --> T282
    T289 --> T290
    T289 --> T296

    GX7["plan 09 X-7 harness agreement"]
    GSTACK["live constrained-volume stack + plan 11 measurement"]
    GCOV["source-coverage inventory + owner decision"]
    GX7 -.-> T283
    GSTACK -.-> T282
    GCOV -.-> T266

    classDef task fill:#cfe8ff,stroke:#2f6f9f,color:#000
    classDef gate fill:#fff,stroke:#2f6f9f,stroke-dasharray:4 3,color:#000
    class T210,T216,T252,T266,T280,T282,T283,T286,T287,T288,T289,T290,T292,T293,T296,T298,T299,T309,T314,T315,T316,T318 task
    class GX7,GSTACK,GCOV gate
```

*Legend: solid arrows run prerequisite -> dependent (the same convention as the chart above); dashed arrows point at an external input that is not a task. Edges to closed tasks are listed in the table and are not drawn, because the chart carries one node per open task. `PA-ING-06` is an acceptance gate, not a task; its state lives in `.ai/roadmap.yaml`.*

**Gates.**

```
.\Makefile.ps1 roadmap-render
  roadmap render: Now block already current
  exit 0; `git status --porcelain` empty afterwards (no-op confirmed)

.\Makefile.ps1 roadmap-check
  verdict: 0 fail, 41 warn (exit 0)
  exit 0
```

The 41 warns are 40 `done-status` plus 1 `tmp-retention`. The only `done-status` line this change adds is `279-..._DONE.yaml` with `status: 'blocked'` — the warn plan 88 D6 accepts ("The resulting `roadmap-check` WARN lines are accepted (exit 0)"); the pre-change baseline at `097213f5` had 39 non-`done` statuses in `done/`. The rendered Now block agrees with the queue: PA-ING-05 1 (266), PA-ING-06 5 (280, 282, 283, 293, 318), M03 2, IA-01 4. The Open tasks column counts only tasks carrying `roadmap_milestone` (12 of 22 files); the other 10 are outside the registered milestones, a pre-existing mapping property rather than a render failure.

**Coverage confirmed.**

- `G282-01 -> 318` and nobody else: `318:51` is the sole `files:` entry with work targets, `282:32-36` and `282:56-59` keep the artifact as a required, delegated input, and `283`'s `files:`/`tests_to_run:` never name it.
- `293` amendment: 25 task paths named, 22 verified to be in `done/`, replaced by the live surface (`todo/{283,280,282,318}`, `plans/{86,87,88}`, `docs/ROADMAP.md`), with an attributed `amendments:` entry; no acceptance criterion, `status`, `depends_on` or `blocked_by` changed.
- `282 -> 318` is a true work prerequisite, not a convenience edge: `282`'s pass criterion 4 requires the module `318` creates, and no earlier `depends_on` entry delivers it. `282` remains blocked only by its external inputs.

**Residual dispositions.**

| Residual | Disposition | Owner |
| --- | --- | --- |
| Closed `279` keeps `status: blocked` and `blocked_by: ['283']` | Accepted. It is the truthful reachability statement, kept by the byte-identical move rule (plan 88 D6); no open task or dispatcher reads it, and its `roadmap-check` warn is accepted. Normalisation would be an audit-trail edit. | Maintainer (plan 88 D6) |
| `282.failure_action` still names closed `279` (`282:78`) | Stale after the close; rewrite the failure target list to the live owners. Non-blocking: `282` cannot be dispatched before its external inputs and `318`. | 293 at dispatch |
| `293:16` still says "every owner task from 259 to 284 is still open" | Stale (22 of them are in `done/`); the `3a211452` amendment corrected only `files:`. Non-blocking: the acceptance criteria and change bullets already drive the reconciliation. | 293 at dispatch |
| `282:32-36` files note says the module is "still absent from the tree" | True until `318` lands; refresh it when the artifact exists. | 293 at dispatch |
| `depends_on` ids `234`, `214`, `215` have no task file | Pre-existing. The `done/` records were deleted by retention commit `28ad617c` after close; `210:15-18` and `216:26-29` record their acceptance. No action required. | Maintainer, only if the queue is normalised |
| `ae0b4302` subject carries no task id | Inherited verbatim from `72552df5`; matches the established batch-authoring precedent (`0516eb5f`, `06b62f29`, `872e4a58`) and writes no milestone state. No action. | - |

