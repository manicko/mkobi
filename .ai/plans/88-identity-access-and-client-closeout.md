# 88 — Identity/access and client close-out

## Header

| Field | Value |
| --- | --- |
| Plan | 88 (next free number; `.ai/plans/` holds `85`, the two `86-*` plans and `87`) |
| Worktree / revision | `C:\py_dev\mkobi\.worktrees\eager-squid` · `worktree/mkobi-eager-squid-1d26665d` · authored at `30a990b6`, clean tree · all three audits taken at `30a990b6` |
| Milestone IA-01 | *Identity and access remediation* · `track: ia` · `review_by: 2026-12-22` · served by 287, 289, 290, 296 |
| Milestone PA-ING-06 | *Ingestion capacity, locks and residence* · `track: pa-ing` · `review_by: 2026-12-22` · served by 279 only |
| Unmilestoned work | 253, 288, 292, 298 and 299 carry no `roadmap_milestone` by their own terms (253 is a verification of already-landed commits; 288/292/298 serve plans 13/16 which no milestone owns; 299 carries its re-scope in its own file) |
| Inputs (read, not restated) | `.ai/tmp/audit-batch-ingestion-2026-12-09.md`, `.ai/tmp/audit-batch-identity-2026-12-09.md`, `.ai/tmp/audit-batch-client-2026-12-09.md`; `.ai/tasks/todo/{279,253,287,289,290,296,292,298,288,299}-*.yaml`; `.ai/research/253-worktrunk-open-code-desktop-lifecycle.md`; `.ai/plans/86-identity-access-remediation-execution.md` |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task or milestone status. Milestone lifecycle lives only in `.ai/roadmap.yaml`; task state only in the task files.

PA-ING-06's registry row still names `.ai/plans/86-ingestion-artifacts-execution-plan.md` as its `plan`; this plan is a supplementary lane under the same milestone for its one remaining residence task (279). Repointing a registry `plan` field is a maintainer edit and is not performed here (D7); plan 87 sets the same precedent. IA-01 is registered with `accepts_when` and `review_by` and needs no change to be dispatched.

## 1. Selected batch

Ten tasks, eight implementation and two verify-and-finalize, on **one lane with one Implementor**:

`279 → 253 → 287 → 289 → 290 → 296 → 292 → 298 → 288 → 299`

The dispatch order is fixed by the Tech Lead. Two selections are verify-and-finalize because the audit proves the deliverable already exists at `30a990b6`, not because the work is doubtful:

- **279** — `src/mkobi/utils/file_utils.py` already ships `USERS_SEGMENT`, the lazy `_configured_users_root()`, `_validated_user_id()` UUID-or-refuse, the non-creating `resolve_user_temp_dir()` and the creating `get_user_temp_dir()`; `tests/test_file_utils.py` runs `16 passed, 1 skipped` on the host. Three production consumers reference the helper (`api/routes/upload.py`, `services/file_processing.py`, `utils/__init__.py`).
- **253** — `.ai/research/253-worktrunk-open-code-desktop-lifecycle.md` exists with 12 per-case verdicts and two recorded revisions (`5e924263`, `33db4242`). Its Desktop-UI half is operator-only and **must not be re-automated from an agent session**; residuals R13/R14 stay with 259/260, and end-to-end acceptance stays with task 260.

### Exclusions and reasons

| Task | Reason | Owner |
| --- | --- | --- |
| 283 | Not dispatchable: the cleanup sweep still builds its per-user base from `platformdirs.user_cache_dir` and `tests/conftest.py` still applies the session-wide platformdirs mask. It cannot start until plan 09 harness ownership decision **`X-7`** (the compat-base redirect shape) is made. | plan 09 owner / Tech lead |
| 280 | Hard `depends_on: ['279','283']`; it documents a residence that 283 must first make true. Cannot run before 283. | Tech lead (via 283 / X-7) |
| 282 | Missing live constrained-volume stack, missing plan 11 capacity evidence (no longer in-tree), and missing `tests/test_container_legacy_upload_residence.py` (verified absent). | residence-block owners + plan 11 owner + operator |
| 252 | Open maintainer input in `blockers[release_registry_and_rollback]` (registry namespace, immutable tags, qualified digest set / rollback baseline), and its recorded `blocked_by` edge names `210`, itself a Codex task outside this executor. | Repository maintainer + Codex |

> **Amendment — the PA-ING-06 header cell and the `283`/`280`/`282` rows are superseded (Tech Lead, 2026-12-09; plan [91 — ingestion queue reconciliation](./91-ingestion-queue-reconciliation.md), D5).** The header cell "PA-ING-06 … served by 279 only" and the three rows above are kept as the record they were. (a) The milestone's remaining open task is `282`; `283`, `280`, `318` and `279` are closed in `.ai/tasks/done/`. (b) `283` is delivered at `9711de34` + `e448766a` (moved at `02164ca4`), not `X-7`-blocked: the discharge is recorded at the `X-7` row of [the decision register](../00-overview/decision-register.md). (c) `280` is delivered at `dd0d87f1` (moved at `489668f5`). (d) `tests/test_container_legacy_upload_residence.py` has existed since `0ef5b0da`, so `282`'s remaining inputs are the live constrained-volume stack and the plan 11 measurement evidence, alone. No task status changes by this note, and this note accepts no milestone.

## 2. Dependency graph and dispatch order

Declared edges were checked against the real file sets; three forcing constraints come from shared files, not from the declarations.

```
279 ── 253 ── 287 ──> 289 ──> 290 ──> 296          (identity lane, serial)
                              │
                              └─> (299 needs 290: both edit docs/SPEC.md)
292 ──> 298 ──> 288 ── 299                         (client lane, serial; 299 last)
```

| Forced serialisation | Why |
| --- | --- |
| `287` before `289` | 287 deletes a handler from `api/routes/admin.py`; 289 edits `delete_user_admin_endpoint` in the same module. They must never run concurrently. |
| `287` and `290` never regenerate the contract in the same window | Both regenerate `.ai/context/openapi.json` and `frontend/src/shared/api/generated/api.ts`; 287 also regenerates `.ai/context/api-inventory.json` and `docs/99-reference/api-capability-inventory.md`. Each lands alone with its own artifacts. |
| `289` before `290` before `296` | All three edit `core/permissions.py` / `api/deps.py`; 290 adds a layout-scoped guard beside `AdminUser` in `deps.py` that 296 then retypes; 296 retypes the verdict inputs 289 rewrote. |
| `292` before `298` before `288` | All three touch `features/dashboards` and `shared/*`. 298 edits `aggregated-stale-data.test.tsx`, which 292 runs and 288 extends; 288 rebases on 292's keyed component shape and 298's single failure predicate instead of forking a third rule. |
| `299` after `290` | Both edit `docs/SPEC.md`. 299's append-only rule also means 290's version row must exist before 299 states the issuer-locality correction against a settled file. |
| `279` before `253` | No shared file; the order is administrative — the cheap verification lands first so the lane's first commit is a one-line move. |

## 3. Task classification

| Order | Task | Kind | Complexity | Risk | Tests required | Evidence that proves acceptance |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 279 | verify-and-finalize | trivial | low | yes — re-run only | `16 passed, 1 skipped` in `tests/test_file_utils.py`; `test_upload_api` / `test_file_cleanup` green in the container; cited symbols present at `ed58b13b` content |
| 2 | 253 | verify-and-finalize | low | low | no | the delivered report re-verified at `HEAD`; CLI half re-probed; Desktop half recorded as operator-owned, unchanged |
| 3 | 287 | implementation | simple code, wide artifact/doc fan-out | medium | yes — rewrite + regenerate | retired path uncallable and absent from both generated artifacts; POST one-time path green; redaction regression retained |
| 4 | 289 | implementation | complex | high | yes — new outage case | 503 on a simulated dependency outage, 500 on an unrelated fault, 403 on a real refusal, all RFC 9457, with the protected action not running |
| 5 | 290 | implementation | simple | medium | yes — re-derive + regenerate | three layout writes answer 403 `PERMISSION_DENIED` with no row mutation; every other `AdminUser` consumer keeps `INSUFFICIENT_PERMISSIONS` |
| 6 | 296 | implementation | complex | high | yes — new typing + narrowing proof | `mypy src/mkobi` clean with no new ignore; one verdict per HTTP request; one lock refusal; one marker builder |
| 7 | 292 | implementation | simple | high defect, low change | yes — must fail before the fix | warm A→B navigation renders B's controls, requests B's filters, writes only `dashboard-filters-<B>` |
| 8 | 298 | implementation | simple | low | yes — new 401 retention case | one authoritative-failure predicate; no Tailwind class in the no-rows branch; `LogViewer` shows the problem title and retries only when retryable |
| 9 | 288 | implementation | complex | high | yes — session-transition test + recorded browser evidence | two authenticated revisions in one tab never read each other's dashboard/data cache; the test fails before the fix |
| 10 | 299 | documentation | simple | low | no — `roadmap-check` only | four corrected statements, each traced to a tree symbol; two dropped findings cite their evidence |

## 4. Decisions

Each entry is the ruling this batch is dispatched under, with the alternative it rejected, written to paste into a commit body. A decision that constrains future work beyond this batch goes to [the decision register](../../docs/00-overview/decision-register.md) before acceptance; the wording below is deliberately local.

**D1 — 289's file set expands to five paths (approved).** Its acceptance criteria are unprovable against the declared set: `tests/test_route_error_detail_vocabulary.py::TestRouteErrorDetailVocabulary::test_admin_delete_user_serves_fixed_detail` actively asserts the `ValueError → PERMISSION_DENIED` arm the task removes, and `api/routes/data.py`, `api/routes/graphs.py` and `services/data_service.py` own the outer `except Exception → INTERNAL_ERROR` arms that decide the 503-versus-500 outcome. The availability classification is modelled on the existing `_AUTH_GATE_AVAILABILITY_ERRORS` and is defined **once in the lower layer** (`core/permissions.py`), imported by `api/deps.py` — no second tuple. `check_role`'s similar swallow stays unchanged: its role comes from a typed column, so a failure there is a mapping or statement defect, not a dependency fault, and must reach the 500 handler. *Rejected:* leaving the file set as declared and letting the implementor under-deliver the 503 arm, or inventing a second availability tuple in `deps.py` so the two gates can drift.

**D2 — 290's file set expands by two paths (approved).** `tests/test_openapi.py` asserts the exact 403 codes 290 changes, and `docs/SPEC.md` carries the statement. The SPEC edit is an **appended version row**; rows `3.51` and `3.53` are history and are never edited, re-dated or removed. *Rejected:* editing row 3.53 in place, which breaks the append-only rule the task itself imposes, or shipping a false SPEC statement to keep the file set small.

**D3 — 296 narrows to the HTTP dependency surface and depends on 289.** Its "one verdict per request" criterion is scoped to `api/deps.py`'s three dashboard dependencies plus the `api/routes/data.py` and `api/routes/graphs.py` callers that already hold `current_user`. The signature is `check_dashboard_access(..., role: UserRole | None = None)`: when a role is supplied the admin-bypass row re-read is skipped; when it is absent — the `services/data_service.py` path, where `DataService` holds only `guard.actor_user_id` — the existing row read remains, with a comment naming `services/managed_dashboard_guard.py`'s deliberate per-operation freshness ruling ("column queries bypass stale ORM identity-map user and ACL snapshots"). `services/managed_dashboard_guard.py` is not changed and its freshness behaviour is not weakened. `resolve_effective_permission` and `resolve_layout_readability` narrow `UserRole | str | None` → `UserRole | None`; `tests/test_permissions.py:61`, which passes the string `"editor"`, is updated. *Rejected:* giving `ManagedDashboardGuard` a role field so the service path also skips the read — that changes a file outside the declared set and reverses a documented freshness decision.

**D4 — 299 is re-scoped to 4 of its 6 findings (approved).** Two change bullets are already satisfied and are recorded as such, not re-executed: SPEC version row `3.49` (2026-12-06) already records the plan 07 boundary delivery with the three named symbols, and `docs/07-frontend/frontend-security.md` already gates the `storage` listener and claims no cross-tab synchronisation. The real remaining findings are the SPEC issuer-locality sentence, `docs/07-frontend/auth-flow.md`'s development-storage section plus its duplicated registration numbering, and register row `D-05-J`'s two nonexistent function names. *Rejected:* executing change bullet 2 as written, which appends a second row describing the same delivery and contradicts the task's own append-only criterion.

**D5 — 288's browser criterion is resolved without adding a browser harness (approved).** No Playwright/`@vitest/browser` harness, config, dependency or spec exists in `frontend/`; task 301 carries the attributed precedent that re-scoped a browser-capture criterion to jsdom. The chosen solution is three-part: (a) the code fix — session-scope every unscoped dashboard/data query key and purge caches at the authenticated-session boundary, with no prefetch work because `grep` for prefetch/ensureQueryData finds none; (b) committed proof — a vitest/RTL session-transition test driving two authenticated session revisions, which must fail before the fix; (c) browser-level verification recorded as **evidence, not as a committed CI dependency** — a one-shot `npx playwright` / `agent-browser` lane against a live compose stack with two synthetic accounts, transcript and verdict stored under `.ai/tmp/288-*`. *Rejected:* adding a Playwright dependency, config and spec to `frontend/package.json` for one criterion, and *rejected:* proving the criterion by argument alone.

**D6 — 279 and 253 move byte-identically.** The queue's enforced convention is a byte-identical rename into `done/`: 39 of the 46 files in `.ai/tasks/done/` still carry `status: pending`. The discrepancy with [development-process.md](../../docs/00-overview/development-process.md) §Task lifecycle ("a `done/` task carries `status: done`") is a recorded finding for the maintainer, not something this batch reinterprets: normalising 279 or 253 would make them the only two corrected files and would also erase 279's `blocked_by: ['283']`, which is still the truthful statement of the helper's reachability. *Rejected:* rewriting `status` in the two moved files, and *rejected:* clearing `279.blocked_by` as part of the move — both are audit-trail edits the maintainer owns.

**D7 — One commit per task.** Subject names the task id and the milestone id (`task <id>, <milestone>` or `no milestone`); the body states the decision or the rejected alternative where the change encodes one. Explicit paths only: no `git add -A`, no `--amend`, no history rewrite. The implementor never writes milestone state. *Rejected:* a squashed batch commit, which would destroy the only surviving pointer from the code back to the work once the task files are deleted at acceptance.

## 5. Constraints

- **Shared-file serialisation.** The lane is single-threaded. `api/routes/admin.py` is written by 287 then 289; `core/permissions.py` and `api/deps.py` by 289 then 290 then 296; `docs/SPEC.md` by 287, 290 and 299 in that order; `features/dashboards/**` and `shared/*` by 292 then 298 then 288. No task starts before the previous commit is on the branch.
- **Generated artifacts are regenerated, never hand-edited.** 287 and 290 each land alone with their own artifacts. Two lanes: `docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm --no-deps -v "$PWD/.ai/context:/app/.ai/context" test-app python /app/.ai/tools/export_openapi.py`, then `npm --prefix frontend run generate`; verify with `.\Makefile.ps1 config-check --contracts` and `.\Makefile.ps1 api-inventory -Check`. The `-Check` lanes exit `0` clean, `1` drift, `2` unavailable (never clean), `3` usage.
- **Host DB port.** A bare `uv run pytest` dials the main-checkout default `15434` and fails with connection-refused in this worktree. Every host DB run needs `$env:TEST_DB_HOST_PORT='23105'` (test-db `0.0.0.0:23105`, test-redis `0.0.0.0:23106`, test-app `23107`, project `mkobi-eager-squid-1d26665d`). The stack is already up; do not restart it.
- **libmagic.** The Windows host has no `libmagic`, so any module whose import graph reaches `services/file_processing.py` cannot run on the host. Verified at `30a990b6`: `tests/test_data_service.py`, `tests/test_route_error_detail_vocabulary.py`, `tests/test_openapi.py` and `tests/test_deps.py` fail collection or session teardown on the host. Run those through `.\Makefile.ps1 test-select <args>`. Host-safe: `uv run --no-sync pytest -q --no-cov <files>`; frontend: `.\Makefile.ps1 fe-test-fast <paths>` and `.\Makefile.ps1 fe-lint`.
- **No browser dependency.** Nothing is added to `frontend/package.json` (D5). Browser work is one-shot, outside the tree, and its transcript is scratch under `.ai/tmp/`.
- **Append-only documentation.** No historical SPEC version row is edited; 287 and 290 append, 299 corrects prose statements and one register row's evidence without touching the ruling, status or evidence columns.
- **Code changes only inside each task's `files:`.** A needed change outside that set stops the task and is reported, unless D1/D2/D3 already authorised it.
- **Moved files keep their existing task `status` field (D6).** The resulting `roadmap-check` WARN lines are accepted (exit 0); only a validator or the maintainer sets `status: done` at an acceptance gate.
- **No migration, no schema change.** No task in this batch touches Alembic, a model column or the request path's storage contract.

## 6. Per-task execution detail

Lanes: **H** = host `uv run --no-sync pytest -q --no-cov <paths>` · **D** = same with `$env:TEST_DB_HOST_PORT='23105'` · **C** = `.\Makefile.ps1 test-select <paths> -q` · **F** = `.\Makefile.ps1 fe-test-fast <paths>` · **L** = `.\Makefile.ps1 fe-lint` · **M** = `uv run --no-sync mypy <paths>` · **R** = `.\Makefile.ps1 roadmap-check`.

### 279 — Verify the residence helper (verify-and-finalize)

- **Goal:** prove the shipped helper satisfies the task at this revision; change nothing.
- **Units to re-check:** `src/mkobi/utils/file_utils.py` — `USERS_SEGMENT`, `_configured_users_root`, `_validated_user_id`, `resolve_user_temp_dir` (non-creating, `resolve().is_relative_to()` containment), `get_user_temp_dir` (creating); `tests/test_file_utils.py`.
- **Commands:** H `tests/test_file_utils.py` (`16 passed, 1 skipped`; the skip is the Windows symlink privilege case and is expected); C `tests/test_upload_api.py tests/test_file_cleanup.py`; R.
- **Acceptance gate:** the four `acceptance_criteria` hold with no code diff; the evidence record names the revision, both lanes and the skip; the task file moves unchanged to `done/`.
- **Out of scope:** the sweep base, the `conftest.py` platformdirs mask and the flat compatibility sweep (283). Record — do not fix — that `resolve_user_temp_dir` still has no reclaiming consumer and that `<temp_dir>/users` is unreachable by every reclaimer until 283 lands.

### 253 — Verify the Worktrunk/Desktop lifecycle record (verify-and-finalize)

- **Goal:** confirm the delivered research record answers this task's two acceptance criteria at `30a990b6`.
- **Units to re-check:** `.ai/research/253-worktrunk-open-code-desktop-lifecycle.md` (12 per-case verdicts, both revisions, the CLI-versus-Desktop separation, R13/R14); `docs/11-guides/worktree-development.md` for the link and the forward-declared residuals; CLI probes `wt --version`, `git worktree list`.
- **Constraints:** **do not** drive or automate the OpenCode Desktop UI; the operator-owned cases are recorded as unchanged. Do not edit the research file. Do not chase the task record's stale `verifies: ['39d548f7','72edee72']` — record it as an advisory in the evidence and move on; the report's own lineage is correct.
- **Acceptance gate:** the evidence states that the report was re-verified at `HEAD`, names the CLI cases re-probed, and states which cases remain operator-owned and who owns the residuals (259/260).
- **Out of scope:** R13 (Desktop removal of a clean-but-unmerged worktree) and R14 (Poppler `pdftotext` flake under the Worktrunk pre-merge hook); end-to-end acceptance stays with 260.

### 287 — Retire the deprecated credential GET

- **Goal:** the legacy GET cannot retrieve a credential and is absent from the published contract, while the POST path and both redaction layers survive.
- **Units:** delete `retrieve_temp_password_admin_endpoint` from `src/mkobi/api/routes/admin.py`; keep `retrieve_temp_password_post_admin_endpoint`, `TempPasswordRetrievalRequest` and the shared `_retrieve_temp_password` body (the POST remains its caller). Keep `core/logging_config.py`'s `redact_credential_paths` / `CredentialPathRedactionFilter` and `docker/nginx/nginx.conf.template`'s `map $loggable_uri` block, and update their comments to say the route is retired and the filter is retained defence-in-depth, so neither comment describes a route that no longer exists.
- **Rewritten tests:** `tests/api/test_temp_password_retrieval.py` — retired path answers 404/405, POST one-time retrieval unchanged, and the `legacy_get_token_` locator-redaction regression retargeted to a surface that can still carry a handle (retargeted, never removed). Seven further suites name the retired path and are in `287.files` under finding `VI-postaudit-E1-02`: the four end-to-end proofs (`tests/test_registration_flow.py:76`, `tests/test_admin_user_management.py:1053`, `tests/test_auth_api.py:382`, `tests/test_force_password_change_backend.py:130`) **convert into refusal/absence assertions rather than being deleted**, and the two redaction suites (`tests/test_logging.py`, `tests/test_nginx_edge_listener.py`) must keep proving the retired path's locator never reaches application or edge logs; `tests/test_route_response_shapes.py` converts its two response-shape assertions to the retired path's 404/405 shape. One mutation per case.
- **Regenerated:** `.ai/context/openapi.json`, `frontend/src/shared/api/generated/api.ts`, `.ai/context/api-inventory.json` and `docs/99-reference/api-capability-inventory.md`.
- **Docs:** append one SPEC version row acknowledging the retirement (never edit the existing rows); correct `docs/04-admin/admin-api.md`, `docs/07-frontend/pages.md`, `docs/08-security/security-overview.md`, `docs/99-reference/agent-verification-playbook.md` and `docs/06-backend/logging.md` where they describe the live alias.
- **Commands:** C `tests/api/test_temp_password_retrieval.py tests/test_logging.py tests/test_nginx_edge_listener.py tests/test_route_response_shapes.py tests/test_registration_flow.py tests/test_admin_user_management.py tests/test_auth_api.py tests/test_force_password_change_backend.py` (the container lane is authoritative; `test_route_response_shapes.py` cannot collect on the host); H `tests/test_logging.py tests/test_nginx_edge_listener.py` for the fast redaction loop; `config-check --contracts`; `api-inventory -Check`; `npm --prefix frontend run check`.
- **Acceptance gate:** the retired path is absent from both generated artifacts and answers 404/405; POST still delivers once; the retargeted and converted cases pass and no former end-to-end proof was dropped; both drift checks exit 0.
- **Out of scope:** the roadmap statement in criterion 4 ("U-04 and IA-01 remain unaccepted until the retirement is verified") is a roadmap fact, not code work — it is not written by this batch (D7). No change to the temp-password store or its Redis locator.

### 289 — Classify dashboard access-check faults at the API boundary

- **Goal:** a real refusal stays 403, a dependency outage becomes 503, an unrelated fault becomes 500, and the protected action never runs on either fault.
- **Units:** `src/mkobi/core/permissions.py` — define the dependency-availability tuple **once** here (promoted from `api/deps.py::_AUTH_GATE_AVAILABILITY_ERRORS`) and import it in `deps.py`; replace `_check_access_with_session`'s `except Exception → return False` with a classification that raises the service-unavailable problem for the availability class and lets every other exception propagate through `check_dashboard_access`. `check_role` keeps its swallow, with a one-line comment stating why (D1). `src/mkobi/api/deps.py` — the three dashboard dependencies already raise on `False` with no `try`, so a raised fault reaches the central handler; no new swallow may be added. `src/mkobi/api/routes/data.py` and `src/mkobi/api/routes/graphs.py` — their `except Exception → INTERNAL_ERROR` arms must let the availability problem through (`except AppException: raise` ahead of the generic arm) so the wire answer is 503, not 500. `src/mkobi/services/data_service.py` — the three `check_dashboard_access` call sites keep `False → DashboardPermissionError` and let a raised availability problem propagate instead of converting it. `src/mkobi/api/routes/admin.py::delete_user_admin_endpoint` — delete the `except ValueError → PERMISSION_DENIED` arm. `src/mkobi/services/user_service.py::UserService.delete_user` — confirm it raises only typed refusals; if a `ValueError` path exists, stop and report rather than narrowing.
- **Refusal contract (fixed, not a judgement call).** The availability refusal is raised from **one module-level constant** in `src/mkobi/core/permissions.py` as `AppException(code=ErrorCode.SERVICE_UNAVAILABLE, detail="Access check is temporarily unavailable")`, logged at `error` with the operation context (user id, dashboard id, required permission), and it sets **no** `Retry-After` header — the existing auth gate in `api/deps.py` sets none, so the dashboard gate must not invent one. The access-control fault table states that exact detail string. *Rejected:* reusing the auth gate's "Authentication service is temporarily unavailable" detail — a dashboard ACL outage is not an authentication outage, and the operator-facing text must say what failed.
- **Tests:** re-derive `tests/test_route_error_detail_vocabulary.py::…::test_admin_delete_user_serves_fixed_detail` (it asserts the removed arm) into the 500-policy assertion; add the missing outage case to `tests/test_dashboard_access.py` (503, RFC 9457, the fixed detail, protected action not run) and the corresponding 503-not-500 case for `api/routes/data.py` and one `graphs.py` route in their suites; keep the last-active-administrator `403 PERMISSION_DENIED` and the bounded lock-wait `503 SERVICE_UNAVAILABLE` assertions unchanged.
- **Commands:** C `tests/test_permissions.py tests/test_dashboard_access.py tests/test_admin_user_management.py tests/test_deps.py tests/test_route_error_detail_vocabulary.py tests/test_data_service.py tests/test_dashboards_api.py tests/test_dashboards_access_api.py`; D `tests/test_permissions.py tests/test_dashboard_access.py` for the fast loop; M `src/mkobi/core/permissions.py src/mkobi/api`.
- **Docs:** `docs/08-security/access-control.md` gains the 403/503/500 fault table (additive — it has none today), states the exact `"Access check is temporarily unavailable"` detail for the dashboard gate's 503, and stops implying that any failure to delete is a permission refusal.
- **Acceptance gate:** all five acceptance criteria observed; the delete-refusal table is truthful; `mypy` clean.
- **Out of scope:** 290's layout codes, 296's retyping, and any change to `managed_dashboard_guard.py`.

### 290 — Restore PERMISSION_DENIED on the three layout role denials

- **Goal:** a non-admin gets 403 `PERMISSION_DENIED` on layout POST/PUT/DELETE with no mutation, while every other `AdminUser` consumer keeps `INSUFFICIENT_PERMISSIONS`.
- **Units:** `src/mkobi/api/deps.py` — add one layout-scoped admin dependency beside `AdminUser`, raising `ErrorCode.PERMISSION_DENIED` with the existing "Admin access required" detail; leave `require_admin_role`'s code alone (its consumers are `admin.py` ×9, `users.py` ×4, `dashboards_crud.py` ×2, `dashboard_package_catalog.py` ×1). `src/mkobi/api/routes/layouts.py` — swap the declared 403 object on the three write routes to `error_403_permission_denied` and correct the three docstrings. `src/mkobi/api/schemas/responses.py` — keep both constants; note in the module that `error_403_insufficient_permissions` has no route consumer after this change and stays because `error-format.md` documents it as vocabulary.
- **Tests:** re-derive `tests/test_refusal_code_normalisation.py::TestLayoutWriteRefusalCode` so all three verbs assert 403, `PERMISSION_DENIED`, a `/permission_denied` problem `type` and an unchanged row; update `tests/test_layouts.py`'s three write-code assertions (it carries 7 hits for `403|INSUFFICIENT_PERMISSIONS|permission_denied`) and `tests/test_openapi.py`'s three 403 examples.
- **Regenerated:** `.ai/context/openapi.json` and `frontend/src/shared/api/generated/api.ts` (this task is alone in this window). Run `api-inventory -Check`; if the inventory records the 403 code it will drift — then its regenerated files join this commit and the addition is recorded in the commit body.
- **Docs:** `docs/08-security/error-format.md`, `docs/08-security/access-control.md`, `docs/04-admin/admin-api.md`, `docs/02-dashboards/dashboard-configuration-api.md`; `docs/SPEC.md` gains one appended version row (D2), never an edit to `3.51` or `3.53`.
- **Commands:** C `tests/test_refusal_code_normalisation.py tests/test_layouts.py tests/test_layout_service.py tests/test_openapi.py tests/test_admin_user_management.py tests/test_users_api.py tests/test_dashboards_api.py tests/test_dashboard_access.py`; M `src/mkobi`; `config-check --contracts`; `api-inventory -Check`; `npm --prefix frontend run check`.
- **Acceptance gate:** all six acceptance criteria observed, including that the four other guard consumers still answer `INSUFFICIENT_PERMISSIONS`; both drift checks clean.
- **Out of scope:** retyping the shared guard; `ACCESS_DENIED`; `require_editor_role`; the admin routes' declared 403 example (the audit's ambiguity note) is **reported**, not silently changed.

### 296 — Type the repository port, single-source the verdict and centralise the lock refusal

- **Goal:** one type for the port, one verdict per HTTP request, one lock refusal, one marker builder.
- **Units:** `src/mkobi/interfaces/repository_interfaces.py` — a real return type per shape (a `TypeVar` bound to the model, applied to `IRepository` and to the two shapes that do not derive from it, `IAggregatedDataRepository` and `IRegistrationRequestRepository`), and delete the two false `ignore_errors` claims from `IUserRepository.get_active_admin_population` and `IAccessRepository.grant_access`. `src/mkobi/core/permissions.py` — `check_dashboard_access(..., role: UserRole | None = None)` per D3; `resolve_effective_permission` and `resolve_layout_readability` narrow to `UserRole | None`; `_check_access_with_session` skips the row read when a role is supplied and keeps it with the freshness comment when it is not. `src/mkobi/api/deps.py` — the three dashboard dependencies pass `role=user.role`; `api/routes/data.py` and `api/routes/graphs.py` pass their `current_user.role`. `src/mkobi/services/data_service.py` — unchanged call shape (`role` omitted); if a comment is needed to name the guard's freshness ruling, it belongs here. `src/mkobi/services/dashboard_service.py` — `get_dashboard` and `get_user_dashboards` declare `user_role: str | None = None` and pass it straight into `resolve_effective_permission`, so their annotations narrow to `UserRole | None` in step with the resolver or `mypy` fails at those call sites; runtime is unchanged because `UserRole` is a `StrEnum`. `src/mkobi/services/user_service.py` — one helper taking the operation, logging the context and raising the shared `SERVICE_UNAVAILABLE` refusal; each call site keeps its own `await db.rollback()` before the raise. `src/mkobi/core/security.py` — a withdrawal-marker prefix constant plus one key builder beside `BLACKLIST_PREFIX` / `REFRESH_TOKEN_BLACKLIST_PREFIX`, used by `revoke_all_user_tokens`, `are_tokens_revoked` and `is_user_tokens_revoked`.
- **Tests:** `tests/test_permissions.py` — the `"editor"` string at ~61 becomes a `UserRole`, plus a case-varied-input case proving the ADMIN bypass is no longer silently dropped and an unknown value still fails as the classified validation refusal; `tests/test_dashboard_access.py` — a same-subject/same-dashboard case proving the three dependencies agree; `tests/test_data_service.py` — its stubs of `mkobi.services.data_service.check_dashboard_access` stay valid; `tests/test_user_service.py` — all three administrator-mutation paths raise the identical problem for a `55P03` wait, after rollback; `tests/test_user_token_revocation_marker.py` — the three revocation tests pass unchanged through the one builder.
- **Budgeted churn:** `warn_redundant_casts` is on and `user_service.py` carries `cast(UserRead, UserRead.model_validate(...))` three times; narrowing the port may make those casts redundant and fail `mypy`. Adjust the casts inside the same file — that is not a caller rewrite.
- **Re-run only, not edited:** `tests/test_layouts.py` and `tests/test_layout_service.py` stay in the command list and out of `files:` — neither imports `resolve_layout_readability` or `resolve_effective_permission` (zero test callers), their `role="viewer"` literals are `UserRepository.create()` writes coerced to the enum column, and the route passes `current_user.role`, already a `UserRole`. If the narrowing does turn out to need one of them, stop and report rather than widening silently.
- **Commands:** C `tests/test_user_service.py tests/test_user_token_revocation_marker.py tests/test_permissions.py tests/test_dashboard_access.py tests/test_admin_user_management.py tests/test_users_api.py tests/test_layouts.py tests/test_layout_service.py tests/test_data_service.py`; M `src/mkobi`; `uv run --no-sync ruff check src/mkobi`.
- **Acceptance gate:** `mypy` clean with no new ignore; the "one verdict" criterion proven on the HTTP surface; identical lock refusal on the three paths; the three revocation tests pass unchanged.
- **Out of scope:** `services/managed_dashboard_guard.py` (not edited; freshness preserved — D3); relaxing mypy configuration; Q1-06. If narrowing the port needs a caller change beyond a cast at a genuine boundary, stop and report.

### 292 — Reset the standalone dashboard filter state per dashboard id

- **Goal:** a warm A→B navigation renders B's controls, requests B's filters and writes only B's key.
- **Units:** `frontend/src/features/dashboards/ui/DashboardView.tsx` — key the unmanaged child by the route id (the minimal fix the audit confirms). `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx` — no second copy of the persistence rules; the mount-time `useState` initializer is correct once the component remounts per id. `getFilterStorageKey` / `readPersistedFilters` / `writePersistedFilters` are already per-id and stay unchanged.
- **Tests:** `filter-persistence.test.tsx` must drive a real route-id change (mutable `useParams` mock or `MemoryRouter` navigation) and assert B's controls, B's first aggregate request and B's storage key; it must fail on the current code. Re-run `UnmanagedDashboardView.test.tsx`, `filter-range-removal.test.tsx`, `aggregated-stale-data.test.tsx`.
- **Commands:** F `src/features/dashboards/__tests__/filter-persistence.test.tsx src/features/dashboards/__tests__/UnmanagedDashboardView.test.tsx src/features/dashboards/__tests__/filter-range-removal.test.tsx src/features/dashboards/__tests__/aggregated-stale-data.test.tsx`; L.
- **Acceptance gate:** all five acceptance criteria observed, including the "fails before the fix" requirement, which is recorded as two runs (pre-fix red, post-fix green).
- **Out of scope:** query-key scoping (288); the managed filter projection; `docs/02-dashboards` (no paragraph describes the persisted-filter contract — verified 0 matches, so no doc edit).

### 298 — Align client failure classification and clean up the chart and log surfaces

- **Goal:** one authoritative-failure predicate, an MUI no-rows branch, and a `LogViewer` that never prints a transport string.
- **Units:** `frontend/src/shared/api/authoritativeFailure.ts` (new) — the single home for `AUTHORITATIVE_FAILURE_CODES` and `isAuthoritativeFailure`; it keeps the 401-without-a-recognised-code rule and the authorization/not-found codes, and it is the only definition in the app. `frontend/src/shared/hooks/useRetainedQueryState.ts` — imports both symbols from that module and drops its private copy. `frontend/src/shared/auth/identityFailure.ts` — `classifyIdentityFailure` imports the same predicate and drops its own 401 rule. `frontend/src/features/dashboards/ui/charts/ChartRenderer.tsx` — the no-rows branch drops `className="flex items-center justify-center h-64 text-gray-500"` for MUI components/props (the only `className` in the file; there is no Tailwind layer). `frontend/src/features/admin/ui/LogViewer.tsx` — render the problem title/detail and offer Retry only for a retryable classification.
- **Tests:** a new 401-retention case in `aggregated-stale-data.test.tsx` that fails before the fix; a no-rows/MUI case in `ChartRenderer.test.tsx` (none exists); rewrite `LogViewer.test.tsx:140`, which pins `'Failed to load logs: backend offline'`; `authenticatedViewTokenRefresh.test.tsx` stays green. One mutation per changed test.
- **Commands:** F `src/features/dashboards/__tests__/aggregated-stale-data.test.tsx src/features/dashboards/ui/charts/ChartRenderer.test.tsx src/features/admin/__tests__/LogViewer.test.tsx src/features/upload/__tests__/authenticatedViewTokenRefresh.test.tsx`; L.
- **Acceptance gate:** all five criteria observed; the 401 retention case is recorded red-before/green-after.
- **Docs:** `docs/07-frontend/frontend-security.md` states the terminal/transient rule for session clearing; if the retention rule now differs nowhere, add one sentence so the doc and the code agree — and only that sentence.
- **Out of scope:** 292's per-id state; 288's key scoping; `frontend/src/shared/auth/tokenStore.ts` (source; a wording nit there becomes a separate finding, never a docs fix).

### 288 — Isolate dashboard and data caches by authenticated session

- **Goal:** a session transition never presents the previous authenticated session's dashboard or data result, even on a cache hit.
- **Two halves, only one of which is work.** The late-response fence is already shipped: `shared/api/axiosInstance.ts` stamps the session revision on every request and rejects a response whose stamp no longer matches, so acceptance criterion 2 needs proof, not code. **Do not duplicate that fence.**
- **Units (code fix):** `frontend/src/features/dashboards/api/dashboardApi.ts` — scope `myDashboardsQueryKey`, the `useAggregatedData` key and `filterValuesQueryKey` by the authenticated actor and session revision, matching the existing `dashboardDetailQueryKey` shape. `frontend/src/features/dashboards/ui/UnmanagedDashboardView.tsx` and `DashboardList.tsx` — consume the scoped keys; the `DashboardList.tsx` retention comment stops describing the unscoped key as the workaround. `frontend/src/features/auth/model/useAuth.ts` — hosts the purge below; it already removes the identity key at login and logout. `frontend/src/shared/hooks/useRetainedQueryState.ts` is **read, not forked**: import 298's predicate if it is needed.
- **Purge boundary (fixed).** The protected prefixes (`dashboards`, `aggregatedData`, `filterValues`) are purged on login, on logout, and on any transition where the **stamped authenticated-session revision actually changes** — nothing else. A token refresh that leaves the session revision unchanged must **not** purge, so same-session cache reuse survives criterion 3. The revision is the single boundary signal: no second notion of "session changed", no timer, no actor-id comparison on its own.
- **No prefetch work.** `grep` for `prefetchQuery|prefetchInfiniteQuery|ensureQueryData` finds zero matches in `frontend/src`; execution bullet 2's prefetch half has nothing to align and is recorded as such (D5).
- **Tests (committed proof):** a vitest/RTL session-transition test driving two `beginAuthenticatedSession(...)` revisions in one component, asserting the second session never reads the first session's dashboard list or aggregate, following the existing pattern in `features/admin/__tests__/DashboardPackagePicker.test.tsx` and `features/dashboards/__tests__/managedDashboardFence.test.tsx`. It must fail before the fix. Update the key/observer suites: `dashboardApi.queryKey.test.tsx`, `DashboardList.test.tsx`, `DashboardView.test.tsx`, `filter-persistence.test.tsx`, `filter-range-removal.test.tsx`, `UnmanagedDashboardView.test.tsx`.
- **Browser evidence (not a CI dependency):** one-shot `npx playwright` (v1.65.2) or `agent-browser` against a live compose stack with two synthetic accounts; transcript and verdict under `.ai/tmp/288-<date>/`. Nothing is added to `frontend/package.json`.
- **Commands:** F `src/features/dashboards/__tests__/DashboardList.test.tsx src/features/dashboards/__tests__/DashboardView.test.tsx src/features/dashboards/__tests__/filter-persistence.test.tsx src/features/dashboards/__tests__/filter-range-removal.test.tsx src/features/dashboards/__tests__/UnmanagedDashboardView.test.tsx src/features/dashboards/__tests__/aggregated-stale-data.test.tsx src/features/dashboards/api/__tests__/dashboardApi.queryKey.test.tsx`; L; `npm --prefix frontend run build`.
- **Acceptance gate:** criteria 1 and 3 observed as amended by D5; criterion 2 proven by the existing fence plus the session-transition test; browser evidence recorded with the exact commands and outcomes.
- **Out of scope:** the admin, upload and processing-status keys (`['admin','logs'|'dashboards'|'users'|'registration-requests']`, `['processingStatus']`) are equally unscoped but are **not** claimed here — record the residual and let the owner decide, rather than widening the commit silently.

### 299 — Reconcile the SPEC, the frontend auth documents and the register

- **Goal:** four statements match the tree; history stays append-only.
- **Findings in scope (4 of 6):** the SPEC issuer-locality sentence (`docs/SPEC.md` · "Issuer-local temporary password storage": the shipped image runs one Uvicorn process per container, `CMD` has no `--workers`, while the multi-issuer deployment gate stays a gate); `docs/07-frontend/auth-flow.md`'s development-storage section (the fallback is opt-in via `VITE_DEV_SESSION_TOKEN_STORAGE` in a non-production build, production writes nothing, a stale development entry is discarded) plus the duplicated registration step at lines 153/154; register row `D-05-J`'s two nonexistent function names → `services/file_cleanup.py::cleanup_stale_temp_files`, `workers/data_worker.py::cleanup_stale_processing_logs`, `db/starter.py::cleanup_old_logs`, with the 24-hour/90-day ruling, status and evidence column intact.
- **Findings already satisfied (2 of 6) — do not duplicate:** the SPEC version row for the plan 07 boundary delivery exists as row `3.49`; `docs/07-frontend/frontend-security.md` already gates the `storage` listener and claims no cross-tab synchronisation. Both are recorded with their evidence in the task file.
- **Commands:** R; manual symbol cross-check of `docker/Dockerfile` CMD, `shared/auth/tokenStore.ts`, `core/request_body_admission.py`, `core/security.py`, `services/file_cleanup.py`, `workers/data_worker.py`.
- **Acceptance gate:** each corrected sentence resolves to a named symbol; no historical SPEC row changed in the diff; the register's ruling survives.
- **Out of scope:** finding `D4-04`'s stale plan links; Q2-07's ruling; any code, test or generated artifact. If a statement cannot be made true from the tree, report it.

## 7. Gates

**Per-task acceptance gate.** A task's own `acceptance_criteria` are observed, not asserted: the gate is the named command's exit status plus the recorded evidence, at one revision. Verify-and-finalize tasks (279, 253) additionally record the two lanes' output verbatim and state that no code changed. No task is accepted by its implementor.

**Batch validation gate** (separate lane, after 299):

1. Every per-task gate re-run at one recorded revision, with command and exit status per task.
2. `.\Makefile.ps1 roadmap-check` exits 0 (the `done/`-status WARNs are expected and accepted).
3. `.\Makefile.ps1 config-check --contracts` exits 0 and `.\Makefile.ps1 api-inventory -Check` exits 0 — proving 287 and 290 each regenerated rather than hand-edited.
4. `npm --prefix frontend run check` and `npm --prefix frontend run build` are clean; `.\Makefile.ps1 fe-lint` clean.
5. `uv run --no-sync mypy src/mkobi` clean, with no new `ignore` comment and no `pyproject.toml` change.

**Documentation gate.** Every behavioural change in this batch that a document states is corrected in the same commit: 287's retired route, 289's fault table, 290's 403 vocabulary and SPEC row, 298's retention rule sentence, 299's four statements. Nothing historical is rewritten; the register gains only corrections to evidence, never a rewritten ruling. A documentation claim that cannot be checked against a file or a test fails the gate.

## 8. Risks

| # | Risk | Mitigation |
| --- | --- | --- |
| R1 | 279 or 253 gets "re-implemented" and rewrites accepted content | D6 is binding: gates only, byte-identical move, no edits to the deliverable |
| R2 | 287 and 290 regenerate the contract in one window and produce a diff neither can attribute | Each lands alone; `config-check --contracts` and `api-inventory -Check` run per task, not only at the batch gate |
| R3 | 289's classification is copied into `deps.py` as a second tuple | D1: one tuple in the lower layer, imported. A second tuple is a failed task |
| R4 | 289 keeps the 500 on `data.py`/`graphs.py` because the route arms swallow first | The new outage cases assert 503 on one route of each module, not only on the dependency |
| R5 | Backend pytest modules fail to collect on the host (libmagic) and the failure is read as a code defect | Verified at `30a990b6`: `test_data_service`, `test_route_error_detail_vocabulary`, `test_openapi`, `test_deps` are container-only; run them through `test-select` |
| R6 | Host DB runs dial `15434` and report connection-refused | `$env:TEST_DB_HOST_PORT='23105'` on every host DB command |
| R7 | 296's port narrowing cascades into repository callers | The ownership note binds: a change beyond a cast at a genuine boundary stops the task and is reported |
| R8 | 288's fix widens into the admin/upload keys | Explicitly out of scope; the residual is recorded for the owner |
| R9 | The browser evidence lane is read as a CI dependency and a harness gets added | D5: one-shot, outside the tree, `.ai/tmp` transcript, no `package.json` change |
| R10 | 299 re-executes its two satisfied bullets and appends a duplicate SPEC row | D4 plus the attributed task amendment; the audit's evidence is cited in the task file |

## 9. Definition of done for the batch

1. 279 and 253 are in `done/` byte-identically, one commit each, with the verification evidence recorded (D6).
2. 287, 289, 290, 296, 292, 298 and 288 each satisfy their own `acceptance_criteria`, with the pre-fix red run recorded wherever a criterion demands it (292, 298, 288).
3. 299's four statements are corrected and its two satisfied findings are recorded with their evidence, not re-executed.
4. Every commit subject names the task id and its milestone id (or `no milestone`); no `git add -A`, no amend, no history rewrite (D7).
5. The contract artifacts (`.ai/context/openapi.json`, `frontend/src/shared/api/generated/api.ts`, `.ai/context/api-inventory.json`, `docs/99-reference/api-capability-inventory.md`) are regenerated, never hand-edited, and both drift checks are clean.
6. `roadmap-check` exits 0; `mypy src/mkobi` is clean; `fe-lint` and `frontend run build` are clean.
7. No task or milestone status was written by this plan's authoring or by the implementor; acceptance remains a validator or maintainer gate, and this plan accepts no milestone.
