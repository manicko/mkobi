# Plan 28 — F1–F11 remediation batch (tasks 028–041)

Owner: Tech Lead (execution) — Implementor makes all code commits.
Audit input: `.ai/tmp/audit-028-041.md` (Signed: Auditor, 2026-11-08).
Provenance: `.ai/plans/_code-context/theiss-post-implementation-audit-2026-11-08.md` findings F1–F11.
Task files remain the SSOT — this roadmap is a ledger and does not rewrite requirements.

## Rules for every task in this batch

- One Implementor at a time (repo rule). No background agents.
- Meaningful behavior/integration tests first; no tests of internals or stubbed boundaries that hide the defect (known false-green traps: 031 stubbed `createPdf`, 030 assert-before-fix, 041 built-in exception fakes).
- Python harness tasks (030/033/034/035/039/040/041) run in-container: `.\Makefile.ps1 test-select <module> -q` (host lacks `libmagic`).
- Frontend tasks (031/032/036/038): `npm --prefix frontend run test -- --run <selector> --coverage.enabled=false`, `npm --prefix frontend run lint`, `npm --prefix frontend run build`.
- Stage only task-related files, including the task move `todo/*.yaml` → `done/*_DONE.yaml`. One conventional commit per task. No `git add -A/.`, no reset/checkout/restore, no history rewrite, no push. Do not pop stashes. The dirty working tree contains Tech-Lead-owned changes — leave them alone.
- Do not fix unrelated defects; report them in the Implementation final message.

## Dependency DAG

```
028  (G-SIZING)                                  -> BLOCKED, out of batch
030 -> 035 -> 039
031 -> 032 -> 038
033 -> 034 -> 040 -> 041
036  (independent)
037  (independent)
```

## Waves (serialised by cluster; no shared file within a wave)

| Wave | Tasks | Cluster | Gate reason |
|---|---|---|---|
| 0 | 037, 030 | docs, packaging | low risk, independent |
| 1 | 035, 036, 031 | packaging, policy, PDF | 035←030 |
| 2 | 039, 032, 033 | packaging, PDF, probe | 039←035, 032←031 |
| 3 | 038, 034 | PDF, probe | 038←032, 034←033 |
| 4 | 040, 041 | probe | 040←034, 041←040 |

## Status ledger

| id | title | wave | status | planner | agent notes | commit |
|---|---|---|---|---|---|---|
| 028 | Apply approved import bounds | — | BLOCKED (G-SIZING) | — | Auditor §1g/§9: no approved manifest, no B07 override path. Must not be invented. | — |
| 030 | Fix wheel package discovery | 0 | DONE | inline | `namespaces = true`; red test renamed to `test_installed_release_acceptance_ships_and_loads_the_package` plus 4 new membership/negative tests; `docs/06`, `docs/10`, inventory updated. 39 passed in-container; `uv build --offline --wheel` → 154 members (143 `.py`, 6 `.json`, `mkobi/app.py`, `mkobi/workers/ingestion_batch_worker.py`). | `3b11a0ac` |
| 031 | Fix pdfmake page node | 1 | DONE | inline | Typed `ManagedPdfPageNode` (`{stack}`) with explicit `pageBreak`; `pageLeaves` → `plannedPageLeaves`; snapshot `info` preserved. New real-pdfmake 0.3.13 encoder test asserts `%PDF-` bytes and real page count == plan; mutation proof: restoring `{content}` fails 5 tests. 27 passed; build keeps pdfmake/vfs_fonts as lazy chunks. | `d7226916` |
| 032 | Measure and render the same PDF content | 2 | DONE | Planner applied | Title/context/status/captions are now measured plan blocks rendered verbatim; `content_overflow` typed refusal; overlong-word splitting. 88 passed incl. real-encoded-PDF case with ToUnicode decoding; 4 mutation checks red. | `eadeef3b` |
| 033 | Bind probe to authorized dashboard + publication | 2 | DONE | Planner applied | Digest guard, UUID-bound apply, finalize-once + poll, generation reconciliation, `published_revision`. 39 passed; 5 mutation checks red; `python -m` hand-off command. | `4bc7dfb1` |
| 034 | Independent budgets vs separately configured API | 3 | DONE | Planner applied | Second isolated origin via `MKOBI_DV2_LOW_BUDGET_BASE_URL/_USERNAME/_PASSWORD`; origin validated before credentials, alias refused, per-origin token, constant filter context, scoped chart-set guard. 54 passed; 4 mutation proofs. | `0935d673` |
| 035 | Offline installed release check | 1 | DONE | inline | Index-free build/install (`pip --no-index --find-links`, `UV_OFFLINE=1`), bounded preflight naming the first missing lock wheel, `release_artifact_identity`, `release` pytest marker + `-m 'not release'` default. 50 passed, 1 deselected. Real green offline run needs an operator wheelhouse (none exists on this host) — behaviour covered by deterministic identity/report tests. | `82a4f780` |
| 036 | Extract batch observation policy | 1 | DONE | inline | New `managedBatchObservationPolicy.ts` (no React, no state, one-way import); controller imports the three helpers + `boundedReadBudgetSpent`. 200 passed (9 files) unchanged observation/admission/authority suites; lint + `tsc -b` clean. | `0f326e6d` |
| 037 | Align managed API error docs | 0 | DONE | inline | Central page is now the canonical RFC 9457 contract; 3 references + inventory link aligned; 18 problem-format tests pass; 0 missing local links. | `5ea9c771` |
| 038 | Separate screen and PDF typography | 3 | DONE | Planner applied | New `managedChartFigureType.ts`: screen 12/11 px, PDF 17/17 px; one figure builder with explicit profile; planner measures smallest visible px incl. `uniformtext`. 161 passed in scope, mutation proofs red, impossible placement still refuses. | `9a693f04` |
| 039 | API/worker artifact parity check | 2 | DONE | Planner applied | `RoleCandidate`/`RoleProbe`, in-image `ROLE_SCRIPT`, `compare_role_reports` with typed `RoleParityFailure`, source-shadow rejection, baked-editable allowance, staging handshake. 76 passed, 1 deselected; default selection stays network-free. Live parity verified against rebuilt images. | `ed599f18` |
| 040 | Validate probe option pages | 4 | DONE | inline | `_probe_options`/`_require_options` rewritten: absolute offsets, echoed limit, fixture `total_count`, unique IDs, ordered candidate comparison from `expected.paging.labels`, per-search literal evidence, production `OptionPage` model. 64 passed; pre-fix mutation reproduced `completed`. | `b8c8871d` |
| 041 | Normalize live probe transport failures | 4 | DONE | inline | Shared `_HttpxTransport` (`follow_redirects=False`, `trust_env=False`, bounded timeout) for both origins; typed `ProbeTransportFailure`; evidence limited to failure class + route-template operation. 74 passed; all 10 new tests red pre-fix; redirect/proxy mutation proofs. | `c713f24b` |

## Meaningful test requirements

- **030** — wheel membership (handlers present, all Theiss JSON resources), installed import works; negative: a wheel with zero packages fails the contract.
- **031** — encode with the real pinned pdfmake encoder (not stubbed `createPdf`) producing ≥2 planned pages; assert PDF bytes and page breaks; keep injected-loader refusal tests.
- **032** — 11 positions + unavailable chart + long context/captions: page count equals the plan, content inside page bounds, no clipped lines, snapshot metadata survives; typed failure when it cannot fit.
- **033** — mismatched digest, no-overlap completion after finalize, wrong apply target, missing result, unexpected overlap, failed batch, deadline; assert no unauthorized writes / no Load calls.
- **034** — aliased origin refused before writes; token+generation bound per origin; empty successful-looking scoped response rejected; combined request differs only by output limit.
- **035** — default suite performs no network call; explicit invocation fails closed without a wheel.
- **036** — existing observation/admission/authority tests pass unchanged; policy callable headless.
- **037** — docs only; verify links resolve; no runtime test change.
- **038** — screen/PNG tokens match approved design; PDF adapter uses its own profile through the same builder; 11-chart PDF passes the 9 pt floor and 032 geometry; impossible placement refuses.
- **039** — reject source-shadowed role and mismatched artifact/processor/queue/migration/staging; report contains no credentials/source paths.
- **040** — duplicated/reordered/missing/wrong-context pages rejected; correct two-page fixture admitted.
- **041** — real `httpx.ConnectError`/`ReadTimeout` through the public adapter; redirect/proxy disabled; sanitized verdict; injected cases still pass.

## Quality gates per task and for the batch

Per task: targeted tests + `.\Makefile.ps1 lint` + `.\Makefile.ps1 typecheck` for Python, or frontend `lint`/`build` for TS.
Batch end: `.\Makefile.ps1 test`, `npm --prefix frontend run test`, then Validator acceptance, then docs-specialist pass, then those docs committed by the Implementor.

## Risks (from Auditor §9)

1. 028 must stay blocked.
2. Host `libmagic` forces in-container Python tests.
3. False-green traps listed above — acceptance requires the real runtime boundary.
4. Shared-file clusters stay serialised.
5. Dirty working tree is Tech-Lead-owned; stage per task only.

Signed: Tech Lead, 2026-11-08

## Progress log

- **Wave 0 complete** — 037 (`5ea9c771`), 030 (`3b11a0ac`). Evidence verified by Tech Lead against commit stats and working tree; both commits are scoped to task files and the task move.
  - Pre-existing red gate recorded: `.\Makefile.ps1 typecheck` has 12 errors at HEAD in `src/mkobi/utils/batch_staging.py`, `services/managed_dashboard_guard.py`, `services/dashboard_package_service.py`, `workers/data_worker.py`, `workers/ingestion_batch_worker.py`. Not introduced by this batch; accepted as a known baseline, to be reported to the batch Validator rather than fixed here.
  - Pre-existing broken anchors in `docs/10-deployment/deployment.md` and the POSIX-`/bin/bash` limitation of the installed-release harness are recorded as unrelated defects.
- **Wave 1 complete** — 035 (`82a4f780`), 036 (`0f326e6d`), 031 (`d7226916`). All three commits verified scoped; task moves recorded as renames.
  - 031 renames `pageLeaves` → `plannedPageLeaves` — task 032 (wave 2) must target the new name.
  - 035 introduces a `release` pytest marker + `-m 'not release'` in `pyproject.toml` addopts; task 039 (wave 2) must not break that default selection.
  - Open verification items for the batch Validator: (a) 031 real-encoder test really exercises the pinned pdfmake (not a stub) and fails on the old node shape; (b) 035 default selection performs no network call; (c) 036 behaviour equivalence of retry/stop/request counts.
- **Wave 2 complete** — 039 (`ed599f18`), 032 (`eadeef3b`), 033 (`4bc7dfb1`). Commits verified scoped.
  - 032 restructured the plan into measured blocks and added `content_overflow`. Task 038 must build on that shape and must not re-introduce an encoder-prepended title.
  - 033 reshaped the probe helpers: `parse_batch_status`, `parse_publication`, `_parse_preview`/`_parse_apply`, `require_fixture_digest`, `scoped_run_command`, runnable `-m` entry point. Tasks 034/040/041 must reuse these and the bounded request helper instead of re-adding ad-hoc parsing.
  - 039 added a live-evidence path that requires images and DB coordinates; task 041 must keep any transport adapter usable by both origins and keep the default test selection network-free.
  - Cross-cluster observation: 039's live probe rebuilt `mkobi/app:local` / `mkobi/rq-worker:local`. Not a source change; recorded for the Validator.
- **Wave 3 complete** — 038 (`9a693f04`), 034 (`0935d673`). Commits verified scoped.
  - 038 introduced `managedChartFigureType.ts` with `MANAGED_SCREEN_FIGURE_TYPE` (12/11 px) and `MANAGED_PDF_FIGURE_TYPE` (17/17 px); the figure builder takes an explicit profile. 161 passed in the selected run; full frontend suite 1087/1088 with one load-sensitive flake in `ManagedDashboardView.test.tsx` (passes in isolation) — to be re-checked by the Validator.
  - 034 introduced `MKOBI_DV2_LOW_BUDGET_BASE_URL` / `_USERNAME` / `_PASSWORD` (+ existing `_DASHBOARD_ID`), origin validation before credentials, alias refusal, constant filter context. 54 passed; 4 mutation proofs.
  - Task 041 must reuse 034's per-origin `_request`/`_query` and share one bounded adapter across both origins.
- **Wave 4 complete** — 040 (`b8c8871d`), 041 (`c713f24b`). Commits verified scoped. All 12 implementable tasks are committed; only 028 remains blocked.
  - Open item for the Validator: 041's `httpx.RequestError` adapter clause is defence-in-depth only (not independently mutation-proven because `_request` re-normalizes); the contract is guarded at the public boundary.
- **Validator gate** (`.ai/tmp/validation-batch-028-041.md`, Signed: Validator) — 9 PASS, 3 PASS WITH NOTES (035, 039, 041), 028 N/A. Gates: lint PASS; typecheck 12 errors identical to baseline `d3eebfe8` (pre-existing); Python suite 3 failed / 2675 passed, all three reproducible at baseline; frontend lint/build PASS and one pre-existing load-sensitive flake. **No required fixes.** All five open items adjudicated ACCEPTABLE.
- **Hardening** — `0a9e3b0b` (W1: `@vitest-environment node` moved to the file-top docblock, 36 tests still pass), `e94090cf` (W2: wheel member counts stated as observation, membership asserted). Validator W3/W4/W5 recorded as follow-ups, not batch defects.
- **Docs pass** — docs-specialist found the RFC 9457 rename had been applied only to the four task files and nine other docs still stated RFC 7807 as the current contract; it also documented the probe's two-origin env contract, the offline `release` marker, the role-parity invocation and the PDF plan/typography behaviour. Committed by the Implementor as `dd933a87` (14 files, links verified, no link needed fixing).
- **Batch closed.** 028 remains BLOCKED on `G-SIZING`; the external plan 29 / tasks 042–047 cover that gate and are not part of this batch. Open follow-ups: mypy baseline (12 errors), `ManagedDashboardView` pagination flake, probe coverage of the `.zip` upload member name (D2-0), and a stale `.ai/tasks/todo/028-…` path reference in `docs/06-backend/testing.md`.


- **External activity detected during wave 3** (not mine, not to be touched): `.ai/plans/29-theiss-b07-sizing-gate.md`, new todo tasks `042`–`047`, modified plan 26 and modified `028` task file. These are another agent's work on the `G-SIZING` gate. Our 028 row stays BLOCKED in this batch; the external changes do not authorize implementing 028 here.




