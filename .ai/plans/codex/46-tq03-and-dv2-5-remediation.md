# Plan 46 — TQ-03 and DV2-5 remediation (tasks 107, 108, 109)

Status: complete — 107 (`7f5d20d2`), 109 (`47689708`), 108 (`fe3bf3d7`) accepted; advisory cleanup follow-up tracked below
Owner: Planner
Created: 2026-11-12
Source audit: `.ai/tmp/audit-107-108-109.md` (Auditor, 2026-11-12T19:20Z)

## 0. Directory and numbering confirmation

- **Plans directory**: `.ai/plans/codex/` is the correct location. The audit
  report, the source plan `.ai/plans/codex/45-theiss-batch-4-acceptance.md`, and
  the roadmap `.ai/plans/codex/theiss-roadmap.md` all live here, and the task
  `source_reference` values point here.
- **Number `46` is free.** The highest existing plan in `.ai/plans/codex/` is
  `45-theiss-batch-4-acceptance.md`. Confirmed by directory listing.
- **Single file chosen**, not a TQ-03 / DV2-5 split: the audit recommended one
  planning artifact for the batch, and the single-implementor sequencing is a
  cross-cutting decision that one file expresses more clearly than two.
- **Milestones confirmed against the roadmap** (`.ai/plans/codex/theiss-roadmap.md`):
  - task 107 → `TQ-03` (roadmap row links 107, 108, 111) — matches YAML.
  - task 108 → `TQ-03` (same row) — matches YAML.
  - task 109 → `DV2-5` (roadmap row links 109) — matches YAML.
  No renumbering required. Task YAMLs are **not** modified by this plan.

## 1. Order and dependencies

Recommended execution order (from the audit): **107 → 109 → 108**.

```
103 (done) ──▶ 107 ──┐
                     ├── (both independent; serialized by single-implementor rule)
096 (done) ──▶ 109 ──┘
059 (done) ──▶ 108  (independent measurement; must run on a quiet host)
```

- **107 and 109 are mutually independent.** 107 touches `Makefile.ps1` and the
  shadow contract tests; 109 touches the Theiss rollback build driver and its
  contract tests. They share no file, no symbol, and no dependency edge.
- **They are still serialized, not parallel.** `.kilo/rules/commands.md` allows
  at most **1 implementor agent at a time** (2 subagents total). Both 107 and
  109 are implementor tasks carrying code changes plus new regression tests, so
  they cannot run concurrently without violating that cap. They are sequenced to
  honor the rule, not because of a technical dependency.
- **108 runs last and on a quiet host.** 108 is an advisory measurement whose
  validity depends on a quiet measurement host — the audit and plan 45 line 19
  both require "no competing heavy jobs on the measurement host", and 059's own
  logs record that a concurrent audit inflated wall times. Running 107 (host /
  container pytest) or 109 (Docker builds) concurrently with 108's samples would
  contaminate the wall-time and spread numbers. 108 is placed last so the host is
  idle. Note that 111 (PostgreSQL worker benchmark) is also `TQ-03` and is
  `in_progress`; 108 must not sample while 111 is running a measured workload on
  the same host.

## 2. Per-task sections

### 2.1 Task 107 — Verify checkout identity before running a test-shadow selection

- **Milestone**: `TQ-03`. **Depends on**: 103 (done). **Status**: `done` — commit `7f5d20d2`, validated PASS (`.ai/tmp/validation-107-108-109.md`).
- **Goal**: `test-shadow` can plan against any candidate ref but executes tests
  from the local checkout. Bind execution to the resolved candidate and make the
  published command actually replayable in PowerShell.

**Acceptance criteria (quoted verbatim from `107-bind-test-shadow-to-checkout.yaml`)**:

> 1. Resolve and record the candidate commit and plan from the repository containing Makefile.ps1, including when called from another working directory. Plan-only mode can inspect an arbitrary ref without running a command.
> 2. Before execution, reject a mismatched commit or dirty checkout with a nonzero result and an actionable message. Staged, unstaged and untracked changes outside Git ignore rules are covered. Keep the explicit-path mode advisory and label its selection source.
> 3. Published command and environment can be reproduced in PowerShell and match the executed runner. A clean matching checkout still runs the existing host or container selection and propagates the test verdict.
> 4. Scratch Git tests exercise matching, mismatched and dirty checkouts and prove refusals execute no test command. Preserve rename and full-required behavior. Record the local routing evidence for TQ-03.

**Code seams identified by the audit (semantic anchors, no line numbers)**:

- `Makefile.ps1`
  - `Resolve-ShadowPlan` — resolves base/candidate (`git rev-parse --verify`,
    `git merge-base`), builds the plan; the place to resolve and **record the
    candidate commit** from `$PSScriptRoot`'s repository.
  - The plan record's host `Command` field (built as
    `(@('COVERAGE_FILE=' + $coverageFile) + $quoted) -join ' '`) — POSIX inline
    env syntax that PowerShell cannot replay; must become a PowerShell-replayable
    display (e.g. `$env:COVERAGE_FILE='…'; …` or an explicit `Env` block the
    operator can set) that matches `Argv`/`Env`.
  - `Invoke-TestShadow` — executes selections with
    `Push-Location -LiteralPath $PSScriptRoot` regardless of `--candidate`; add
    the pre-execution guard (mismatch / dirty → nonzero, actionable message, no
    test command run). Preserve the existing exit-code contract (0 / 2 /
    first-failing-selection) and the `full-required` (2) path.
  - `Show-ShadowPlanHuman` — surface the recorded candidate commit and the
    selection source label (explicit-path mode stays advisory and labelled).
  - `test-shadow` dispatch — unchanged target name.
- `tests/test_makefile_test_shadow.py` — the existing scratch-Git contract
  harness (`_scratch_makefile`, `_run_shadow`, `_git`) is the fixture base for the
  new tests.

**Constraints from project rules**:

- Preserve rename handling and the `full-required` exit (2) (audit + AC 4).
- Keep `--paths` advisory with a labelled selection source (AC 2).
- Cross-ref planning (`--candidate <ref>` without executing) must remain allowed
  while execution is refused on mismatch.
- Hosted adoption stays out of scope.
- Follow existing patterns; no new abstractions without justification
  (`AGENTS.md` 5, 7). Production code is not distorted to fit tests
  (`AGENTS.md` 2).

**Risk notes**: high — it gates whether an executed selection actually tested the
candidate it claims (correctness/provenance). The principal hazard is a guard
that refuses too aggressively (blocking a legitimate plan-only cross-ref) or too
weakly (a dirty tree slipping through).

**Status**: `done` — commit `7f5d20d2`; 24 tests pass post-fix, 11 new tests fail on the pre-fix artifact; live refusal exit 3 and verbatim PowerShell replay verified.

### 2.2 Task 109 — Limit the rollback image overlay to the frozen Theiss resource

- **Milestone**: `DV2-5`. **Depends on**: 096 (done). **Status**: `done` — commit `47689708`, validated PASS.
- **Goal**: The live driver uses the V1 COPY Dockerfile for both builds and
  passes the repository root as the V2 context. Replace that wiring with one V1
  overlay built from an allowlisted scratch context and V2 taken directly from
  the base image.

**Acceptance criteria (quoted verbatim from `109-scope-rollback-variant-build.yaml`)**:

> 1. Resolve the selected base image once and verify its identity and source revision in the build and evidence. The V2 service image resolves to that base. Keep the generated Dockerfile, build context and run image tags scoped to the disposable rehearsal.
> 2. V1 copies only the frozen manifest and its declared role files. The resource context excludes repository files. The recorded build plan and the executed arguments agree. No production registry or Compose behavior changes.
> 3. A regression test exercises the live driver build wiring and fails on the former V2 COPY or repository-root context. In the real image pair, the anchor path and hash delta consists only of intended role files. Verify expected definitions and the common data-contract fingerprint.
> 4. Repeat the isolated HTTP rollback, confirming 1 to 2 to 3 on the same dashboard, retained data and both stale-generation refusals. Record the pinned source, image identities, build inputs and owned cleanup for DV2-5 review.

**Code seams identified by the audit (semantic anchors, no line numbers)**:

- `tests/dashboard_packages/theiss_v2_live_rollback_stage.py`
  - `variant_build_command(variant, *, repository, resource_root)` — context is
    `Path(resource_root) if resource_root is not None else Path(repository)`;
    V2 (`resource_root=None`) currently takes the **repository root**. This is
    the wiring to re-scope.
  - `render_variant_dockerfile(*, base_image, resource_root)` — renders ONE
    Dockerfile; V1 emits `COPY . <REGISTRY_ANCHOR>`; V2 emits no `COPY`. The V1
    `COPY .` must run against an **allowlisted scratch context**, not the repo
    root.
  - `_write_variant_dockerfile(workdir, repository)` — writes
    `Dockerfile.theiss-rollback` at the repo root; both variants build through it.
    Scope the generated Dockerfile, context and tags to the disposable rehearsal.
  - `variant_build_plan(*, base_image=DEFAULT_APP_IMAGE)` — records the build
    plan; must resolve the selected base image once and agree with the executed
    args.
  - `_require_complete_resource` / `ROLES` / `REGISTRY_ANCHOR` — the frozen
    manifest's declared role files define the allowlist.
  - `verify_variants` — asserts each variant serves exactly its recorded resource
    (`fingerprint`, `data_contract_fingerprint`).
- `tests/dashboard_packages/test_theiss_v2_live_rollback_stage.py` — 22 existing
  contract tests; they pin the variant plan/fingerprints but (plan 45 line 17) do
  **not** fail on the repository-root V2 context. New/updated contract tests land
  here.
- `.dockerignore` (settings seam, read-only for this task): excludes `.git/`,
  `docs/`, `.ai/`, `frontend/node_modules/`, but **not** `frontend/`, `tests/`,
  `src/`, or `Dockerfile.theiss-rollback` — the repo-root context therefore
  copies a large non-resource tree (096's counted 1,979 files) into the V2
  anchor.

**Constraints from project rules**:

- `src/mkobi/**` (the registry / production resource anchor) must stay untouched;
  096's feasibility note and AC 2 both require **no production registry or
  Compose change**. The only seam is the image build.
- Allowlisted context = the frozen manifest plus its declared role files only
  (`ROLES`), not the repository tree.
- Single base-image identity resolution, recorded in both build and evidence
  (AC 1).
- Docker is required (build + owned disposable Compose project using the
  `mkobi-088-candidate` pattern from 096).

**Risk notes**: high — a wrong context silently ships repository files into a
served resource anchor. `.dockerignore` does not exclude the offending trees, so
an allowlisted scratch context is mandatory rather than optional.

**Status**: `done` — commit `47689708`; 28 tests pass, the V2 repo-root injection fails the regression, live 1→2→3 rollback recorded in the DONE YAML.

### 2.3 Task 108 — Measure bounded Vitest worker counts on the covered frontend suite

- **Milestone**: `TQ-03`. **Depends on**: 059 (done, PASS on `a911e54b`).
  **Status**: `done` — commit `fe3bf3d7`, validated PASS.
- **Goal**: Compare the existing worker configuration with explicit worker limits
  of 2, 4 and 8 on one pinned revision and host, using the full covered frontend
  suite with the existing browser-heavy and Poppler cases.

**Acceptance criteria (quoted verbatim from `108-benchmark-frontend-test-workers.yaml`)**:

> 1. Use an isolated checkout and the same Node, lock, suite, coverage floors, timeout settings and tool availability for all variants. Record commands, effective settings and host load. Preflight Poppler and record any environment blocker before treating the workload as representative.
> 2. Collect at least three comparable samples per configuration. Report wall time, spread, slow tests, coverage results and pass, skip and failure parity by test ID. Treat transform, setup and test timings as worker aggregates.
> 3. Attach a concise TQ-03 evidence record with the tested revision, retained logs and a recommendation grounded in the measurements. Leave test defaults and timeout budgets unchanged for Codex review.

**Code seams identified by the audit (semantic anchors, no line numbers)**:

- `Makefile.ps1` — `Invoke-FeTest` (= `npm --prefix frontend run test` =
  `vitest run --coverage`) and `Invoke-FeTestFast` (focused Vitest, no coverage).
  No bounded-worker target exists; variants are run by passing `--maxWorkers`
  2/4/8 through the existing command, **without changing defaults**.
- `frontend/package.json` — `"test": "vitest run --coverage"` (the command under
  measurement).
- `frontend/vite.config.ts` — no `maxWorkers`/`minWorkers`/`pool`; no global
  `testTimeout` (deliberate, per the in-file comment); coverage floors statements
  42 / branches 47 / functions 31 / lines 42. All must be held constant across
  variants.
- Installed CLI (`npx vitest --help`) exposes `--maxWorkers <workers>`,
  `--pool <pool>`, `--fileParallelism`.

**Constraints from project rules**:

- Leave test defaults and timeout budgets unchanged (AC 3).
- Constant Node, lock, suite, coverage floors and timeout settings across all
  variants (AC 1).
- ≥3 comparable samples per configuration; parity by test ID (AC 2).

**Risk notes**: low — advisory measurement; the task explicitly forbids changing
defaults. The real risk is invalid evidence: sampling on a loaded host, or
treating the workload as representative when the Poppler toolchain is absent
(AC 1 makes Poppler preflight a gate).

**Status**: `done` — commit `fe3bf3d7`; evidence record `.ai/plans/codex/47-tq03-frontend-worker-evidence.md`; defaults unchanged; `--maxWorkers 4` fastest (113.47 s mean, 1.2% spread) but not significant at n=3, so no default change.

## 3. Test requirements

Meaningful behavior/integration tests only. No trivial internal-detail tests.

### 3.1 Task 107 — REQUIRED (behavioral binding tests)

Semantic unit under test: the shipping `Makefile.ps1` target `Invoke-TestShadow`
(plan resolution via `Resolve-ShadowPlan`), exercised through the existing
scratch-Git harness in `tests/test_makefile_test_shadow.py`.

Behavior contracts to assert (each on a scratch Git repository built in
`tmp_path` — matching, mismatched, dirty):

1. **Bind to the checkout it is executed from.** Execution from a foreign/wrong
   checkout relative to the resolved `--candidate` either rebinds correctly or
   **refuses**. The refusal must be a **distinct, assertable outcome** (a
   specific nonzero exit and an identifiable refusal message / machine-readable
   plan label), not a generic failure: assert the exit code, the refusal text or
   label, and — critically — that **no test command ran**.
2. **Dirty-checkout refusal** covering staged, unstaged and untracked changes
   outside Git ignore rules; assert refusal runs no test command.
3. **PowerShell-replayable command display.** The published `Command` / `Env` for
   the host runner must be replayable in PowerShell (no POSIX
   `VAR=value cmd` form) and must **match the executed `Argv`/`Env`**. Assert the
   displayed form parses/executes in a scratch `pwsh` invocation, or that the
   display is an explicit `Env` block consistent with the executed environment.
4. **Match still runs** (regression guard): a clean, matching checkout runs the
   existing host or container selection and propagates the test verdict.
5. **Preserved contracts** (regression guard): rename contributes both paths;
   `full-required` still yields exit 2; `--paths` explicit mode stays advisory
   and labels its selection source.

**How to exercise without browser automation and without mutating the developer's
working tree**: reuse the module's established strategy — copy `Makefile.ps1`
into a scratch directory (`_scratch_makefile`) so `$PSScriptRoot` is inside
`tmp_path`, build scratch Git repositories with `_git(...)` for the match /
mismatch / dirty histories, and run the plan / refusal paths under `pwsh` via
`_run_shadow(...)`. Refusal tests must be constructed so the runner is invoked in
a scratch checkout whose identity deliberately mismatches the candidate, and the
assertion is that the refusal fires **before** any command execution. No real
repository history, no working-tree mutation, and no browser are touched.

### 3.2 Task 109 — REQUIRED (regression + owned rollback)

Semantic unit under test: `variant_build_command` and `render_variant_dockerfile`
in `tests/dashboard_packages/theiss_v2_live_rollback_stage.py`, exercised by the
contract suite in `tests/dashboard_packages/test_theiss_v2_live_rollback_stage.py`.

Behavior contracts to assert:

1. **Regression test that FAILS against the former V2 repo-root context.** A test
   that exercises the **live driver build wiring** and fails on the former V2
   `COPY` / repository-root context, then passes with the scoped/allowlisted
   context. This is the AC 3 regression gate; it must be written so the old
   wiring is the failing case.
2. **Plan / executed-args agreement.** The recorded build plan and the executed
   `docker build` arguments agree (AC 2).
3. **Resource-only anchor delta.** In the real image pair, the anchor path and
   hash delta consists only of intended role files; verify expected definitions
   and the common `data_contract_fingerprint` (AC 3, via `verify_variants`).
4. **Base-image identity** resolved once and recorded in build + evidence (AC 1).
5. **Owned HTTP rollback re-run** (AC 4): 1 → 2 → 3 on the same dashboard,
   retained data and both stale-generation refusals, with pinned source, image
   identities, build inputs and owned cleanup. Run against a disposable Compose
   project (the `mkobi-088-candidate` pattern from 096).

### 3.3 Task 108 — NO new test (evidence record only)

108 is a measurement/benchmark protocol, not a behavior change; the task
preserves existing defaults. No new test code is required. The Evidence artifacts
it **must** produce:

- A **TQ-03 evidence record** with: the tested revision, at least three samples
  per configuration (workers 2/4/8 and the current default), wall time, spread,
  slow tests, coverage results, and pass/skip/failure parity **by test ID**.
- **Retained logs** for every sample, plus recorded commands, effective settings
  and host load.
- A **Poppler preflight result** recorded before the workload is treated as
  representative; if the toolchain is absent, state it as an environment blocker.
- The record lands under the TQ-03 evidence path used by 059's record (task
  evidence conventions for `TQ-03`).

## 4. Agent assignment and rationale

| Task | Step | Agent | Reason |
|------|------|-------|--------|
| 107 | Implement checkout-binding guard, PowerShell-replayable display, plan labels | Implementor | Code change plus new regression tests — one implementor task. |
| 107 | Author the scratch-Git match/mismatch/dirty contract tests | Implementor (same task) | Tests are part of the same coherent change; not split. |
| 107 | Verify refusals run no command, exit contract preserved, rename/full-required kept | Validator | Independent confirmation of the provenance gate and preserved contracts. |
| 109 | Implement allowlisted V1 context, V2 from base, single base resolution | Implementor | Code change plus regression test — one implementor task. |
| 109 | Author the fails-on-former-wiring regression + plan/args agreement tests | Implementor (same task) | Regression test is part of the deliverable. |
| 109 | Verify anchor delta, fingerprint, no registry/Compose change, owned rollback evidence | Validator | Independent confirmation of image-wiring correctness and evidence. |
| 108 | Run the measurement protocol and produce the TQ-03 evidence record | Implementor | Measurement execution on a quiet host (evidence collection, no tests). |
| 108 | Audit the evidence record for parity, host-load caveat and Poppler honesty | Auditor | The record is the deliverable; independent audit guards against fabricated/loaded sampling. |

**Researcher: NOT required for any task.** The audit states explicitly that
research is not needed for 107, 108 or 109 — the 103 design and git primitives
exist (107); worker flags exist and the heavy cases are known (108); the 096
driver, frozen V1 fixture, registry anchor and fingerprint method all exist
(109). The audit calls the discrepancies "minor" and records no unresolved design
question that needs approach comparison. The one open design surface — 109's
mechanism for the allowlisted scratch context — is a bounded implementation
choice (scratch directory + allowlist built from `ROLES`), not an approach
comparison, so Researcher is **no** and no "just in case" agent is added.

## 5. Risks and mitigations

1. **108 Poppler / host-load preflight.** The workload is only representative if
   the Poppler toolchain is available and the host is quiet. Mitigation: make the
   Poppler preflight a hard gate before sampling (AC 1); if Poppler tooling is
   absent on this Windows host, the evidence record **must flag it as an
   environment blocker, not fabricate a representative measurement**. Record host
   load per sample; do not sample while 111 or 107/109 workloads contend. This is
   why 108 is scheduled last.
2. **107 PowerShell inline-env replayability.** The current host `Command` uses
   POSIX `COVERAGE_FILE=… cmd`, which PowerShell cannot replay (audit-confirmed).
   Mitigation: the published command/environment must be a PowerShell-replayable
   form that matches the executed `Argv`/`Env`, pinned by a contract test.
3. **109 `.dockerignore` / context leakage.** `.dockerignore` excludes `.git/`,
   `docs/`, `.ai/`, `frontend/node_modules/` but **not** `frontend/`, `tests/`,
   `src/` or `Dockerfile.theiss-rollback`; a repo-root context therefore copies a
   large non-resource tree. Mitigation: build V1 only from an **allowlisted
   scratch context** (frozen manifest + declared role files), never the repo root;
   the regression test must fail on the former repo-root V2 context.
4. **109 regression baseline = 096's 1,979-file V2 anchor.** 096's own correction
   records the V2 overlay used the repository root as build context, yielding
   1,979 files vs ~12 in the base package (incl. `node_modules/`, `frontend/`,
   `tests/`, `src/`). Mitigation: use that 1,979-file figure as the named
   regression baseline — the test and evidence must show the anchor delta is
   resource-only after the fix, i.e. the repository trees are gone.
5. **Single-implementor sequencing.** 107 and 109 are both implementor tasks and
   cannot run concurrently (`.kilo/rules/commands.md`). Mitigation: sequence
   107 → 109 as the order states; do not launch a second implementor.

## 6. Definition of done per task

Common commit expectation (all tasks): move the task YAML `todo → done`, one
conventional commit, **task-related files only** (never commit other agents'
in-flight modifications visible in `git status`), no scope creep.

### 107 — Done when

- Acceptance criteria 1–4 satisfied; new scratch-Git tests prove match / mismatch
  / dirty refusals run no command; rename and `full-required` preserved.
- Checks:
  - `.\Makefile.ps1 test-select -k test_makefile_test_shadow -v`
  - `.\Makefile.ps1 lint` and `.\Makefile.ps1 typecheck`
  - `.\Makefile.ps1 test` if the shadow harness intersects the full gate.
- Evidence feeds the **TQ-03** row (local routing evidence).

### 109 — Done when

- Acceptance criteria 1–4 satisfied; regression test fails on former wiring;
  owned HTTP rollback re-run confirms 1→2→3, both stale-generation refusals,
  resource-only anchor delta, common `data_contract_fingerprint`; no production
  registry or Compose change.
- Checks:
  - `.\Makefile.ps1 test-select -k theiss_v2_live_rollback -v`
  - `.\Makefile.ps1 lint` and `.\Makefile.ps1 typecheck`
  - The owned rollback run is executed against a disposable Compose project and
    cleaned up (owned cleanup).
- Evidence feeds the **DV2-5** row.

### 108 — Done when

- Acceptance criteria 1–3 satisfied; ≥3 samples per configuration; parity by test
  ID; Poppler preflight recorded; defaults unchanged; evidence record + retained
  logs attached.
- Checks:
  - `.\Makefile.ps1 fe-test` (baseline, default config)
  - `npm --prefix frontend run test -- --maxWorkers 2`, `--maxWorkers 4`,
    `--maxWorkers 8` (the measured variants), each ≥3 times, host quiet.
  - `.\Makefile.ps1 fe-lint` (sanity that no config was disturbed).
- Evidence feeds the **TQ-03** row.

## 7. Attributed addendum notes

> Addendum (Planner, 2026-11-12) — **task 107 `files:` staleness.** Task 107's
> `files:` list includes `.ai/context/commands.md`, but task 103's own correction
> and the audit confirm the command SSOT is `.kilo/rules/commands.md`. Both files
> currently exist (verified), so the entry is **stale but not wrong**. The
> implementor should treat `.kilo/rules/commands.md` as the authoritative
> `test-shadow` documentation and update it; `.ai/context/commands.md` may be
> updated only if it still restates the target. The original task YAML is **not**
> modified by this plan.

> Addendum (Planner, 2026-11-12) — **task 109 scope note.** The task's stated
> target "V2 taken directly from the base image" is already the code's intent
> (`resource_root=None` → no `COPY`). The substantive change is therefore the V1
> overlay's allowlisted scratch context and removing the repo-root V2 context
> path — matching the audit's discrepancy note. No scope extension is intended;
> the implementor works to the quoted acceptance criteria only.

> Addendum (Planner, 2026-11-12) — **task 108 has no code seam.** 108 requires no
> source or test change; it reuses `Invoke-FeTest` / `frontend/package.json`
> `test` with a `--maxWorkers` override. The only writable artifact is the TQ-03
> evidence record and its retained logs.

## 8. Agent notes log

_(Reserved. Signed progress entries only.)_

- Planner — 2026-11-12: Plan 46 created from the 107/108/109 audit. Verified
  `.ai/plans/codex/` is the plans directory, `46` is free, and all three
  `roadmap_milestone` values match the roadmap rows (107 TQ-03, 108 TQ-03, 109
  DV2-5). No task YAML modified.

- Auditor — 2026-11-12: Audit complete, no blockers. 107 and 109 complex/high
  risk with required behavioural tests; 108 simple/low risk, measurement only.
  Environment verified: Docker 29.9.2, `mkobi-test` services healthy, Node
  24.15.0/npm 11.12.1 with `frontend/node_modules`. Report:
  `.ai/tmp/audit-107-108-109.md`.

- Implementor (107) — 2026-11-12: `IMPLEMENTATION_COMPLETE`, commit `7f5d20d2`.
  Execution bound to `$PSScriptRoot` checkout; exit 3 refusal before any command;
  PowerShell-replayable host command; 24 tests pass, 11 fail on the pre-fix
  artifact; live refusal and verbatim replay verified. Docs: `.kilo/rules/commands.md`
  and `.ai/context/commands.md`.

- Implementor (109) — 2026-11-12: `IMPLEMENTATION_COMPLETE`, commit `47689708`.
  Base resolved once and pinned; V1 built from an allowlisted scratch context with
  explicit per-file `COPY`; V2 is the base image; live owned rollback 1→2→3 with
  both 409 fences and 12-file anchor; 28 tests pass.

- Implementor (108) — 2026-11-12: `IMPLEMENTATION_COMPLETE`, commit `fe3bf3d7`.
  Poppler 26.09.0 present and exercised; 3 samples × 4 configurations on a quiet
  16-CPU host; 1,181/1,181 tests and identical coverage in every configuration;
  no default, timeout or CI change. Evidence: `.ai/plans/codex/47-…md`.

- Validator — 2026-11-12: **PASS on all three**, no required fixes. Negative
  controls confirmed: 107's new tests fail 11/24 on `7f5d20d2^`; injecting the
  former V2 repo-root build fails the 109 regression. Advisory findings logged
  (dead guard, stale operator doc, unused `docker` arg, stale test name,
  single-participant `test-shadow`, reported-not-re-executed live rollback).
  Report: `.ai/tmp/validation-107-108-109.md`.

- Tech Lead — 2026-11-13: batch closed. Cleanup landed in `b1b785e3` (dead
  `_guard_rehearsal_dockerfile` removed, `prepare_rehearsal` `docker` argument
  dropped with the executable resolution preserved via `_require_docker`, stale
  test renamed) and docs in `77a5ae57`. The first cleanup attempt weakened the
  former-wiring regression (its predicate was bound only to the scratch repo), so
  the Validator's recheck rejected it; `a465c51d` binds every build context and
  `-f` Dockerfile path to both the conductor repository and the real repository
  root, and both negative controls now fail. Final Validator verdict: **PASS on
  all three tasks, no required fixes**. Accepted commits: `7f5d20d2`,
  `47689708`, `fe3bf3d7`, `b1b785e3`, `77a5ae57`, `a465c51d`. Residual,
  non-blocking: 109's live rollback stays producing-run evidence;
  `test-shadow` remains a single-participant clean-checkout tool; plan 45 and
  `theiss-roadmap.md` remain another participant's uncommitted batch-4 work.
