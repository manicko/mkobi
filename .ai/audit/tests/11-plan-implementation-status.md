---
phase: 11-plan-implementation-status
executed: 2026-12-01
executor: auditor
problems-only: true
findings: 9
by-severity:
  CRITICAL: 0
  HIGH: 2
  MEDIUM: 4
  LOW: 3
---

# Phase 11 — Implementation status of the test improvement plan

## Summary

This phase audits whether the changes described by
[the test improvement plan](08-test-improvement-plan.md) exist in the tree at
`d2de8fcc` (2026-12-01) and whether the acceptance evidence cited by
[the execution ledger](../../plans/43-test-improvement-execution.md) (2026-11-12/13)
is real, stale or unverifiable.

Every scoped repair that the plan names as a *code or test change* is present at HEAD:
the named fast entry points, the writable coverage path with 65% enforcement, the
repaired browser-handoff and batch-contention tests, the per-run/per-worker resource
names, all seven BEQ repairs, both managed/frontend quality repairs, the `exec sleep`
timeout fixture, the rehearsal reuse fixture, and the advisory shadow runner. Fifteen of
the seventeen reviewed items are VERIFIED.

The ledger itself has not kept up with the tree. Its "current HEAD" covered run is the
`85657b30` Linux log from 2026-11-13; HEAD collects **3,630** tests (366 more than the
3,264 in that log), the Linux image now skips **39** cases rather than 37, and the
frontend suite is 94 test files rather than the 73 measured. Two task records it cites
as delivered (`107`, `108`) still declare `status: pending`, and one of them carries no
evidence block at all. The aggregate `check` target still omits backend pytest and has
never included the frontend production build.

## Verification basis

All commands were run in this worktree, read-only, with nothing installed.

| Check | Result |
| --- | --- |
| `git status --porcelain` | one pre-existing modification: `frontend/src/.../managedDashboardPdfPlan.test.ts` |
| `git log -1` | `d2de8fcc docs(tasks): complete 190 graph metadata aggregate hydration` (2026-12-01) |
| `docker version --format '{{.Server.Version}}'` | `29.9.2` — daemon reachable |
| `docker images` | `mkobi-test-test-app:latest` = `sha256:f1ee8945e152…` (not the `026e011f…` image task 113 recorded) |
| `docker run … sh -c 'command -v dash/docker/pwsh/git'` | dash: yes, docker: **no**, pwsh: **no**, git: yes |
| `uv run --no-sync pytest --version` | creates an empty `.venv`; `import fastapi` → ModuleNotFoundError |
| `uv run --no-sync pytest tests/test_makefile_test_shadow.py` | `ModuleNotFoundError: No module named 'sqlalchemy'`, exit 4 |
| `Test-Path frontend/node_modules` | `False` |
| collection in the test image (`--collect-only -q --no-cov`) | `3630/3631 tests collected (1 deselected) in 13.79s` |

Consequences for the audit: the backend gate is runnable **only** inside the test image
(no `.venv`, and `uv sync` is an install); the 34 PowerShell-gated tests are runnable
**nowhere** in this environment (the image has no `pwsh`, the host has no Python deps);
the frontend gate is not runnable (`node_modules` absent). Items that need PostgreSQL,
Redis or a live origin were therefore verified statically and are labelled as such.

## Status matrix

| Item | Status | Decisive evidence |
| --- | --- | --- |
| 0A scoped feedback recipe | VERIFIED (doc only) | [plan appendix](08-test-improvement-plan.md#appendices) commands match `Makefile.ps1` targets `test-fast`/`test-select`/`fe-test-fast` |
| 0B comparable baseline | PARTIAL | baselines recorded at `a911e54b`/`85657b30`; both are now behind HEAD (see F1, F5) |
| 1A named fast entry points + docs | VERIFIED | `Makefile.ps1:310-326` `Invoke-TestFast`, `:1043-1055` `Invoke-FeTestFast`, dispatch `:1938`, `:1949`; docs at `README.md:166-171`, `docs/06-backend/testing.md:406-420`, `.ai/context/commands.md:32,55,193,199`; re-ran the slice: **132 passed in 4.25 s** with no services |
| 1B writable coverage path, floors, propagation | VERIFIED | `Makefile.ps1:307` `-e COVERAGE_FILE=/tmp/.coverage`; 65% floor in `pyproject.toml:191,208`; frontend 42/47/31/42 in `frontend/vite.config.ts:86-91`; measured exit 0 / exit 1 propagation through the wrapper |
| 1B aggregate `check` / complete-gate owner | PARTIAL | `Invoke-Check` (`Makefile.ps1:1070-1090`) = lint, mypy, fe-lint, fe-test, migration-check — **no backend pytest** (comment `:1067-1069`) and no frontend build; owner is "Codex … pending confirmation of a hosted runner" |
| 2A six handoff consumers independent | VERIFIED (static) | no `_STAGED` symbol remains (0 matches); `staged_browser` fixture `test_theiss_v2_browser_stage.py:430-490`; 7 consumers take it (`:493,585,629,654,913,944,1020`) |
| 2A real `project_networks` scope filter | VERIFIED | `test_theiss_v2_browser_stage.py:687-706` asserts the exact argv, stubs only `stage.subprocess.run`, calls the real filter, expects `[project, project + "_default"]` |
| 2A batch contention without sleeps | VERIFIED (static) | `_blocked_contender` `test_batch_repository.py:45-80` observes `pg_blocking_pids` on a third connection under `asyncio.timeout(5)`; used by `:208` and `:318`; `asyncio.sleep(0.03)` gone (only 0.01 s polls of observable state) |
| 2B worker/per-run resource ownership | VERIFIED (static) | `tests/conftest.py:22-30` token validation, `:33-40` worker suffix, `:49-74` DB name + 63-byte guard, `:77-82` staging name, `:99` queue name |
| 2B `test_task_queue.py` exclusivity | VERIFIED (static) | id-scoped `_drain_owned_jobs` `tests/test_task_queue.py:74-115`; neighbour-survival `:317`, finished-registry `:357`, two-token `:415`, killed-consumer `:456` |
| 2B run-token rejection | VERIFIED | `tests/test_config.py:543-598` (ASCII-alnum, worker-alias, length, case-folding, pre-setup refusal) |
| 2C BEQ-001 upload enqueue boundary | VERIFIED | `e6e3086a`; `tests/test_upload_api.py:596-650` parameterises default/overwrite/append and asserts `mode` |
| 2C BEQ-002 DB dependency usability | VERIFIED | `tests/test_deps.py` `TestGetDbDependency::test_get_db_session_usable` uses `aclosing(get_db_dependency())`, real `SELECT 1`, close spy |
| 2C BEQ-003 layouts list | VERIFIED | `tests/test_layouts.py:61-91` finds the owned id across pages and compares the whole row |
| 2C BEQ-004 salt duplicate deleted | VERIFIED | `test_same_password_same_hash` removed; `tests/test_security.py:346` `test_password_hash_uniqueness` survives |
| 2C BEQ-005 anonymous sweep deleted | VERIFIED | `_is_anonymous…` 0 matches; sweep + 2 controls removed; named-shape and credential tests remain |
| 2C BEQ-006 lock doc corrected | VERIFIED | `docs/06-backend/testing.md:331-341` describes the PostgreSQL session advisory lock and names `db/test_database_lock.py::acquire_test_database_recreate_lock` |
| 2C BEQ-007 durable DELETE | VERIFIED | `tests/test_layouts.py:198-231` seed+commit, present before, absent after from a fresh session, compensating delete |
| 2C QUALITY-MF-004 query validation | VERIFIED | `test_dashboard_query_api.py:67-86` service-free `validation_client`; `:89-101` problem+json/`VALIDATION_ERROR`/loc; both cases `query.assert_not_called()` |
| 2C QUALITY-MF-005 frontend fallback | VERIFIED | `errorMessages.test.ts:5` unknown wire code; detail + default cases `:42,46`; overlapping known-key case replaced; RFC normalisation kept in `errorHandler.test.ts:6-107` |
| 2D frontend baseline + slow-case budget | PARTIAL | budget exists: `ManagedDashboardView.test.tsx:290` `CONTENDED_INTERACTION_TIMEOUT_MS = 80_000`; baseline is 73 files/1,182 tests at `a911e54b`, HEAD has 94 test files; raw `.ai/tmp` artifacts absent |
| 2E timeout fixture `exec sleep` | VERIFIED | `test_theiss_installed_release_check.py:4514-4531` uses `["sh","-c","exec sleep 30"]` with `timeout_s=0.5` and asserts the typed verdict + exit 124 |
| 3A backend worker benchmark | VERIFIED | `.ai/plans/codex/51-tq03-postgresql-worker-evidence.md` (serial 78.26 s / `-n 2` 53.30 s / `-n 4` 57.96 s, 170 tests, parity); no xdist flag in `pyproject.toml:191` addopts |
| 3B frontend worker benchmark | VERIFIED (evidence) / task record inconsistent | `.ai/plans/codex/47-tq03-frontend-worker-evidence.md` (12 samples, §5 table); `108-…_DONE.yaml:3` still `status: pending` and carries no evidence block |
| 3C rehearsal reuse fixture | VERIFIED | `test_theiss_v2_managed_batch_rehearsal.py:363` `provisioned`, `:402` `shared_observation`, `:423` `rehearsed`, plus the 4 new cases `:799,834,858,905` |
| 4A shadow routing target | VERIFIED | see the three reproductions below; contract tests `tests/test_makefile_test_shadow.py` (24 collected) |
| 4B hosted adoption | MISSING | roadmap `TQ-03` = "Blocked — external input"; ledger: "hosted adoption … awaits a confirmed runner"; no paired shadow/full sample set |

## Findings

### PLAN-IMPL-001 — The ledger's "current HEAD" coverage verdict is an 18-day-old log (HIGH)

**Zone** — "Complete gate evidence and its attribution".

**Observation** — The execution ledger states the covered gate "on the current HEAD reports
3226 passed, 37 skipped, 1 deselected, 84.10%" and identifies the source revision as
`85657b30` (2026-11-13). HEAD is `d2de8fcc` (2026-12-01), 190 task numbers later.

**Evidence** — `git log -1 --format='%h %ad' 85657b30` → 2026-11-13; `git log -1 HEAD` →
2026-12-01. Collection in the test image at HEAD:
`3630/3631 tests collected (1 deselected) in 13.79s`. That is 366 more items than the
3,264 (3,226 + 37 + 1) in the recorded run. The ledger text itself carries the contradiction:
[line 9](../../plans/43-test-improvement-execution.md) says "the current HEAD", while
[line 17](../../plans/43-test-improvement-execution.md) correctly names `85657b30`.

**Consequence** — The only end-to-end coverage number the plan's Phase 1 exit criterion
relies on describes a revision that no longer exists. A reader can take "84.10% at the
current HEAD" as established when nothing has measured HEAD.

**Recommendation** — Either re-run the covered gate at the revision under review and
replace the figure, or restate the ledger line as an archived observation tied to
`85657b30` (DOC-UPDATE, trivial). Do not carry a stale revision forward under the words
"current HEAD".

### PLAN-IMPL-002 — Phase 1's exit criterion (complete gate on the exact candidate) is unmet for every revision after `85657b30` (HIGH)

**Zone** — "Complete gate ownership".

**Observation** — Phase 1B requires: "Assign the complete gate to a named reviewer or
confirmed CI runner and record the result against the exact merge or candidate revision",
and the exit criterion requires "The complete gate reports coverage and identifies
applicable platform or release evidence". The ledger's own candidate section states
"Backend `cd1f6059` … The full covered result is pending", and the roadmap records
`TQ-01` as Accepted on the strength of the `85657b30` log plus host re-runs.

**Evidence** — [43-test-improvement-execution.md:16](../../plans/43-test-improvement-execution.md)
("The full covered result is pending"); [:17](../../plans/43-test-improvement-execution.md);
`.ai/plans/codex/theiss-roadmap.md:88` (`TQ-01` Accepted, citing 113/85657b30);
`113-…_DONE.yaml` `codex_review.covered_run_revision: '85657b30'`,
`reviewed_revision: c94db53b`. No record anywhere in `.ai/` cites a covered run at a
revision containing tasks 114-190.

**Consequence** — Acceptance of the local covered entry point is real for
`85657b30` and undocumented for everything after. Any claim that the gate "is accepted
now" is an inference, not evidence.

**Recommendation** — Run `.\Makefile.ps1 test-all` once on a named candidate and record
revision, exit, counts, skips and coverage (mandatory for the plan's own exit criterion;
medium effort, one run). Until then the ledger should say "verified at `85657b30`; no
covered run at HEAD".

### PLAN-IMPL-003 — Two task records cited as delivered still declare `status: pending` (MEDIUM)

**Zone** — "Task bookkeeping against the ledger".

**Observation** — The ledger's blocks 3 and 4 credit `107` and `108`. Both files live in
`.ai/tasks/done/` but declare `status: pending` in their header, and `108` has **no**
evidence block at all — its evidence lives in a separate plan document.

**Evidence** — `108-benchmark-frontend-test-workers_DONE.yaml:3 status: pending` (file ends
at acceptance criteria, no `evidence_addendum`); `107-bind-test-shadow-to-checkout_DONE.yaml:3
status: pending` (same shape). The implementations they claim are present:
`Makefile.ps1:512-573` `Test-ShadowCheckoutBinding`, `:486-501`
`Format-ShadowPowerShellCommand`, and 24 collected contract tests in
`tests/test_makefile_test_shadow.py`.

**Consequence** — The task queue cannot be reasoned about programmatically: a `done/`
file that says `pending` breaks any status-driven dispatch, and readers cannot tell
whether 107/108 were accepted or merely moved.

**Recommendation** — Rewrite the two YAML headers (`status: done`) and attach the
`47-tq03-frontend-worker-evidence.md` reference plus the three shadow reproductions to
108/107 (DOC-UPDATE, trivial). Finding a `pending` record inside `done/` suggests a
generator path that moves files without rewriting status (investigate before batch-editing).

### PLAN-IMPL-004 — The aggregate `check` gate omits backend pytest and the frontend production build (MEDIUM)

**Zone** — "Aggregate gate scope".

**Observation** — Plan 1B says to "Start the remaining complete checks with `fe-test` and
existing lint, typecheck, frontend build and migration drift commands". At HEAD
`Invoke-Check` runs lint, mypy, fe-lint, fe-test and migration-check. Backend pytest is
excluded with an explicit comment attributing the omission to phase 09 (VAL-08-007); no
target in the aggregate runs `npm --prefix frontend run build`, and `Invoke-Typecheck` is
`mypy src/ alembic/env.py` only.

**Evidence** — `Makefile.ps1:1070-1090` (body), `:1057-1069` (the "do not fix it back"
comment), `:1031-1033` (`Invoke-Typecheck`), `:1039-1041` (`Invoke-FeTest`),
`:1921-1976` (dispatch list — no `build`/`fe-build` target). `README.md:154-156` states the
same five gates.

**Consequence** — A contributor can run the documented aggregate gate and never execute
the backend suite or a production frontend build. The plan's "complete applicable gate"
is therefore spread across commands a developer must remember, which is the exact
failure mode PLAN-001 was filed to fix.

**Recommendation** — Decide the aggregate's scope once and document it either way: either
add a `fe-build` step and a separate `check-all` that chains `test-all`, or state in
`README.md` and `.ai/context/commands.md` that `check` is a *static* gate and the complete
gate is `test`/`test-all` plus `npm run build`. Effort small; priority recommended.

### PLAN-IMPL-005 — Frontend baseline evidence is stale and its raw artifacts are not in the tree (MEDIUM)

**Zone** — "Phase 2D and the 3B baseline".

**Observation** — The 2D baseline is one covered pass at `a911e54b` reporting 73 files and
1,182 tests. HEAD carries 94 frontend test files. The recheck document points at
`.ai/tmp/frontend-gate-recheck/coverage-results.json`, and the ledger's candidate section
cites a different count again (1,181 at `52ae77df`). `.ai/tmp` does not exist in this
worktree, so no cited scratch artifact can be inspected.

**Evidence** — `10-frontend-gate-recheck.md:18,30,71`; `43-test-improvement-execution.md:15`;
`Get-ChildItem .ai/tmp` → "Cannot find path … it does not exist";
`(Get-ChildItem frontend/src -Recurse -Include *.test.ts,*.test.tsx).Count` → **94**;
`frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx:290`
`CONTENDED_INTERACTION_TIMEOUT_MS = 80_000` (used at `:404,449,476,528,556`).

**Consequence** — The 2D recovery ("complete for the 059 candidate") is true for one
revision and one run; it is not a current baseline, and the FE-RECHECK-001 recommendation
(instrument mount, options rendering, user-event queries, chart/request settlement) is
not implemented — only the timeout budget was raised. `.ai/tmp` being git-ignored means
this will recur for every reader in a fresh checkout.

**Recommendation** — Commit a one-page measurement record (revision, counts, per-phase
durations, coverage) under `.ai/plans/codex/` as task 108 already does for the worker
benchmark, instead of relying on `.ai/tmp` (DOC-UPDATE, small). Keep the 80 s budget.

### PLAN-IMPL-006 — Skip inventory drifted from 37 to 39 and is not reconciled by ID (MEDIUM)

**Zone** — "Phase 2 exit — reconcile skips by ID and reason".

**Observation** — The ledger and task 113 both state "3,226 passed, 37 skipped": 34
PowerShell-gated makefile cases plus 3 docker-CLI live-stage cases. At HEAD the Linux
image skips **39**: the same 34, the same 3, plus 2 new docker-gated cases introduced by
`tests/test_nginx_edge_listener.py` (added 2026-11-16, after the recorded run).

**Evidence** —
- `tests/test_makefile_dev_env_guard.py:36` `skipif(shutil.which("pwsh") is None)` — module
  collects **10** tests (measured).
- `tests/test_makefile_test_shadow.py:59` `skipif(pwsh is None or git is None)` — collects
  **24** tests. `git` **is** in the image (`command -v git` → `/usr/bin/git`), `pwsh` is not.
- Node-level run of the five docker-gated cases in the image:
  `5 skipped in 2.86s` with reasons `test_nginx_edge_listener.py:309` ×2,
  `test_theiss_v2_live_fixture.py:1741`, `test_theiss_v2_browser_stage.py:556`,
  `test_theiss_v2_managed_batch_rehearsal_stage.py:224`.
- `git log --diff-filter=A -- tests/test_nginx_edge_listener.py` → `af7cd978 2026-11-16`.
- Image capabilities: `dash` present, `docker` absent, `pwsh` absent, `git` present, so
  the remaining conditional skips (`test_theiss_prepare_capacity.py:546` root-only,
  `test_theiss_sizing_cli.py:1806` cgroup-only, `tests/core/test_temp_password_store.py:317`
  Redis-up, `test_theiss_installed_release_check.py:1207,4478,5684`) do not fire in the
  covered image.

**Consequence** — The number a reader will check ("37") is wrong at HEAD, and the two
added skips are exactly the ones a "reconcile skips by ID and reason" step exists to
catch. The 34 PowerShell skips are the largest structural evidence gap in the plan and
task 113 explicitly deferred them.

**Recommendation** — Record the skip set by node id and reason in the audit record
(trivial), and decide whether to install PowerShell 7 into the `test` stage so the 34
makefile cases execute in the covered gate (medium; the decorators already gate correctly
and would simply run). Until then, `makefile`-family coverage is host-only and unverified
in CI.

### PLAN-IMPL-007 — Task 113's recorded test image no longer matches the local image (LOW)

**Observation** — `113-…_DONE.yaml` records `mkobi-test-test-app` as
`sha256:026e011fb4d1…`. The local image resolves to `sha256:f1ee8945e152…`.

**Consequence** — The image-boundary evidence (`git` in `test`, absent from `prod`) has
since been reproduced on a different build; the conclusion still holds at HEAD
(`git` present, `docker`/`pwsh` absent) but the recorded coordinate is stale.

**Recommendation** — Restate the evidence as a capability check on the current tag rather
than an immutable id, or re-record the id when the image changes (trivial).

### PLAN-IMPL-008 — Phase 2E's documented 1-second budget differs from the code's 0.5 s (LOW)

**Observation** — The plan says "one-second timeout" and cites 1.007 s for
`sh -c 'exec sleep 30'`. The test uses `timeout_s=0.5`.

**Evidence** — [08-test-improvement-plan.md:92](08-test-improvement-plan.md);
`test_theiss_installed_release_check.py:4523-4530`.

**Consequence** — None functionally (the test is faster and still asserts the typed
verdict and exit 124); only the record disagrees with the code.

**Recommendation** — Update the plan/ledger wording to 0.5 s (trivial) or leave it and
treat the plan as the historical rationale.

### PLAN-IMPL-009 — All cited raw artifacts live under a git-ignored `.ai/tmp` that is absent (LOW)

**Observation** — Every "raw_results"/"retained logs" reference in tasks 099, 100, 104,
108, 112 and the frontend recheck points into `.ai/tmp/…`. The directory does not exist
in this worktree (it is git-ignored), so none of the raw evidence is auditable from the
tree.

**Consequence** — Summary numbers can be trusted only where an independent record exists
(`47-*`, `51-*` plan documents). This is a reproducibility gap, not proof of fabrication.

**Recommendation** — For accepted work, keep the derived table committed and mark the raw
log as "operator-local"; for anything a validator must re-check, commit a hash plus the
derived JSON (small).

## Residual questions

### Does `check` (aggregate) include backend pytest today?

**No.** `Invoke-Check` (`Makefile.ps1:1070-1090`) runs lint, typecheck (mypy), fe-lint,
fe-test (covered) and migration-check. The omission is deliberate and documented at
`Makefile.ps1:1067-1069`: "Invoke-Test is deliberately NOT chained here. Its omission is
owned by phase 09 (recorded as VAL-08-007) … Do not 'fix' it back into this list."
`README.md:154-156` and `.ai/context/commands.md` describe the same five gates. The
frontend production build (`npm run build`) is also absent from every aggregate path.

### Current skip inventory — do the 37 skips still exist?

**They exist in their original composition, plus two new ones; the total is 39.**

Measured, not inferred:

1. Collection at HEAD inside the image — `3630/3631 tests collected (1 deselected) in 13.79s`.
   The recorded run had 3,264 items, so the suite grew by 366.
2. `tests/test_makefile_dev_env_guard.py` collects 10, `tests/test_makefile_test_shadow.py`
   collects 24 → 34 cases gated on `shutil.which("pwsh")`, and the image has no `pwsh`.
3. The five docker-gated cases were executed directly:
   `5 skipped in 2.86s` (`test_nginx_edge_listener.py:309` ×2,
   `test_theiss_v2_live_fixture.py:1741`, `test_theiss_v2_browser_stage.py:556`,
   `test_theiss_v2_managed_batch_rehearsal_stage.py:224`), and the image has no `docker`.

**Why they skip** — two capability gaps, both deliberate: (a) no PowerShell in the `test`
stage, which is the only reason the 34 makefile/shadow cases do not run (the shadow gate's
`git` half was satisfied by task 113); (b) no Docker CLI in the `test` stage, which is why
the five compose-configuration probes defer to the operator host. The plan's own
"reconcile skips by ID and reason" step has not been done in any record I could find.

I did **not** run the full suite (it needs `test-db`/`test-redis` and 18-21 minutes); the
39 figure is 34 measured-by-collection + 5 measured-by-execution, and would need a full
run only to catch an unforeseen conditional skip.

### Environment capability for the two gates

| Gate | Runnable here? | Evidence |
| --- | --- | --- |
| Backend, host (`test-fast`) | **No** | no `.venv`; `uv run --no-sync pytest … tests/test_makefile_test_shadow.py` → `ModuleNotFoundError: No module named 'sqlalchemy'`, exit 4. Fixing it needs `uv sync` (an install), which this audit must not do. |
| Backend, Linux image (`test`/`test-all`/`test-select`) | **Yes** | image `mkobi-test-test-app:latest` present, daemon 29.9.2; ran `--collect-only` (3,630), the five-file slice (132 passed, 4.25 s), a below-floor covered probe (24 passed, 24.91%, exit 1), and `test-select` exit 0 / exit 1. PostgreSQL/Redis were **not** started, so anything service-backed is unverified. |
| Frontend (`fe-test`, `fe-test-fast`) | **No** | `Test-Path frontend/node_modules` → `False`; `npm ci` would be an install. |
| PowerShell suite (`test-shadow`, 34 makefile tests) | **Host: partially** | `pwsh` 7 and `git` are present; `.\Makefile.ps1 test-shadow …` reproduced plan/refusal behaviour, but the 24 shadow tests need an importable `pytest` + repo deps and fail at `sqlalchemy`. |

### Contradictions between the ledger and HEAD

1. "the full covered gate **on the current HEAD** reports 3226 passed, 37 skipped … 84.10%"
   vs HEAD collecting 3,630 and skipping 39 (F1, F6).
2. "Backend `cd1f6059` … The full covered result is **pending**" vs block 1 "**Accepted**"
   and roadmap `TQ-01` "Accepted" (F2).
3. "`[107]` … delivered"/"`[108]` measured" vs `status: pending` in both records, and 108
   carrying no evidence block (F3).
4. Frontend counts: 1,182/73 files (`a911e54b`), 1,181/73 files (`52ae77df`) vs 94 test
   files at HEAD (F5).
5. 2D "**Complete** for the 059 candidate" vs FE-RECHECK-001's open recommendation to
   instrument the interaction; only the budget was raised (F5).
6. "37 skipped" (ledger, task 113) vs 39 in the image at HEAD (F6).
7. Task 113's image id `026e011f…` vs local `f1ee8945e152…` (F7).
8. Plan 2E "one-second timeout" vs `timeout_s=0.5` (F8).

## Residual work genuinely required by the plan's own exit criteria

Ordered by dependency. Each row names the acceptance evidence that is currently missing;
nothing here is invented — every row maps to a clause quoted in
[08-test-improvement-plan.md](08-test-improvement-plan.md).

| # | Work | Plan clause | Missing acceptance evidence |
| --- | --- | --- | --- |
| 1 | Run the covered gate once at a named revision and record revision, exit, counts, skip ids, coverage | Phase 1B: "record the result against the exact merge or candidate revision"; Phase 1 exit: "The complete gate reports coverage" | A covered run after `85657b30`. Today only that log exists; HEAD is 3,630 items. **Blocks nothing else technically, but everything else cites it.** |
| 2 | Decide and record the complete-gate owner (named reviewer *or* confirmed CI runner) | Phase 1B first sentence; Phase 1 exit: "Publish the new local default after the full gate has an owner" | Current owner is "Codex … pending confirmation of a hosted runner" (099). No confirmed runner, no scheduled job. |
| 3 | Reconcile the skip set by node id and reason (39 in the image) | Phase 2 exit: "Reconcile skips by ID and reason" | A recorded list. 34 are pwsh-gated, 5 docker-gated; the 2 added by `af7cd978` are unrecorded. |
| 4 | Decide whether the 34 pwsh-gated cases run in the covered gate | Prerequisite of #3 and of any claim that the makefile/shadow contract is gated | Either a `test`-stage PowerShell install with the 34 flipping to executed, or a written decision that they stay host-only with that gap accepted. |
| 5 | Close 2D's instrumented measurement (per-phase timing of the managed interaction) | Phase 2D: "time mount, options rendering, user-event queries and chart/request settlement"; FE-RECHECK-001 recommendation | Per-phase durations at a named revision. The 80 s budget exists; the measurement does not. |
| 6 | Produce a current frontend baseline (94 files) to replace the 73-file figures | Phase 3B: "same host and revision"; Phase 2D: "Use these runs as the recovery baseline" | A covered run at HEAD. The two benchmark documents describe a 73-file tree. |
| 7 | Shadow both routes on the same revision and compare 20+ ordinary samples | Phase 4B: "Shadow both routes on the same revision"; Phase 4 exit: "At least 20 ordinary feature samples inform initial p95" | Any paired sample. The ledger states "paired results still await the full covered gate"; roadmap `TQ-03` is Blocked on a hosted runner. |
| 8 | Confirm a hosted runner and map a PR to the routing rules | Phase 4A/4B; roadmap `TQ-03` external input | A runner identity, a mapped PR, and a nightly/failure owner. |
| 9 | Re-run the backend worker benchmark only if a covered-gate default change is proposed | Phase 3 exit: "Retain the serial implementation for configurations without a measured win" | Not required today: 111 measured a 1.47× win for a four-file scope and deliberately left serial the default, with `addopts` unchanged — so #9 is *satisfied by not acting*. Listed only to mark the plan's option as closed. |

Deliberately **not** listed as work: any change to the six handoff tests, the batch
contention tests, the queue/database/staging isolation, BEQ-001..007, QUALITY-MF-004/005,
the `exec sleep` fixture, the rehearsal reuse fixture, or the shadow runner's binding
logic. All of those exist at HEAD and meet their stated criteria as far as static
inspection and the reproductions above can show.

## Appendix — reproductions used as evidence

```text
# 1A backend fast slice, no services, in the test image
docker compose -p mkobi-status-audit -f docker/docker-compose.test.yml run --rm --no-deps \
  -e COVERAGE_FILE=/tmp/.coverage test-app pytest -q --no-cov \
  tests/test_time_utils.py tests/test_validators.py tests/test_pydantic_models.py \
  tests/test_graph_service.py tests/test_layout_service.py
-> 132 passed, 1 warning in 4.25s                                   exit 0

# 1B below-floor propagation through the real wrapper
.\Makefile.ps1 test-select tests/test_time_utils.py -q --no-cov
-> 24 passed                                                        exit 0
.\Makefile.ps1 test-select tests/test_time_utils.py -q --cov=src/mkobi
-> FAIL Required test coverage of 65% not reached. Total coverage: 24.91%
-> 24 passed                                                        exit 1

# collection at HEAD
docker compose ... test-app pytest --collect-only -q --no-cov -p no:cacheprovider
-> 3630/3631 tests collected (1 deselected) in 13.79s

# collection of the pwsh-gated modules
tests/test_makefile_dev_env_guard.py -> 10 tests collected
tests/test_makefile_test_shadow.py   -> 24 tests collected

# the five docker-gated cases, executed in the image
docker compose ... test-app pytest -q -rs --no-cov \
  tests/test_nginx_edge_listener.py::test_live_entrypoint_serves_the_export_policy \
  tests/test_nginx_edge_listener.py::test_live_entrypoint_with_image_only_allowance_refuses_the_worker \
  tests/dashboard_packages/test_theiss_v2_live_fixture.py::test_docker_compose_config_accepts_the_disposable_project \
  tests/dashboard_packages/test_theiss_v2_browser_stage.py::test_docker_compose_config_accepts_the_rendered_project \
  tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal_stage.py::test_docker_compose_config_accepts_the_rendered_project
-> 5 skipped in 2.86s

# 4A shadow routing, three behaviours at HEAD
.\Makefile.ps1 test-shadow --plan --paths tests/test_validators.py
-> verdict scoped; candidate commit d2de8fcc…; checkout HEAD d2de8fcc…; runner host    exit 0
.\Makefile.ps1 test-shadow --plan --paths tests/test_totally_unknown.py
-> verdict full-required; "no reviewed selection for tests/test_totally_unknown.py"       exit 2
.\Makefile.ps1 test-shadow --paths tests/test_validators.py
-> checkout-binding: refused (dirty-checkout); "unstaged frontend/…/managedDashboardPdfPlan.test.ts"
   "Nothing was executed"                                                              exit 3

# image capabilities
docker run --rm --entrypoint /bin/sh mkobi-test-test-app:latest -c \
  "command -v dash; command -v docker || echo NO_DOCKER; command -v pwsh || echo NO_PWSH; command -v git"
-> /usr/bin/dash, NO_DOCKER, NO_PWSH, /usr/bin/git
```

No production code, test, runner configuration or audit definition was modified. The only
file written by this phase is this report. One environment side effect is recorded for
transparency: `uv run --no-sync pytest --version` created an empty `.venv/` in the worktree
(git-ignored; `git status --porcelain` still shows only the pre-existing frontend test
modification).
