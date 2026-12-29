# Continuous Architecture & Performance Assurance

**Milestone:** PERF-04. **Objective:** OBJ-033. **Execution batch:** 512.
[Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) and
[execution batches](../../docs/00-overview/development-process.md#execution-batches).

## Approved admission

PO, 2026-12-19: Continuous Architecture & Performance Assurance. Make changes that degrade the architecture or
performance quickly detectable. Register this separate milestone and one DeepSeek-coordinated batch, with Codex
independent acceptance. Reuse the qualified PERF-03 baseline rather than inventing a parallel benchmark framework.
The objective's source and criteria are in the ledger; PERF-R, DIA, ADR-009 and existing error/semantic rules remain.

## PO clarification / REPLAN — 2026-12-20

PERF-03 establishes a reproducible protected baseline of the current corrected revision; PERF-04 is where future
changes are compared with that reference (and matched base/candidate when needed for regression detection and
calibration). The goal is to detect deterioration early, not to require continuous speedups. Keep the approved baseline
fixed until an independently reviewed, explicitly authorized reseed; do not let successive small changes hide drift.
Fast deterministic architecture and code-quality guards run on every PR. Runtime tests run only for potentially
performance-impacting changes, with conservative coverage for shared/unknown changes and a recorded non-impact skip
policy. Select minimal representative workloads, reuse the 510 runner/manifest and justify heavier periodic/release
qualification within a separately approved cost and resource envelope; the rejected four-hour matrix is not a default.
Distinguish regression detection from absolute product SLO attainment: recording a baseline miss does not pass or
amend its owning requirement. Actual regression, missing required evidence, bad correctness or unauthorized reference
changes remain failures. 513/515/516/522 specify this routing and comparison contract; 518 independently demonstrates
both failure detection and economical selection. Preserve the existing dependencies, objective and independent gate.

## REPLAN — 2026-12-21 (513 verdict, PO decisions and audits)

- **Verdict and dispositions.** 513 closed done at `b83fad68` with verdict `go`; durable report
  `.ai/research/513-assurance-tool-selection.md` (SHA-256 `35afc136…`) carries the inventory, measured comparison,
  selected toolchain, full gate contract, handoffs, proposed decision-register rows `PERF-R12`..`PERF-R17` and
  dispositions for all 20 material findings. `reopen 514`: `A-365-STRUCTURAL-GUARD`, `R513-NEW-DEPS`,
  `R513-DUPLICATE-IMPORT-GUARD`, `R513-DEAD-SIGNALS`, `R513-API-LAYERING-HOST`. `reopen 515`:
  `R513-LOAD-PROFILE-RETIRED`, `R513-REFERENCE-INITIAL`. `reopen 516`: `R513-WORKFLOW-REUSE`. `reopen 517`:
  `R513-TELEMETRY-SEAMS`. `mapped_to_objective` (OBJ-033/C3): `R513-GATE-RULE`, `R513-PR-ENVELOPE`,
  `R513-RETENTION`. `rejected`: `R513-REJECTED-TOOLS`. `pending_decision`: `R513-ROOT-NODE-TOOLCHAIN` (owner
  tech-lead), `R513-TELEMETRY-THRESHOLDS`, `R513-TELEMETRY-SCOPE`, `R513-SCHEDULE-AUTHORITY`, `R513-HOSTED-ACTIONS`
  (owner Product Owner). `verified_no_change`: `R513-FRONTEND-BOUNDARY`, `R513-TEST-SHADOW`.
- **Approved Product Owner decisions (2026-12-21, verbatim in report §7):** approve both pinned frontend dev
  dependencies `knip 6.57.0` and `jscpd 5.4.4`; jscpd threshold 20 lines / 100 tokens with the 3 reviewed
  baseline clone pairs; regression rule "+10% slowdown = regression" with the approved 5% noise-rejection rule
  unchanged; bounded per-PR runtime envelope 15-minute job, matched base+candidate on the bounded read/options
  scenario group, max 1 confirmation rerun within budget, scratch ≤3 GiB; artifact retention 7 days. The plan
  may not reopen these; no new workflow file, dependency beyond the two approved, protected-reference change or
  new monitoring stack.
- **Corrected premises.**
  - `.ai/tools/load_profile.py` targets retired routes in 4 of 5 shapes; 515 replaces it as a target with the
    real 510 paths `.ai/tools/qualification_runner.py`,
    `tests/dashboard_packages/qualification_first_stage_scenario.py`,
    `qualification_first_stage_fixture.py` and the immutable reference/manifest.
  - The 510 first-stage reference is initial/noise-rejected (`comparison_permitted: false` everywhere, 4 of 5
    cells rejected, `capacity_claim: none`, raw samples absent, artifact expires 2026-12-28); 515 pins its
    identity/digest and re-evaluates noise per comparison, never treating values as calibrated thresholds or
    rewriting the reference.
  - The runner is pinned to `workflow_dispatch` and `performance-qualification`; 515 delivers the event-neutral
    callable entry point consumed by 516 and 522.
  - No branch protection/ruleset, PR or hosted `ci.yml` run exists; 516 preserves the six handles and the PO
    adds the new required check handle. 519 grants no schedule/release trigger authority; 522 stays
    trigger-neutral until the PO rules.
- **Tech Lead ownership decisions.** 514 owns the static quality implementation files: `frontend/package.json`,
  `frontend/package-lock.json`, one tool-config location under `frontend/` (`frontend/knip.json`,
  `frontend/.jscpd.json`), the pure-AST module `tests/test_architecture_hygiene.py` and one machine-readable
  exception manifest `tests/fixtures/static_quality_exceptions.json`; 516 owns `Makefile.ps1` and
  `.github/workflows/ci.yml` wiring plus `tests/test_ci_assurance_workflow.py` (one canonical host entry point
  `static-quality` if needed); 515 owns `.ai/tools/performance_regression.py` and the event-neutral entry point
  in `.ai/tools/qualification_runner.py`; 517 owns its telemetry seams/docs; 522 owns
  `.github/workflows/performance-qualification.yml` and its policy tests
  `tests/test_performance_qualification_workflow.py`.
- **Shared-file serialization.** `tests/dashboard_packages` (514 then 515); `docs/06-backend/testing.md`
  (514 then 515 then 516, plus 522); `docs/00-overview/decision-register.md` append-only rows
  (515 PERF-R12..R14, 516 PERF-R15/R17, 517 PERF-R16; serialize by dispatch order); `docs/10-deployment/deployment.md`
  (serialize 517 with 522); `Makefile.ps1` and `ci.yml` only 516; `performance-qualification.yml` and its policy
  tests only 522.
- **Pending decisions and blockers.** Nothing is authored against a pending decision. 516 is blocked for
  hosted acceptance evidence on `R513-HOSTED-ACTIONS` (local implementation may proceed; closure requires exact
  521 evidence). 517 is blocked on `R513-TELEMETRY-THRESHOLDS` and `R513-TELEMETRY-SCOPE`. 522 is blocked on
  `R513-SCHEDULE-AUTHORITY` and `R513-HOSTED-ACTIONS`. 514 excludes root `package.json` toolchain from its
  dead-dependency scope while `R513-ROOT-NODE-TOOLCHAIN` stays pending with the tech-lead. No status, milestone,
  closed record, new task or dependency edge changed.

## REPLAN — 2026-12-21 (517 telemetry decisions; observed HEAD 9668a98b)

- **Answers.** The Product Owner answered the two pending decisions `R513-TELEMETRY-THRESHOLDS` and
  `R513-TELEMETRY-SCOPE` on 2026-12-21 through the Tech Lead decision pack 2 recorded at
  `.ai/tmp/batch-512/po-decisions-2.md`. Both were `pending_decision` (owner Product Owner) in the 513
  dispositions; both are now answered and their disposition becomes `reopen 517` (unstarted 517 amended, the
  answers recorded verbatim — Russian original plus English rendering — in 517's `amendments` and encoded in its
  `description`, `acceptance_criteria` and `source_findings`). 514 and 515 closed `done` at `84534dc0` and
  `9668a98b`; 513 closed `done` (`go`) at `b83fad68`.
- **Approved alert threshold set (refined):** `capacity_refusal` any typed 503 storage/queue refusal in a
  5-minute window (classified as capacity; normal refusals at configured limits are not critical failures);
  `correctness_failure` any non-refusal 5xx or failed settled batch in 5 minutes; `missing_data` `scrape_up 0`
  or a required series absent for more than 5 minutes (missing is never zero and never a pass);
  `slo_regression` options/filter p95 > 200 ms over 5 minutes when telemetry is healthy and no correctness
  failure takes precedence; `queue` admission depth at limit 4 sustained 5 minutes, oldest job age > 4500 s
  worst-case wall or admission refusal > 0 in 5 minutes; `storage` free headroom below the 4 GiB reserve or
  budget refusal > 0; `resources` service memory > **80%** of the declared container limit (not 90%) or CPU
  throttling > **25%** sustained 5 minutes; `stage/throughput` trends only with no threshold from the
  noise-rejected reference. Memory 80% and CPU throttling 25% are preliminary warning thresholds calibratable
  from real operation; no automatic limits, stops or restarts; no performance threshold from an unreliable
  baseline.
- **Ownership, mechanism, scope, staging, frontend.** Alert/escalation owner: maintainer (`manicko`); runbook
  and diagnostic-command owner: Tech Lead; receiver provisioning stays operator-gated until real deployment.
  Mechanism: bounded stdlib metrics extension reusing the existing internal exposition pattern (route-template
  histogram plus status-class counters, stage durations, one build-info gauge; bounded labels only; no new
  stack or dependency). Scope: deployed revision identifier on admin `/health/detailed`, structured log context
  and the build-info gauge; bounded CPU/memory headroom signal (cgroup where available, absent-not-zero
  elsewhere); T2 query cost typed unmeasured with owner and re-entry (no `pg_stat_statements` extension).
  Staging: isolated staging/synthetic alert-recovery exercise approved (capacity refusal, correctness failure,
  missing telemetry visible failure, SLO breach, recovery; explicitly staged, never a production telemetry
  claim). Frontend: client-errors-only boundary kept; frontend performance documented as unmeasured in 517;
  frontend performance regression checks belong to 515/516 with existing browser testing tools and no new
  frontend telemetry infrastructure or dependency at this stage.
- **Superseded plan statements (kept readable above, no longer in force).** The "pending `R513-TELEMETRY-SCOPE`
  and `R513-TELEMETRY-THRESHOLDS`; nothing is authored against them" wording in *Operational monitoring*, the
  `pending_decision` rows for the two telemetry findings in *513 residual dispositions* and the blocked-517
  handoff bullet; 517's `blocked_by` and pending wording in its record are removed/rewritten with the replaced
  text in `superseded`. Delivery-order row and Graph updated to the answered state. No status, milestone,
  closed record, new task or dependency edge changed; 516, 518 and 522 (`R513-SCHEDULE-AUTHORITY`,
  `R513-HOSTED-ACTIONS`) and `R513-ROOT-NODE-TOOLCHAIN` stay exactly as recorded.

## REPLAN — 2026-12-21 (PO pack 3 schedule authority and root toolchain; observed HEAD 1154bf87)

- **Answers and owner ruling.** The Product Owner's final decision of 2026-12-21 recorded at
  `.ai/tmp/batch-512/po-decisions-3.md` answered `R513-SCHEDULE-AUTHORITY` (superseding the initial pack
  selections): weekly schedule every Monday **06:17 UTC** (`17 6 * * 1`; the offset avoids the GitHub Actions
  top-of-hour load warning); manual `workflow_dispatch` on an approved revision as the pre-release check;
  only the five previously approved first-stage scenarios; standard `ubuntu-24.04` hosted runner; workflow
  timeout **120 minutes** with the measurement itself at most **90 minutes** (manifest budget 5400 s); result
  retention **30 days for small reports, 7 days for bulky artifacts** (this scheduled/release lane; the
  PR-lane 7-day decision is unchanged); **Maintainer** as owner with verification that they actually receive
  the failure notifications; use the existing testing mechanism and the reliable protected baseline — do not
  create a separate periodic-testing framework, do not expand the matrix, do not update the baseline
  automatically; GitHub's automatic disabling of a schedule after 60 days of repository inactivity applies to
  public repositories (this repository is public). The Russian original and English rendering are recorded
  verbatim in 522's `amendments` and encoded in its description, files, acceptance criteria, evidence and
  documentation impact. The tech-lead decision named in the 513 residual closed `R513-ROOT-NODE-TOOLCHAIN`:
  **retain the root `package.json`/`package-lock.json` toolchain unchanged** (`ts-morph`, `ts-node`, `tsx`,
  `js-yaml`, `typescript`, `@types/*`); it is unexercised, no adopted gate scans the repository root (knip is
  scoped to `frontend/`), it is excluded from 514's dead-dependency scope, no exception entry is added, and
  it is revisited only if a future gate adopts the root toolchain (closed 514 is not edited).
- **State.** 513, 514, 515 and 517 are closed `done` (`b83fad68`, `84534dc0`, `9668a98b`, `1154bf87`); 516,
  522 and 518 are pending. 516's dispatch-blocking `blocked_by` is removed because its `depends_on` 514 and
  515 are closed done (the free-text gate contradicted its own record, which permits local implementation).
  522's `R513-SCHEDULE-AUTHORITY` blocker is removed (answered) and its `R513-HOSTED-ACTIONS` entry moves
  from `blocked_by` to an explicit outstanding **acceptance prerequisite** — the same treatment as 516 —
  because the Product Owner hosted action gates closure, acceptance and 518 hosted verification, not local
  workflow implementation once `depends_on` 516 and 515 are terminal; a `blocked_by` free-text gate would
  leave 522 undispatched after 516 closes and contradict the granted schedule authority. 522 remains
  `depends_on` 516 and 515; no `depends_on`/`verifies` edge changed; 518 unchanged. Both records keep the
  replaced field text in `superseded`; 516's acceptance criteria, evidence, files and `tests_to_run` are
  unchanged. Only `R513-HOSTED-ACTIONS` stays open (Product Owner).
- **Superseded plan statements (kept readable above, no longer in force).** The "pending tech-lead decision
  `R513-ROOT-NODE-TOOLCHAIN`" wording in *Tools and gate design* and the `pending_decision` row for that
  finding in *513 residual dispositions*; the "`R513-HOSTED-ACTIONS` is recorded as 516's acceptance
  blocker" wording in *CI integration*; the "519 grants no schedule/release trigger authority … only
  trigger-neutral preparation is permitted" wording in *Scheduled and release qualification workflow* and
  the two `blocked_by` rows on 516/522; the delivery-order 516/522 rationale rows; the Mermaid graph node
  labels and the `R513-SCHEDULE-AUTHORITY` gate; the "pending decisions and PO actions recorded on the
  members are blockers" wording in *Integrated acceptance*. The 516 acceptance criteria, 513's closed record
  and 514/515/517's closed records are unchanged.

## EXTEND — 2026-12-21 (R516-STATIC-CLONE-01 clone pair from 517; observed HEAD 7e56f9ba)

- **Finding.** The canonical `.\Makefile.ps1 static-quality` gate wired by 516's local implementation at
  `7e56f9ba` fails honestly: `[FAIL] static-quality: unlisted jscpd clone pair:
  src/mkobi/core/operational_metrics.py <-> src/mkobi/queue_exporter.py (22 lines, 128 tokens)`, exit 1
  (`manifest-comparison`). jscpd 5.4.4 at the approved 20 lines / 100 tokens reports 4 clone pairs; 3 are
  the reviewed 514 baseline and the fourth is the duplicated internal-exposition HTTP request handling
  (`handle_process_metrics_client` / `_handle_client`: request-line parse, method / `/healthz` / `/metrics`
  / 404 branching, response building and bounded header drain). The pair is new code from closed 517
  (`1154bf87`) and is absent from `tests/fixtures/static_quality_exceptions.json`; 516's implementor
  correctly did not weaken the gate or grow the manifest. Finding id: `R516-STATIC-CLONE-01`.
- **Disposition and new member.** `reopen 517` is not available for a closed record, so closed 517 is cited
  by new member **525** (`.ai/tasks/todo/525-share-internal-metrics-http-helper.yaml`, implementation,
  DeepSeek, priority high, risk medium, `depends_on: ['517']`, `batch_parent: '512'`, objective `OBJ-033`,
  milestone `PERF-04`, `source_findings: [R516-STATIC-CLONE-01]`). 525 refactors the duplicate away:
  one shared helper owned by a single module (preferably a new small module under `src/mkobi/core/`, e.g.
  `src/mkobi/core/metrics_http.py`) imported by both `core/operational_metrics.py` and `queue_exporter.py`,
  with the caller-facing handlers kept as thin wrappers, per-surface bounds preserved (5.0 s request
  timeout on both; header drain cap 32 for the process listener and 64 for the queue exporter), exact wire
  behaviour preserved, and `tests/fixtures/static_quality_exceptions.json` byte-identical. Only if
  refactoring were genuinely inappropriate may 525 propose — never silently add — an independently
  reviewed, owned manifest entry (named owner, rationale, re-entry) to the Tech Lead; the default is
  refactor with no baseline growth. The closed 517 record, 514's manifest and 516's gate are not edited.
- **Edges and unchanged records.** `517 -> 525` is added (the only prerequisite: 525 touches only 517's
  modules; the gate already exists at `7e56f9ba`, and 516's hosted acceptance `R513-HOSTED-ACTIONS` is a
  separate acceptance prerequisite, not a dispatch block). 518 is amended to add `525` to `verifies` and
  `depends_on` (original lists verbatim in its `amendments`; executor, criteria, steps and evidence
  unchanged). Closed 513/514/515/517 records, 516, 522, all statuses, milestone state and the Product
  Owner decisions of 2026-12-21 (jscpd threshold 20 lines / 100 tokens, 3 reviewed baseline pairs,
  exceptions cannot silently grow) are untouched; nothing is reopened. 525 is a member of batch 512 and is
  verified by 518 under the batch's existing independent-validator rule.
- **Evidence for closure.** `.\Makefile.ps1 static-quality` exit 0 with the manifest byte-identical; 19
  architecture/hygiene tests; 148 selected telemetry tests (`test_health`, `test_request_duration`,
  `test_queue_exporter`, `test_processing_logs`); `test-fast`; scoped ruff check/format; a diff limited to
  the two 517 modules and the one shared helper. 516's local implementation and hosted acceptance remain
  as recorded (`R513-HOSTED-ACTIONS` still the only open Product Owner item).

## EXTEND — 2026-12-21 (R516-ASSURANCE-PARITY-01 cross-revision parity and failure attribution; observed HEAD b9c9e5ee)

- **Finding.** The first hosted execution of the 516 PR gate failed at `b9c9e5ee` (run 50841492612, attempt 1,
  event `pull_request`, head `b9c9e5eee257696dd596406aa1721baeb5ab4be3`, merge
  `a366bc738076f1931246023c127081d3c63cbe10`, job `ci-assurance-performance` id 156914568769, artifact
  `assurance-performance-50841492612-1` id 17455452582): exit 2 with report
  `regression_verdict.status: unavailable`, `reason_code: runner_unavailable`, `reason: "base arm:
  qualification runner reported an unavailable prerequisite"`, `runner_invocation_failure: {"arm": "base",
  "classification": "runner_unavailable", "returncode": 2}` and routing `runtime_required` with scenarios
  `baseline_1x`, `read_3x`. Root cause (confirmed read-only): `qualification_runner._production_parity`
  byte-compares the origin's `docker/docker-compose.yml` SHA-256 with the workflow-checkout (`repo_root`)
  compose SHA-256 and fails when they differ. On the matched PR lane the base arm origin is the PR base
  revision `4cec23eb` while the workflow checkout is the PR merge commit `a366bc73`; `git diff 4cec23eb
  b9c9e5ee -- docker/docker-compose.yml` shows they differ only by closed 517's benign `APP__REVISION:
  "${IMAGE_TAG:-local}"` environment additions on `app`, `rq-worker` and `queue-metrics` (approved
  postgres/redis image pins and db/app/rq-worker/redis resource limits unchanged). The single-revision
  byte-equality contract is invalid for declared cross-revision matched lanes. Secondary gap:
  `performance_regression.execute_comparison` discards the runner's captured stdout/stderr, so typed
  `failures`/`error_code` never reach the comparison report or gate output (no failure attribution).
  Finding id: `R516-ASSURANCE-PARITY-01` (observed at `b9c9e5ee`; evidence as cited above).
- **Disposition and new member.** `reopen 515` by citation: the 515 record is closed (`done`, closure
  revision `84534dc0`; implementation/fix revisions `9668a98b`/`6b0d9b85`) and is not reopened or edited,
  so new member **526** (`.ai/tasks/todo/526-repair-cross-revision-production-parity-and-runner-failure-attribution.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: ['515']`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings: [R516-ASSURANCE-PARITY-01]`) cites
  515 and states why its result is insufficient. 526 performs one bounded remediation: (1)
  `qualification_runner._production_parity` verifies each arm origin's production pins/limits independently
  against the approved constants (`PRODUCTION_DB_IMAGE`, `PRODUCTION_REDIS_IMAGE`, `PRODUCTION_LIMITS`) and
  verifies the origin's `docker/docker-compose.qualification.yml` override (when present) preserves
  production pins, no longer requiring byte equality between origin and workflow-checkout compose when the
  arm revision differs from the workflow revision on the declared `pull_request` lane, while keeping the
  existing byte-equality contract and every existing test/behaviour for `manual_dispatch`/same-revision
  runs unchanged and failing closed on any changed approved pin or resource limit on either side; (2)
  `performance_regression` surfaces bounded, sanitized runner failure attribution (stdout JSON
  `failures`/`error_code`, readable result-document fields and an optional bounded stderr excerpt) under
  `runner_invocation_failure` in the comparison report and in gate output for unavailable/blocked/failed
  arm exits, never emitting secrets, raw data or absolute host paths. Tests add positive and negative
  controls in `tests/test_qualification_runner.py` and `tests/test_performance_regression.py`; the revised
  parity and report contract is documented in `docs/06-backend/testing.md` under the objective's existing
  documentation obligation. No pin, limit, threshold, protected reference, manifest, dependency or gate is
  relaxed or changed.
- **Edges and unchanged records.** `515 -> 526` is added (the only prerequisite: 526 touches 515's runner and
  comparison modules; 515 is closed and its modules are already delivered). 518 is amended to add `526` to
  `verifies` and `depends_on` (current lists kept verbatim in its `amendments`; executor, criteria, steps
  and evidence unchanged). Closed 513/514/515/517/525 records, 516, 522, all statuses, milestone state, the
  Product Owner decisions of 2026-12-21 (5% noise rule, +10% regression boundary, protected immutable
  reference, no threshold/pin/limit relaxation), the 513 toolchain selection and the batch constraints are
  untouched; nothing is reopened. 526 is a member of batch 512 and is verified by 518 under the batch's
  existing independent-validator rule. `R513-HOSTED-ACTIONS` remains the only open Product Owner item.
- **Evidence for closure.** Hosted run/job/artifact evidence cited above plus the `git diff 4cec23eb
  b9c9e5ee -- docker/docker-compose.yml` proof that only benign non-pin env additions differ; local
  cross-revision parity positive control (benign env difference passes with pins intact) and negative
  controls (changed image pin or resource limit fails; `manual_dispatch`/same-revision compose mismatch
  still fails; origin override pin alteration fails; missing/unparseable origin compose fails); report
  excerpt showing bounded failure codes for an unavailable arm with sanitization intact;
  `uv run --no-sync pytest -q --no-cov tests/test_qualification_runner.py tests/test_performance_regression.py`,
  `.\Makefile.ps1 static-quality`, `.\Makefile.ps1 test-fast` and scoped ruff check/format passing; diff
  limited to the two tools modules, the two test modules and `docs/06-backend/testing.md`.

## EXTEND — 2026-12-21 (R526-CELL-FAILURE-DETAIL-01 per-cell runner failure attribution; observed HEAD 99c335d0)

- **Finding.** The second hosted execution of the 516 PR gate at `99c335d0` (run 50850903884, attempt 1,
  event `pull_request`, head `99c335d0e67a802ea56a6cdea73bab7f05d339b3`, merge
  `3523fb33bc628c9ebd898b9a3b690b3baf1502b1`, job `ci-assurance-performance` id 156947359079, artifact
  `assurance-performance-50850903884-1` id 17460402012) now passes the runner parity/suitability and the base
  arm completed (cleanup `base_passed: true`, candidate cleanup passed); the candidate arm exited 1 with
  report `regression_verdict: {status: fail, reason_code: runner_failed, reason: "candidate arm:
  qualification runner exited with code 1"}` and `runner_invocation_failure: {arm: candidate, returncode: 1,
  failures: ["read_3x:failed"]}`. Failure attribution stops at the top-level `failures`/`error_code` fields of
  the runner result document. The arm result document (read as `candidate_doc` by `performance_regression`)
  carries `cells`: per-cell results including `failures` entries (e.g. `scenario_exit:*`,
  `scenario_result_failure` codes added by `qualification_runner._run_cell_scenario`/`_run_first_stage`) and
  `oracles.correctness.checks` entries from the scenario, where a failed check is named `failure:<code>`
  (e.g. `failure:oracle_mismatch`, `failure:response_failure`, `failure:unexpected_http_status`) with a
  `detail` text. `performance_regression._structured_failure_fields` reads only top-level fields, so the typed
  per-cell failure code/detail that would attribute the `read_3x` failure is never surfaced in the comparison
  report or gate output. Finding id: `R526-CELL-FAILURE-DETAIL-01` (observed at `99c335d0`).
- **Disposition and new member.** Closed 526 cannot be reopened, so closed 526 (implementation at `99c335d0`,
  record in `done/`) is cited by new member **527**
  (`.ai/tasks/todo/527-surface-per-cell-runner-failure-attribution.yaml`, implementation, DeepSeek, priority
  high, risk medium, `depends_on: ['526']`, `batch_parent: '512'`, objective `OBJ-033`, milestone `PERF-04`,
  `source_findings: [R526-CELL-FAILURE-DETAIL-01]`). 527 extends the bounded sanitized runner failure
  attribution in `performance_regression` to collect per-cell failure entries from the arm result document:
  for each failed cell its name with its `failures` entries and failing `oracles.correctness.checks` names
  plus a bounded sanitized `detail` excerpt (e.g. `read_3x:failure:oracle_mismatch` with a bounded detail
  excerpt, `read_3x:scenario_exit:1` from the cell failures), bounded to the existing attribution entry and
  character limits (`FAILURE_ATTRIBUTION_MAX_ENTRIES`, `FAILURE_ATTRIBUTION_MAX_TEXT_CHARS`), passing
  `_sanitize_attribution_text` (no secrets, no raw measurement data, no absolute host paths), surfaced under
  `runner_invocation_failure` and in the printed gate summary (`_print`/`_failure_summary_line`), with every
  existing attribution field and behaviour unchanged. Tests add positive and negative controls in
  `tests/test_performance_regression.py`; the attribution contract in `docs/06-backend/testing.md` is
  extended. No pin, limit, threshold, protected reference, manifest, dependency or gate is changed; the
  actual `read_3x` defect remediation is a later step informed by the surfaced code and is not part of 527.
- **Edges and unchanged records.** `526 -> 527` is added (the only prerequisite: 527 touches 526's comparison
  module and test file; 526 is closed done and its modules are already delivered). 518 is amended to add `527`
  to `verifies` and `depends_on` (current lists kept verbatim in its `amendments`; executor, criteria, steps
  and evidence unchanged). Closed 513/514/515/517/525/526 records, 516, 522, all statuses, milestone state,
  the Product Owner decisions of 2026-12-21 (5% noise rule, +10% regression boundary, protected immutable
  reference, no threshold/pin/limit relaxation), the 513 toolchain selection and the batch constraints are
  untouched; nothing is reopened. 527 is a member of batch 512 and is verified by 518 under the batch's
  existing independent-validator rule. `R513-HOSTED-ACTIONS` remains the only open Product Owner item.
- **Evidence for closure.** Hosted run/job/artifact evidence cited above (base arm passed; candidate arm exit 1
  with `read_3x:failed` top-level attribution while the arm result document carried the per-cell failures and
  `oracles.correctness.checks` evidence); local report excerpt for a simulated failed `read_3x` cell showing
  bounded sanitized per-cell attribution (for example `read_3x:failure:oracle_mismatch` with a bounded detail
  excerpt) under `runner_invocation_failure` with `find_sanitization_problems == []` and no raw measurement
  values, secrets or absolute host paths; printed gate summary naming the per-cell attribution;
  `uv run --no-sync pytest -q --no-cov tests/test_performance_regression.py`, `.\Makefile.ps1
  static-quality`, `.\Makefile.ps1 test-fast` and scoped ruff check/format passing; diff limited to
  `.ai/tools/performance_regression.py`, `tests/test_performance_regression.py` and
  `docs/06-backend/testing.md`.

## EXTEND — 2026-12-21 (R516-REFERENCE-GATING-01 bounded initial-reference gating exception; observed HEAD 6bc9ca8f)

- **Finding.** Under the approved no-pass policy the fixed-reference (cumulative drift) comparison is
  inconclusive because the only protected reference is the initial, noise-rejected 510 reference:
  `measured_reference.comparison_permitted` is false in every cell and
  `performance_regression._reference_noise_permitted_by_reference` returns
  `reference_comparison_not_permitted`, so every fixed-reference cell verdict is inconclusive and
  `evaluate_comparison` composes an overall `inconclusive` verdict (exit 2) even when the matched
  base/candidate comparison passes. Every runtime-required PR therefore fails the gate while the
  reference stays initial. Observed hosted run 50859332041 job 156976686741 failed first on the known
  transient hosted-harness flake (attribution `baseline_1x:stack:up_app: app/rq-worker failed to become
  healthy`, the flake also seen in 510 attempt 1), but the structural issue is independent of it: a
  fully passing arms run still yields overall `inconclusive` and a non-zero exit. Observed at HEAD
  `6bc9ca8f950b271ff0cbc1b2ec3177df9b2d4c55` (working tree clean; 527 closed done). Finding id:
  `R516-REFERENCE-GATING-01`.
- **Product Owner bounded exception (2026-12-21, verbatim in `.ai/tmp/batch-512/po-decisions-4.md`).**
  Russian original: "вариант 1 — Bounded exception. Но с обязательными условиями: Не отключать
  действующие проверки регрессий. При ближайшем согласованном нагрузочном тестировании получить
  достоверный baseline. После независимой проверки baseline автоматически восстановить обязательное
  сравнение с ним. Назначить ответственного за выполнение этого условия. Это позволит продолжать
  разработку, не блокируя все изменения, но не потерять нашу первоначальную цель — предотвращение
  накопительной деградации архитектуры." English rendering: Option 1 — bounded exception with
  mandatory conditions: do not disable the active regression checks; at the next agreed load test
  obtain a reliable baseline; after independent verification of that baseline automatically restore
  the mandatory comparison against it; assign an owner for the condition. Tech Lead assignment in the
  same file: **accountable owner for the re-entry condition: Tech Lead** (organises and runs the next
  agreed hosted first-stage qualification and prepares the independently reviewed reference reseed
  proposal); **authorization authority for the hosted load test and the reseed: Product Owner** (per
  `PERF-R12`/`PERF-R17`: no automatic reuse, explicit PO decision and independent review). Re-entry
  trigger: the protected reference is reseeded with `comparison_permitted: true` after an
  independently reviewed qualification; the fixed-reference comparison then becomes gating
  automatically, with no code toggle. Rejected alternative: blocking every runtime-required PR until
  a reseed (keeps the goal but stops delivery). The decision is recorded in the comparison report and
  gate summary, in the decision register (`PERF-R18`) and in `docs/06-backend/testing.md`.
- **Disposition and new member.** `reopen 527` is not available for a closed record, and the finding is
  a product-authorized bounded exception to the gating composition rather than a defect in 527's
  attribution, so the finding becomes new member **528**
  (`.ai/tasks/todo/528-bound-fixed-reference-comparison-until-reference-reseeded.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: ['527']`,
  `batch_parent: '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`,
  `source_findings: [R516-REFERENCE-GATING-01]`), citing closed 515, 526 and 527 for the module
  lineage without editing any closed record. 528 performs one bounded change: (1) while the
  protected reference does not permit comparison (`comparison_permitted` false, initial/noise-rejected
  reference), the fixed-reference comparison is still evaluated and recorded
  `inconclusive`/advisory and is **non-gating** — the overall verdict is driven by the matched
  base/candidate comparison (exact oracles/correctness, cleanup, +10 % slowdown boundary, 5 %
  noise-rejection rule, missing required evidence, invalid reference, invalid routing/unauthorised
  skip) and the deterministic guards, with the relative `regression_verdict` and absolute
  `target_verdict` kept separate; (2) all active regression checks stay enabled (no disabling of
  matched comparison, correctness, cleanup, noise, missing-evidence, invalid-reference or skip
  checks; a real matched-base regression still fails; matched inconclusive/unavailable still
  no-pass); (3) automatic re-entry with no code toggle — the fixed-reference comparison becomes
  gating again as soon as the protected reference is reseeded with `comparison_permitted: true`, the
  gating state being a function of the verified reference state only (no flag, argument, environment
  variable, constant or manifest change); (4) the report and gate summary record the bounded
  exception: typed status/reason, `gating: false`, owner `tech-lead`, authorization authority
  `product-owner` and the re-entry condition, with no silent passing; (5) `docs/06-backend/testing.md`
  states the fixed-reference gating rule, the exception, owner, re-entry condition and automatic
  restoration, and `docs/00-overview/decision-register.md` appends one row (`PERF-R18`). Tests prove
  both states: (a) initial reference with a clean matched run → advisory fixed-reference comparison
  with typed status/reason, owner and re-entry condition, overall PASS (exit 0); (b) initial
  reference plus matched regression → FAIL; (c) initial reference plus matched
  inconclusive/missing evidence/noise rejected → INCONCLUSIVE/UNAVAILABLE no-pass; (d) permitted
  (reseeded) reference plus reference regression → FAIL (gating restored); (e) permitted reference
  plus reference inconclusive → no-pass; (f) invalid-reference/correctness/cleanup failures
  unchanged. No threshold, pin, limit, noise rule, protected-reference or manifest change; no
  automatic reseed; no new dependency.
- **Edges and unchanged records.** `527 -> 528` is added (the only prerequisite: 528 modifies 527's
  comparison module and test file, both delivered and 527 closed done at `6bc9ca8f`; 516's hosted
  acceptance `R513-HOSTED-ACTIONS` is a separate acceptance prerequisite, not a dispatch block).
  518 is amended to add `528` to `verifies` and `depends_on` (prior lists kept verbatim in its
  `amendments`; executor, criteria, steps and evidence unchanged). Closed 513/514/515/517/525/526/527
  records, 516 and 522 fields, all statuses, milestone state, the Product Owner decisions of
  2026-12-21 (5 % noise rule, +10 % regression boundary, protected immutable reference, threshold
  authority, no threshold/pin/limit relaxation) and the batch constraints are untouched; nothing is
  reopened. 528 is a member of batch 512 and is verified by 518 under the batch's existing
  independent-validator rule. `R513-HOSTED-ACTIONS` remains the only open Product Owner ruling or
  action, now alongside the recorded **re-entry obligation** owned by the Tech Lead (next agreed
  hosted load test and the independently reviewed reference reseed, authorized by the Product
  Owner).
- **Evidence for closure.** Hosted run 50859332041 job 156976686741 attribution and run
  50850903884 candidate-arm evidence; report excerpts for the initial reference (clean matched run
  overall `pass`, exit 0, fixed-reference section `inconclusive`, advisory record with `gating: false`,
  owner and re-entry condition) and for a `comparison_permitted: true` reference (fixed-reference
  regression overall `fail`, exit 1, `fixed_reference` named), with `find_sanitization_problems == []`;
  printed gate summary naming the advisory state; `uv run --no-sync pytest -q --no-cov
  tests/test_performance_regression.py`, `.\Makefile.ps1 static-quality`, `.\Makefile.ps1
  test-fast` and scoped ruff check/format passing; diff limited to
  `.ai/tools/performance_regression.py`, `tests/test_performance_regression.py`,
  `docs/06-backend/testing.md` and `docs/00-overview/decision-register.md`.

## EXTEND — 2026-12-22 (R516-PR-LANE-CALIBRATION-01 PR-lane evidence calibration; observed HEAD 1ab5b02c)

- **Finding.** Hosted attempt 2 of run 50866171266 (head `1ab5b02c338a4d63532a5488af09f3572dac1b2c`,
  attempt 2, artifact `assurance-performance-50866171266-2` id 17518870288) completed both arms (cleanup
  passed) and computed a matched comparison, but returned overall `inconclusive` / `noise_rejected` (exit 2)
  for two independent reasons: (a) on `baseline_1x` the A/A drift was stable (base 4.2491% / candidate
  4.3192%, cross-arm duty drift 0.5%), medians were +0.9% (`full_dashboard`) and +1.5% (`options_only`) and
  p95 was +0.7% / -7.4%, yet ONLY `resource_peaks.app.peak_cpu_percent` 2.68% → 3.13% (+0.45 percentage
  points, +16.79% relative) flagged `regression_boundary_exceeded`, making the cell verdict `regression`;
  (b) on `read_3x` the candidate A/A drift 8.2761% exceeded the approved 5% noise rule, so the comparison
  was not permitted (`noise_rejected`), while medians were +1.5% / +1.1% and p95 was -1.1% (`full`) and
  +13.3% (`options`, `p95_regression` true) at n=30 on a shared runner; the CPU-percent counters were app
  18.88 → 23.91 (+5.03 pp, +26.6%), db 36.67 → 42.2 (+5.53 pp, +15.1%) and redis 4.33 → 6.45 (+2.12 pp,
  +49%). Observed A/A drift across arms was 2.6–8.3%. Attempt 3 (artifact
  `assurance-performance-50866171266-3` id 17519373524) failed on the known transient hosted stack flake
  (`read_3x:stack:up_app`). The 528 / `PERF-R18` fixed-reference bounded exception worked as approved
  (advisory, non-gating). Finding id: `R516-PR-LANE-CALIBRATION-01`.
- **Product Owner decision (2026-12-22, verbatim in `.ai/tmp/batch-512/po-decisions-5.md`).** Selected option:
  "Evidence-calibrated PR lane (Recommended)" — three bounded, registered calibrations from observed data:
  (1) CPU-percent resource counters stay gating but require BOTH relative > +10% AND absolute delta > 5
  percentage points (0.45 pp noise no longer trips; memory/storage/SQL/queue/bytes counters unchanged);
  (2) the timing regression verdict uses the robust MEDIAN delta with the approved +10% boundary (p95
  remains reported and the absolute 200 ms p95 target stays separate; p95 no longer gates regression at
  n=30 on shared runners); (3) bounded PR-lane noise rejection threshold 10% A/A or host-drift (observed
  2.6–8.3%; >10% still rejected/inconclusive/no-pass; the first-stage reference keeps 5%). Conditions
  retained: all active correctness/regression checks stay enabled (matched base/candidate, exact oracles,
  correctness, cleanup, noise rejection, missing required evidence, invalid reference, unauthorised skip);
  the 528 fixed-reference bounded exception and no-pass rules remain; the decision row records evidence,
  owner (Tech Lead), authorization authority (Product Owner) and review/re-entry. The three calibrations
  are the only threshold changes authorized; nothing else may be relaxed.
- **Disposition and new member.** The finding is a Product-Owner-approved calibration of the existing
  comparison module, not a defect in a single closed member; closed 515 (comparison module), 526, 527 and
  528 (same module and test file; 528 closed done at `1ab5b02c`) are cited for lineage and are not
  reopened or edited. New member **529**
  (`.ai/tasks/todo/529-calibrate-pr-lane-evidence-boundaries.yaml`, implementation, DeepSeek, priority
  high, risk medium, `depends_on: ['528']`, `batch_parent: '512'`, objective `OBJ-033`,
  `roadmap_milestone: PERF-04`, `source_findings: [R516-PR-LANE-CALIBRATION-01]`) implements the three
  calibrations in `.ai/tools/performance_regression.py`: (1) `_compare_counters`/`_delta_record` require
  BOTH the +10% relative boundary and an absolute increase > 5.0 percentage points for unit-`percent`
  counters (exactly `resource_peaks.<service>.peak_cpu_percent`), while memory MiB, storage/database
  bytes, SQL `pg_delta` counts, queue depth and every other counter keep the relative-only +10% boundary;
  (2) `_shape_regression` derives the shape regression verdict from the median delta at the unchanged
  +10% boundary while `p95_delta`, `p95_valid` and `p95_regression` stay reported/supporting, p95 validity
  and `MIN_P95_SAMPLES` unchanged, and `_target_verdict` keeps computing `dia_200ms_p95` from p95
  unchanged and separate; (3) the noise-rejection threshold becomes envelope-aware (10% on `pr_bounded`
  only, 5% on every other envelope and in `qualification_runner.NOISE_MAX_DRIFT_FRACTION` /
  `evaluate_noise` and the 510 first-stage reference semantics), re-evaluated per comparison with the
  effective threshold/source recorded in `noise.rule` and the effective thresholds reported in the
  policy block and printed summary. Every other check, verdict and exit mapping stays unchanged; the
  report stays sanitized and bounded. Tests add positive and negative controls for each calibration in
  `tests/test_performance_regression.py` (CPU percent 2.68 → 3.13 and 4.33 → 6.45 do not exceed while
  18.88 → 23.91 and 36.67 → 42.2 do; non-CPU counters unchanged; median > +10% regresses while p95
  > +10% with median within does not gate and the absolute target verdict still comes from p95; A/A
  8.2761% on `pr_bounded` stable/permitted, >10% rejected/inconclusive no-pass, 5% kept for non-PR
  envelopes/reference and existing active checks still failing); existing tests that pin the
  pre-calibration boundaries are deliberately updated under the PO calibration (at minimum the cross-arm
  5%-drift test and the policy-constant assertions, extended to prove both the 10% `pr_bounded` threshold
  and the unchanged 5% reference rule) and are enumerated in closure evidence. `docs/06-backend/testing.md`
  records the calibration and `docs/00-overview/decision-register.md` appends one `PERF-R19` row (decision,
  rejected alternatives — keep the 5% rule + p95 gating + relative-only CPU counters; a docs-only passing
  control — evidence run 50866171268/50866171266 attempt 2, owner Tech Lead, authorization authority
  Product Owner, review/re-entry). No other threshold, pin, limit, protected reference or manifest
  change; no automatic reseed; no new dependency; no code toggle. Note for accuracy: under the calibrated
  CPU-percent rule the observed `read_3x` counters (app +5.03 pp, db +5.53 pp, both also > +10% relative)
  still exceed the boundary, so the real `read_3x` regression remains flagged and its remediation is not
  part of 529.
- **Edges and unchanged records.** `528 -> 529` is added (the only prerequisite: 529 modifies the
  comparison module and test file delivered through 515 → 526 → 527 → 528; 516's hosted acceptance
  `R513-HOSTED-ACTIONS` is a separate acceptance prerequisite, not a dispatch block). 518 is amended to
  add `529` to `verifies` and `depends_on` (prior lists kept verbatim in its `amendments`; executor,
  criteria, steps and evidence unchanged). Closed 513/514/515/517/525/526/527/528 records, 516 and 522
  fields, all statuses, milestone state, the earlier Product Owner decisions (2026-12-21: 5% noise rule,
  +10% regression boundary, protected immutable reference, threshold authority, bounded fixed-reference
  exception) and the batch constraints are otherwise untouched; this EXTEND registers the Product Owner's
  2026-12-22 calibration decision and reopens nothing. 529 is a member of batch 512 and is verified by
  518 under the batch's existing independent-validator rule.
- **Evidence for closure.** The hosted artifact evidence cited above; report excerpts for each
  calibration (CPU-percent delta at or below the absolute floor reported without exceeding; median > +10%
  regression and p95-only flag non-gating with p95 still reported; absolute `dia_200ms_p95` unchanged;
  `pr_bounded` A/A 8.2761% stable/permitted and >10% rejected exit 2; non-PR envelope still rejected
  above 5%; effective thresholds in `noise.rule` and the policy block) with
  `find_sanitization_problems == []`; `uv run --no-sync pytest -q --no-cov
  tests/test_performance_regression.py`, `.\Makefile.ps1 static-quality`, `.\Makefile.ps1 test-fast`,
  scoped ruff check/format and `uv run --no-sync mypy .ai/tools/performance_regression.py` passing; diff
  limited to `.ai/tools/performance_regression.py`, `tests/test_performance_regression.py`,
  `docs/06-backend/testing.md` and `docs/00-overview/decision-register.md`.

## EXTEND — 2026-12-22 (R516-PR-LANE-CALIBRATION-02 Tech Lead design PR-lane calibration, stack-up diagnostics and transient harness retry; observed HEAD 8bea2074)

- **Finding.** Hosted run 51024102254 (head `8bea2074d435af69a590562d6ad8731e6f67657b`, working tree
  clean, 529 closed done): attempt 1 (artifact `assurance-performance-51024102254-1` id 17530524867)
  failed on the known transient hosted-harness flake (`baseline_1x:stack:up_app: app/rq-worker failed
  to become healthy`, runner_failed, no container logs captured); attempt 2 (artifact id 17535082335)
  failed the same way on `read_3x:stack:up_app`; attempt 3 (artifact
  `assurance-performance-51024102254-3` id 17540146966) completed both arms (correctness/cleanup
  passed) but returned overall `inconclusive` / `noise_rejected` (exit 2) for three noise-driven
  reasons: (a) on `baseline_1x` (A/A 2.77% / 1.70% stable) the shape medians were within
  −4.6%..+0.5% (`full_dashboard` 112.894 → 111.578 ms, −1.17%; `options_only` 20.887 → 19.935 ms,
  −4.56%; p95 flat −0.05% / −0.14%), yet ONLY single-observation publication stages gated the cell
  verdict: `fresh_1x.publish_ms` 2996.446 → 4169.028 ms (+39.13%) and `fresh_1x.queue_wait_ms`
  2996.446 → 4169.027 ms (+39.13%, +1.17 s worker scheduling wait); `resource_peaks.db.
  peak_cpu_percent` 18.35 → 23.16 (+26.2% relative) was correctly NOT flagged because +4.81 pp is
  below the approved 5.0 pp floor; (b) `resource_peaks.redis.peak_memory_mib` 4.4 → 5.5 MiB
  (+1.1 MiB, +25%) was flagged because memory counters had no absolute floor; (c) on `read_3x` the
  candidate A/A drift 11.82% exceeded the 10% PR-lane threshold (observed A/A drifts 0.1%..11.82%)
  so the comparison was not permitted (`noise_rejected`), while medians were flat (+0.47%, −0.10%)
  and p95 +1.53% / +22.95% (non-gating under the median-gated rule). The 528/`PERF-R18` advisory
  exception and the 529/`PERF-R19` calibration values worked as recorded. Finding id:
  `R516-PR-LANE-CALIBRATION-02`.
- **Attribution correction (2026-12-22).** The Product Owner clarified that regression-gate design,
  statistics and thresholds are the **Tech Lead's** responsibility; the Product Owner owns the
  requirement (detect regressions, do not disable active regression checks, no thresholds from an
  unreliable baseline). The User confirmed the Tech Lead's recommendations. The decisions below are
  therefore **Tech Lead design decisions** taken under that Product Owner requirement and confirmed
  by the User — not Product Owner decisions — recorded verbatim in the retitled
  `.ai/tmp/batch-512/po-decisions-6.md` ("Tech Lead design decisions - pack 6 (second PR-lane
  calibration + stack diagnostics), 2026-12-22"). The recorded pack-5 calibrations (`PERF-R19`,
  owner label) are Tech Lead design decisions too; the `PERF-R19` "Product Owner PR-lane
  calibration decision" label is corrected by the appended `PERF-R20` row without rewriting any
  existing register row (the register is append-only) and without editing the closed 529 record.
- **Tech Lead design decisions (2026-12-22, verified in the retitled `.ai/tmp/batch-512/
  po-decisions-6.md`; made under the Product Owner regression-detection requirement and confirmed
  by the User).** (1) "Non-gating advisory on pr_bounded (Recommended)" — single-observation
  publication stage timings remain reported unchanged but do not gate the PR-lane verdict (n=1
  scheduling noise); multi-observation shape medians, counters, correctness and cleanup keep
  gating; scheduled/release envelopes may keep them gating under a separately authorized
  calibration. (2) "Relative >+10% AND absolute >32 MiB (Recommended)" — memory resource counters
  (`resource_peaks.*.peak_memory_mib`) gate only when BOTH relative > +10% AND absolute delta
  > 32 MiB; database_bytes/SQL/queue counters are unchanged. (3) "Raise PR-lane threshold to 15%
  (Recommended)" — `pr_bounded` rejects only A/A/host drift > 15%; the first-stage
  reference/qualification rule keeps 5%; > 15% is still rejected/inconclusive/no-pass. (4) "Add
  bounded stack diagnostics (Recommended)" — on `stack:up_app` failure capture bounded sanitized
  `docker compose ps` status/state summaries and capped `docker compose logs --tail` excerpts for
  `app`/`rq-worker` into the cell failure detail/report (sanitized, capped; no behavior change on
  success). (D5) bounded automatic harness retry for the transient stack-up failure (attempts 1
  and 2 of run 51024102254): when an arm's runner result is `runner_failed` (or otherwise
  unavailable) AND the bounded failure attribution / `cell_failures` identifies the transient
  hosted-harness `stack:up_app` health failure (`stack:up_app: app/rq-worker failed to become
  healthy`), retry that arm once within the remaining `pr_bounded` envelope wall budget
  (`max_wall_seconds` 900 unchanged; insufficient remaining budget means no retry and the typed
  failure with a recorded budget-skip marker); no retry for correctness/oracle mismatch,
  regression-boundary, invalid-reference, missing-evidence or other failures; the report records
  the retry (arm, reason, attempts, performed vs skipped-budget, remaining budget) and the
  failure/verdict path surfaces it; the retry never changes a verdict rule (a successful retry
  continues the normal comparison; a second failure fails as today with attribution). All active
  correctness/regression checks except the explicitly approved non-gating publication stages on
  `pr_bounded` stay enabled; the 528 exception and no-pass rules remain.
- **Disposition and new member.** The finding is a Tech Lead design refinement (under the Product
  Owner regression-detection requirement) of the comparison module and scenario, not a defect in a
  single closed member; closed 515, 526, 527, 528 and 529 (comparison module and test file) and
  closed 517 and 525 (scenario/telemetry lineage) are cited for lineage and are not reopened or
  edited.
  New member **530**
  (`.ai/tasks/todo/530-calibrate-pr-lane-advisory-boundaries-and-stack-up-diagnostics.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: ['529']`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`,
  `source_findings: [R516-PR-LANE-CALIBRATION-02]`) implements the four bounded changes plus D5:
  (1) `.ai/tools/performance_regression.py` makes the publication-stage timing boundary
  envelope-aware — on `pr_bounded` noise-stable single-observation publication stage deltas stay
  recorded/reported unchanged (`base`, `candidate`, `delta`, `relative_delta_fraction`,
  `observed_boundary_exceeded`, `comparison_permitted`) but are advisory/non-gating
  (`_compare_publication`, `_compare_cell_core`, `_cell_verdict_from_evidence`,
  `_regression_failure`, policy block/summary), while `first_stage_approved` keeps its existing
  publication gating under separate authorization and the state derives only from the declared
  envelope (no toggle, flag, argument, env var or constant);
  (2) memory resource counters `resource_peaks.<service>.peak_memory_mib` (unit `MiB`) exceed only
  when BOTH relative > +10% AND an absolute increase strictly greater than 32 MiB hold (4.4 → 5.5
  MiB does not exceed; 100 → 140 MiB does), with the delta record stating the rule/floor/flags and
  `resource_peaks.<service>.peak_cpu_percent` (5.0 pp floor) and every other counter
  (storage/database bytes, SQL `pg_delta`, queue depth, ms, counts) unchanged;
  (3) `PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION = 0.15` for `pr_bounded` A/A median and host/cross-arm
  duty-cycle drift while `NOISE_MAX_DRIFT_FRACTION = 0.05` stays the reference/qualification rule,
  the `first_stage_approved` envelope and `qualification_runner.NOISE_MAX_DRIFT_FRACTION` /
  `evaluate_noise` / 510 first-stage reference semantics (11.82% admitted; > 15% rejected →
  inconclusive → no-pass exit 2 with at most one bounded confirmation rerun); the effective
  threshold and source are recorded in `noise.rule` and the report policy block/summary, with the
  attribution strings changed to the Tech Lead design source (`PERF-R19`/`PERF-R20`, Tech Lead
  PR-lane calibration decision under the Product Owner regression-detection requirement) replacing
  "PERF-R19 / Product Owner PR-lane calibration decision 2026-12-22" and the policy `basis`
  wording; the 528 `FIXED_REFERENCE_EXCEPTION_*` fields stay unchanged;
  (4) `tests/dashboard_packages/qualification_first_stage_scenario.py` (and
  `qualification_first_stage_fixture.py` only if a bounded sanitizer helper is strictly required)
  captures bounded sanitized `docker compose ps` status/state summaries and capped
  `docker compose logs --tail N` excerpts for `app`/`rq-worker` on `stack:up_app` failure and
  attaches them to the failed check detail (shadow-secret redaction plus absolute-path, bearer,
  credential and token scrubbing; bounded line/char caps and short timeouts; diagnostic failures
  swallowed; no behavior or extra commands on success), surfaced through the cell result
  (`oracles.correctness.checks` / `failure:stack:up_app`) and 527's per-cell attribution;
  (D5) `execute_comparison` automatically retries an arm once when its runner result is
  `runner_failed` (or otherwise unavailable) AND the bounded attribution / `cell_failures`
  identifies the transient hosted-harness `stack:up_app` health failure (`stack:up_app:
  app/rq-worker failed to become healthy`), within the remaining `pr_bounded` envelope wall budget
  (`max_wall_seconds` 900 unchanged, never extended; insufficient remaining budget skips the retry
  and fails typed with a recorded budget-skip marker); never for correctness/oracle mismatch,
  regression-boundary, invalid-reference, missing-evidence or other failures; at most one retry
  per arm; the report records the retry (arm, reason, attempts, performed/skipped-budget, remaining
  budget) and the failure/verdict path surfaces it; a successful retry continues the normal
  comparison and the verdict rules are unchanged. No `qualification_runner.py` edit is needed or
  authorized. Tests extend `tests/test_performance_regression.py` and
  `tests/dashboard_packages/test_qualification_first_stage_scenario.py` with positive and negative
  controls (including the retry success/second-failure/budget-skip/non-stack-failure controls);
  existing tests that pin the pre-calibration boundaries are deliberately updated under the
  approved decisions and enumerated in closure evidence. `docs/06-backend/testing.md` records the
  Tech Lead design calibrations (attribution corrected), stack-up diagnostics and bounded harness
  retry, and `docs/00-overview/decision-register.md` appends exactly one `PERF-R20` row as a
  **Tech Lead design ruling** (owner `tech-lead`; authority: Tech Lead design authority under the
  Product Owner regression-detection requirement — no Product Owner authorization authority named;
  decision including D5 and the attribution correction for `PERF-R19`, rejected alternatives —
  keep publication stages gating; keep the 10% PR-lane noise threshold; relative-only memory
  counters; no diagnostics; no bounded retry — evidence run 51024102254 attempts 1–3,
  review/re-entry). No other threshold, pin, limit, protected reference or manifest change; no new
  dependency; no code toggle; no automatic reseed.
- **Edges and unchanged records.** `529 -> 530` is added (the only prerequisite: 530 modifies the
  comparison module and test file delivered through 515 → 526 → 527 → 528 → 529 and the scenario
  module delivered through 510/517/525; 516's hosted acceptance `R513-HOSTED-ACTIONS` is a separate
  acceptance prerequisite, not a dispatch block). 518 is amended to add `530` to `verifies` and
  `depends_on` (prior lists kept verbatim in its `amendments`; executor, criteria, steps and
  evidence unchanged); 518 also verifies the Tech Lead-owned calibration values and their corrected
  attribution, and that the bounded auto-retry is limited to the transient stack class and does not
  mask regression/correctness failures. Closed 513/514/515/517/525/526/527/528/529 records, 516 and
  522 fields, all statuses, milestone state, the earlier 2026-12-21 decisions, the recorded pack-5
  values and the batch constraints are otherwise untouched; this EXTEND registers the Tech Lead
  design decisions of 2026-12-22 pack 6 taken under the Product Owner regression-detection
  requirement and confirmed by the User. 530 is a member of batch 512 and is verified by 518 under
  the batch's existing independent-validator rule.
- **Evidence for closure.** The hosted artifact evidence cited above; report excerpts for each
  change (a publication stage delta > +10% on `pr_bounded` reported with `observed_boundary_exceeded`
  true and advisory/non-gating while a shape median > +10% still fails and `first_stage_approved`
  publication gating is unchanged; memory 4.4 → 5.5 MiB not exceeding and 100 → 140 MiB exceeding;
  `pr_bounded` A/A 11.82% stable/permitted and 15.5% rejected inconclusive exit 2; non-PR envelope
  still rejected above 5%; effective thresholds and the Tech Lead design attribution in
  `noise.rule` and the policy block/summary) with `find_sanitization_problems == []`; bounded
  sanitized stack-up diagnostic test output (ps summary and capped app/rq-worker log excerpts,
  truncation, secret/path/token scrubbing, failure-only bounded calls, unchanged success path);
  retry controls (transient `stack:up_app` failure retried once with a successful retry yielding a
  normal report/verdict, a second failure or budget-skip failing typed with the retry recorded, no
  retry for regression/correctness/invalid-reference/missing-evidence/other failures);
  `uv run --no-sync pytest -q --no-cov tests/test_performance_regression.py`,
  `uv run --no-sync pytest -q --no-cov tests/dashboard_packages/test_qualification_first_stage_scenario.py
  tests/dashboard_packages/test_qualification_first_stage_reference.py`,
  `.\Makefile.ps1 test-select tests/dashboard_packages/test_qualification_first_stage_scenario.py
  tests/dashboard_packages/test_qualification_first_stage_reference.py -s`,
  `.\Makefile.ps1 static-quality`, `.\Makefile.ps1 test-fast`, scoped ruff check/format and
  `uv run --no-sync mypy .ai/tools/performance_regression.py` passing; diff limited to
  `.ai/tools/performance_regression.py`, `tests/test_performance_regression.py`,
  `tests/dashboard_packages/qualification_first_stage_scenario.py`,
  `tests/dashboard_packages/test_qualification_first_stage_scenario.py` (plus the fixture only if a
  bounded sanitizer helper was required), `docs/06-backend/testing.md` and
  `docs/00-overview/decision-register.md`.

## EXTEND — 2026-12-22 (R516-PR-LANE-EVIDENCE-03 PR-lane noise re-evaluation and per-attempt transient stack retry; observed HEAD cb453015)

- **Finding.** Hosted run 51055443359 on PR #1 (head `cb45301537635cf2b49a1a4a21c9e77cc5cebb66`,
  working tree clean, 530 closed done at `ab2ff3231a15ad9c49e39053b395b9c082987794` with its
  implementation committed at `cb453015`): attempt 1 (artifact
  `assurance-performance-51055443359-1` id 17546118530, exit 1, `runner_failed`, arm `base`) and
  attempt 2 (artifact `assurance-performance-51055443359-2` id 17548504220, exit 2,
  `inconclusive`/`noise_rejected`); reports
  `.ai/tmp/run-51055443359/a1/out/report.json` and `a2/out/report.json`
  (`.ai/tmp/batch-512/finding-51055443359.md`). Two defects in the 530 implementation:
  (1) **Envelope-aware noise re-evaluation defect (primary):** on `read_3x` of attempt 2 the base
  cell's recorded noise status was `rejected` because the 510 scenario computes its A/A probe with
  the runner's 5% rule (`aa_median_drift_fraction: 0.050634`, busy 0.005; candidate stable A/A
  3.36%), and `performance_regression.re_evaluate_noise` honours a recorded rejection as a
  rejection — so the approved `pr_bounded` envelope threshold 15% (`PERF-R19`/`PERF-R20`, Tech Lead
  design under the Product Owner regression-detection requirement) never takes effect on such
  cells. Under 15% the comparison is permitted: shape medians +1.36% (`full_dashboard`) / +5.79%
  (`options_only`) within +10%, p95 +1.14% / −5.17% reported only (not gating), no counter
  exceeded, publication stages advisory, and `baseline_1x` already PASS (medians −1.87% / −0.40%,
  p95 −4.5% / −6.2%, noise stable base A/A 0.64% / candidate 2.11%). (2) **Transient stack retry
  budget per comparison attempt (secondary):** attempt 1 showed the base-arm automatic
  `stack:up_app` retry succeeded (`harness_retry` attempted true, outcome succeeded,
  remaining_wall_seconds 732.848, `transient_stack_up_app_health`), the comparison ran and the
  bounded confirmation rerun started; in that second attempt the base arm hit the transient stack
  flake again, but the retry allowance was already consumed at the job level (`retried_arms` is
  created once before the confirmation-attempt loop), so the second transient was refused
  (`retry_limit_reached`) → `runner_failed`. Documentation-only note: the 530 stack-up diagnostics
  live in the measured origin's scenario; the base arm runs the base revision (which predates
  them), so base-arm stack failures cannot show them until the base includes the scenario change
  (after merge); the candidate side and the retry cover the lane. Finding id:
  `R516-PR-LANE-EVIDENCE-03`.
- **Disposition and new member.** The finding is a defect in the 530 implementation, not a new
  policy ruling; closed 530 cannot be reopened, so closed 530 is cited by new member **531**
  (`.ai/tasks/todo/531-re-evaluate-pr-lane-noise-and-reset-transient-stack-retry-per-attempt.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: ['530']`,
  `batch_parent: '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`,
  `source_findings: [R516-PR-LANE-EVIDENCE-03]`), with closed 515/526/527/528/529 cited for the
  comparison-module lineage. 531 performs the one bounded fix in
  `.ai/tools/performance_regression.py`: (1) for the bounded PR envelope (effective threshold !=
  the runner/qualification 5% rule) `re_evaluate_noise` re-evaluates the raw cell noise components
  (`_cell_noise_evidence`: A/A median drift and host duty-cycle drift) against the declared
  envelope threshold instead of honouring the scenario's recorded 5%-rule rejection status; the
  reference comparison semantics stay unchanged (`_reference_noise_permitted_by_reference` as it
  is: the protected reference's recorded status / `comparison_permitted: false` still makes the
  fixed-reference comparison advisory under 528/`PERF-R18`); non-PR envelopes keep the 5% rule
  (recorded rejection equals the rule there); raw drift above 15% on `pr_bounded` is still
  rejected → inconclusive → no-pass with the existing bounded confirmation rerun; recorded
  `unavailable`/missing noise evidence stays fail-closed; the effective threshold/source stay in
  `noise.rule`/policy/summary and the re-evaluation basis is recorded for auditability; no
  toggle/flag/argument/env/constant; (2) `execute_comparison` resets the per-arm transient
  `stack:up_app` retry allowance for each comparison attempt in the bounded PR envelope
  (`retried_arms` scoped per attempt; still at most 1 retry per arm per attempt; wall budget
  `max_wall_seconds` 900 s unchanged and never extended or reset; retry only the transient
  `stack:up_app` harness health class via `TRANSIENT_STACK_HEALTH_FAILURE_MARKER` /
  `_transient_stack_health_identified`; never correctness/regression/invalid-reference/
  missing-evidence/deterministic-guard/usage/blocked or other failures;
  `first_stage_approved` keeps single-invocation-per-arm), and the report records every retry
  event per attempt/arm (a bounded `records` list/count inside the typed `harness_retry` object,
  attempt, arm, reason/transient reason, attempted, performed/skipped, outcome, remaining budget,
  unchanged `max_wall_seconds`) instead of one overwritten record, surfaced in the printed
  summary/failure path with verdict rules and exit mapping unchanged; (3) `docs/06-backend/
  testing.md` records the corrected noise re-evaluation wording, the per-attempt retry allowance
  and records, and the honest base-arm stack-up diagnostics limitation (documentation only; the
  scenario is not changed). Tests extend `tests/test_performance_regression.py` with positive and
  negative controls (attempt-2-like data admitted with matched PASS exit 0 and the fixed-reference
  advisory; >15% rejected exit 2; recorded unavailable/missing fail-closed; non-PR 5% and reference
  semantics unchanged; a second transient on the confirmation rerun retried once per arm per
  attempt within the unchanged wall budget with per-attempt/arm records; no retry for other
  failure classes on any attempt), with pre-fix tests deliberately updated (at minimum
  `test_noisy_environment_over_five_percent_is_inconclusive_not_regression`,
  `test_recorded_noise_rejection_is_honoured_even_with_stable_evidence` and the retry tests that
  pin the job-level allowance) and enumerated in closure evidence. No threshold, pin, limit,
  protected reference, manifest, tool configuration, workflow, CI wiring or
  `qualification_runner.py` change; no new dependency; no code toggle; no decision-register row
  appended (bug fixes to `PERF-R20`'s implementation, not new policy; `PERF-R18`/`PERF-R19`/
  `PERF-R20` rows untouched).
- **Edges and unchanged records.** `530 -> 531` is added (the only prerequisite: 531 modifies the
  comparison module and test file delivered through 515 → 526 → 527 → 528 → 529 → 530; 516's hosted
  acceptance `R513-HOSTED-ACTIONS` is a separate acceptance prerequisite, not a dispatch block).
  518 is amended to add `531` to `verifies` and `depends_on` (prior lists kept verbatim in its
  `amendments`; executor, criteria, steps and evidence unchanged). Closed
  513/514/515/517/525/526/527/528/529/530 records, 516 and 522 fields, all statuses, milestone
  state, the earlier decisions (`PERF-R18` bounded fixed-reference exception; `PERF-R19`/`PERF-R20`
  Tech Lead design decisions — 15% PR-lane threshold, median-gated timing, publication advisory,
  memory 32 MiB floor, sound floors, bounded auto-retry; the 5% rule for
  reference/qualification/first-stage) and the batch constraints are untouched; nothing is
  reopened; all active regression checks stay enabled. 531 is a member of batch 512 and is
  verified by 518 under the batch's existing independent-validator rule.
- **Evidence for closure.** Hosted run 51055443359 attempt 1 (artifact 17546118530) and attempt 2
  (artifact 17548504220) evidence cited above; report excerpts for attempt-2-like data showing the
  recorded-rejected base cell re-evaluated from the raw components at 15% → matched cell `pass` →
  overall matched `pass` exit 0 with the fixed-reference section `inconclusive` advisory
  (`gating: false`); >15% still rejected inconclusive exit 2; recorded unavailable/missing
  fail-closed; non-PR envelope still rejecting > 5%; retry controls showing a retry on attempt 1
  and a second retry on the confirmation rerun for the arm (per-attempt/arm records, 900 s wall
  budget unchanged), a second failure failing typed with the retry recorded, budget-skip marker,
  and no retry for other failure classes on any attempt; `find_sanitization_problems == []`;
  `uv run --no-sync pytest -q --no-cov tests/test_performance_regression.py`,
  `.\Makefile.ps1 static-quality`, `.\Makefile.ps1 test-fast`, scoped ruff check/format and
  `uv run --no-sync mypy .ai/tools/performance_regression.py` passing; diff limited to
  `.ai/tools/performance_regression.py`, `tests/test_performance_regression.py` and
  `docs/06-backend/testing.md`.

## EXTEND — 2026-12-22 (pre-existing hosted CI remediations F1/F2/F3; observed HEAD 02923fee)

- **State and evidence.** Observed HEAD `02923feefe0fb99e874da70c10ccaefa7c9d7b19` (working tree
  clean); `516` closed done at `02923fee` with hosted control evidence on PR #1 run 51073570970
  (attempt 2; `ci-assurance-static` job 157725179774 success, `ci-assurance-performance` job
  157725176149 success, artifact `assurance-performance-51073570970-2` id 17557039384, verdict
  pass with fixed reference advisory). Ruleset `in-required-ci` (id 30135882, active)
  requires both new handles and the six pre-existing handles. The remaining four red checks
  are pre-existing defects of the existing jobs, first exercised on hosted because `ci.yml`
  never ran before PR #1 and reproducible from base logic/environment; because the ruleset
  requires all eight handles they block a green PR. Source:
  `.ai/tmp/batch-512/finding-pre-existing-ci.md`. The batch constraints stand (no new
  dependency/service without justification; a pinned tool download with checksum is
  acceptable CI toolchain pinning for F2; no weakening of existing checks); 516's six
  preserved handles/triggers/permissions/assurance jobs, the `in-required-ci` facts and the
  Product Owner requirement that all required gates be green and honest are not reopened.
- **F1 — `R516-PREEXISTING-PLANNING-GRAPH-TESTS-01`.** Hosted `ci-backend-tests` job
  157725175956 attempt 2, step "Backend test suite (test-all)" failed
  `2 failed, 6073 passed, 216 skipped, 1 deselected`: failures
  `tests/test_planning_graph.py::test_live_graph_findings_are_derived_from_the_corpus` and
  `::test_the_derived_expectation_cannot_tolerate_a_missing_finding`. Local repro
  `uv run --no-sync pytest -q --no-cov tests/test_planning_graph.py -k "live_graph_findings or
  cannot_tolerate"` fails because the engine publishes exactly two triples `_derived_findings`
  omits: `('continuity', 'OBJ-032', '')` and `('continuity', 'OBJ-033', '')` — active
  objectives whose stored `planned_stage` continuation has `trigger: "505"` met (505
  delivered/closed), so `planning_graph.trigger_met` and `_objective_findings` publish the
  stale-placeholder warning; the `_derived_findings` docstring explicitly anticipates "a stale
  planned stage, an overdue deferral - adds that rule here when the corpus first exercises
  it". New member **532**
  (`.ai/tasks/todo/532-derive-live-planning-graph-findings-for-stale-stages-and-overdue-continuations.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: []`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R516-PREEXISTING-PLANNING-GRAPH-TESTS-01]`) extends `_derived_findings` in
  `tests/test_planning_graph.py` to derive every class the live corpus publishes per the
  engine's designed semantics from authoritative corpus facts (stale planned-stage trigger
  met, overdue stored continuation due date, deferred objective `review_by` elapsed, plus the
  existing dependency/milestone/continuity classes), keeping the equality assertion and the
  missing-finding control and adding no filter/suppression or hardcoded subject ids/counts.
  Test-only: engine `planning_graph.py`, objectives ledger, roadmap registry, milestones and
  live corpus are unchanged; the stale planned-stage warnings remain visible (never FAIL),
  and a genuinely stale corpus state that needs a planning repair would be reported rather
  than hidden.
- **F2 — `R516-PREEXISTING-CI-COMPOSE-VERSION-02`.** Hosted `ci-config` job 157725175341
  step "Render the deployment configuration (synthetic inputs)" failed
  `docker compose config exited 1; no rendered document was produced`; `ci-static-and-frontend`
  job 157725175779 steps "Build the checked-out tools image"/"Backend type check" failed
  `validating .../docker/docker-compose.override.yml: services.frontend.develop.watch.0
  additional properties 'initial_sync' not allowed`. Hosted runner Compose is v2.38.2; the
  repository documents/requires Compose v5.8.1 features (`docs/11-guides/docker.md`,
  `docs/11-guides/worktree-development.md`, `Makefile.ps1` comments; local v5.8.1 accepts
  `initial_sync`). The dev override's `services.frontend.develop.watch.*.initial_sync: true`
  is documented dev Compose Watch behaviour (MAINT-03/110 design) and must not be removed
  without design justification. New member **533**
  (`.ai/tasks/todo/533-pin-checksum-verified-docker-compose-release-in-pr-ci.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: ['516']`,
  `batch_parent: '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`,
  `source_findings: [R516-PREEXISTING-CI-COMPOSE-VERSION-02]`, citing closed 516 for the
  workflow/test lineage) first verifies read-only that the official Docker Compose v5.8.1
  Linux x86-64 release asset and published SHA-256 exist, then pins version + checksum in
  `.github/workflows/ci.yml` and installs/verifies it before the first compose invocation in
  every Linux PR job that invokes `docker compose` (`ci-static-and-frontend`,
  `ci-backend-tests`, `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`,
  `ci-assurance-performance`), failing closed on any download/checksum/version mismatch; it
  preserves the six existing handles, both 516 assurance handles, `pull_request` +
  `workflow_dispatch`, `contents: read`, concurrency, action SHA pins and all required gates
  (no new workflow file, no `paths:` filter, no job-level `if` skip, no new Actions
  dependency); `tests/test_ci_assurance_workflow.py` is deliberately updated for the pin's
  contract and legitimate step shape only, and `docs/11-guides/docker.md` records the CI pin
  and aligns prerequisite wording. `docker/docker-compose.override.yml` and `initial_sync`
  stay unchanged.
- **F3 — `R516-PREEXISTING-NGINX-EXEC-BIT-03`.** Hosted `ci-deployable-images` job
  157725175851 step "Render the edge configuration and run nginx -t" failed
  `exec: "/etc/nginx/entrypoint-render.sh": permission denied` (exit code 126);
  `git ls-files -s docker/nginx/entrypoint-render.sh` shows `100644`, so a Linux checkout's
  bind mount keeps 0644 and cannot exec the entrypoint. New member **534**
  (`.ai/tasks/todo/534-make-nginx-render-entrypoint-executable-in-the-repository.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: []`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R516-PREEXISTING-NGINX-EXEC-BIT-03]`) marks `docker/nginx/entrypoint-render.sh` executable
  as git mode `100755` (content/LF unchanged), optionally adds an additive
  `COPY --chmod=755 docker/nginx/entrypoint-render.sh /etc/nginx/entrypoint-render.sh` in
  the `frontend-nginx` stage without changing compose mounts (never a substitute for the git
  mode), and adds a cheap platform-independent guard test asserting git index mode `100755`
  (and the Dockerfile `--chmod=755` if included) without requiring a Docker daemon; existing
  nginx/edge/read-only-root/tmpfs contracts stay unchanged.
- **Edges and unchanged records.** Only new task dependency edge: `516 -> 533` (516 closed
  done at `02923fee`; 532 and 534 have no prerequisites). 518 is amended to add `532`, `533`
  and `534` to `verifies` and `depends_on` (original lists kept verbatim in its `amendments`
  `superseded`; executor, criteria, steps, evidence, tests_to_run and documentation_impact
  unchanged). Closed 513/514/515/516/517/525/526/527/528/529/530/531 records, 522 fields, all
  statuses and milestone state are not edited; nothing is reopened. The 528 re-entry
  obligation (Tech Lead; Product Owner authorization) and `R513-HOSTED-ACTIONS` (Product
  Owner; the only open ruling or action) remain as recorded.
- **Documentation obligations and evidence for closure.** Task 533 updates
  `docs/11-guides/docker.md` under the objective's documentation obligation; 532 and 534
  declare evidenced `no_impact_reason` (test-only derivation; restored executable mode).
  Evidence: the hosted job/run identities above; local F1 before/after
  `uv run --no-sync pytest -q --no-cov tests/test_planning_graph.py` showing equality now
  includes the stale planned-stage findings with the missing-finding control still failing on
  a dropped triple; F2 read-only official asset/checksum verification, workflow diff with
  checksum verification/exact `docker compose version` assertion in every compose-invoking
  job, `uv run --no-sync pytest -q --no-cov tests/test_ci_assurance_workflow.py`,
  `.\Makefile.ps1 roadmap-check`, `.\Makefile.ps1 config-check --offline`; F3
  `git ls-files -s`/committed tree mode `100755`, unit guard without Docker,
  `tests/test_nginx_edge_listener.py`, `tests/test_docker_build_efficiency.py` and
  `.\Makefile.ps1 static-quality` passing; hosted green re-run evidence for all three through
  521 once the Product Owner acts on `R513-HOSTED-ACTIONS` is recorded by 518 and is never
  assumed.

## EXTEND — 2026-12-22 (R533-TL-REVIEW-PLUGIN-DIR-01 Compose install plugin directory; observed HEAD 9d560145)

- **Finding.** Tech Lead review of closed task 533 (commit
  `9d5601455895f799b466e005e0b7bc0f56b2a835`, working tree clean) before the Product Owner pushes
  the branch (`.ai/tmp/batch-512/finding-533-plugin-dir.md`): the six identical `Install the
  checksum-verified Docker Compose release` steps in `.github/workflows/ci.yml`
  (`ci-static-and-frontend`, `ci-backend-tests`, `ci-postgresql18-parity`, `ci-config`,
  `ci-deployable-images`, `ci-assurance-performance`) compute
  `plugin_dir="${DOCKER_CONFIG:-${HOME}/.docker}/cli-plugins"`,
  `plugin="${plugin_dir}/docker-compose"` and
  `asset_url="https://github.com/docker/compose/releases/download/v${COMPOSE_VERSION}/docker-compose-linux-x86_64"`,
  then run `curl --fail --location --silent --show-error --retry 3 --output "${plugin}.download"
  "${asset_url}"` without ever creating `${plugin_dir}`. On a fresh GitHub-hosted `ubuntu-24.04`
  runner the user CLI plugin directory `~/.docker/cli-plugins` is not guaranteed to exist (the
  runner ships Compose as a system plugin under `/usr/libexec/docker/cli-plugins`), so `curl
  --output` fails with "Failed to create the file ... No such file or directory", the step exits
  1 via the fail-closed branch and all six compose-invoking jobs fail before any test runs on
  PR #1. The fail-closed behaviour is correct; the missing directory creation is the defect. The
  contract test `test_compose_invoking_jobs_install_and_verify_the_pinned_release_before_compose`
  in `tests/test_ci_assurance_workflow.py` pins the install step's run body but does not assert
  the directory creation, so the omission passed the suite. Finding id:
  `R533-TL-REVIEW-PLUGIN-DIR-01`.
- **Disposition and new member.** Closed 533 cannot be reopened or edited, so it is cited by
  new member **535**
  (`.ai/tasks/todo/535-create-the-docker-cli-plugin-directory-before-the-compose-download.yaml`,
  implementation, DeepSeek, priority high, risk low, `depends_on: ['533']`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R533-TL-REVIEW-PLUGIN-DIR-01]`, `source_reference` this plan, `source_section: CI
  integration`). 535 runs `mkdir -p "${plugin_dir}"` before the `curl` download in every one of
  the six install steps (failing closed under `set -euo pipefail`), keeping the official
  v5.8.1 release URL, the `sha256sum` comparison against `${COMPOSE_LINUX_X86_64_SHA256}`
  (`cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359`), the `chmod 0755`/`mv -f`
  user-plugin install, the exact `Docker Compose version v${COMPOSE_VERSION}` assertion and every
  fail-closed `exit 1` branch unchanged, and extends the contract assertion in
  `tests/test_ci_assurance_workflow.py` to require the directory creation before the download in
  every compose-invoking job (positive, semantic command-plus-ordering assertion; no existing
  assertion deleted or weakened). Code/test-only fix: all six handles, triggers, permissions,
  concurrency, action pins, constants, the two 516 assurance handles, `ci-assurance-static`/
  `ci-host-contracts` and `docker/docker-compose.override.yml` stay unchanged; 535 declares an
  evidenced `no_impact_reason` (`docs/11-guides/docker.md` already records the CI pin and
  `~/.docker/cli-plugins`; no docs change expected). No new workflow file, no new external
  Actions dependency, no tool added.
- **Edges and unchanged records.** `533 -> 535` is added (the only prerequisite: 535 edits the
  install steps and contract test delivered by closed 533 at `9d560145`). 518 is amended to add
  `535` to `verifies` and `depends_on` (prior lists kept verbatim in its `amendments`; executor,
  criteria, steps, evidence and `tests_to_run` unchanged). The approved decisions stand and are not
  reopened: the pinned official v5.8.1 digest, user plugin precedence, fail-closed handling, no
  new external Actions dependency, no new workflow file, and the batch 512 constraints. Closed
  513/514/515/516/517/525/526/527/528/529/530/531/532/533/534 records, 522 fields, all statuses
  and milestone state are not edited; nothing is reopened. `R513-HOSTED-ACTIONS` (Product Owner)
  and the 528 re-entry obligation (Tech Lead) remain as recorded.
- **Evidence for closure.** The finding record and `git show 9d560145 -- .github/workflows/ci.yml
  tests/test_ci_assurance_workflow.py`; the workflow diff adding `mkdir -p "${plugin_dir}"`
  before the download in the six install steps with checksum/version/fail-closed branches
  unchanged; `uv run --no-sync pytest -q --no-cov tests/test_ci_assurance_workflow.py` passing
  with the extended contract and every prior contract, a negative control (directory creation
  removed or moved after the download) failing the contract test, workflow YAML `yaml.safe_load`
  parsing, `.\Makefile.ps1 roadmap-check`, `.\Makefile.ps1 config-check --offline` and scoped
  ruff check/format passing; diff limited to `.github/workflows/ci.yml`,
  `tests/test_ci_assurance_workflow.py` plus the task record move and re-rendered roadmap.
  Hosted green re-run evidence for the six compose-invoking jobs via 521 stays with the Product
  Owner's `R513-HOSTED-ACTIONS` action and is recorded by 518, never assumed.

## EXTEND — 2026-12-22 (four Tech Lead review findings from hosted PR #1 run 51108263066; observed HEAD 9529416e)

- **State and evidence.** Observed HEAD `9529416ebb86caee5562278a7dcc1b7c98f93456` (working tree
  clean); hosted PR #1 run 51108263066 (head `9529416e`, base `4cec23eb`, merge
  `6de6376b7198e6f90e01259a7a0bd8d8948cb123`). Passing: `ci-assurance-static`, `ci-config`,
  `ci-static-and-frontend`, `ci-postgresql18-parity`, `ci-host-contracts`. Failing required jobs:
  `ci-assurance-performance` job 157821397396 (`regression_boundary_exceeded`), `ci-backend-tests`
  job 157821397916 (`test_external_cancellation_is_not_settled` and
  `test_tracked_entrypoint_mode_is_executable_in_git`), `ci-deployable-images` job 157821398019
  (smoke migrate exit 1). Findings in `.ai/tmp/batch-512/finding-run-51108263066.md`; research
  `.ai/tmp/batch-512/research-cancellation-flake.md` and
  `.ai/tmp/batch-512/research-perf-gate-noise.md`; failing/passing reports
  `.ai/tmp/run-51108263066/artifact/report.json` and
  `.ai/tmp/run-51073570970/a2/out/report.json`. 522's implementation landed at `9529416e` and it
  stays open pending its `R513-HOSTED-ACTIONS` acceptance prerequisite; 518 open; closed members
  513-535.
- **F1 — `R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01` (rework of closed 534).** Hosted
  `ci-backend-tests`: `tests/test_nginx_edge_listener.py::test_tracked_entrypoint_mode_is_executable_in_git`
  fails `git ls-files -s -- docker/nginx/entrypoint-render.sh` exit 128 in `/app` inside the
  `test-app` container because `docker/docker-compose.test.yml` does not mount `.git` and
  `.dockerignore` excludes it; closed 534's guarded mode contract (`100755`, Dockerfile
  `--chmod=755`) is correct, the test's access path is wrong for the containerized lane. Tech
  Lead design ruling (approved, may not be reopened): do NOT mount `.git` into the test container
  (it would change other git-dependent tests, e.g. the `tests/test_config.py` git check-ignore
  test that currently skip without `.git`); make the guard platform-aware in
  `tests/test_nginx_edge_listener.py` only — POSIX asserts the executable filesystem mode (exec
  bits) of the checkout/mounted `docker/nginx/entrypoint-render.sh` (a Linux checkout preserves
  git mode `100755` and compose mounts `../docker:/app/docker`), Windows (`os.name == 'nt'`)
  asserts the git index mode `100755` via `git ls-files -s`; keep the Dockerfile
  `COPY --chmod=755` assertion. Preserve the entrypoint mode/content and the Dockerfile. New
  member **536** (`.ai/tasks/todo/536-make-the-nginx-entrypoint-mode-guard-platform-aware.yaml`,
  implementation, DeepSeek, priority low, risk medium, `depends_on: ['534']`, `batch_parent:
  '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01]`; evidenced `no_impact_reason`).
- **F2 — `R536-TL-REVIEW-SMOKE-ENV-02`.** Hosted `ci-deployable-images` "Smoke the disposable
  production stack": `migrate` exits 1; locally reproduced with the synthetic env and production
  compose — `.github/workflows/ci.yml` writes `ADMIN_USERNAME=ci-smoke-operator`, rejected by the
  settings email validation (`is_valid_email_address`; `ci-smoke-operator@ci-smoke.example` is
  accepted, `.invalid`/`.test` domains rejected); the clean checkout also lacks the gitignored
  `docker/secrets/redis.conf` and `docker/secrets/redis_password`, so Compose creates
  directories, Redis starts WITHOUT `requirepass`, and `REDIS__PASSWORD_FILE` resolves to a
  directory (warning) — the smoke does not exercise the production-authenticated Redis path. New
  member **537**
  (`.ai/tasks/todo/537-repair-the-disposable-production-stack-smoke-environment.yaml`,
  implementation, DeepSeek, priority medium, risk high, `depends_on: ['516']`, `batch_parent:
  '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R536-TL-REVIEW-SMOKE-ENV-02]`): sets a valid email `ADMIN_USERNAME`; generates throwaway
  per-run equal Redis auth material exactly as production compose expects
  (`docker/secrets/redis_password` raw secret and `docker/secrets/redis.conf` with `dir /data`
  and `requirepass <secret>`, never printed/logged/committed; the checkout is disposable and the
  files are gitignored) so Redis is authenticated and the app reads `REDIS__PASSWORD_FILE`; adds
  bounded sanitized `docker compose logs` tail diagnostics on smoke failure; verifies the whole
  smoke step locally against production-target images built from the candidate revision with
  the exact synthetic env/override and TLS certs (`migrate` exit 0, app/nginx healthy,
  TLS/redirect/health probes work); fixes any additional pre-existing smoke-env defect only if
  needed for the step to pass honestly; never weakens production compose, image pins, probes or
  gates. Updates `tests/test_ci_assurance_workflow.py` only if it pins the step shape; evidenced
  `no_impact_reason` (docs already record the valid-email `ADMIN_USERNAME` and the
  `redis_password`/`redis.conf` contract).
- **F3 — `R536-TL-REVIEW-CANCELLATION-CLASS-03`.** `tests/dashboard_packages/test_batch_publication.py::test_external_cancellation_is_not_settled`
  intermittently failed (`State.FAILED` committed while `CancelledError` propagated), passed at
  `ff4f1b7c` on identical source. Research found a real pre-existing production
  misclassification in `src/mkobi/workers/ingestion_batch_worker.py` (`external_cancel` is
  False when a `CancelledError` overlaps an expired `asyncio.Timeout` scope because
  `scope.expired()` is true in `EXPIRING`/`EXPIRED` and an overlapping external cancel prevents
  CPython 3.12 `Timeout` converting to `TimeoutError`; the handler then takes the relaxed
  `settle_deadline_failure` branch and commits `FAILED`, then re-raises `CancelledError`) plus a
  structurally flaky test (the row-lock-contending `UPDATE` makes `task.cancel()` always follow
  the worker's 60 s deadline). Tech Lead ruling: treat an external `CancelledError` as external
  regardless of `scope.expired()` (the owned scope expiry converts to `TimeoutError`),
  preserving owned-deadline settlement and live-lease `repo.fail` behaviour; verify the
  documented invariant "an external cancellation is never the deadline"; rewrite the test
  deterministically (comfortably larger `job_timeout_seconds` e.g. 300, event-gated writer
  instead of `sleep(60)`, remove the row-lock-contending `UPDATE`, wait/poll via a separate
  read-only session for committed lease expiry, then cancel -> `CancelledError` and
  `State.PREPARING`); add a deterministic positive/negative overlap control; keep existing
  deadline-failure tests passing unchanged. New member **538**
  (`.ai/tasks/todo/538-classify-external-cancellation-and-make-batch-cancellation-test-deterministic.yaml`,
  implementation, DeepSeek, priority medium, risk high, `depends_on: []`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R536-TL-REVIEW-CANCELLATION-CLASS-03]`; evidenced `no_impact_reason`).
- **F4 — `R536-TL-REVIEW-PR-GATE-CROSSARM-04`.** Hosted `ci-assurance-performance` returned a
  false `regression_boundary_exceeded` on runtime-identical code (run 51073570970 at `ff4f1b7c`
  passed; run 51108263066 at `9529416e` failed; `src/` and `.ai/tools/` byte-identical; only
  Dockerfile/nginx-mode/workflow/docs/tests changed); sequential whole arms on a shared runner
  with cross-arm host speed shift, within-arm A/A drift and duty-cycle probe structurally blind
  to it. Tech Lead design ruling (approved, may not be reopened): counterbalanced bounded
  confirmation on `pr_bounded` for the matched-base comparison only — attempt 1 unchanged;
  attempt 2 triggered only on matched-boundary regression (shape median and/or gated counter)
  with noise stable, all hard checks passing, and the remaining 900 s PR gate wall budget able to
  cover attempt-1 elapsed plus a small safety margin; never more than two attempts total and one
  rerun kind per run; attempt 2 runs reversed arm order (candidate then base); shape regression
  confirmed only when `combined_ratio = sqrt((1+r1)*(1+r2))` exceeds the unchanged strict +10 %
  boundary, else the single-attempt exceedance is rescinded and recorded; p95 reported only;
  gated counters confirmed only when the same counter exceeds its unchanged boundary in BOTH
  attempts; confirmed regression -> `regression` exit 1; all attempt-1 exceedances rescinded
  with both attempts valid and hard checks passing -> `pass` exit 0 with the confirmation
  recorded; attempt 2 invalid/noise-rejected/unavailable/missing-evidence/environment-drift/
  invalid-routing/budget-insufficient or any hard-check failure -> no-pass (inconclusive exit 2)
  typed, never a pass; typed bounded sanitized confirmation record preserving
  `confirmation_rerun`; report-only non-gating arm order, attempt elapsed wall time and small
  host-side throughput probe; scenario module unchanged (executes from each arm's origin
  revision); unchanged +10 % boundary, 15 % `pr_bounded` noise threshold, 5 %
  reference/qualification rule, CPU 5 pp floor, memory 32 MiB floor, relative-only counters,
  publication advisory, `PERF-R18` and gating state, `first_stage_approved`, routing/envelope/
  no-pass rules, workflow handles/triggers/permissions/action pins/retention, no new dependency
  or service; active regression checks stay enabled; no threshold from the available baseline.
  New member **539**
  (`.ai/tasks/todo/539-counterbalance-the-pr-lane-matched-base-performance-confirmation.yaml`,
  implementation, DeepSeek, priority high, risk high, `depends_on: ['515']`, `batch_parent:
  '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`, `source_findings:
  [R536-TL-REVIEW-PR-GATE-CROSSARM-04]`): implementation in
  `.ai/tools/performance_regression.py` (and `.ai/tools/qualification_runner.py` only for the
  report-only host probe), tests in `tests/test_performance_regression.py` (and
  `tests/test_qualification_runner.py` only if the runner changes), `docs/06-backend/testing.md`
  and a NEW appended decision-register row (expected `PERF-R22`); out of scope: `ci.yml`/
  timeout, scenario/fixture, protected reference, thresholds/noise rule/floors, qualification
  runner 5 % semantics, the earlier 15 % calibration and PO decisions.
- **Edges and unchanged records.** Added task edges: `534 -> 536`, `516 -> 537`, `515 -> 539`
  (538 has no prerequisites). 518 is amended to add 536, 537, 538 and 539 to `verifies` and
  `depends_on` (original lists kept verbatim in its `amendments` `superseded`; executor,
  criteria, steps and evidence unchanged). Approved decisions stand and are not reopened: the
  batch 512 constraints (no new dependency/service without justification; pinned tool downloads
  ok; no gate weakening; production code is king; test-only platform guard per F1;
  `R513-HOSTED-ACTIONS` remains the Product Owner action via 521; agents never push/dispatch);
  the Tech Lead rulings above; closed 513-535 records and open 522/518 requirement fields are
  not edited; no status or milestone state changed; nothing reopened.
- **Documentation obligations and evidence for closure.** 536, 537 and 538 declare evidenced
  `no_impact_reason` (test-only platform guard; CI-only synthetic smoke env aligned with already
  documented behaviour; internal failure-classification correction matching its documented
  invariant). 539 updates `docs/06-backend/testing.md` and appends one `PERF-R22` decision-register
  row under the objective's documentation obligation. Evidence: the hosted job/run identities
  above; local F1 before/after guard runs and the recorded container-path expectation; F2 full
  local smoke run (`migrate` exit 0, authenticated Redis, TLS/redirect/health probes) and
  `tests/test_ci_assurance_workflow.py`; F3 deterministic cancellation test and overlap control
  with the existing deadline tests unchanged; F4 positive/negative confirmation controls, exact
  boundary, counters both-attempt rule, no-pass and budget controls, sanitized report; scoped
  ruff/static-quality/test-fast; hosted green re-run evidence for all four through 521 once the
  Product Owner acts on `R513-HOSTED-ACTIONS`, recorded by 518 and never assumed.

## Tools and gate design

513 inventories and pilots current checks before comparing off-the-shelf tools. Evaluate actual coverage, runtime,
false positives, deployment/CI coupling, cost, maintenance, integration, and whether a tool adds anything beyond
existing lint, tests, Template Compliance, options benchmark and load_profile. Select only justified capabilities.
No new dependency/service, runner expense or unapproved policy threshold by assumption.

**513 outcome:** extend the existing pure-AST pytest census (direct-only backend layer rules, dead-module,
zero-reference-symbol and `tomllib`+AST declared-dependency census), registry-parameterized Template Compliance
and the Vitest layering test; one committed exception manifest with owner/rationale/re-entry and a shrink-only
ratchet; PO-approved pinned frontend devDependencies `knip 6.57.0` (files/dependencies/devDependencies blocking;
exports/types advisory or reviewed; generated API ignored) and `jscpd 5.4.4` (20 lines / 100 tokens, generated
and test paths excluded, 3 reviewed baseline clone pairs). Rejected on the measured comparison: `import-linter
2.18`, `vulture 2.16`, `deptry 0.25.1`, `pylint duplicate-code` and custom ESLint layer rules. One canonical
callable entry point per gate family; 516 owns `Makefile.ps1`/`ci.yml` wiring and the `static-quality` host
target. The root `package.json`/`package-lock.json` toolchain is **retained unchanged** by the tech-lead
decision of 2026-12-21 (`R513-ROOT-NODE-TOOLCHAIN` resolved): `ts-morph`, `ts-node`, `tsx`, `js-yaml`,
`typescript` and `@types/*` are unexercised, no adopted gate scans the repository root (knip is scoped to
`frontend/`), it is excluded from 514's dead-dependency scope, no exception entry is added, and it is
revisited only if a future gate adopts the root toolchain.

## Architecture and quality gates

514 turns enforceable architecture rules into fast deterministic fitness functions and quality checks from existing
tools, including cross-template compliance, layering, single-pass, query count, draft zero read/render, declared
dependencies, parity, resource bounds, dead/duplicate new code and owned exceptions. Every new regression finding
should gain a permanent guard whenever feasible. Prove negative controls, not merely test presence.

514 also fixes host collectability of `tests/test_api_layering.py` (resolve routes from `Path(__file__)`, import
no `mkobi`), adds the pure-AST `tests/test_architecture_hygiene.py`, dedupes the forbidden-package tuple and
shared-preparation leaf guard between `test_resource_contracts.py` and the `test_template_compliance.py` owner,
records the reviewed baseline signals in `tests/fixtures/static_quality_exceptions.json`, and keeps the existing
Vitest layering test with pure negative fixtures. `files` ownership includes `frontend/package.json`,
`frontend/package-lock.json`, `frontend/knip.json` and `frontend/.jscpd.json`.

## Performance regression gate

515 uses the protected approved reference and matched base/candidate comparisons for regression detection and
calibration. Report absolute existing target violations independently, and reject real performance/resource
regressions or missing required evidence. Existing reference and measurements are used, not rewritten to make a gate green. Separate
structural counters, bounded API-first PR cases, heavier scale/capacity campaigns only within a
separately PO-authorized envelope, and rendered evidence where needed.

515 owns the comparison/regression module `.ai/tools/performance_regression.py` and the event-neutral callable
entry point in `.ai/tools/qualification_runner.py`, consuming the 510 reference/manifest/scenario/fixture (never
building on `load_profile.py`). Required mechanics from 513 §6: immutable reference identity plus committed digest
pin and fail-closed `invalid_reference`; two independent verdicts (`regression_verdict` vs `target_verdict`);
matched base/candidate on comparable isolated hardware plus fixed-reference cumulative comparison; unchanged 5%
noise-rejection rule; +10% slowdown = regression on a noise-stable comparison; inconclusive → at most one bounded
confirmation rerun within budget → no-pass; conservative routing output (`runtime_required`,
`runtime_skip_non_impact`, `invalid_routing`) with empty/unknown/shared scope escalating to all bounded relevant
scenarios; 15-minute bounded read/options PR envelope, scratch ≤3 GiB, 7-day sanitized artifact retention; never
rewrite, regenerate or ratchet the reference. The fixed-reference gating rule for the initial
noise-rejected reference carries the Product Owner bounded exception of 2026-12-21 (member 528; see the
EXTEND entry above): the fixed-reference comparison is advisory and non-gating while the reference does
not permit comparison, and becomes gating again automatically once the reseeded reference permits it.
The Product Owner PR-lane evidence calibration of 2026-12-22 (member 529; see the EXTEND entry above)
governs the three PR-lane boundaries from here: CPU-percent resource counters
(`resource_peaks.<service>.peak_cpu_percent`) exceed only when BOTH the +10 % relative boundary and an
absolute increase greater than 5.0 percentage points hold, while every other counter keeps the
relative-only +10 % boundary; the shape regression verdict follows the median delta at the unchanged
+10 % boundary with p95 reported and the absolute 200 ms p95 target verdict separate and computed from
p95; the noise-rejection threshold is envelope-aware, 10 % on the `pr_bounded` envelope only and 5 % on
every other envelope and in the runner/reference qualification rule, with the effective threshold and
source recorded in `noise.rule` and the effective thresholds reported in the policy block. All active
correctness/regression checks, the 528 exception and the no-pass rules stay enabled; the 5 % rule and the
+10 % boundary elsewhere are unchanged and are not reopened.
The Tech Lead design calibrations of 2026-12-22 taken under the Product Owner regression-detection
requirement (member 530; see the EXTEND entry above; `PERF-R20`; attribution corrected from "Product
Owner decision" — regression-gate design, statistics and thresholds are the Tech Lead's
responsibility, the Product Owner owns the requirement, and the User confirmed the Tech Lead's
recommendations; the recorded pack-5 values are Tech Lead design decisions too) then refine three
PR-lane boundaries, add one diagnostic surface and D5 (bounded automatic harness retry) without
reopening the earlier decisions: single-observation publication stage timings on `pr_bounded`
remain reported unchanged but are advisory/non-gating (multi-observation shape medians, counters,
correctness and cleanup still gate; `first_stage_approved` keeps its publication gating under a
separately authorized calibration), memory resource counters
(`resource_peaks.<service>.peak_memory_mib`, unit MiB) exceed only when BOTH relative > +10 % AND an
absolute increase greater than 32 MiB hold (CPU-percent keeps its 5.0 pp floor; storage/database bytes,
SQL counts, queue depth and other counters keep the relative-only boundary), and the `pr_bounded`
noise-rejection threshold is 15 % A/A median and host/cross-arm duty-cycle drift versus the unchanged
5 % reference/qualification rule and `first_stage_approved` envelope (drift > 15 % still rejected →
inconclusive → no-pass) with the Tech Lead design source (`PERF-R19`/`PERF-R20`) recorded in
`noise.rule`/policy/summary; on `stack:up_app` failure the scenario additionally captures bounded sanitized
`docker compose ps` status/state summaries and capped `docker compose logs --tail` excerpts for
`app`/`rq-worker` into the failed check detail (secret/path/token scrubbing, bounded caps, no change on
success); and D5 retries an arm once when `runner_failed` and the bounded attribution/`cell_failures`
identifies the transient `stack:up_app` health failure, within the remaining envelope wall budget
(900 s unchanged; insufficient budget skips the retry; never for correctness/oracle,
regression-boundary, invalid-reference, missing-evidence or other failures; retry recorded in the
report and failure path; verdict rules unchanged). All other active checks, the 528 exception, the
no-pass rules, the 5 % reference rule and the protected reference stay unchanged; the 528
`FIXED_REFERENCE_EXCEPTION_*` authority fields are not touched.
The 530 implementation is corrected by member 531 of 2026-12-22 (`R516-PR-LANE-EVIDENCE-03`; see the
EXTEND entry above; bug fixes to `PERF-R20`'s implementation, not new policy, no register row): on the
bounded PR envelope (`pr_bounded`, effective threshold 15 % != the runner/qualification 5 % rule) the
raw cell noise components (A/A median drift and host duty-cycle drift) are re-evaluated against the
declared envelope threshold instead of honouring the scenario's recorded 5 %-rule rejection status,
while non-PR envelopes and the reference/qualification rule keep the 5 % rule (recorded rejection
equals the rule there), drift above 15 % is still rejected → inconclusive → no-pass, unavailable or
missing noise evidence stays fail-closed, and the reference comparison semantics stay unchanged
(`_reference_noise_permitted_by_reference` as it is; 528/`PERF-R18` advisory). The transient
`stack:up_app` retry allowance is reset per comparison attempt in the bounded PR envelope (at most one
retry per arm per attempt; the 900 s wall budget is unchanged and never extended or reset; transient
stack health class only, never other failure classes) and the report records each retry event per
attempt/arm (a bounded records list/count instead of a single overwritten record). The
`docs/06-backend/testing.md` wording also notes the honest limitation that the 530 stack-up
diagnostics live in the measured origin's scenario, so the base arm (which runs the base revision
predating them) cannot show them until the base includes the scenario change (after merge).
The 2026-12-22 EXTEND adds the counterbalanced bounded confirmation (member 539, finding
`R536-TL-REVIEW-PR-GATE-CROSSARM-04`; see the EXTEND entry above; `PERF-R22`): on `pr_bounded`
only and for the matched-base comparison only, attempt 2 runs with reversed arm order (candidate
then base) when attempt 1's verdict is a matched-boundary regression with noise stable, all hard
checks passing, and the remaining 900 s wall budget can cover attempt-1 elapsed plus a small
safety margin, with at most two attempts total and one rerun kind per run; shape regression is
confirmed only when `combined_ratio = sqrt((1+r1)*(1+r2))` exceeds the unchanged strict +10 %
boundary (otherwise the single-attempt shape exceedance is rescinded and recorded), gated
counters are confirmed only when the same counter exceeds its unchanged boundary in both
attempts, confirmed regression yields exit 1, all rescinded exceedances with both attempts valid
and hard checks passing yield pass exit 0 with the confirmation recorded, and any invalid/
unavailable/noise-rejected/missing-evidence/environment-drift/invalid-routing/budget-insufficient
attempt 2 or hard-check failure is a typed no-pass (exit 2), never a pass; the typed bounded
sanitized confirmation record preserves `confirmation_rerun`; report-only non-gating diagnostics
carry arm order, attempt elapsed wall time and a symmetric host-side throughput probe; the
scenario module, protected reference, thresholds/noise rule/floors, `PERF-R18`, `first_stage_approved`,
routing/envelope/no-pass rules and workflow timeout stay unchanged.

## CI integration

516 integrates checks in existing required PR CI using the same callable runner. 522 owns separate
scheduled/release qualification within a separately PO-authorized envelope. All PRs get
fast deterministic checks; conservative affected-workload routing defaults to all bounded scenarios for unknown
or shared changes. Preserve existing required check names, no broad permissions, explicit resource cleanup and
bounded artifacts; actual CI positive and negative controls are part of acceptance. A PO push on an existing PR can
trigger pull_request; a push without a PR should not be assumed to run the current workflow. If another event is
needed, choose only a narrow explicit approved trigger. Agents read evidence with 521, never write or dispatch.

516 extends `.github/workflows/ci.yml` only (no new workflow file): preserve `pull_request` + `workflow_dispatch`,
`contents: read`, existing concurrency and the six stable handles (`ci-static-and-frontend`, `ci-backend-tests`,
`ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`, `ci-host-contracts`); add always-reporting job
handle(s) consuming 515's event-neutral entry point and one canonical callable entry point per gate family
(including the `static-quality` host target for knip/jscpd and the pure-AST tests). No `paths:` filter or
job-level `if` skip for a required gate. No branch protection/ruleset exists today: the PO must add the new required
handle outside the file; `R513-HOSTED-ACTIONS` is recorded as 516's outstanding acceptance prerequisite (not a
dispatch block: 514 and 515 are closed done and local implementation is dispatchable; closure and acceptance
still require exact hosted 521 evidence at the matching SHA/run/attempt).

The 2026-12-22 EXTEND adds three hosted CI rework members under the same CI integration contract:
536 (finding `R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01`) makes the nginx entrypoint
executable-mode guard platform-aware in `tests/test_nginx_edge_listener.py` only — POSIX asserts
the executable filesystem mode of the mounted `docker/nginx/entrypoint-render.sh`, Windows
asserts the git index mode `100755` via `git ls-files -s`, keeping the Dockerfile `--chmod=755`
assertion — without mounting `.git` into the test container (which would change other
git-dependent tests that skip without it); 537 (finding `R536-TL-REVIEW-SMOKE-ENV-02`) repairs
the disposable production-stack smoke environment in `.github/workflows/ci.yml` with a valid
email `ADMIN_USERNAME`, throwaway per-run equal `docker/secrets/redis_password` +
`docker/secrets/redis.conf` Redis auth material matching production compose (never printed,
logged or committed), bounded sanitized `docker compose logs` tail diagnostics on failure, and a
full local smoke verification against production-target images without weakening production
compose, image pins, probes or gates; and 538 (finding `R536-TL-REVIEW-CANCELLATION-CLASS-03`)
fixes the pre-existing external-cancellation misclassification in
`src/mkobi/workers/ingestion_batch_worker.py` (external `CancelledError` is external regardless
of `scope.expired()`) and makes `test_external_cancellation_is_not_settled` deterministic with
an overlap control, without weakening any deadline settlement or active check.

## Scheduled and release qualification workflow

522 extends the approved 520 performance workflow and 515 runner for justified, separately authorized scheduled
and release scale/concurrency qualification.
Use PO-approved schedule, permitted refs, manual workflow_dispatch and runner/time/storage/cost limits. Separate
heavy qualification from bounded PR checks; reuse the same runner and reference. No deploy side effect. Capture
exact Actions revision, run and attempt via 521; require operator action on missed/failed required runs. Hosted
runner accessibility or trigger approval is a blocker, not a local proxy for success.

522 extends `.github/workflows/performance-qualification.yml` and its policy tests
`tests/test_performance_qualification_workflow.py` only; no new workflow file and no `pull_request` trigger.
The Product Owner's final decision of 2026-12-21 (`R513-SCHEDULE-AUTHORITY`, answered) grants the
scheduled/release authority: weekly schedule every Monday **06:17 UTC** (cron `17 6 * * 1`; avoids the GitHub
Actions top-of-hour load); manual `workflow_dispatch` on an approved revision as the pre-release check; only
the five previously approved first-stage scenarios; standard `ubuntu-24.04` hosted runner; workflow timeout
**120 minutes** with the measurement itself at most **90 minutes** (manifest budget 5400 s); result retention
**30 days for small reports, 7 days for bulky artifacts** (this scheduled/release lane; PR-lane 7-day
retention unchanged); **Maintainer** owner with verification that failure notifications are actually
received; use the existing testing mechanism and the reliable protected baseline — no separate
periodic-testing framework, no matrix expansion, no automatic baseline update; GitHub auto-disables a
schedule after 60 days of repository inactivity on public repositories (this repository is public). The
existing manual `workflow_dispatch` contract stays intact. `R513-HOSTED-ACTIONS` remains an outstanding
acceptance prerequisite (not a dispatch block: 522 stays `depends_on` 516, and is dispatchable for local
implementation once 516 closes): the PO merges the reviewed workflow to the default branch, lets the schedule
run or dispatches authorized runs on the approved revision, and keeps `GH_READ_TOKEN` read-only for 521
evidence.

## Operational monitoring

517 reuses existing runtime instrument sources and adds only justified bounded gaps, with actionable stage/route
latency, errors/refusals, queues, throughput, CPU/memory, storage, resource headroom and tested alerts. No
high-cardinality private data or parallel monitoring stack. Distinguish real production deployment from staged
validation.

517's scope and numeric alert thresholds are pending Product Owner decisions `R513-TELEMETRY-SCOPE` and
`R513-TELEMETRY-THRESHOLDS`; nothing is authored against them. **Answered 2026-12-21** — see the REPLAN entry
above and the verbatim answers in 517's `amendments`: the approved threshold set, named owners, bounded stdlib
metrics mechanism, revision and CPU/memory additions, T2 typed unmeasured, isolated staging exercise and
client-errors-only frontend boundary now govern 517. Required contracts: preserve pinned health,
request-duration, queue-exporter and stage contracts; add a bounded deployed-revision identity; reconcile
`oldest_job_read_unavailable` honestly; record unmeasured T2/CPU-memory/frontend axes with owner/re-entry;
typed four-class classification (`capacity_refusal`, `correctness_failure`, `missing_data`, `slo_regression`)
with absence-not-zero; staged/synthetic alert-recovery evidence (never production telemetry); low-overhead proof
via the 515 report schema; serialize `docs/10-deployment/deployment.md` with 522.

## Delivery order and split rationale

| Task | Lane | Prerequisite | Rationale |
|---|---|---|---|
| 512 | DeepSeek Tech Lead | 505 (accepted, satisfied) | Coordinated decision cycle and integrated acceptance; reference is an external prerequisite. |
| 513 | DeepSeek research | - | Risk containment: ready-made tools versus reuse, approve thresholds and CI/env policy first. Closed done (go) at b83fad68. |
| 514 | DeepSeek implementor | 513 | Deterministic guard oracle separate from noisy timing evidence; owns static quality implementation including approved knip/jscpd, hygiene module, manifest and tool configs. |
| 515 | DeepSeek implementor | 513, 514 | Independent benchmark/comparison oracle; owns comparison module and event-neutral entry point, reuses 510 runner/scenario (not retired load_profile); serialize shared fixture and testing documentation edits. |
| 516 | DeepSeek implementor | 514, 515 | Bounded required PR checks after callable guards; owns ci.yml/Makefile.ps1 wiring and workflow tests; no new workflow; `R513-HOSTED-ACTIONS` was an outstanding acceptance prerequisite. Closed done at 02923fee with hosted control evidence on PR #1 run 51073570970 (`ci-assurance-static` and `ci-assurance-performance` succeeded; six existing handles preserved; ruleset `in-required-ci` requires all eight handles). |
| 522 | DeepSeek implementor | 515, 516 | Separate scheduled/release qualification under the PO final authority of 2026-12-21 (weekly Monday 06:17 UTC, manual workflow_dispatch on an approved revision, five approved first-stage scenarios, ubuntu-24.04, 120-min workflow / at-most-90-min measurement, 30-day/7-day retention, Maintainer owner); owns performance-qualification.yml and policy tests; `R513-HOSTED-ACTIONS` is an outstanding acceptance prerequisite; serialize shared CI/docs. |
| 517 | DeepSeek implementor | 513 | Independent telemetry/alert oracle with no overlap in CI wiring; PO threshold/scope decisions answered 2026-12-21 (approved thresholds, named owners, stdlib metrics mechanism, revision + CPU/memory additions, T2 typed unmeasured, isolated staging exercise, client-errors-only frontend boundary); serialize deployment.md with 522. |
| 525 | DeepSeek implementor | 517 | Rework of closed 517 (R516-STATIC-CLONE-01): eliminate the unlisted jscpd clone pair between core/operational_metrics.py and queue_exporter.py with one shared helper; no manifest growth; verified by 518. |
| 526 | DeepSeek implementor | 515 | Rework of closed 515 (R516-ASSURANCE-PARITY-01): verify each arm origin's production pins/limits independently on declared cross-revision pull_request lanes (keeping manual_dispatch/same-revision byte equality and fail-closed pins/limits) and surface bounded sanitized runner failure attribution in the comparison report and gate output; verified by 518. Closed done at 99c335d0. |
| 527 | DeepSeek implementor | 526 | Rework of closed 526 (R526-CELL-FAILURE-DETAIL-01): extend the bounded sanitized runner failure attribution to collect per-cell failure entries from the arm result document (cell failures and failing oracles.correctness.checks names plus bounded sanitized detail excerpt) under runner_invocation_failure and in the gate summary, keeping existing fields/behaviour and the existing attribution limits/sanitizer; verified by 518. Closed done at 6bc9ca8f. |
| 528 | DeepSeek implementor | 527 | Product Owner bounded exception (R516-REFERENCE-GATING-01): while the protected reference is initial/noise-rejected and does not permit comparison, the fixed-reference comparison is recorded inconclusive/advisory and non-gating (typed status/reason, `gating: false`, owner Tech Lead, authorization Product Owner, re-entry condition), the overall verdict is driven by the matched base/candidate comparison and deterministic guards, every active regression check stays enabled, and the gating comparison is restored automatically once the reference is reseeded with `comparison_permitted: true` with no code toggle; testing.md and the appended `PERF-R18` row record it; verified by 518. |
| 529 | DeepSeek implementor | 528 | Tech Lead design PR-lane evidence calibration (R516-PR-LANE-CALIBRATION-01; recorded with a "Product Owner" label at the time, corrected by 530/`PERF-R20` — Tech Lead design decision under the Product Owner regression-detection requirement): CPU-percent counters require BOTH the +10% relative boundary and absolute >5.0 pp while every other counter keeps the relative-only boundary; shape regression verdict from the median delta with p95 reported and the absolute 200 ms p95 target separate; envelope-aware noise threshold 10% on `pr_bounded` versus the 5% reference/qualification rule; testing.md and the appended `PERF-R19` row record it; verified by 518. Closed done at 8bea2074. |
| 530 | DeepSeek implementor | 529 | Tech Lead design PR-lane calibration, bounded stack-up diagnostics and transient harness retry (R516-PR-LANE-CALIBRATION-02; taken under the Product Owner regression-detection requirement, confirmed by the User): single-observation publication stage timings are advisory/non-gating on `pr_bounded` while still reported (shape medians, counters, correctness, cleanup stay gating; `first_stage_approved` keeps its publication gating); memory resource counters (`resource_peaks.*.peak_memory_mib`) require BOTH relative >+10% AND absolute >32 MiB with every other counter unchanged; `pr_bounded` noise threshold 15% versus the 5% reference/qualification rule with Tech Lead design attribution (`PERF-R19`/`PERF-R20`) in `noise.rule`/policy/summary; bounded sanitized `docker compose ps`/logs stack-up diagnostics attached to the failed `stack:up_app` check detail (no change on success); D5 bounded one-shot automatic harness retry for the transient `stack:up_app` runner health failure within the remaining envelope wall budget (no retry for real failures; verdict rules unchanged); testing.md and the appended `PERF-R20` Tech Lead design ruling record it; verified by 518. Closed done at ab2ff323 with its implementation at cb453015. |
| 531 | DeepSeek implementor | 530 | Rework of closed 530 (R516-PR-LANE-EVIDENCE-03; bug fixes to `PERF-R20`'s implementation, no new policy, no decision-register row): on the bounded PR envelope (`pr_bounded`, 15% != the runner/qualification 5% rule) `re_evaluate_noise` re-evaluates the raw cell noise components (A/A median drift and host duty-cycle drift) against the envelope threshold instead of honouring the scenario's recorded 5%-rule rejection status, with the reference comparison semantics unchanged (`_reference_noise_permitted_by_reference` as is; 528/`PERF-R18` advisory), non-PR envelopes on the 5% rule, unavailable/missing noise fail-closed and >15% still rejected/inconclusive/no-pass; `execute_comparison` resets the per-arm transient `stack:up_app` retry allowance per comparison attempt in the bounded PR envelope (at most one retry per arm per attempt, 900 s wall budget unchanged and never extended or reset, transient stack class only, never other failure classes) and records each retry event per attempt/arm (a records list/count, not one overwritten record); testing.md records the corrected wording and the base-arm stack-up diagnostics limitation; verified by 518. Closed done at ff4f1b7c. |
| 532 | DeepSeek implementor | - | Test-only remediation of the pre-existing hosted `ci-backend-tests` failure (R516-PREEXISTING-PLANNING-GRAPH-TESTS-01): `_derived_findings` models every class the engine publishes from the loaded corpus — including the stale planned-stage continuity warnings for active objectives whose stored `planned_stage` trigger is met (OBJ-032/OBJ-033 trigger 505) and overdue continuations/deferred review_by — using engine helpers/dates, keeping the equality and missing-finding control with no filter/suppression or hardcoded ids/counts; engine, objectives, roadmap registry and milestones untouched; verified by 518. |
| 533 | DeepSeek implementor | 516 | Remediation of the pre-existing hosted `ci-config`/`ci-static-and-frontend` Compose failure (R516-PREEXISTING-CI-COMPOSE-VERSION-02): after read-only official asset/checksum verification, pin checksum-verified Docker Compose v5.8.1 in `.github/workflows/ci.yml` with exact-version verification before compose use in every compose-invoking PR job, preserving six existing handles, triggers, permissions, concurrency, both 516 assurance handles, action pins and required gates while keeping `docker/docker-compose.override.yml` `develop.watch.*.initial_sync` dev behavior unchanged; update `tests/test_ci_assurance_workflow.py` deliberately and document the CI Compose pin in `docs/11-guides/docker.md`; verified by 518. |
| 534 | DeepSeek implementor | - | Remediation of the pre-existing hosted `ci-deployable-images` nginx permission failure (R516-PREEXISTING-NGINX-EXEC-BIT-03): set git mode 100755 on `docker/nginx/entrypoint-render.sh` (content unchanged), optionally add additive `COPY --chmod=755` for the `frontend-nginx` stage without changing compose bind mounts (never a substitute for the git mode), and add a cheap platform-independent guard test asserting git index mode 100755 without Docker; existing nginx edge/TLS/read-only contracts preserved; verified by 518. |
| 535 | DeepSeek implementor | 533 | Rework of closed 533 (R533-TL-REVIEW-PLUGIN-DIR-01, Tech Lead review before the Product Owner's push): create the user CLI plugin directory (`mkdir -p "${plugin_dir}"`, i.e. `~/.docker/cli-plugins`) before the checksum-verified Compose v5.8.1 `curl` download in all six `Install the checksum-verified Docker Compose release` steps, keeping the checksum verification, exact-version assertion and fail-closed branches unchanged, and extend the `tests/test_ci_assurance_workflow.py` contract assertion to require the directory creation before the download in every compose-invoking job; code/test-only (`docs/11-guides/docker.md` already states `~/.docker/cli-plugins`, evidenced `no_impact_reason`); all handles/triggers/permissions/pins/constants and `docker/docker-compose.override.yml` unchanged; verified by 518. Closed done at 5b484a2b. |
| 536 | DeepSeek implementor | 534 | Rework of closed 534 (R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01, hosted `ci-backend-tests`): make the nginx entrypoint executable-mode guard platform-aware in `tests/test_nginx_edge_listener.py` only — POSIX asserts the executable filesystem mode of the checkout/mounted `docker/nginx/entrypoint-render.sh`, Windows (`os.name == 'nt'`) asserts the git index mode `100755` via `git ls-files -s`; keep the Dockerfile `COPY --chmod=755` assertion, do NOT mount `.git` into the test container, and leave the entrypoint content/mode, Dockerfile, test mounts and other git-dependent test behaviour unchanged; evidenced `no_impact_reason`; verified by 518. |
| 537 | DeepSeek implementor | 516 | Repair the disposable production-stack smoke environment (R536-TL-REVIEW-SMOKE-ENV-02, hosted `ci-deployable-images`): valid-email `ADMIN_USERNAME` in the synthetic smoke env, throwaway per-run equal `docker/secrets/redis_password` + `docker/secrets/redis.conf` Redis auth material matching production compose (never printed/logged/committed), bounded sanitized `docker compose logs` tail diagnostics on smoke failure, and full local smoke verification against production-target images with the exact synthetic env/override and TLS certs; update `tests/test_ci_assurance_workflow.py` only if it pins the step shape; never weaken production compose, image pins, probes or gates; evidenced `no_impact_reason`; verified by 518. |
| 538 | DeepSeek implementor | - | Classify external cancellation as external and make the batch cancellation test deterministic (R536-TL-REVIEW-CANCELLATION-CLASS-03, hosted `ci-backend-tests`): in `src/mkobi/workers/ingestion_batch_worker.py` treat an external `CancelledError` as external regardless of `scope.expired()` while preserving owned-deadline settlement and live-lease `repo.fail`; rewrite `tests/dashboard_packages/test_batch_publication.py::test_external_cancellation_is_not_settled` deterministically (larger `job_timeout_seconds` e.g. 300, event-gated writer, no row-lock-contending `UPDATE`, committed-lease-expiry precondition, cancel -> `CancelledError` and `State.PREPARING`) with a deterministic positive/negative overlap control and existing deadline tests unchanged; evidenced `no_impact_reason`; verified by 518. |
| 539 | DeepSeek implementor | 515 | Counterbalance the PR-lane matched-base performance confirmation (R536-TL-REVIEW-PR-GATE-CROSSARM-04, hosted `ci-assurance-performance`): counterbalanced bounded confirmation on `pr_bounded` for the matched-base comparison only — attempt 1 unchanged, attempt 2 only on matched-boundary regression with noise stable, hard checks passing and remaining 900 s budget sufficient (max two attempts total, one rerun kind per run), reversed arm order (candidate then base), combined shape ratio `sqrt((1+r1)*(1+r2))` against the unchanged strict +10 % boundary with rescission recorded, gated counters confirmed only when exceeded in both attempts, confirmed regression -> exit 1, all rescinded with both attempts valid and hard checks passing -> pass exit 0 with confirmation recorded, invalid/unavailable/noise-rejected/missing/environment-drift/invalid-routing/budget-insufficient attempt 2 or hard-check failure -> typed no-pass exit 2 (never pass); typed bounded sanitized confirmation record preserving `confirmation_rerun`; report-only non-gating arm order/attempt elapsed/host probe; scenario/reference/thresholds/floors/`PERF-R18`/workflow timeout unchanged; updates `docs/06-backend/testing.md` and appends `PERF-R22`; verified by 518. |
| 518 | Codex validator | 516, 517, 522, 525, 526, 527, 528, 529, 530, 531, 532, 533, 534, 535, 536, 537, 538, 539 | Independent integrated verification of actual enforcement and operational alert; also verifies the 525 clone-pair rework, the 526 cross-revision parity/failure-attribution rework, the 527 per-cell attribution rework, the 528 bounded initial-reference gating exception with its automatic restoration (EXTEND 2026-12-21), the 529 PR-lane evidence calibration (EXTEND 2026-12-22), the 530 Tech Lead design second PR-lane calibration, bounded stack-up diagnostics and transient harness retry (EXTEND 2026-12-22), including the Tech Lead-owned calibration values/attribution and that the bounded retry is limited to the transient stack class and masks no real regression/correctness failure, the 531 noise re-evaluation and per-attempt transient retry rework (EXTEND 2026-12-22), the 532 planning-graph finding derivation fix, the 533 checksum-verified Docker Compose v5.8.1 CI pin and the 534 nginx entrypoint executable mode/guard (pre-existing hosted CI remediations, EXTEND 2026-12-22), the 535 plugin-directory creation before the Compose download (rework of closed 533, R533-TL-REVIEW-PLUGIN-DIR-01, EXTEND 2026-12-22), and the 536 platform-aware nginx executable-mode guard, 537 disposable smoke environment/Redis auth repair, 538 external-cancellation classification/test determinism and 539 counterbalanced PR-lane confirmation (Tech Lead review findings from run 51108263066, EXTEND 2026-12-22), confirming the reference advisory exception, the no-pass rules and every active regression check are unchanged. |

## Integrated acceptance

Map AC1-AC5 to OBJ-033/C1-C5 at a pinned integrated revision. Codex exercises the required PR lanes,
clean and deliberate negative controls, incremental slowdown vs fixed reference, invalid or missing metrics,
noise rejection, separately PO-authorized scheduled/release cases and staged alert/recovery. Failures are assigned to the owning slice;
not accepted if a mandatory gate can be bypassed. Hosted runner access and branch protection are not assumed.

513 closed `go` at `b83fad68`; 518 independently verifies the 513 gate contract as well as the members:
immutable reference identity/digest guard, separate regression vs target verdicts, the 5% noise rule
for the reference/qualification lane, and the +10% regression boundary as calibrated by the Tech Lead
design decisions of 2026-12-22 taken under the Product Owner regression-detection requirement and
confirmed by the User (529: CPU-percent counters require both the
relative boundary and an absolute increase > 5.0 percentage points, the shape regression verdict follows
the median delta with p95 reported and the absolute 200 ms p95 target separate; 530: single-observation
publication stages are advisory/non-gating on `pr_bounded` while still reported, memory counters
require both the relative boundary and an absolute increase > 32 MiB, the `pr_bounded` noise threshold
is 15% with the 5% rule retained for the reference/qualification lane and the `first_stage_approved`
envelope, the recorded source attribution is the Tech Lead design ruling `PERF-R19`/`PERF-R20`, and
D5 retries an arm once only for the transient `stack:up_app` runner health failure within the
remaining envelope wall budget, never masking real regression/correctness failures; 531 reworks
closed 530 so that on the bounded PR envelope the raw cell noise components are re-evaluated
against the 15% envelope threshold instead of honouring the scenario's recorded 5%-rule rejection
status — with the 5% rule, the reference comparison semantics and the >15% no-pass unchanged —
and the transient `stack:up_app` retry allowance is reset per comparison attempt within the
unchanged 900 s wall budget with per-attempt/arm records), at most one
bounded confirmation rerun then no-pass, conservative routing including
unknown/shared changes, `static-quality` knip/jscpd baselines and exception manifest, typed four-class telemetry
classification with absence-not-zero, staged alert/recovery, bounded sanitized stack-up failure
diagnostics surfaced through the per-cell attribution, 7-day retention and hosted evidence via 521 only.
The 2026-12-22 pre-existing hosted CI EXTEND adds members 532 (planning-graph finding derivation
for stale planned-stage/overdue continuations), 533 (checksum-verified Docker Compose v5.8.1 pin
for compose-invoking PR CI jobs) and 534 (nginx render entrypoint executable git mode and guard),
all verified by 518; they restore honest green for the existing required handles alongside the two
516 assurance handles required by ruleset `in-required-ci`, without weakening any gate or
removing the documented dev Compose Watch `initial_sync` behavior.
The 2026-12-22 EXTEND for hosted PR #1 run 51108263066 adds four Tech Lead review reworks, all
verified by 518: 536 (platform-aware nginx entrypoint executable-mode guard without mounting
`.git`), 537 (disposable production-stack smoke environment with valid-email `ADMIN_USERNAME`,
throwaway per-run production-shaped Redis auth material and bounded sanitized failure
diagnostics), 538 (external-cancellation classification corrected to match its documented
invariant plus a deterministic cancellation test and overlap control), and 539 (counterbalanced
bounded confirmation with reversed second attempt for matched-base `pr_bounded` boundary
regressions, typed sanitized record, report-only diagnostics, documentation and the appended
`PERF-R22` row), confirming no active regression check, threshold, noise rule, floor, protected
reference, `PERF-R18` gating state, `first_stage_approved` behavior, routing/envelope/no-pass rule
or workflow timeout is weakened.
Open PO actions recorded on the members are outstanding acceptance prerequisites (not dispatch blocks), never
passes; a local or branch-only proxy is never hosted evidence.

Objective documentation obligations: backend testing, development process required gates and authority,
new-dashboard authoring guidance, health and deployment operational runbook; document decisions constraining
future work in the existing register before acceptance (proposed rows `PERF-R12`..`PERF-R17` assigned to
515/516/517, `PERF-R18` — the bounded initial-reference gating exception — assigned to 528, `PERF-R19`
— the first PR-lane evidence calibration, held as a Tech Lead design ruling with the attribution
corrected by `PERF-R20` — assigned to 529, and `PERF-R20` — the second PR-lane design calibration,
stack-up diagnostics, bounded transient harness retry and the `PERF-R19` attribution correction —
assigned to 530). Member 531 records the corrected noise re-evaluation/retry wording and the
base-arm stack-up diagnostics limitation in `docs/06-backend/testing.md` under the same objective
obligation; it is a bug fix to `PERF-R20`'s implementation and appends no decision-register row
(`PERF-R18`/`PERF-R19`/`PERF-R20` rows stay untouched). No extra state store or duplicate workflow.
The 2026-12-22 pre-existing CI EXTEND adds `docs/11-guides/docker.md` (task 533) to the objective's
documentation obligation to record the checksum-verified Docker Compose v5.8.1 CI pin and align the
prerequisite wording with the documented Compose Watch `initial_sync` requirement; tasks 532 and
534 declare evidenced `no_impact_reason` (test-only derivation; restored executable mode).
Task 535 (the 2026-12-22 Tech Lead review rework of closed 533, `R533-TL-REVIEW-PLUGIN-DIR-01`)
declares an evidenced `no_impact_reason` as well: `docs/11-guides/docker.md` already records the
checksum-verified CI Compose pin and the user CLI plugin directory (`~/.docker/cli-plugins`), and
the fix is a code/test-only directory creation plus its contract assertion.
The 2026-12-22 EXTEND for run 51108263066 adds `docs/06-backend/testing.md` and one appended
`PERF-R22` decision-register row to the objective's documentation obligation (task 539: the
counterbalanced bounded confirmation/adjudication, diagnostics, budget guard and unchanged
thresholds; the row records the Tech Lead design ruling under the Product Owner
regression-detection requirement with evidence runs 51073570970 pass vs 51108263066 false
regression on identical runtime code and residual risks/open re-entry). Tasks 536, 537 and 538
declare evidenced `no_impact_reason` (test-only platform guard; CI-only synthetic smoke env
aligned with the already documented valid-email `ADMIN_USERNAME` and `redis_password`/`redis.conf`
contract; internal failure-classification correction matching its documented invariant).

## Graph

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    R["513 · DeepSeek · done"]
    A["514 · DeepSeek · done"]
    C["515 · DeepSeek · done"]
    I["516 · DeepSeek · done"]
    M["517 · DeepSeek · done"]
    S["522 · DeepSeek · pending"]
    P["525 · DeepSeek · done"]
    Q["526 · DeepSeek · done"]
    T["527 · DeepSeek · done"]
    U["528 · DeepSeek · done"]
    W["529 · DeepSeek · done"]
    X["530 · DeepSeek · done"]
    Y["531 · DeepSeek · done"]
    Z["532 · DeepSeek · done"]
    AA["533 · DeepSeek · done"]
    AB["534 · DeepSeek · done"]
    AC["535 · DeepSeek · done"]
    AD["536 · DeepSeek · pending"]
    AE["537 · DeepSeek · pending"]
    AF["538 · DeepSeek · pending"]
    AG["539 · DeepSeek · pending"]
    V["518 · Codex · pending"]
    G516["R513-HOSTED-ACTIONS · PO · open acceptance prerequisite"]
    R --> A
    R --> C
    A --> C
    A --> I
    C --> I
    R --> M
    I --> V
    C --> S
    I --> S
    S --> V
    M --> V
    M --> P
    P --> V
    C --> Q
    Q --> V
    Q --> T
    T --> V
    T --> U
    U --> V
    U --> W
    W --> V
    W --> X
    X --> Y
    Y --> V
    I --> AA
    AA --> AC
    Z --> V
    AA --> V
    AB --> V
    AC --> V
    AB --> AD
    I --> AE
    AD --> V
    AE --> V
    AF --> V
    C --> AG
    AG --> V
    G516 -.-> I
    G516 -.-> S
    G516 -.-> V
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class A,AA,AB,AC,AD,AE,AF,AG,B,C,I,M,P,Q,R,S,T,U,W,X,Y,Z,V task
    class G516 gate
```

The Tech Lead released 512 after 505 integrated acceptance (505 closed accepted at `2c31f189`; `depends_on`
505 stays recorded and satisfied). Membership comes from batch_parent, not scheduling edges. Graph labels
describe the authoring snapshot only. Dashed arrows are external decisions/actions, not task dependencies.
`R513-SCHEDULE-AUTHORITY` is answered (2026-12-21) and `R513-ROOT-NODE-TOOLCHAIN` is resolved by the
tech-lead decision; the dashed `R513-HOSTED-ACTIONS` gate is an outstanding acceptance prerequisite for
522 and hosted re-verification in 518, not a task dependency. `516` closed done at `02923fee` with
hosted control evidence (run 51073570970: `ci-assurance-static` and `ci-assurance-performance`
succeeded; six existing handles preserved; ruleset `in-required-ci` requires all eight handles). `P` is 525, the
2026-12-21 EXTEND rework of closed 517 (`R516-STATIC-CLONE-01`): `517 -> 525 -> 518`, verified by 518. `Q` is
526, the 2026-12-21 EXTEND rework of closed 515 (`R516-ASSURANCE-PARITY-01`): `515 -> 526 -> 518`, verified
by 518 and closed done at `99c335d0`. `T` is 527, the 2026-12-21 EXTEND rework of closed 526
(`R526-CELL-FAILURE-DETAIL-01`): `526 -> 527 -> 518`, verified by 518 and closed done at `6bc9ca8f`; the
actual `read_3x` defect remediation remains a later step informed by the surfaced per-cell code. `U` is
528, the 2026-12-21 EXTEND bounded exception (`R516-REFERENCE-GATING-01`, Product Owner decision of
2026-12-21): `527 -> 528 -> 518`, verified by 518 and closed done at `1ab5b02c`. `W` is 529, the
2026-12-22 EXTEND PR-lane evidence calibration (`R516-PR-LANE-CALIBRATION-01`, recorded with a
"Product Owner" label at the time and corrected by 530/`PERF-R20` to a Tech Lead design decision
under the Product Owner regression-detection requirement): `528 -> 529 -> 518`, verified by 518 and
closed done at `8bea2074`. `X` is 530, the 2026-12-22 EXTEND Tech Lead design calibration, bounded
stack-up diagnostics and transient harness retry (`R516-PR-LANE-CALIBRATION-02`, taken under the
Product Owner regression-detection requirement and confirmed by the User): `529 -> 530 -> 518`,
verified by 518 and closed done at `ab2ff323` with its implementation at `cb453015`. `Y` is 531,
the 2026-12-22 EXTEND rework of closed 530 (`R516-PR-LANE-EVIDENCE-03`; bug fixes to `PERF-R20`'s
implementation, no new policy): envelope-aware PR-lane noise re-evaluation from the raw cell
components and the per-attempt transient `stack:up_app` retry allowance with per-attempt/arm
records: `530 -> 531 -> 518`, verified by 518 and closed done at `ff4f1b7c`. `Z` is 532, `AA` is 533
and `AB` is 534, the 2026-12-22 EXTEND pre-existing hosted CI remediation members (`532`:
`R516-PREEXISTING-PLANNING-GRAPH-TESTS-01`, test-only planning-graph finding derivation, no task
prerequisites; `533`: `R516-PREEXISTING-CI-COMPOSE-VERSION-02`, checksum-verified Docker Compose
v5.8.1 pin, `516 -> 533 -> 518`; `534`: `R516-PREEXISTING-NGINX-EXEC-BIT-03`, nginx entrypoint
executable git mode and guard, no task prerequisites), all verified by 518. `Z` (532), `AA` (533) and
`AB` (534) closed done (implementations at `76ac04a3` for 532, `9d560145` for 533 and `a9cac2fc`
for 534). `AC` is 535, the 2026-12-22 EXTEND rework
of closed 533 (`R533-TL-REVIEW-PLUGIN-DIR-01`, Tech Lead review before the Product Owner's push):
create the user CLI plugin directory (`mkdir -p "${plugin_dir}"`) before the checksum-verified Compose
v5.8.1 download in all six compose-invoking jobs and extend the workflow contract assertion; edge
`533 -> 535 -> 518`; verified by 518 and closed done at `5b484a2b` with its implementation at
`5b484a2b`. `AD` is 536, `AE` is 537, `AF` is 538 and `AG` is 539, the 2026-12-22 EXTEND Tech
Lead review reworks from hosted PR #1 run 51108263066: `AD` 536 (`R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01`,
platform-aware nginx entrypoint guard, `534 -> 536 -> 518`); `AE` 537
(`R536-TL-REVIEW-SMOKE-ENV-02`, disposable smoke env/Redis auth repair, `516 -> 537 -> 518`); `AF`
538 (`R536-TL-REVIEW-CANCELLATION-CLASS-03`, external-cancellation classification and deterministic
test, no task prerequisites, `538 -> 518`); `AG` 539 (`R536-TL-REVIEW-PR-GATE-CROSSARM-04`,
counterbalanced PR-lane confirmation, `515 -> 539 -> 518`); all verified by 518.

## Finding dispositions and handoff

- No consolidated permanent cross-revision gate found: 513 tool comparison (go, `b83fad68`), 515 matched
  comparison, 516 required CI.
- 365 structural guard pending: 514 maps and protects it; reuse current checks and avoid duplicating 378/493/504.
- Ongoing load and real-world degradation: 515 shared profile, 522 scheduled/release workflow, 517 telemetry and alerting.
- PO-CI-20261219: 516 required PR checks and 522 recurring/release qualification use read-only evidence protocol 521. No additional independent framework.
- Baseline reseed, new tool/service and CI runner cost or threshold changes requiring a product decision: owner PO,
  decision before implementation. Missing or declined authorization stays visible, not a green check.

### 513 residual dispositions (report §9.7; record on 513 `DONE`)

- `A-365-STRUCTURAL-GUARD`, `R513-NEW-DEPS`, `R513-DUPLICATE-IMPORT-GUARD`, `R513-DEAD-SIGNALS`,
  `R513-API-LAYERING-HOST` → `reopen 514` (amended 2026-12-21).
- `R513-LOAD-PROFILE-RETIRED`, `R513-REFERENCE-INITIAL` → `reopen 515` (amended 2026-12-21).
- `R513-WORKFLOW-REUSE` → `reopen 516` (amended 2026-12-21).
- `R513-TELEMETRY-SEAMS` → `reopen 517` (amended 2026-12-21).
- `R513-GATE-RULE`, `R513-PR-ENVELOPE`, `R513-RETENTION` → `mapped_to_objective` OBJ-033/C3 (PO decisions
  of 2026-12-21 encoded in 515/516/522 requirements).
- `R513-REJECTED-TOOLS` → `rejected` (measured comparison; no task authored).
- `R513-ROOT-NODE-TOOLCHAIN` → resolved by the tech-lead decision of 2026-12-21 (the owner named in the 513
  residual): retain the root `package.json`/`package-lock.json` toolchain unchanged (`ts-morph`, `ts-node`,
  `tsx`, `js-yaml`, `typescript`, `@types/*`); it is unexercised, no adopted gate scans the repository root
  (knip is scoped to `frontend/`), it is excluded from 514's dead-dependency scope, no exception entry is
  added, and it is revisited only if a future gate adopts the root toolchain. Closed 513/514 records are not
  edited; the resolved pending decision is removed from the plan's pending lists.
- `R513-TELEMETRY-THRESHOLDS`, `R513-TELEMETRY-SCOPE` → `pending_decision` owner Product Owner; recorded on
  517 `blocked_by`/`unblocked`; unblocks 517 alert rules/seams/tests/runbook/staged exercise and 518 telemetry
  verification. **Answered 2026-12-21** by the Product Owner; both findings now `reopen 517` (unstarted 517
  amended, answers recorded verbatim in its `amendments`; blocker removed; see the REPLAN entry above).
- `R513-SCHEDULE-AUTHORITY` → answered 2026-12-21 by the Product Owner (final decision pack 3; supersedes
  the initial pack selections); `reopen 522` (unstarted 522 amended, verbatim Russian original and English
  rendering recorded in its `amendments` and encoded in description/files/acceptance criteria/evidence/docs;
  blocker removed). Fixes weekly Monday 06:17 UTC (`17 6 * * 1`), manual `workflow_dispatch` on an approved
  revision, five previously approved first-stage scenarios, standard `ubuntu-24.04`, 120-minute workflow
  timeout with at most 90-minute measurement (5400 s manifest budget), 30-day small-report / 7-day
  bulky-artifact retention (PR-lane 7 days unchanged), Maintainer owner with notification-receipt
  verification, existing testing mechanism and reliable protected baseline, no separate framework, no
  matrix expansion, no automatic baseline update; 60-day inactivity disabling applies to public repositories.
- `R513-HOSTED-ACTIONS` → `pending_decision` owner Product Owner (still open; the only open ruling or
  action); recorded on 516 and 522 as an explicit outstanding acceptance prerequisite (removed from
  `blocked_by` so local implementation is dispatchable once `depends_on` is satisfied) and on 518 as
  hosted-verification input; unblocks 516/522 closure and acceptance evidence and 518 independent hosted
  verification. No hosted evidence exists yet; agents never push, dispatch or mutate branch protection.
- `R513-FRONTEND-BOUNDARY`, `R513-TEST-SHADOW` → `verified_no_change` at `4cec23eb` (documented boundary;
  test-shadow stays advisory).

### R516-STATIC-CLONE-01 disposition (EXTEND 2026-12-21, observed HEAD 7e56f9ba)

- `R516-STATIC-CLONE-01` → `reopen 517` by citation: the 517 record is closed (`done`, `1154bf87`) and is
  not reopened or edited, so the new member **525** cites 517 and states why its result is insufficient —
  the code 517 introduced creates an unlisted jscpd clone pair
  (`src/mkobi/core/operational_metrics.py <-> src/mkobi/queue_exporter.py`, 22 lines, 128 tokens at the
  approved 20/100 threshold) that fails the canonical `.\Makefile.ps1 static-quality` gate at `7e56f9ba`.
  Owner: DeepSeek implementor (525); evidence: the exact gate failure plus the jscpd report (4 pairs: 3
  reviewed baseline + 1 unlisted); target: task 525. Default remediation is refactor with the reviewed
  manifest byte-identical; a manifest entry may only be proposed with named owner/rationale/re-entry and
  independent review, never silently added. Verified by 518 (`verifies` and `depends_on` amended).

### Live planning handoff — REPLAN 2026-12-21 (observed HEAD b83fad68)

- Pending operation: none open. REPLAN amended unstarted 514/515/516/517/522 and appended 512 batch context;
  no status, milestone, closed record, new task or dependency edge changed.
- Pending decisions: `R513-ROOT-NODE-TOOLCHAIN` — owner tech-lead, decision request above, unblocks root
  toolchain disposition and 514 dead-dependency scope (514 excludes it meanwhile). `R513-TELEMETRY-THRESHOLDS`
  and `R513-TELEMETRY-SCOPE` — owner Product Owner, unblocks 517 and 518 telemetry verification.
  `R513-SCHEDULE-AUTHORITY` — owner Product Owner, unblocks 522 trigger/contract changes and hosted evidence.
- Blockers: 516 acceptance is blocked on PO hosted actions (`R513-HOSTED-ACTIONS`); 517 is blocked on the two
  PO telemetry decisions; 522 is blocked on `R513-SCHEDULE-AUTHORITY` and `R513-HOSTED-ACTIONS`. 514 is ready
  after closed 513; 515 after 514; 518 after 516/517/522. A pushed branch without a recorded matching run, or
  an unavailable runner, is a blocker and never a pass.
- Next actions: Tech Lead dispatches 514 (DeepSeek implementor) with the amended ownership/files; then 515;
  then 516 local wiring (acceptance pending PO hosted action); 517 after the PO telemetry decisions; 522 after
  the PO schedule/hosted decisions; 518 independent validation after all members are terminal. No runtime
  scheduler exists; the trigger is the next dispatch after 513's closure and, for 517/522/516 acceptance, the
  recorded Product Owner decisions/actions. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (external blocker gates now rendered on
  516/517/522) and `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot
  edit `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `2d55c81d69ce4186053229d9d3d5a987fe8f6ef38c16ba6eb1603fdd0964fb07` to
  `eb69f4da190f2946539397eb8e79216d7b64d4eb11a70f7d4978366767b1a64e` in the same commit.

### Live planning handoff — REPLAN 2026-12-21 (observed HEAD 9668a98b, 517 telemetry decisions)

- Pending operation: none open. REPLAN amended unstarted 517 (blocked_by removed, description/
  acceptance_criteria/source_findings updated, verbatim PO answers appended in `amendments`), appended 512
  `batch_context.updates`, updated this plan and rendered `docs/ROADMAP.md`; no status, milestone, closed
  record, new task or dependency edge changed.
- Pending decisions: `R513-ROOT-NODE-TOOLCHAIN` — owner tech-lead (unblocks root toolchain disposition and
  514 dead-dependency scope; 514 is closed, so the exclusion now lives in its record). `R513-SCHEDULE-AUTHORITY`
  — owner Product Owner (unblocks 522 trigger/contract changes and hosted evidence). `R513-HOSTED-ACTIONS` —
  owner Product Owner (unblocks 516/522 acceptance evidence and 518 hosted verification). Answered and closed
  for planning: `R513-TELEMETRY-THRESHOLDS` and `R513-TELEMETRY-SCOPE` (Product Owner, 2026-12-21; `reopen 517`).
- Blockers: 516 acceptance remains blocked on PO hosted actions (`R513-HOSTED-ACTIONS`; local implementation
  may proceed). 522 remains blocked on `R513-SCHEDULE-AUTHORITY` and `R513-HOSTED-ACTIONS`. 517 has no blocker
  left: `depends_on` 513 is closed `done` (`go` at `b83fad68`) and its former PO telemetry blockers are
  answered; it is dispatchable (serialize `docs/10-deployment/deployment.md` with 522). 514 and 515 are closed
  `done` (`84534dc0`, `9668a98b`); 518 waits on 516/517/522. A pushed branch without a recorded matching run,
  or an unavailable runner, is a blocker and never a pass.
- Next actions: Tech Lead dispatches 517 (DeepSeek implementor) with the approved threshold/owner/mechanism/
  scope/staging/frontend boundary now in its record; 516 local wiring next (acceptance pending PO hosted
  action); 522 after the PO schedule/hosted decisions; 518 independent validation after all members are
  terminal. No runtime scheduler exists; the trigger is the next dispatch and, for 516/522 acceptance and 518
  hosted verification, the recorded Product Owner actions. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (517 external blocker gates removed; Now block
  reads "512 in progress; next member 517 - Add operational regression telemetry and alerts") and
  `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot edit
  `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `199d8f59daa732f1eb45c154424e73222548e897a9cd44915d5d1f9a6e8b7e8f` to
  `65764bd9980e9e6cfe2159e7d3266e6bb4b2a829fc35fdbf854b563c72fb0b98` in the same commit.

### Live planning handoff — REPLAN 2026-12-21 (observed HEAD 1154bf87, PO pack 3 schedule authority and root toolchain)

- Pending operation: none open. REPLAN amended unstarted 516 (dispatch-blocking `blocked_by` removed,
  description/unblocked rewritten with originals in `superseded`, attributed amendment with the outstanding
  acceptance prerequisite; acceptance criteria, evidence, files, `tests_to_run` and `out_of_scope`
  unchanged) and unstarted 522 (`R513-SCHEDULE-AUTHORITY` and `R513-HOSTED-ACTIONS` removed from
  `blocked_by`, final PO decision recorded verbatim — Russian original plus English rendering — in
  `amendments` and encoded in description/files/acceptance criteria/evidence/documentation impact/
  `out_of_scope`, `source_findings` appends `R513-SCHEDULE-AUTHORITY`, `R513-HOSTED-ACTIONS` recorded as an
  outstanding acceptance prerequisite); appended 512 `batch_context.updates`; updated this plan and rendered
  `docs/ROADMAP.md`. Closed 513/514/515/517 records, 518, statuses, milestone state, new tasks and
  dependency edges are untouched.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, the only open item (candidate push/open
  PR, branch-protection/ruleset required handle(s), default-branch merge of the reviewed qualification
  workflow, authorized dispatches and read-only `GH_READ_TOKEN`); unblocks 516/522 acceptance evidence and
  518 hosted verification. Answered for planning: `R513-SCHEDULE-AUTHORITY` (Product Owner final decision,
  2026-12-21; `reopen 522`). Resolved by owner ruling: `R513-ROOT-NODE-TOOLCHAIN` (tech-lead, 2026-12-21:
  retain the root `package.json`/`package-lock.json` toolchain unchanged; no exception entry; revisit only
  if a future gate adopts it). `R513-TELEMETRY-THRESHOLDS` and `R513-TELEMETRY-SCOPE` answered (`reopen
  517`).
- Blockers: no dispatch blocker remains on 516: `depends_on` 514 and 515 are closed done (`84534dc0`,
  `9668a98b`), so the Tech Lead may dispatch 516 (DeepSeek implementor) for local wiring and
  workflow/selection tests; closure and acceptance still require `R513-HOSTED-ACTIONS` and exact hosted 521
  evidence at the matching SHA/run/attempt. 522 stays `depends_on` 516 and 515 (515 closed done): it is
  dispatchable for local implementation once 516 closes, with the same outstanding acceptance prerequisite
  `R513-HOSTED-ACTIONS`. 517 is closed done (`1154bf87`). 518 waits on 516/517/522. A pushed branch without
  a recorded matching run, or an unavailable runner, is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 516 (DeepSeek implementor) now with the recorded local scope;
  (2) after 516 closes `done`, Tech Lead dispatches 522 under the granted PO schedule/release authority
  (serialize shared CI/docs); (3) Product Owner performs `R513-HOSTED-ACTIONS` so 516/522 acceptance and
  518 hosted verification can be evidenced read-only via 521; (4) Tech Lead dispatches 518 (Codex validator)
  after 516/517/522 are terminal. No runtime scheduler exists; the trigger is the next dispatch and, for
  acceptance, the recorded Product Owner action. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (516/522 external blocker gates removed; Now
  block reads "512 in progress; next member 516 - Require bounded assurance gates in PR CI") and
  `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot edit
  `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `fcdb8ab4ad3f353eedbd6ca7c601495b8f44ede03c645123155cda8b8ce229e7` to
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` in the same commit.

### Live planning handoff — EXTEND 2026-12-21 (observed HEAD 7e56f9ba, R516-STATIC-CLONE-01)

- Pending operation: none open. EXTEND created member **525**
  (`.ai/tasks/todo/525-share-internal-metrics-http-helper.yaml`), appended 512 `batch_context.updates`,
  amended 518 (`verifies` and `depends_on` gain `525`; original lists verbatim in its `amendments`),
  updated this plan and rendered `docs/ROADMAP.md`. Closed 513/514/515/517 records, 516, 522, all
  statuses, milestone state and the registry are untouched; no original statement, criterion or list
  entry was rewritten (the 518 lists keep their originals verbatim in `superseded`).
- Finding disposition: `R516-STATIC-CLONE-01` → `reopen 517` by citation (closed 517 is cited by 525,
  which states why the 517 result is insufficient: the new unlisted jscpd clone pair
  `core/operational_metrics.py <-> queue_exporter.py`, 22 lines / 128 tokens, failing
  `.\Makefile.ps1 static-quality` at `7e56f9ba`). Default and expected remediation is refactor with the
  reviewed manifest byte-identical; a manifest entry may only be proposed with named owner/rationale/re-entry
  and independent review.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open item (candidate
  push/open PR, branch-protection/ruleset required handle(s), default-branch merge of the reviewed
  qualification workflow, authorized dispatches and read-only `GH_READ_TOKEN`); unblocks 516/522 acceptance
  evidence and 518 hosted verification. None of the Product Owner decisions of 2026-12-21 is reopened.
- Blockers: 525 has no dispatch blocker: `depends_on` 517 is closed `done` (`1154bf87`) and the
  `static-quality` gate already exists at `7e56f9ba`; 516's hosted acceptance (`R513-HOSTED-ACTIONS`) is a
  separate acceptance prerequisite and not a prerequisite of 525. 518 waits on 516, 517, 522 and 525. 522
  still waits on 516 and its own acceptance prerequisite. A pushed branch without a recorded matching run,
  or an unavailable runner, is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 525 (DeepSeek implementor) when the batch's dispatch slot frees —
  it is ready now; (2) 516's local scope remains dispatched as recorded (acceptance still requires
  `R513-HOSTED-ACTIONS`); (3) after 516 closes, dispatch 522; (4) Product Owner performs
  `R513-HOSTED-ACTIONS`; (5) after 516/522/525 are terminal, dispatch 518 (Codex validator), which now also
  verifies 525. No runtime scheduler exists; the trigger is the next dispatch and, for acceptance, the
  recorded Product Owner action. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (525 added to the PERF-04 hierarchy, the
  batch 512 internal-order graph and the global task graph; batch 512 now has 5 open members). The Now
  block reads "512 in progress; next member 525 - Deduplicate the internal metrics HTTP handling with one
  shared helper" because 525 has a shallower dependency depth than 516 at equal priority (517 is closed);
  516 remains ready too and the dispatch order stays the Tech Lead's. `roadmap check` exits 0 with 0 fail
  and the pre-existing 53 warnings. The planner cannot edit `tests/test_roadmap_render.py`; the Implementor
  must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `9c897218eb27858f7660013d1156e187e5bc94f2926970518201ce526687cd59` in the same commit.

### R516-ASSURANCE-PARITY-01 disposition (EXTEND 2026-12-21, observed HEAD b9c9e5ee)

- `R516-ASSURANCE-PARITY-01` → `reopen 515` by citation: the 515 record is closed (`done`, closure
  revision `84534dc0`; implementation/fix revisions `9668a98b`/`6b0d9b85`) and is not reopened or edited,
  so the new member **526** cites 515 and states why its result is insufficient — the first hosted
  execution of the 516 PR gate (run 50841492612, attempt 1, head `b9c9e5ee`, merge `a366bc73`, job
  `ci-assurance-performance` id 156914568769, artifact id 17455452582) failed at exit 2 with
  `runner_unavailable` because `_production_parity` byte-compares the origin's `docker/docker-compose.yml`
  SHA-256 with the workflow-checkout compose on a declared matched cross-revision `pull_request` lane
  where the base arm origin is `4cec23eb` and only closed 517's benign `APP__REVISION` env additions
  differ, and `performance_regression` discards the runner's captured stdout/stderr so failure codes never
  reach the report. Owner: DeepSeek implementor (526); evidence: the hosted run/report identity plus
  `git diff 4cec23eb b9c9e5ee -- docker/docker-compose.yml`; target: task 526. The cross-revision
  remediation verifies every arm origin's production pins/limits independently against the approved
  constants on the declared lane while preserving the existing byte-equality contract for
  `manual_dispatch`/same-revision runs and failing closed on any changed pin or limit; the attribution
  remediation surfaces bounded sanitized runner failure codes in the comparison report and gate output.
  Verified by 518 (`verifies` and `depends_on` amended).

### Live planning handoff — EXTEND 2026-12-21 (observed HEAD b9c9e5ee, R516-ASSURANCE-PARITY-01)

- Pending operation: none open. EXTEND created member **526**
  (`.ai/tasks/todo/526-repair-cross-revision-production-parity-and-runner-failure-attribution.yaml`),
  appended 512 `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `526`; prior lists
  verbatim in its `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed
  513/514/515/517/525 records, 516, 522, all statuses, milestone state and the registry are untouched; no
  original statement, criterion or list entry was rewritten (the 518 lists keep their originals verbatim
  in `superseded`).
- Finding disposition: `R516-ASSURANCE-PARITY-01` → `reopen 515` by citation (closed 515 is cited by 526,
  which states why the 515 result is insufficient on the declared matched cross-revision `pull_request`
  lane: origin/workflow compose byte-inequality on benign non-pin env differences, plus discarded runner
  failure codes; remediation is independent per-origin pin/limit verification on that lane with
  fail-closed pins/limits and bounded sanitized failure attribution in the report and gate output).
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open item (candidate
  push/open PR, branch-protection/ruleset required handle(s), default-branch merge of the reviewed
  qualification workflow, authorized dispatches and read-only `GH_READ_TOKEN`); unblocks 516/522
  acceptance evidence and 518 hosted verification. None of the Product Owner decisions of 2026-12-21
  (5% noise rule, +10% regression boundary, protected immutable reference, no threshold/pin/limit
  relaxation), the 513 toolchain selection or the batch constraints is reopened.
- Blockers: 526 has no dispatch blocker: `depends_on` 515 is closed `done` and the runner/comparison
  modules already exist at `b9c9e5ee` (516's hosted acceptance `R513-HOSTED-ACTIONS` is a separate
  acceptance prerequisite and not a prerequisite of 526). 516 remains dispatchable/pending hosted
  acceptance at its local implementation `b9c9e5ee`; 522 stays `depends_on` 516 and 515; 518 waits on
  516, 517 (closed), 522, 525 (closed) and 526. A pushed branch without a recorded matching run, or an
  unavailable runner, is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 526 (DeepSeek implementor) — it is ready now — or continues the
  recorded 516 local/hosted lane; (2) Product Owner performs `R513-HOSTED-ACTIONS` (push/open PR,
  branch protection required handle(s), default-branch workflow merge, authorized runs, read-only
  `GH_READ_TOKEN`) so 516/522 acceptance and 518 hosted verification can be evidenced read-only via 521;
  (3) after 516 closes, dispatch 522; (4) after 516/522/526 are terminal, dispatch 518 (Codex validator),
  which now also verifies 526. No runtime scheduler exists; the trigger is the next dispatch and, for
  acceptance, the recorded Product Owner action. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (526 added to the PERF-04 hierarchy, the
  batch 512 internal-order graph and the global task graph; batch 512 now has 5 open entries including
  the parent). The Now block reads "512 in progress; next member 516 - Require bounded assurance gates
  in PR CI" because 516 and 526 share priority and dependency depth and the lower id is rendered first;
  both are ready and the dispatch order stays the Tech Lead's. `roadmap check` exits 0 with 0 fail and
  the pre-existing 53 warnings. The planner cannot edit `tests/test_roadmap_render.py`; the Implementor
  must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `74d3769d4d1dc5cd619bf3da5caa800042c4c51af0b288fd3498cfa51d4bb519` in the same commit.

### R526-CELL-FAILURE-DETAIL-01 disposition (EXTEND 2026-12-21, observed HEAD 99c335d0)

- `R526-CELL-FAILURE-DETAIL-01` → `reopen 526` by citation: the 526 record is closed (`done`, its record is
  in `.ai/tasks/done/`, implementation committed at `99c335d0`) and is not reopened or edited, so the new
  member **527** cites 526 and states why its result is insufficient — the second hosted execution of the 516
  PR gate (run 50850903884, attempt 1, event `pull_request`, head `99c335d0`, merge `3523fb33`, job
  `ci-assurance-performance` id 156947359079, artifact `assurance-performance-50850903884-1` id 17460402012)
  passes runner parity/suitability and the base arm (cleanup base_passed true; candidate cleanup passed) but
  the candidate arm exited 1 with `regression_verdict` fail/`runner_failed` and
  `runner_invocation_failure: {arm: candidate, returncode: 1, failures: ["read_3x:failed"]}`: the attribution
  stops at the top-level fields while the arm result document's `cells` carry the per-cell `failures` and
  `oracles.correctness.checks` evidence (`failure:<code>` names with `detail`) that would attribute the
  `read_3x` failure. Owner: DeepSeek implementor (527); evidence: the hosted run/report/artifact identity
  plus `qualification_runner` cell result shape; target: task 527. 527 extends the bounded sanitized runner
  failure attribution to collect per-cell failure entries (cell name, its `failures`, failing
  `oracles.correctness.checks` names and a bounded sanitized detail excerpt) within the existing attribution
  entry/character limits and sanitizer, surfaced under `runner_invocation_failure` and in the printed gate
  summary, keeping every existing field/behaviour; no pin, limit, threshold, reference, manifest or gate
  change; the actual `read_3x` defect remediation is a later step informed by the surfaced code. Verified by
  518 (`verifies` and `depends_on` amended).

### Live planning handoff — EXTEND 2026-12-21 (observed HEAD 99c335d0, R526-CELL-FAILURE-DETAIL-01)

- Pending operation: none open. EXTEND created member **527**
  (`.ai/tasks/todo/527-surface-per-cell-runner-failure-attribution.yaml`), appended 512
  `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `527`; prior lists verbatim in its
  `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed 513/514/515/517/525/526 records,
  516, 522, all statuses, milestone state and the registry are untouched; no original statement, criterion or
  list entry was rewritten (the 518 lists keep their originals verbatim in `superseded`).
- Finding disposition: `R526-CELL-FAILURE-DETAIL-01` → `reopen 526` by citation (closed 526 is cited by 527,
  which states why the 526 result is insufficient: the hosted candidate-arm failure `read_3x:failed`
  is attributed only at the top level while the arm result document carries the typed per-cell failure codes
  and check details; remediation is bounded sanitized per-cell attribution in the report and gate output).
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open item (candidate
  push/open PR, branch-protection/ruleset required handle(s), default-branch merge of the reviewed
  qualification workflow, authorized dispatches and read-only `GH_READ_TOKEN`); unblocks 516/522 acceptance
  evidence and 518 hosted verification. None of the Product Owner decisions of 2026-12-21 (5% noise rule,
  +10% regression boundary, protected immutable reference, no threshold/pin/limit relaxation), the 513
  toolchain selection or the batch constraints is reopened.
- Blockers: 527 has no dispatch blocker: `depends_on` 526 is closed `done` and the comparison module/tests
  already exist at `99c335d0` (516's hosted acceptance `R513-HOSTED-ACTIONS` is a separate acceptance
  prerequisite and not a prerequisite of 527). 516 remains dispatchable/pending hosted acceptance at its
  local implementation; 522 stays `depends_on` 516 and 515; 518 waits on 516, 517 (closed), 522, 525
  (closed), 526 (closed) and 527. A pushed branch without a recorded matching run, or an unavailable runner,
  is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 527 (DeepSeek implementor) — it is ready now — or continues the
  recorded 516/522 local/hosted lane; (2) Product Owner performs `R513-HOSTED-ACTIONS` (push/open PR,
  branch protection required handle(s), default-branch workflow merge, authorized runs, read-only
  `GH_READ_TOKEN`) so 516/522 acceptance and 518 hosted verification can be evidenced read-only via 521;
  (3) after 516 closes, dispatch 522; (4) after 516/522/527 are terminal, dispatch 518 (Codex validator),
  which now also verifies 527; the actual `read_3x` defect remediation is a later step informed by the
  surfaced per-cell code. No runtime scheduler exists; the trigger is the next dispatch and, for acceptance,
  the recorded Product Owner action. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (527 added to the PERF-04 hierarchy, the
  batch 512 internal-order graph and the global task graph; batch 512 now has 5 open entries including
  the parent). The Now block reads "512 in progress; next member 516 - Require bounded assurance gates
  in PR CI" because 516 and 527 share priority and dependency depth and the lower id is rendered first;
  both are ready and the dispatch order stays the Tech Lead's. `roadmap check` exits 0 with 0 fail and
  the pre-existing 53 warnings. The planner cannot edit `tests/test_roadmap_render.py`; the Implementor
  must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `a9d5089d3252b3df8d3d14fc7acdff3d5ff8421db54ac873ce40df22f0635f94` in the same commit.

### R516-REFERENCE-GATING-01 disposition (EXTEND 2026-12-21, observed HEAD 6bc9ca8f)

- `R516-REFERENCE-GATING-01` → `new task` 528 (with citation of closed 515/526/527 for the module
  lineage; no closed record is reopened or edited). The approved no-pass policy makes the
  fixed-reference (cumulative drift) comparison `inconclusive` (`reference_comparison_not_permitted`)
  because the only protected reference is the initial, noise-rejected 510 reference
  (`comparison_permitted` false in every cell), so every runtime-required PR fails the gate even when
  the matched base/candidate comparison passes; hosted run 50859332041 job 156976686741 failed first
  on the transient hosted-harness flake (`baseline_1x:stack:up_app: app/rq-worker failed to become
  healthy`) but the structural issue stands for a fully passing arms run. Authority: Product Owner
  bounded exception of 2026-12-21 (`.ai/tmp/batch-512/po-decisions-4.md`, Russian original and English
  rendering recorded verbatim in 528's description and above); accountable owner for the re-entry
  condition: Tech Lead; authorization authority for the hosted load test and the reseed: Product
  Owner; re-entry trigger: the protected reference is reseeded with `comparison_permitted: true`
  after an independently reviewed qualification, after which the fixed-reference comparison becomes
  gating automatically with no code toggle. Disposition: new member 528 makes the fixed-reference
  comparison advisory and non-gating while the reference does not permit comparison (typed
  status/reason, `gating: false`, owner `tech-lead`, authorization `product-owner`, re-entry
  condition), keeps every active regression check enabled, drives the overall verdict from the
  matched base/candidate comparison and deterministic guards, restores gating automatically from the
  verified reference state (no flag/argument/env/constant toggle), records the exception in the report
  and gate summary, updates `docs/06-backend/testing.md` and appends `PERF-R18` to
  `docs/00-overview/decision-register.md`. Rejected alternative recorded in the row: blocking every
  runtime-required PR until a reseed. No threshold, pin, limit, noise rule, protected reference or
  manifest change; no automatic reseed; no dependency. Verified by 518 (`verifies` and `depends_on`
  amended).

### Live planning handoff — EXTEND 2026-12-21 (observed HEAD 6bc9ca8f, R516-REFERENCE-GATING-01)

- Pending operation: none open. EXTEND created member **528**
  (`.ai/tasks/todo/528-bound-fixed-reference-comparison-until-reference-reseeded.yaml`), appended 512
  `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `528`; prior lists verbatim
  in its `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed
  513/514/515/517/525/526/527 records, 516 and 522 fields, all statuses, milestone state and the
  registry are untouched; no original statement, criterion or list entry was rewritten (the 518 lists
  keep their originals verbatim in `superseded`).
- Finding disposition: `R516-REFERENCE-GATING-01` → `new task` 528 under the Product Owner bounded
  exception of 2026-12-21; the accountable owner for the re-entry condition is the Tech Lead (next
  agreed hosted load test and independently reviewed reseed proposal) and the authorization authority
  is the Product Owner (PERF-R12/PERF-R17).
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling or
  action (candidate push/open PR, branch-protection/ruleset required handle(s), default-branch merge
  of the reviewed qualification workflow, authorized dispatches and read-only `GH_READ_TOKEN`);
  unblocks 516/522 acceptance evidence and 518 hosted verification. New standing **re-entry
  obligation** (not a decision; an owner obligation with a trigger): Tech Lead obtains a reliable
  baseline at the next agreed hosted load test and prepares the independently reviewed reference
  reseed with `comparison_permitted: true`, authorized by the Product Owner; that reseed
  automatically restores the gating fixed-reference comparison with no code toggle. None of the
  Product Owner decisions of 2026-12-21 (5 % noise rule, +10 % regression boundary, protected
  immutable reference, threshold authority, no threshold/pin/limit relaxation, bounded exception) is
  reopened.
- Blockers: 528 has no dispatch blocker: `depends_on` 527 is closed `done` (`6bc9ca8f`) and the
  comparison module/tests already exist there (516's hosted acceptance `R513-HOSTED-ACTIONS` is a
  separate acceptance prerequisite and not a prerequisite of 528). 516 remains
  dispatchable/pending hosted acceptance at its local implementation; 522 stays `depends_on` 516 and
  515; 518 waits on 516, 517 (closed), 522, 525 (closed), 526 (closed), 527 (closed) and 528. A
  pushed branch without a recorded matching run, or an unavailable runner, is an acceptance blocker
  and never a pass.
- Next actions: (1) Tech Lead dispatches 528 (DeepSeek implementor) — it is ready now — or continues
  the recorded 516/522 local/hosted lane; (2) Product Owner performs `R513-HOSTED-ACTIONS` (push/open
  PR, branch protection required handle(s), default-branch workflow merge, authorized runs, read-only
  `GH_READ_TOKEN`) so 516/522 acceptance and 518 hosted verification can be evidenced read-only via
  521; (3) Tech Lead schedules the next agreed hosted load test and prepares the independently
  reviewed reference reseed (re-entry obligation); (4) after 516 closes, dispatch 522; (5) after
  516/522/528 are terminal, dispatch 518 (Codex validator), which now also verifies 528 and checks
  that the bounded exception is recorded, owner-named and automatically reversible. No runtime
  scheduler exists; the trigger is the next dispatch, the recorded Product Owner action and the next
  agreed hosted load test. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (528 added to the PERF-04 hierarchy,
  the batch 512 internal-order graph and the global task graph; PERF-04 open count 4 → 5; batch 512
  now has 5 open entries including the parent). The Now block still reads "512 in progress; next
  member 516 - Require bounded assurance gates in PR CI" because 516 and 528 share priority and the
  lower id is rendered first; both are ready and the dispatch order stays the Tech Lead's.
  `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot edit
  `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `1834dc2bfe81e137e0d0791e8e76e3d58e40933c57eb9ee566109d067dff9373` in the same commit.

### R516-PR-LANE-CALIBRATION-01 disposition (EXTEND 2026-12-22, observed HEAD 1ab5b02c)

- `R516-PR-LANE-CALIBRATION-01` → `new task` 529 (with citation of closed 515/526/527/528 for the
  module lineage; no closed record is reopened or edited). The Product Owner's 2026-12-22 decision
  (`.ai/tmp/batch-512/po-decisions-5.md`, selected option "Evidence-calibrated PR lane (Recommended)")
  calibrated three PR-lane evidence boundaries from the hosted attempt-2 data of run 50866171266 (artifact
  `assurance-performance-50866171266-2` id 17518870288; attempt 3 artifact
  `assurance-performance-50866171266-3` id 17519373524 was the known transient `read_3x:stack:up_app`
  hosted flake): (1) CPU-percent resource counters (`resource_peaks.<service>.peak_cpu_percent`, unit
  percent) stay gating but require BOTH the +10% relative boundary AND an absolute increase greater than
  5.0 percentage points (2.68 → 3.13 / +0.45 pp noise no longer trips; 18.88 → 23.91 / +5.03 pp still
  does), while memory, storage/database bytes, SQL `pg_delta` counts, queue depth and every other counter
  keep the relative-only +10% boundary; (2) the timing regression verdict uses the robust MEDIAN delta at
  the unchanged +10% boundary, with p95 still reported/supporting (`p95_delta`, `p95_valid`,
  `p95_regression`) and the absolute DIA 200 ms p95 target verdict unchanged, separate and still
  computed from p95 (read_3x options p95 +13.3% at n=30 with median +1.1% no longer gates); (3) the
  noise-rejection threshold is envelope-aware — 10% A/A median and host duty-cycle drift on the
  `pr_bounded` envelope only (the observed 8.2761% drift becomes stable/permitted) and 5% on every other
  envelope and in the qualification runner / 510 first-stage reference semantics — re-evaluated per
  comparison with the effective threshold and source recorded in `noise.rule` and the effective
  thresholds reported in the policy block and summary; >10% on `pr_bounded` is still
  rejected/inconclusive/no-pass. Conditions retained: all active correctness/regression checks stay
  enabled, the 528 fixed-reference bounded exception and no-pass rules remain, and the decision row
  records evidence, owner (Tech Lead), authorization authority (Product Owner) and review/re-entry.
  Owner: DeepSeek implementor (529); evidence: hosted artifacts above plus
  `.ai/tools/performance_regression.py` (`_compare_counters`, `_delta_record`, `_shape_regression`,
  `_compare_shapes`, `_compare_cell_core`, `re_evaluate_noise`, `_reference_noise_permitted_by_reference`,
  `Envelope`, `_empty_report`, `_target_verdict`) and `qualification_runner.evaluate_noise` /
  `NOISE_MAX_DRIFT_FRACTION`; target: task 529. Rejected alternatives recorded in the `PERF-R19` row:
  keeping the 5% noise rule + p95 gating + relative-only CPU counters; a documentation-only passing
  control. `docs/06-backend/testing.md` records the calibration and `docs/00-overview/decision-register.md`
  appends `PERF-R19`. No other threshold, pin, limit, protected reference or manifest change; no new
  dependency; no code toggle. The observed `read_3x` CPU-percent counters (app +5.03 pp, db +5.53 pp,
  both also > +10% relative) still exceed the calibrated boundary, so the real `read_3x` regression
  remains flagged and its remediation is not part of 529. Verified by 518 (`verifies` and `depends_on`
  amended).

### Live planning handoff — EXTEND 2026-12-22 (observed HEAD 1ab5b02c, R516-PR-LANE-CALIBRATION-01)

- Pending operation: none open. EXTEND created member **529**
  (`.ai/tasks/todo/529-calibrate-pr-lane-evidence-boundaries.yaml`), appended 512
  `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `529`; prior lists verbatim
  in its `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed
  513/514/515/517/525/526/527/528 records, 516 and 522 fields, all statuses, milestone state and the
  registry are untouched; no original statement, criterion or list entry was rewritten (the 518 lists
  keep their originals verbatim in `superseded`).
- Finding disposition: `R516-PR-LANE-CALIBRATION-01` → `new task` 529 under the Product Owner
  decision of 2026-12-22 (the three bounded PR-lane calibrations); closed 515/526/527/528 cited for
  lineage only.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling or
  action (candidate push/open PR, branch-protection/ruleset required handle(s), default-branch merge
  of the reviewed qualification workflow, authorized dispatches and read-only `GH_READ_TOKEN`);
  unblocks 516/522 acceptance evidence and 518 hosted verification. The standing **re-entry obligation**
  of 528 remains (Tech Lead obtains a reliable baseline at the next agreed hosted load test and prepares
  the independently reviewed reference reseed; Product Owner authorizes; automatic restoration with no
  code toggle). None of the earlier Product Owner decisions (2026-12-21: 5% noise rule, +10%
  regression boundary, protected immutable reference, threshold authority, bounded fixed-reference
  exception) is reopened; the 2026-12-22 calibration amends only the three named PR-lane boundaries and
  is itself recorded as `PERF-R19` with review/re-entry.
- Blockers: 529 has no dispatch blocker: `depends_on` 528 is closed `done` (`1ab5b02c`) and the
  comparison module/tests already exist there (516's hosted acceptance `R513-HOSTED-ACTIONS` is a
  separate acceptance prerequisite and not a prerequisite of 529). 516 remains dispatchable/pending
  hosted acceptance at its local implementation; 522 stays `depends_on` 516 and 515; 518 waits on 516,
  517 (closed), 522, 525 (closed), 526 (closed), 527 (closed), 528 (closed) and 529. A pushed branch
  without a recorded matching run, or an unavailable runner, is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 529 (DeepSeek implementor) — it is ready now — or continues
  the recorded 516/522 local/hosted lane; (2) Product Owner performs `R513-HOSTED-ACTIONS` (push/open
  PR, branch protection required handle(s), default-branch workflow merge, authorized runs, read-only
  `GH_READ_TOKEN`) so 516/522 acceptance and 518 hosted verification can be evidenced read-only via
  521; (3) Tech Lead schedules the next agreed hosted load test and prepares the independently
  reviewed reference reseed (528 re-entry obligation); (4) after 516 closes, dispatch 522; (5) after
  516/522/529 are terminal, dispatch 518 (Codex validator), which now also verifies 529 and checks
  that each calibration is bounded to its approved scope, that every active regression check stays
  enabled and that the effective thresholds are recorded in the report. No runtime scheduler exists;
  the trigger is the next dispatch, the recorded Product Owner action and the next agreed hosted load
  test. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (529 added to the PERF-04 hierarchy,
  the batch 512 internal-order graph and the global task graph; PERF-04 open count 4 → 5; batch 512
  now has 5 open entries including the parent). The Now block reads "512 in progress; next member
  516 - Require bounded assurance gates in PR CI" because 516 and 529 share priority and dependency
  depth and the lower id is rendered first; both are ready and the dispatch order stays the Tech
  Lead's. `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot
  edit `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `f18b92eb3cbcecdc20b3654d4fecd7382a2a8ec9e65018673ea9deadeb344c9a` in the same commit.

### R516-PR-LANE-CALIBRATION-02 disposition (EXTEND 2026-12-22, observed HEAD 8bea2074)

- `R516-PR-LANE-CALIBRATION-02` → `new task` 530 (with citation of closed 515/526/527/528/529 for the
  comparison-module lineage and closed 517/525 for the scenario/telemetry lineage; no closed record
  is reopened or edited). Attribution (2026-12-22): the Product Owner clarified that regression-gate
  design, statistics and thresholds are the Tech Lead's responsibility; the Product Owner owns the
  requirement (detect regressions, do not disable active regression checks, no thresholds from an
  unreliable baseline). The User confirmed the Tech Lead's recommendations, and the pack files were
  retitled: `.ai/tmp/batch-512/po-decisions-6.md` is now "Tech Lead design decisions - pack 6
  (second PR-lane calibration + stack diagnostics), 2026-12-22" (and pack 5 likewise). The decisions
  are Tech Lead design decisions under that Product Owner requirement, NOT Product Owner decisions;
  the recorded pack-5 calibration values (`PERF-R19`, owner label) are Tech Lead design decisions
  too, and `PERF-R19`'s "Product Owner PR-lane calibration decision" label is corrected by the
  appended `PERF-R20` row without rewriting any existing register row or editing the closed 529
  record. Evidence: hosted run 51024102254 (head `8bea2074`): attempts 1 and 2 (artifacts
  `assurance-performance-51024102254-1` id 17530524867 and id 17535082335) failed on the known
  transient `stack:up_app` hosted-harness flake with no container logs captured; attempt 3 (artifact
  `assurance-performance-51024102254-3` id 17540146966) completed both arms (correctness/cleanup
  passed) and returned overall `inconclusive` / `noise_rejected` (exit 2) for three noise-driven
  reasons — (a) single-observation publication stages gated the otherwise flat `baseline_1x` cell
  (`fresh_1x.publish_ms` 2996.446 → 4169.028 ms +39.13%, `fresh_1x.queue_wait_ms` 2996.446 →
  4169.027 ms +39.13% / +1.17 s worker scheduling wait, while shape medians were within
  −4.6%..+0.5% and `db.peak_cpu_percent` +4.81 pp stayed below the 5.0 pp floor); (b)
  `resource_peaks.redis.peak_memory_mib` 4.4 → 5.5 MiB (+1.1 MiB, +25%) was flagged because memory
  counters had no absolute floor; (c) `read_3x` candidate A/A drift 11.82% exceeded the 10% PR-lane
  threshold (observed A/A drifts 0.1%..11.82%) so the cell was noise-rejected while medians were
  flat (+0.47%, −0.10%) and p95 +1.53% / +22.95% (not gating). Decisions recorded in the retitled
  pack: "Non-gating advisory on pr_bounded (Recommended)", "Relative >+10% AND absolute >32 MiB
  (Recommended)", "Raise PR-lane threshold to 15% (Recommended)", "Add bounded stack diagnostics
  (Recommended)", plus D5 (bounded automatic harness retry for the transient stack-up failure).
  Owner: DeepSeek implementor (530); target: task 530. 530 implements the bounded changes plus D5:
  (1) in `.ai/tools/performance_regression.py` the
  publication-stage timing boundary becomes envelope-aware — single-observation publication stage
  deltas on `pr_bounded` stay reported unchanged (`base`, `candidate`, `delta`,
  `relative_delta_fraction`, `observed_boundary_exceeded`, `comparison_permitted`) but are
  advisory/non-gating in `_compare_publication`, `_compare_cell_core`, `_cell_verdict_from_evidence`,
  the report and the policy summary, while multi-observation shape medians, counters, correctness and
  cleanup keep gating and `first_stage_approved` keeps its publication gating under a separate
  authorization (no toggle/flag/env/constant); (2) `resource_peaks.<service>.peak_memory_mib`
  counters exceed only when BOTH relative > +10% AND an absolute increase > 32 MiB hold
  (4.4 → 5.5 MiB does not exceed; 100 → 140 MiB does), with the delta record stating the
  rule/floor/flags and the CPU-percent 5.0 pp floor and every other counter boundary unchanged;
  (3) `PR_ENVELOPE_NOISE_MAX_DRIFT_FRACTION = 0.15` on `pr_bounded` while
  `NOISE_MAX_DRIFT_FRACTION = 0.05` stays the reference/qualification rule,
  `first_stage_approved` and `qualification_runner.NOISE_MAX_DRIFT_FRACTION`/`evaluate_noise`/510
  first-stage reference semantics, with effective threshold and the Tech Lead design attribution
  (`PERF-R19`/`PERF-R20`, replacing the "PERF-R19 / Product Owner PR-lane calibration decision
  2026-12-22" source string and policy `basis` wording) in `noise.rule` and the policy
  block/summary; (4) in `tests/dashboard_packages/qualification_first_stage_scenario.py`
  bounded sanitized `docker compose ps` status/state summaries and capped `docker compose logs
  --tail N` excerpts for `app`/`rq-worker` are captured on `stack:up_app` failure and attached to
  the failed check detail (shadow-secret redaction plus absolute-path/bearer/credential/token
  scrubbing, bounded caps and short timeouts, diagnostic failures swallowed, no extra commands or
  behavior change on success, cleanup preserved), surfaced through the runner's cell result and
  527's per-cell attribution with no `qualification_runner.py` change; (D5) `execute_comparison`
  retries an arm once when its runner result is `runner_failed` (or otherwise unavailable) AND the
  attribution/`cell_failures` identifies the transient `stack:up_app` health failure, within the
  remaining `pr_bounded` envelope wall budget (900 s unchanged; insufficient budget skips the retry
  with a recorded marker; never for correctness/oracle, regression-boundary, invalid-reference,
  missing-evidence or other failures; retry recorded in report/failure path; verdict rules
  unchanged). Tests extend `tests/test_performance_regression.py` and
  `tests/dashboard_packages/test_qualification_first_stage_scenario.py`; existing tests deliberately
  updated under the approved decisions are enumerated in closure evidence. `docs/06-backend/testing.md`
  records the Tech Lead design calibrations (attribution corrected), stack-up diagnostics and
  bounded retry, and `docs/00-overview/decision-register.md`
  appends `PERF-R20` as a Tech Lead design ruling (owner `tech-lead`, Tech Lead design authority
  under the Product Owner regression-detection requirement; no Product Owner authorization
  authority named; includes D5 and the `PERF-R19` attribution correction; rejected alternatives:
  keep publication stages gating; keep the 10% PR-lane noise threshold; relative-only memory
  counters; no diagnostics; no bounded retry). No other threshold, pin, limit,
  protected reference or manifest change; no new dependency; no code toggle. Verified by 518
  (`verifies` and `depends_on` amended; 518 verifies the Tech Lead-owned calibration
  values/attribution and the bounded auto-retry behaviour).

### Live planning handoff — EXTEND 2026-12-22 (observed HEAD 8bea2074, R516-PR-LANE-CALIBRATION-02)

- Pending operation: none open. EXTEND created member **530**
  (`.ai/tasks/todo/530-calibrate-pr-lane-advisory-boundaries-and-stack-up-diagnostics.yaml`),
  appended 512 `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `530`; prior
  lists verbatim in its `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed
  513/514/515/517/525/526/527/528/529 records, 516 and 522 fields, all statuses, milestone state and
  the registry are untouched; no original statement, criterion or list entry was rewritten (the 518
  lists keep their originals verbatim in `superseded`).
- Finding disposition: `R516-PR-LANE-CALIBRATION-02` → `new task` 530 under the Tech Lead design
  decisions of 2026-12-22 taken under the Product Owner regression-detection requirement and
  confirmed by the User (four bounded calibrations/diagnostics plus D5 bounded transient harness
  retry; attribution corrected from "Product Owner decision", the pack-5/`PERF-R19` values are Tech
  Lead design decisions too); closed 515/526/527/528/529 and 517/525 cited for lineage only.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling or
  action (candidate push/open PR, branch-protection/ruleset required handle(s), default-branch merge
  of the reviewed qualification workflow, authorized dispatches and read-only `GH_READ_TOKEN`);
  unblocks 516/522 acceptance evidence and 518 hosted verification. The standing **re-entry
  obligation** of 528 remains (Tech Lead obtains a reliable baseline at the next agreed hosted load
  test and prepares the independently reviewed reference reseed; Product Owner authorizes; automatic
  restoration with no code toggle). None of the earlier 2026-12-21 decisions or the recorded pack-5
  calibration values (5% reference noise rule, +10% regression boundary, CPU-percent floor,
  median-gated timing verdict, bounded fixed-reference exception) is reopened; the pack-6 Tech Lead
  design decisions amend only the named boundaries/diagnostics/D5 and are recorded as `PERF-R20` with
  review/re-entry. Regression-gate design, statistics and thresholds are the Tech Lead's
  responsibility; the Product Owner retains the requirement.
- Blockers: 530 has no dispatch blocker: `depends_on` 529 is closed `done` (`8bea2074`) and the
  comparison module, scenario and tests already exist there (516's hosted acceptance
  `R513-HOSTED-ACTIONS` is a separate acceptance prerequisite and not a prerequisite of 530). 516
  remains dispatchable/pending hosted acceptance at its local implementation; 522 stays `depends_on`
  516 and 515 and shares `docs/06-backend/testing.md` (serialize the shared document edit with 530);
  518 waits on 516, 517 (closed), 522, 525 (closed), 526 (closed), 527 (closed), 528 (closed),
  529 (closed) and 530. A pushed branch without a recorded matching run, or an unavailable runner,
  is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 530 (DeepSeek implementor) — it is ready now — or continues
  the recorded 516/522 local/hosted lane (serialize the shared `docs/06-backend/testing.md` edit);
  (2) Product Owner performs `R513-HOSTED-ACTIONS` (push/open PR, branch protection required
  handle(s), default-branch workflow merge, authorized runs, read-only `GH_READ_TOKEN`) so 516/522
  acceptance and 518 hosted verification can be evidenced read-only via 521; (3) Tech Lead schedules
  the next agreed hosted load test and prepares the independently reviewed reference reseed (528
  re-entry obligation); (4) after 516 closes, dispatch 522; (5) after 516/522/530 are terminal,
  dispatch 518 (Codex validator), which now also verifies 530 and checks that the Tech Lead-owned
  calibration values and their corrected attribution are recorded, that the publication-stage
  advisory is bounded to `pr_bounded`, that the memory floor/noise threshold changes match the
  approved numbers, that every other active regression check stays enabled, that the bounded
  auto-retry is limited to the transient stack class within the remaining wall budget and masks no
  real regression/correctness failure, and that the stack-up diagnostics are bounded, sanitized and
  change nothing on success. No runtime scheduler exists; the trigger is the next dispatch, the
  recorded Product Owner action and the next agreed hosted load test. Do not release on individual
  member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (530 added to the PERF-04 hierarchy,
  the batch 512 internal-order graph and the global task graph; PERF-04 open count 4 → 5; batch 512
  now has 5 open entries including the parent). The Now block reads "512 in progress; next member
  516 - Require bounded assurance gates in PR CI" because 516 and 530 share priority and 516 has the
  shallower dependency depth; both are ready and the dispatch order stays the Tech Lead's.
  `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot edit
  `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `2e1aeb01f43ab8062cf9e270487a95636aaad9d73ba169b9f6b8fa056c8403f4` in the same commit.

### R516-PR-LANE-EVIDENCE-03 disposition (EXTEND 2026-12-22, observed HEAD cb453015)

- `R516-PR-LANE-EVIDENCE-03` → `new task` 531 (with citation of closed 530 for the implementation
  lineage and closed 515/526/527/528/529 for the comparison-module lineage; no closed record is
  reopened or edited). The finding is a defect in the 530 implementation, not a new policy ruling:
  hosted run 51055443359 on PR #1 (head `cb453015`), attempt 1 (artifact
  `assurance-performance-51055443359-1` id 17546118530, exit 1 `runner_failed`, arm base) and
  attempt 2 (artifact `assurance-performance-51055443359-2` id 17548504220, exit 2
  `inconclusive`/`noise_rejected`), reports `.ai/tmp/run-51055443359/a1/out/report.json` and
  `a2/out/report.json`, show two defects: (1) primary — on `read_3x` of attempt 2 the base cell's
  recorded noise status was `rejected` because the 510 scenario computes A/A with the runner's 5%
  rule (`aa_median_drift_fraction: 0.050634`, busy 0.005; candidate stable A/A 3.36%) and
  `re_evaluate_noise` honours a recorded rejection as a rejection, so the approved 15%
  `pr_bounded` envelope threshold (`PERF-R19`/`PERF-R20`) never took effect on such cells although
  the comparison is permitted under 15% (shape medians +1.36% / +5.79% within +10%, p95 +1.14% /
  −5.17% reported only, no counter exceeded, publication stages advisory; `baseline_1x` already
  PASS); (2) secondary — the transient `stack:up_app` retry allowance is per job invocation
  (`retried_arms` persists across confirmation attempts), so after a successful base-arm retry on
  attempt 1 the second transient on the bounded confirmation rerun was refused
  (`retry_limit_reached`) → `runner_failed`. Owner: DeepSeek implementor (531); evidence: hosted
  artifacts and reports above, `.ai/tools/performance_regression.py` (`re_evaluate_noise`,
  `_cell_noise_evidence`, `_compare_matched_cell`, `_reference_noise_permitted_by_reference`,
  `_invoke_arm_with_transient_retry`, `execute_comparison`'s `retried_arms` loop,
  `qualification_runner.evaluate_noise` unchanged), `tests/test_performance_regression.py`;
  target: task 531. 531 re-evaluates the raw cell noise components (A/A median drift and host
  duty-cycle drift) against the declared envelope threshold on the bounded PR envelope instead of
  honouring the scenario's recorded 5%-rule rejection status (reference comparison semantics, the
  5% rule for non-PR envelopes and the reference/qualification rule, fail-closed
  unavailable/missing handling and >15% no-pass unchanged), resets the per-arm transient
  `stack:up_app` retry allowance per comparison attempt within the unchanged 900 s wall budget
  (one retry per arm per attempt, transient stack class only, never other failure classes) with
  per-attempt/arm retry records instead of one overwritten record, and records the corrected
  wording plus the base-arm stack-up diagnostics limitation in `docs/06-backend/testing.md`. No
  threshold, pin, limit, protected reference, manifest, dependency or CI change; no
  decision-register row (bug fixes to `PERF-R20`'s implementation); no code toggle. Verified by
  518 (`verifies` and `depends_on` amended).

### Live planning handoff — EXTEND 2026-12-22 (observed HEAD cb453015, R516-PR-LANE-EVIDENCE-03)

- Pending operation: none open. EXTEND created member **531**
  (`.ai/tasks/todo/531-re-evaluate-pr-lane-noise-and-reset-transient-stack-retry-per-attempt.yaml`),
  appended 512 `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `531`; prior
  lists verbatim in its `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed
  513/514/515/517/525/526/527/528/529/530 records, 516 and 522 fields, all statuses, milestone
  state and the registry are untouched; no original statement, criterion or list entry was
  rewritten (the 518 lists keep their originals verbatim in `superseded`).
- Finding disposition: `R516-PR-LANE-EVIDENCE-03` → `new task` 531 (defects in the 530
  implementation: PR-lane noise re-evaluated from the raw components at the 15% envelope threshold
  instead of honouring the scenario's recorded 5%-rule rejection; the per-arm transient
  `stack:up_app` retry allowance reset per comparison attempt with per-attempt/arm records).
  `PERF-R18`/`PERF-R19`/`PERF-R20` and the 5% reference rule stand and are not reopened; closed
  530/515/526/527/528/529 cited for lineage only; no decision-register row appended.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling or
  action (candidate push/open PR, branch-protection/ruleset required handle(s), default-branch
  merge of the reviewed qualification workflow, authorized dispatches and read-only
  `GH_READ_TOKEN`); unblocks 516/522 acceptance evidence and 518 hosted verification. The standing
  **re-entry obligation** of 528 remains (Tech Lead obtains a reliable baseline at the next agreed
  hosted load test and prepares the independently reviewed reference reseed; Product Owner
  authorizes; automatic restoration with no code toggle). None of the earlier decisions is
  reopened; 531 is a bug fix to `PERF-R20`'s implementation.
- Blockers: 531 has no dispatch blocker: `depends_on` 530 is closed `done` (`ab2ff323`, its
  implementation committed at `cb453015`) and the comparison module/tests already exist there
  (516's hosted acceptance `R513-HOSTED-ACTIONS` is a separate acceptance prerequisite and not a
  prerequisite of 531). 516 remains dispatchable/pending hosted acceptance at its local
  implementation; 522 stays `depends_on` 516 and 515; 518 waits on 516, 517 (closed), 522,
  525 (closed), 526 (closed), 527 (closed), 528 (closed), 529 (closed), 530 (closed) and 531. A
  pushed branch without a recorded matching run, or an unavailable runner, is an acceptance
  blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 531 (DeepSeek implementor) — it is ready now — or
  continues the recorded 516/522 local/hosted lane; (2) Product Owner performs
  `R513-HOSTED-ACTIONS` (push/open PR, branch protection required handle(s), default-branch
  workflow merge, authorized runs, read-only `GH_READ_TOKEN`) so 516/522 acceptance and 518 hosted
  verification can be evidenced read-only via 521; (3) Tech Lead schedules the next agreed hosted
  load test and prepares the independently reviewed reference reseed (528 re-entry obligation);
  (4) after 516 closes, dispatch 522; (5) after 516/522/531 are terminal, dispatch 518 (Codex
  validator), which now also verifies 531 and checks that the PR-lane noise re-evaluation reads
  the raw components at the 15% envelope threshold without changing the 5% reference/qualification
  rule or the reference comparison semantics, that the transient `stack:up_app` retry is reset
  per comparison attempt with one retry per arm per attempt within the unchanged 900 s wall budget
  and per-attempt/arm records, and that no other failure class is retried. No runtime scheduler
  exists; the trigger is the next dispatch, the recorded Product Owner action and the next agreed
  hosted load test. Do not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (531 added to the PERF-04 hierarchy,
  the batch 512 internal-order graph and the global task graph; PERF-04 open count 4 → 5; batch
  512 now has 5 open entries including the parent). The Now block reads "512 in progress; next
  member 516 - Require bounded assurance gates in PR CI" because 516 has the shallower dependency
  depth (531 depends on closed 530); both are ready and the dispatch order stays the Tech Lead's.
  `roadmap check` exits 0 with 0 fail and the pre-existing 53 warnings. The planner cannot edit
  `tests/test_roadmap_render.py`; the Implementor must re-pin `LIVE_REGION_SHA256` from
  `862a455f79d3e8dd39c131bc088376d7fe84439f18a80cbd0f9a2c0dfed5ab64` to
  `6ad01a9f968feb747908917b344ee6b006d5003fdfb81de21610dd3ccb388703` in the same commit.

### R516-PREEXISTING-PLANNING-GRAPH-TESTS-01 disposition (EXTEND 2026-12-22, observed HEAD 02923fee)

- `R516-PREEXISTING-PLANNING-GRAPH-TESTS-01` → `new task` 532 (no closed record reopened or
  edited). Hosted PR #1 run 51073570970 attempt 2, job `ci-backend-tests` id 157725175956 step
  "Backend test suite (test-all)" failed `2 failed, 6073 passed, 216 skipped, 1 deselected` on
  `tests/test_planning_graph.py::test_live_graph_findings_are_derived_from_the_corpus` and
  `::test_the_derived_expectation_cannot_tolerate_a_missing_finding`; local repro shows the
  engine publishes `('continuity', 'OBJ-032', '')` and `('continuity', 'OBJ-033', '')` for the
  active objectives' stale `planned_stage` continuations whose `trigger: "505"` is met, and
  `_derived_findings` does not model that class (the docstring says a stale planned stage or
  overdue deferral adds its rule here when the corpus first exercises it). Owner: DeepSeek
  implementor (532); evidence: hosted job plus local repro/exact triples; target: task 532.
  532 extends `_derived_findings` to derive every class the engine publishes from the loaded
  corpus (stale planned-stage `trigger_met`, overdue continuation due date, deferred
  `review_by` elapsed, plus existing dependency/milestone/continuity rules) using engine
  helpers/dates with no hardcoded live ids/counts and no filter/suppression, keeps the
  equality and missing-finding control, and is test-only (engine, objectives, roadmap
  registry and milestones untouched; stale warnings remain visible as designed; a genuinely
  stale corpus needing planning repair is reported rather than hidden). Verified by 518
  (`verifies` and `depends_on` amended).

### R516-PREEXISTING-CI-COMPOSE-VERSION-02 disposition (EXTEND 2026-12-22, observed HEAD 02923fee)

- `R516-PREEXISTING-CI-COMPOSE-VERSION-02` → `new task` 533 (citing closed 516 for the
  workflow/test lineage; no closed record reopened or edited). Hosted PR #1 run 51073570970
  attempt 2, job `ci-config` id 157725175341 step "Render the deployment configuration
  (synthetic inputs)" failed `docker compose config exited 1; no rendered document was
  produced`, and job `ci-static-and-frontend` id 157725175779 steps "Build the checked-out
  tools image"/"Backend type check" failed `validating .../docker/docker-compose.override.yml:
  services.frontend.develop.watch.0 additional properties 'initial_sync' not allowed`; hosted
  runner Compose v2.38.2 versus repository-documented/required v5.8.1 features (dev Compose
  Watch `initial_sync`, local v5.8.1 accepts). Owner: DeepSeek implementor (533); evidence:
  hosted jobs and reports; target: task 533. 533 verifies the official Docker Compose v5.8.1
  Linux x86-64 asset and published SHA-256 read-only first, then pins checksum-verified Compose
  v5.8.1 in `.github/workflows/ci.yml` with exact `docker compose version` verification before
  compose use in every compose-invoking PR job (`ci-static-and-frontend`, `ci-backend-tests`,
  `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`, `ci-assurance-performance`),
  failing closed on download/checksum/version mismatch; preserves the six existing handles,
  both 516 assurance handles, `pull_request`+`workflow_dispatch`, `contents: read`,
  concurrency, action SHA pins, required gates and the dev override's `initial_sync` behavior;
  updates `tests/test_ci_assurance_workflow.py` deliberately only for the pin contract/legit
  shape and documents the CI pin in `docs/11-guides/docker.md`. Edge `516 -> 533` added;
  verified by 518 (`verifies` and `depends_on` amended). The approved decision that pinned tool
  downloads with checksum are acceptable CI toolchain pinning for this finding is used; no
  unverified download, no new dependency/service, no gate weakening.

### R516-PREEXISTING-NGINX-EXEC-BIT-03 disposition (EXTEND 2026-12-22, observed HEAD 02923fee)

- `R516-PREEXISTING-NGINX-EXEC-BIT-03` → `new task` 534 (no closed record reopened or
  edited). Hosted PR #1 run 51073570970 attempt 2, job `ci-deployable-images` id 157725175851
  step "Render the edge configuration and run nginx -t" failed `exec:
  "/etc/nginx/entrypoint-render.sh": permission denied` (exit 126); `git ls-files -s
  docker/nginx/entrypoint-render.sh` shows `100644`, so on Linux the bind mount keeps 0644 and
  cannot exec. Owner: DeepSeek implementor (534); evidence: hosted job and git ls-files;
  target: task 534. 534 sets `docker/nginx/entrypoint-render.sh` executable as git mode
  `100755` (content/LF unchanged), optionally adds an additive `COPY --chmod=755
  docker/nginx/entrypoint-render.sh /etc/nginx/entrypoint-render.sh` in the `frontend-nginx`
  stage without changing compose bind mounts (never a substitute for git mode), and adds a
  cheap platform-independent guard test asserting git index mode `100755` (and the Dockerfile
  `--chmod=755` if present) without a Docker daemon; existing nginx/edge/TLS/read-only-root
  contracts are preserved. Verified by 518 (`verifies` and `depends_on` amended).

### R533-TL-REVIEW-PLUGIN-DIR-01 disposition (EXTEND 2026-12-22, observed HEAD 9d560145)

- `R533-TL-REVIEW-PLUGIN-DIR-01` → `new task` 535 (citing closed 533 for the workflow/test
  lineage; closed 533 is not reopened or edited; `reopen 533` is unavailable for a closed record).
  Tech Lead review of closed 533 at commit `9d5601455895f799b466e005e0b7bc0f56b2a835`
  (`.ai/tmp/batch-512/finding-533-plugin-dir.md`): the six identical `Install the
  checksum-verified Docker Compose release` steps compute `plugin_dir` / `plugin` and download
  `${plugin}.download` with `curl` but never create `${plugin_dir}`; on a fresh hosted
  `ubuntu-24.04` runner `~/.docker/cli-plugins` is not guaranteed to exist (hosted Compose is a
  system plugin under `/usr/libexec/docker/cli-plugins`), so the download fails with "No such
  file or directory", the step exits 1 via the existing fail-closed branch, and all six
  compose-invoking jobs (`ci-static-and-frontend`, `ci-backend-tests`,
  `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`,
  `ci-assurance-performance`) would fail before any test runs on PR #1. The fail-closed
  behaviour is correct; the missing directory creation is the defect. The contract test
  `test_compose_invoking_jobs_install_and_verify_the_pinned_release_before_compose` pinned the
  install body but not the directory creation, so the omission passed the suite. Owner:
  DeepSeek implementor (535); evidence: the finding record plus `git show 9d560145 --
  .github/workflows/ci.yml tests/test_ci_assurance_workflow.py`; target: task 535. 535 adds
  `mkdir -p "${plugin_dir}"` before the `curl` download in all six install steps (failing closed
  under `set -euo pipefail`), keeps the official v5.8.1 release URL, checksum verification
  against `${COMPOSE_LINUX_X86_64_SHA256}`
  (`cf2713394ca63900da5d00e0be12045634cea93a504e1ab2f2ae24eed7f2d359`), `chmod 0755`/`mv -f`
  user-plugin install, exact `Docker Compose version v${COMPOSE_VERSION}` assertion and every
  fail-closed branch unchanged, and extends the workflow contract assertion to require the
  directory creation before the download in every compose-invoking job with no prior assertion
  deleted or weakened. Code/test-only fix; `docs/11-guides/docker.md` already states
  `~/.docker/cli-plugins` (evidenced `no_impact_reason`; no docs change expected). No
  version/digest/URL/install-path change, no new dependency or workflow, no weakening of any
  gate. Verified by 518 (`verifies` and `depends_on` amended).

### Live planning handoff — EXTEND 2026-12-22 (observed HEAD 02923fee, pre-existing hosted CI F1/F2/F3)

- Pending operation: none open. EXTEND created members **532**, **533** and **534**
  (`.ai/tasks/todo/532-derive-live-planning-graph-findings-for-stale-stages-and-overdue-continuations.yaml`,
  `.ai/tasks/todo/533-pin-checksum-verified-docker-compose-release-in-pr-ci.yaml`,
  `.ai/tasks/todo/534-make-nginx-render-entrypoint-executable-in-the-repository.yaml`), appended
  512 `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain 532/533/534;
  original lists verbatim in its `amendments`), updated this plan and rendered
  `docs/ROADMAP.md`. Closed 513/514/515/516/517/525/526/527/528/529/530/531 records, 522
  fields, all statuses and milestone state are untouched; no original statement, criterion or
  list entry was rewritten (the 518 lists keep their originals verbatim in `superseded`).
- Finding dispositions: `R516-PREEXISTING-PLANNING-GRAPH-TESTS-01` → `new task` 532;
  `R516-PREEXISTING-CI-COMPOSE-VERSION-02` → `new task` 533 (cites closed 516 lineage);
  `R516-PREEXISTING-NGINX-EXEC-BIT-03` → `new task` 534. They address the three pre-existing
  red handles that, with the ruleset `in-required-ci` requiring all eight handles, block a
  green PR; 516 already closed done at 02923fee with hosted control evidence on run
  51073570970 (`ci-assurance-static` and `ci-assurance-performance` success).
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling
  or action (candidate push/open PR, branch-protection/ruleset required handle(s),
  default-branch merge of the reviewed qualification workflow, authorized dispatches and
  read-only `GH_READ_TOKEN`); unblocks 522 acceptance evidence and 518 hosted verification
  (including hosted green re-runs of the three remediated jobs). The standing 528 re-entry
  obligation (Tech Lead obtains a reliable baseline at the next agreed hosted load test and
  prepares the independently reviewed reference reseed, Product Owner authorizes, automatic
  restoration with no code toggle) remains. No earlier decision is reopened.
- Blockers: 532 has no dispatch blocker (`depends_on` empty; `tests/test_planning_graph.py`
  exists at 02923fee). 533 has no dispatch blocker: `depends_on` 516 is closed done at
  02923fee; its first step is the read-only official v5.8.1 asset/checksum verification, and
  an unavailable or unverifiable asset/checksum is a named blocker for the Tech Lead rather
  than an assumed pass. 534 has no dispatch blocker (`depends_on` empty). 522 remains open
  with `depends_on` 516 and 515 both closed done and `R513-HOSTED-ACTIONS` as its outstanding
  acceptance prerequisite. 518 waits on 516 (closed), 517 (closed), 522, 525-531 (closed),
  532, 533 and 534. A pushed branch without a recorded matching run, or an unavailable runner,
  is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 532, 533 and 534 (DeepSeek implementor) — all three
  are ready now and touch disjoint files (tests/test_planning_graph.py; ci.yml +
  tests/test_ci_assurance_workflow.py + docs/11-guides/docker.md; nginx entrypoint/Dockerfile
  + nginx tests), preserving the dispatch slot discipline; (2) continue 522's recorded local
  implementation lane as appropriate; (3) Product Owner performs `R513-HOSTED-ACTIONS`
  (push/open PR, branch protection required handle(s), default-branch workflow merge,
  authorized runs including a host re-run to confirm the remediated `ci-backend-tests`,
  `ci-config`, `ci-static-and-frontend` and `ci-deployable-images` are green, read-only
  `GH_READ_TOKEN`) so 522 acceptance and 518 hosted verification can be evidenced read-only
  via 521; (4) Tech Lead schedules the next agreed hosted load test and prepares the
  independently reviewed reference reseed (528 re-entry obligation); (5) after 516/522 and
  532/533/534 are terminal, dispatch 518 (Codex validator), which now also verifies 532, 533
  and 534 and confirms the three pre-existing hosted CI defects are honestly fixed with the
  ruleset's eight required handles green. No runtime scheduler exists; the trigger is the
  next dispatch, the recorded Product Owner action and the next agreed hosted load test. Do
  not release on individual member completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (532, 533 and 534 added to the
  PERF-04 hierarchy, the batch 512 internal-order graph and the global task graph; batch 512
  open members are now 522, 532, 533, 534, 518 plus the parent, with 532/533/534 ready and
  the Now block naming the lowest-id ready member). `roadmap check` exits 0 with 0 fail and
  the pre-existing 53 warnings. The planner cannot edit `tests/test_roadmap_render.py`; the
  Implementor must re-pin `LIVE_REGION_SHA256` from
  `7c3d571d32b201986caf777b2f2e05dc9e89a77f484a9a4292609479d4416daf` to
  `9b8d9d89830d78195043c860e5f98076f5db170983883aa9b93145f9f07a91a7` in the same commit.

### Live planning handoff — EXTEND 2026-12-22 (observed HEAD 9d560145, R533-TL-REVIEW-PLUGIN-DIR-01)

- Pending operation: none open. EXTEND created member **535**
  (`.ai/tasks/todo/535-create-the-docker-cli-plugin-directory-before-the-compose-download.yaml`),
  appended 512 `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain `535`; prior
  lists verbatim in its `amendments`), updated this plan and rendered `docs/ROADMAP.md`. Closed
  513/514/515/516/517/525/526/527/528/529/530/531/532/533/534 records, 522 fields, all statuses
  and milestone state are untouched; no original statement, criterion or list entry was rewritten
  (the 518 lists keep their originals verbatim in `superseded`).
- Finding disposition: `R533-TL-REVIEW-PLUGIN-DIR-01` → `new task` 535 (cites closed 533 for the
  workflow/test lineage without editing it: the six `Install the checksum-verified Docker Compose
  release` steps never create the user CLI plugin directory `${plugin_dir}`
  (`~/.docker/cli-plugins`) before `curl --output "${plugin}.download"`, so on a fresh hosted
  `ubuntu-24.04` runner all six compose-invoking jobs fail closed before any test; remediation is
  `mkdir -p "${plugin_dir}"` before the download in every step plus the contract assertion in
  `tests/test_ci_assurance_workflow.py`). Code/test-only fix with an evidenced
  `no_impact_reason` (no docs change expected). The pinned official v5.8.1 digest, user plugin
  precedence, fail-closed handling, all six handles/triggers/permissions/action pins/constants,
  `docker/docker-compose.override.yml` and the batch constraints stand and are not reopened.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling or
  action (candidate push/open PR, branch-protection/ruleset required handle(s), default-branch
  merge of the reviewed qualification workflow, authorized dispatches and read-only
  `GH_READ_TOKEN`); unblocks 522 acceptance evidence and 518 hosted verification (including the
  hosted green re-run of the six compose-invoking jobs with the directory creation in place).
  The standing 528 re-entry obligation (Tech Lead obtains a reliable baseline at the next agreed
  hosted load test and prepares the independently reviewed reference reseed, Product Owner
  authorizes, automatic restoration with no code toggle) remains. No earlier decision is reopened.
- Blockers: 535 has no dispatch blocker: `depends_on` 533 is closed done (implementation at
  `9d560145`) and the six install steps plus the contract test already exist there. 522 remains
  open with `depends_on` 516 and 515 both closed done and `R513-HOSTED-ACTIONS` as its
  outstanding acceptance prerequisite. 518 waits on 516 (closed), 517 (closed), 522, 525-534
  (closed) and 535. A pushed branch without a recorded matching run, or an unavailable runner, is
  an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 535 (DeepSeek implementor) — it is ready now and touches
  only `.github/workflows/ci.yml` and `tests/test_ci_assurance_workflow.py`, serialized against
  no other open task (`522` owns `performance-qualification.yml` and its policy tests); (2)
  continue 522's recorded local implementation lane as appropriate; (3) Product Owner performs
  `R513-HOSTED-ACTIONS` (push/open PR, branch protection required handle(s), default-branch
  workflow merge, authorized runs including a hosted re-run confirming the six compose-invoking
  jobs now pass their install step on a fresh runner, read-only `GH_READ_TOKEN`) so 522
  acceptance and 518 hosted verification can be evidenced read-only via 521; (4) Tech Lead
  schedules the next agreed hosted load test and prepares the independently reviewed reference
  reseed (528 re-entry obligation); (5) after 522 and 535 are terminal, dispatch 518 (Codex
  validator), which now also verifies 535 and confirms the directory creation precedes the
  download in all six install steps while the checksum, exact-version and fail-closed contracts
  are unchanged. No runtime scheduler exists; the trigger is the next dispatch, the recorded
  Product Owner action and the next agreed hosted load test. Do not release on individual member
  completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (535 added to the PERF-04
  hierarchy, the batch 512 internal-order graph and the global task graph; 532/533/534 left the
  open diagrams on closure; batch 512 open entries are now 522, 535, 518 plus the parent; the Now
  block reads "512 in progress; next member 522 - Wire scheduled and release capacity
  qualification in Actions" because 522 has the lower id among the ready members and the dispatch
  order stays the Tech Lead's). `roadmap check` exits 0 with 0 fail and the pre-existing 53
  warnings. The planner cannot edit `tests/test_roadmap_render.py`; the Implementor must re-pin
  `LIVE_REGION_SHA256` from
  `7c3d571d32b201986caf777b2f2e05dc9e89a77f484a9a4292609479d4416daf` to
  `afa716629ad70ea7849d70963d2e8ae147a6cf2b998b68de34767234292149fb` in the same commit.

### R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01 disposition (EXTEND 2026-12-22, observed HEAD 9529416e)

- `R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01` → `new task` 536 (rework citing closed 534 for
  lineage without editing it). Hosted PR #1 run 51108263066 job `ci-backend-tests` id 157821397916:
  `tests/test_nginx_edge_listener.py::test_tracked_entrypoint_mode_is_executable_in_git` fails
  with `git ls-files -s -- docker/nginx/entrypoint-render.sh` exit 128 at `cwd=/app` inside the
  `test-app` container because `docker/docker-compose.test.yml` does not mount `.git` and
  `.dockerignore` excludes it. Closed 534's guarded mode contract (`100755`, Dockerfile
  `--chmod=755`) is correct; the test's access path is wrong for the containerized lane. Owner:
  DeepSeek implementor (536); evidence: hosted job and root cause above; target: task 536.
  Approved Tech Lead ruling: do not mount `.git` (it would change other git-dependent tests
  such as the `tests/test_config.py` git check-ignore test that currently skip without `.git`);
  make the guard platform-aware in `tests/test_nginx_edge_listener.py` only — POSIX asserts the
  executable filesystem mode (exec bits) of the checkout/mounted
  `docker/nginx/entrypoint-render.sh`, Windows (`os.name == 'nt'`) asserts the git index mode
  `100755` via `git ls-files -s`, keeping the Dockerfile `COPY --chmod=755` assertion;
  entrypoint content/mode and Dockerfile unchanged. Verified by 518 (`verifies` and `depends_on`
  amended).

### R536-TL-REVIEW-SMOKE-ENV-02 disposition (EXTEND 2026-12-22, observed HEAD 9529416e)

- `R536-TL-REVIEW-SMOKE-ENV-02` → `new task` 537 (citing closed 516 for the workflow/test lineage
  without editing it). Hosted PR #1 run 51108263066 job `ci-deployable-images` id 157821398019
  "Smoke the disposable production stack" fails because `migrate` exits 1; locally reproduced:
  the synthetic env `ADMIN_USERNAME=ci-smoke-operator` fails the settings email validation
  (accepts `ci-smoke-operator@ci-smoke.example`, rejects `.invalid`/`.test`), and the clean
  checkout lacks the gitignored `docker/secrets/redis.conf` and `docker/secrets/redis_password`,
  so Compose creates directories, Redis starts without `requirepass`, and
  `REDIS__PASSWORD_FILE` resolves to a directory (warning). Owner: DeepSeek implementor (537);
  target: task 537. 537 sets a valid email `ADMIN_USERNAME`, generates throwaway per-run equal
  Redis auth material exactly as production compose expects (`docker/secrets/redis_password` raw
  secret and `docker/secrets/redis.conf` with `dir /data` and `requirepass <secret>`, never
  printed/logged/committed), adds bounded sanitized `docker compose logs` tail diagnostics on
  smoke failure, verifies the whole smoke step locally against production-target images built
  from the candidate revision with the exact synthetic env/override and TLS certs (`migrate`
  exit 0, app/nginx healthy, TLS/redirect/health probes work), fixes any additional pre-existing
  smoke-env defect only if needed for the step to pass honestly, and never weakens production
  compose, image pins, probes or gates. `tests/test_ci_assurance_workflow.py` is updated only if
  it pins the step shape; evidenced `no_impact_reason` (docs already record the valid-email
  `ADMIN_USERNAME` and `redis_password`/`redis.conf` contract). Verified by 518.

### R536-TL-REVIEW-CANCELLATION-CLASS-03 disposition (EXTEND 2026-12-22, observed HEAD 9529416e)

- `R536-TL-REVIEW-CANCELLATION-CLASS-03` → `new task` 538 (no closed record reopened or edited).
  Hosted PR #1 run 51108263066 job `ci-backend-tests` id 157821397916:
  `tests/dashboard_packages/test_batch_publication.py::test_external_cancellation_is_not_settled`
  intermittently failed (`State.FAILED` committed while `CancelledError` propagated), passed at
  `ff4f1b7c` on identical source. Research
  (`.ai/tmp/batch-512/research-cancellation-flake.md`) found a real pre-existing production
  misclassification in `src/mkobi/workers/ingestion_batch_worker.py` — an external
  `CancelledError` overlapping an expired `asyncio.Timeout` scope makes `external_cancel` False
  (the handler takes `settle_deadline_failure` and commits `FAILED`, then re-raises
  `CancelledError`) — and a structurally flaky test (the row-lock-contending `UPDATE` makes
  `task.cancel()` always follow the worker's 60 s deadline). Owner: DeepSeek implementor (538);
  target: task 538. Tech Lead ruling: treat an external `CancelledError` as external regardless
  of `scope.expired()` (the owned scope expiry converts to `TimeoutError`), keep deadline
  settlement and live-lease `repo.fail` behaviour, verify the documented invariant, rewrite the
  test deterministically (larger `job_timeout_seconds` e.g. 300, event-gated writer, no
  row-lock-contending `UPDATE`, committed-lease-expired precondition via a separate read-only
  session, cancel -> `CancelledError` and `State.PREPARING`), add a deterministic
  positive/negative overlap control, and keep existing deadline tests unchanged. `depends_on` is
  empty; evidenced `no_impact_reason`. Verified by 518.

### R536-TL-REVIEW-PR-GATE-CROSSARM-04 disposition (EXTEND 2026-12-22, observed HEAD 9529416e)

- `R536-TL-REVIEW-PR-GATE-CROSSARM-04` → `new task` 539 (citing closed 515 and the closed
  526/527/528/529/530/531 comparison-module lineage for lineage without editing any closed
  record). Hosted PR #1 run 51108263066 job `ci-assurance-performance` id 157821397396 returned a
  false `regression_boundary_exceeded` on runtime-identical code: run 51073570970 at `ff4f1b7c`
  passed while run 51108263066 at `9529416e` failed, `src/` and `.ai/tools/` byte-identical, only
  Dockerfile/nginx-mode/workflow/docs/tests changed. Root cause: sequential whole arms on a
  shared runner with cross-arm host speed shift; within-arm A/A drift and the duty-cycle probe
  are structurally blind to it. Owner: DeepSeek implementor (539); target: task 539. Approved
  Tech Lead design ruling (may not be reopened): counterbalanced bounded confirmation on
  `pr_bounded` for the matched-base comparison only — attempt 1 unchanged; attempt 2 only on
  matched-boundary regression (shape median and/or gated counter) with noise stable, all hard
  checks passing and the remaining 900 s budget able to cover attempt-1 elapsed plus a small
  safety margin; at most two attempts total and one rerun kind per run; reversed arm order
  (candidate then base); shape regression confirmed only when
  `combined_ratio = sqrt((1+r1)*(1+r2))` exceeds the unchanged strict +10 % boundary, else the
  single-attempt exceedance is rescinded and recorded; p95 reported only; gated counters
  confirmed only when the same counter exceeds its unchanged boundary in BOTH attempts; confirmed
  regression -> exit 1; all rescinded with both attempts valid and hard checks passing -> pass
  exit 0 with confirmation recorded; attempt 2 invalid/noise-rejected/unavailable/missing-
  evidence/environment-drift/invalid-routing/budget-insufficient or any hard-check failure ->
  typed no-pass exit 2 (never a pass); typed bounded sanitized confirmation record preserving
  `confirmation_rerun`; report-only non-gating arm order, attempt elapsed wall time and small
  host-side throughput probe; scenario module unchanged (executes from each arm's origin
  revision); unchanged +10 % boundary, 15 % `pr_bounded` noise threshold, 5 %
  reference/qualification rule, CPU 5 pp floor, memory 32 MiB floor, relative-only counters,
  publication advisory, `PERF-R18` and gating state, `first_stage_approved`, routing/envelope/
  no-pass rules, workflow handles/triggers/permissions/action pins/retention, no new
  dependency/service; active regression checks stay enabled; no threshold from the available
  baseline; out of scope `ci.yml`/timeout, scenario/fixture, protected reference,
  thresholds/noise rule/floors, qualification runner 5 % semantics, the earlier 15 % calibration
  and PO decisions. `docs/06-backend/testing.md` and a NEW appended `PERF-R22` decision-register
  row record it. Verified by 518.

### Live planning handoff — EXTEND 2026-12-22 (observed HEAD 9529416e, four Tech Lead review findings from hosted PR #1 run 51108263066)

- Pending operation: none open. EXTEND created members **536**, **537**, **538** and **539**
  (`.ai/tasks/todo/536-make-the-nginx-entrypoint-mode-guard-platform-aware.yaml`,
  `.ai/tasks/todo/537-repair-the-disposable-production-stack-smoke-environment.yaml`,
  `.ai/tasks/todo/538-classify-external-cancellation-and-make-batch-cancellation-test-deterministic.yaml`,
  `.ai/tasks/todo/539-counterbalance-the-pr-lane-matched-base-performance-confirmation.yaml`),
  appended 512 `batch_context.updates`, amended 518 (`verifies` and `depends_on` gain
  536/537/538/539; original lists verbatim in its `amendments`), updated this plan and rendered
  `docs/ROADMAP.md`. Closed 513-535 records, 522 fields, all statuses and milestone state are
  untouched; no original statement, criterion or list entry was rewritten (the 518 lists keep
  their originals verbatim in `superseded`).
- Finding dispositions: `R536-TL-REVIEW-NGINX-GUARD-CONTAINER-01` → `new task` 536 (cites closed
  534 lineage); `R536-TL-REVIEW-SMOKE-ENV-02` → `new task` 537 (cites closed 516 lineage);
  `R536-TL-REVIEW-CANCELLATION-CLASS-03` → `new task` 538 (pre-existing worker/test defect, no
  prerequisites); `R536-TL-REVIEW-PR-GATE-CROSSARM-04` → `new task` 539 (cites closed 515
  lineage; approved Tech Lead design ruling, documented in `docs/06-backend/testing.md` and the
  appended `PERF-R22` row). All four are members of batch 512 verified by 518 under the batch's
  existing independent-validator rule.
- Pending decisions: `R513-HOSTED-ACTIONS` — owner Product Owner, still the only open ruling or
  action (candidate push/open PR, branch-protection/ruleset required handle(s), default-branch
  merge of the reviewed qualification workflow, authorized dispatches and read-only
  `GH_READ_TOKEN`); unblocks 522 acceptance evidence and 518 hosted verification, including
  hosted green re-runs of the remediated `ci-assurance-performance`, `ci-backend-tests` and
  `ci-deployable-images` jobs. The standing 528 re-entry obligation (Tech Lead obtains a reliable
  baseline at the next agreed hosted load test and prepares the independently reviewed reference
  reseed; Product Owner authorizes; automatic restoration with no code toggle) remains. No
  earlier decision is reopened; the four Tech Lead rulings above are recorded and may not be
  reopened.
- Blockers: 536 has no dispatch blocker (`depends_on` 534 is closed done with its implementation
  and the guard test exists at 9529416e). 537 has no dispatch blocker (`depends_on` 516 is closed
  done at `02923fee`; the workflow smoke step and contract test exist). 538 has no dispatch
  blocker (`depends_on` empty; the worker and test exist at 9529416e). 539 has no dispatch
  blocker (`depends_on` 515 is closed done; the comparison module/runner and tests exist). 522
  remains open with its `R513-HOSTED-ACTIONS` outstanding acceptance prerequisite. 518 waits on
  522 and 536-539 (all other members closed). A pushed branch without a recorded matching run,
  or an unavailable runner, is an acceptance blocker and never a pass.
- Next actions: (1) Tech Lead dispatches 536, 537, 538 and 539 (DeepSeek implementor) — all four
  are ready now and touch disjoint files (`tests/test_nginx_edge_listener.py`;
  `.github/workflows/ci.yml` + `tests/test_ci_assurance_workflow.py`;
  `src/mkobi/workers/ingestion_batch_worker.py` +
  `tests/dashboard_packages/test_batch_publication.py`;
  `.ai/tools/performance_regression.py`/`.ai/tools/qualification_runner.py` + tests +
  `docs/06-backend/testing.md` + `docs/00-overview/decision-register.md`), preserving the
  dispatch slot discipline; (2) continue 522's recorded local implementation lane as appropriate;
  (3) Product Owner performs `R513-HOSTED-ACTIONS` (push/open PR, branch protection required
  handle(s), default-branch workflow merge, authorized runs including a hosted re-run confirming
  the remediated jobs are green, read-only `GH_READ_TOKEN`) so 522 acceptance and 518 hosted
  verification can be evidenced read-only via 521; (4) Tech Lead schedules the next agreed
  hosted load test and prepares the independently reviewed reference reseed (528 re-entry
  obligation); (5) after 522 and 536-539 are terminal, dispatch 518 (Codex validator), which now
  also verifies the four reworks and confirms the platform-aware guard, the repaired smoke
  environment/Redis auth path, the external-cancellation classification/deterministic test and
  the counterbalanced PR-lane confirmation (documented in `docs/06-backend/testing.md` and
  `PERF-R22`) without weakening any active check, threshold, noise rule, floor, protected
  reference, `PERF-R18` gating state, `first_stage_approved` behavior, routing/no-pass rule or
  workflow timeout. No runtime scheduler exists; the trigger is the next dispatch, the recorded
  Product Owner action and the next agreed hosted load test. Do not release on individual member
  completion.
- Render note: `roadmap render` regenerated `docs/ROADMAP.md` (536, 537, 538 and 539 added to the
  PERF-04 hierarchy, the batch 512 internal-order graph and the global task graph; 535 left the
  open diagrams on closure; batch 512 open entries are now 522, 536, 537, 538, 539, 518 plus the
  parent; the Now block reads "512 in progress; next member 522 - Wire scheduled and release
  capacity qualification in Actions" because 522 has the lower id among the ready members and
  the dispatch order stays the Tech Lead's). `roadmap check` exits 0 with 0 fail and the
  pre-existing 53 warnings. The planner cannot edit `tests/test_roadmap_render.py`; the
  Implementor must re-pin `LIVE_REGION_SHA256` from
  `7c3d571d32b201986caf777b2f2e05dc9e89a77f484a9a4292609479d4416daf` to
  `e44f4d3b624e09daf70ec7ba76178350cc09c792d14476773bd1930c2fa3374f` in the same commit.

## REPLAN 2026-12-23 after independent verification

[Blocking findings](../tasks/validation/512-continuous-assurance.md#blocking-findings)
at `d525b9118922ff8e147dbcacf7689d82b10306c4` invalidate integrated acceptance. Keep the approved
513 design and PERF-R12 through PERF-R22. Preserve the existing five cells, envelopes, authority,
noise rules and thresholds. No automatic reseed, new framework or extra hosted spend.

| Finding | Member | Split rationale and evidence |
|---|---|---|
| VI-512-static-01 | 540 after 513 and 514 | Parallel execution. The static gate must reject new and replaced clones within a reviewed pair. |
| VI-512-perf-01 | 541 after 513, 515 and 539 | Risk containment. Invalid arm evidence must fail before comparison on every attempt. |
| VI-512-perf-02 | 542 after 513, 539 and 541 | Independent review. A permitted reference veto survives any matched confirmation. |
| VI-512-perf-03 | 543 after 513, 515 and 542 | Independent review. Reordering measured reads cannot hide an absolute miss. |
| VI-512-hosted-01 | 544 after 513, 522 and 543 | Dependency isolation. Prove the existing qualification workflow actually consumes the protected comparison. |
| VI-512-signals-01 | 545 after 513 and 517 | Parallel execution. Invalid snapshots cannot yield healthy alerts or a zero exit. |
| VI-512-signals-02 | 546 after 513, 517 and 525 | Risk containment. Prove real RQ child observations reach the parent scrape after job exit. |
| VI-512-hosted-02 | 518 | Existing operator evidence gate. Obtain Maintainer receipt for 51261882462 or equivalent failure and recovery. |
| VI-512-hosted-03 | 518 | Existing enforcement gate. Require independent protection proof for check code, pins and workflows from the Product Owner. |

Serialize 541 through 544 across the shared comparison module, tests and testing guidance.
515 owns evidence validation and verdicts. The workflow supplies trusted event and revision identity
and uploads the report. Reusing the callable for both triggers avoids a second policy implementation
but requires the complete comparison to fit the approved budget. Preserve existing manual smoke,
per-cell targets and artifact consumers. Verify both triggers and fail closed on missing identities,
insufficient budget or unavailable mandatory evidence. The PO owns any missing base authorization,
hosted runs and protection changes. Agents collect evidence only through 521.

The RQ worker retains the parent listener and forked jobs. Use bounded parent-visible stage
aggregation to preserve the scrape contract without a separate service. Verify successive real
jobs for missing or duplicate observations and record transport overhead and cleanup.

For OBJ-033, align Health API with worker observation lifetime, Backend Testing with per-read targets and scheduled comparisons and Deployment
with operator re-entry. 540 through 542 and 545 restore documented behavior. On completion of 540 through
546 and delivery of both external proofs, Codex repeats 518 against a fresh pin and records AC1-AC5.
No task closure substitutes for independent acceptance.

### Live planning handoff — REPLAN 2026-12-23 (observed HEAD d525b9118922ff8e147dbcacf7689d82b10306c4)

- Pending operation: none open. REPLAN created 540-546 (DeepSeek members of batch 512),
  amended 512 (`batch_context.updates`), amended 518 (`depends_on` and `verifies` gain
  540-546; prior lists kept verbatim in `amendments`; `source_findings` records the two
  external evidence gates), updated this plan and rendered `docs/ROADMAP.md`. Closed 513-539
  records, 522, statuses, milestone state and acceptance criteria are untouched; no
  acceptance or status transition was performed.
- Pending decisions and external gates (owner named; no decision is invented here):
  VI-512-hosted-02 / R5 — Maintainer confirms actual failure notification receipt for run
  51261882462 or documents equivalent controlled failure and recovery, unblocking 518
  AC3-AC4 evidence; VI-512-hosted-03 / R6 — Product Owner demonstrates independent
  protection of check code, pins and workflows or authorizes a remedy (ruleset 30135882
  alone is insufficient; the classic branch-protection HTTP 403 is unknown), unblocking
  518 AC5 evidence; and Product Owner-authorized hosted controls, required before 544's
  scheduled/release comparison acceptance and 518's retest (request only, no authorization
  recorded here). No qualification noise-threshold relaxation is requested or approved.
- Blockers: 540, 541, 545 and 546 have no dispatch blocker (all prerequisites are closed
  done and belong to batch 512); 542 waits on 541; 543 on 542; 544 on 543; 518 waits on
  540-546 and the external evidence gates above.
- Next actions: (1) Tech Lead dispatches 540, 541, 545 and 546 inside batch 512 in parallel
  (disjoint files: static quality gate/tests; performance_regression arm evidence;
  operational_alerts snapshot boundary; RQ worker stage observation transport); (2)
  dispatch 542, then 543, then 544 in that order (shared
  `.ai/tools/performance_regression.py`, `tests/test_performance_regression.py` and
  `docs/06-backend/testing.md`); (3) Maintainer and Product Owner supply VI-512-hosted-02
  and VI-512-hosted-03 evidence; (4) Product Owner supplies the authorized hosted controls
  for 544 and 518; (5) after 540-546 are terminal and both external proofs exist, dispatch
  518 (Codex) against a fresh integrated pin. No runtime scheduler exists; dispatch and the
  recorded owner actions are the triggers. Do not release on individual member completion.
- Validation and render note: `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md`; `uv run --no-sync python .ai/tools/roadmap.py check` exits 0 with 0
  fail and 57 warnings (the pre-existing baseline). `uv run --no-sync pytest -q --no-cov
  tests/test_planning_graph.py -k "live_graph_findings or cannot_tolerate"` and
  `uv run --no-sync pytest -q --no-cov tests/test_roadmap_render.py -k
  "live_region_is_current_and_idempotent or live_check_reports_no_tree_failure"` pass (2
  tests each). The new `LIVE_REGION_SHA256` is
  `672fda0b345314e122484601763150a3bda8a6dc7fefa3559d946a22004bda07`; the outer Implementor
  must re-pin it in `tests/test_roadmap_render.py` in the same commit (the planner does not
  edit tests).

## EXTEND — 2026-12-24 (R512-RECOVERY-TIMEOUT-01 recovery timeout conversion and R512-REVIEW-LANE-01 independent PR review lane; observed HEAD 23d46730)

- **State, caller and evidence.** Planner attribution: `tech-lead` delegation, `EXTEND`, batch 512
  (PERF-04 / OBJ-033), hand-off report `.ai/tmp/batch-512/finding-review-lane-and-recovery-timeout.md`
  (2026-12-24). Observed at HEAD `23d467306a594689bdc7bd148333e7bef2ee9044` (merge of PR #4 adding
  `.github/CODEOWNERS`; hidden-lagoon worktree fast-forwarded from `111ce8a4`, working tree clean).
  Existing batch members 540-546 are closed done; 522 closed done; 518 open and pending.
- **F1 — `R512-RECOVERY-TIMEOUT-01` (implementation).** Hosted run `51409629029`, attempt 1, job
  `ci-backend-tests` (`158850091974`), step 13 failed
  `tests/dashboard_packages/test_batch_recovery.py::test_initial_and_recovery_delivery_have_the_same_admitted_timeout`
  at line 972 with `assert [900, 899] == [900, 900]`; attempt 2 of the same run at
  `f4cecab5352d5fcc0a50893e872ff2d515b3bcf3` passed. Root cause (read at `111ce8a4`, identical on
  `main`): the initial path converts with the shared
  `src/mkobi/services/ingestion_batch_service.py::_delivery_timeout_seconds`
  (`max(1, math.ceil(round(deadline - now_monotonic, 6)))`, introduced by closed 436 at `2948d0d8`),
  while recovery `src/mkobi/services/ingestion_batch_reconciliation.py::IngestionBatchReconciler._deliver`
  still truncates with `int(deadline - now_mono)` (since `1365fa941`) despite its comment — a
  production inconsistency (a recovered delivery can receive a timeout one second shorter than the
  initial delivery of the same batch), not only test noise. New member **547**
  (`.ai/tasks/todo/547-derive-recovery-delivery-timeouts-through-the-shared-conversion.yaml`,
  implementation, DeepSeek, priority high, risk medium, `depends_on: []`, `batch_parent: '512'`,
  objective `OBJ-033`, `roadmap_milestone: PERF-04`,
  `source_findings: [R512-RECOVERY-TIMEOUT-01]`, evidenced `no_impact_reason`): convert the recovery
  path to the one shared conversion (no threshold, policy or deadline semantics change), add a
  deterministic test pinning the recovery-path conversion at a float round-down instant next to
  `test_delivery_timeout_conversion_pins_the_admitted_whole_second`, do not widen the existing
  test's tolerance; 518 verifies. Closed 436/317 are cited as lineage in the description, not a
  scheduler edge (external prerequisites never attach to a member).
- **F2 — `R512-REVIEW-LANE-01` (documentation and agent instructions; closes R6 `VI-512-hosted-03`).**
  Approved Product Owner decision 2026-12-23/24: the independent approver is the agent reviewer and
  the Product Owner merges. GitHub side done, no repository change: ruleset `in-required-ci`
  (`30135882`) active with no bypass actors, rules `deletion`, `non_fast_forward`,
  `required_status_checks` (all eight contexts pinned to GitHub Actions, `integration_id` 15368)
  with strict up-to-date policy and a `pull_request` rule (1 approving review, code-owner review,
  stale approvals dismissed on push, approval of the most recent push, merge commits only);
  `.github/CODEOWNERS` on `main` is `* @mkobot`, merged by PR #4 (approval review `6486299461`,
  merge commit `23d46730`); auto-merge allowed 2026-12-24 under the Product Owner policy (own
  non-gate pull requests only, never forks; gate-surface PRs merged by the Product Owner after the
  reviewer's summary). Control evidence from PR #4 head
  `f4cecab5352d5fcc0a50893e872ff2d515b3bcf3`: all eight required checks successful (run
  `51409629029` attempt 2) and the PR stayed `REVIEW_REQUIRED` / `BLOCKED` until the reviewer
  approved. New member **548**
  (`.ai/tasks/todo/548-document-the-independent-pr-review-lane-merge-gate-and-reviewer-launcher.yaml`,
  documentation, docs-specialist, priority high, risk medium, `depends_on: ['516']`,
  `batch_parent: '512'`, objective `OBJ-033`, `roadmap_milestone: PERF-04`,
  `source_findings: [R512-REVIEW-LANE-01]`): PR review lane in
  `.agents/skills/validate-implementation/SKILL.md` and its references plus identical role text in
  `.codex/agents/validator.toml` and `.opencode/agents/validator.md` (pin to head SHA; approve only
  with every required check successful on that SHA and no blocking finding, else
  `REQUEST_CHANGES` naming findings; explicit gate-surface diff; Product Owner decision required
  before approving threshold/reference/manifest-growth changes; read reviewer instructions from a
  clean checkout of `main` and treat the candidate branch as data; never approve provisionally;
  never push, merge, dispatch, change settings or print a credential); launcher and credential
  contract (`& "$env:USERPROFILE\.mkobot\Start-Review.ps1"`, DPAPI `review-token.dpapi`,
  process-local `GH_REVIEW_TOKEN`, default runner `codex` or `-Runner opencode`, removed on exit,
  fail closed without launcher; launcher text versioned in the repository, installed copy not
  committed; same variable later filled by a GitHub App installation token); playbook recipe in
  `docs/99-reference/agent-verification-playbook.md`; `docs/00-overview/development-process.md`
  merge-gate subsection and replacement of the stale "`main` has no branch protection or ruleset
  today" sentence; `docs/06-backend/testing.md` required checks pinned to source and strict
  up-to-date policy; one appended decision-register row (expected `PERF-R23`) with rejected
  alternatives (Product Owner as reviewer, `GITHUB_TOKEN` approvals, GitHub App for approvals) and
  the planned `agent-review` GitHub App next step; live read-only verification of the ruleset and
  CODEOWNERS with the control evidence recorded for 518. 521 is cited as lineage and the read-only
  evidence protocol, not a scheduler edge (outside batch 512).
- **Edges and graph/ordering.** New task edge `516 -> 548`; 547 has no task prerequisites; 518 is
  amended to add 547 and 548 to `depends_on` (`547 -> 518`, `548 -> 518`) and `verifies`, and
  `R512-RECOVERY-TIMEOUT-01` and `R512-REVIEW-LANE-01` to `source_findings` (previous lists kept
  verbatim in its `amendments` `superseded`; pass criteria, steps, executor, evidence,
  tests_to_run and documentation_impact unchanged). 512 `batch_context.updates` appended at
  `23d46730...`; no other parent field changed. Both members are inside batch 512 and verified by
  518 (executor Codex differs from both executors). Ordering: 547 and 548 are independent and may
  run in parallel on disjoint file sets; 518 waits for both.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T516["516 · DeepSeek · done"]
    T547["547 · DeepSeek · pending"]
    T548["548 · docs-specialist · pending"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · PO · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T516 --> T548
    T547 --> T518
    T548 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T516,T547,T548,T518 task
    class GHR,G2 gate
```

- **Dispositions.** `R512-RECOVERY-TIMEOUT-01` -> `new task` 547 (implementation; cites closed 436
  lineage; verified by 518). `R512-REVIEW-LANE-01` -> `new task` 548 (documentation and agent
  instructions; closes R6 `VI-512-hosted-03` with the live verified control evidence; verified by
  518). `VI-512-hosted-03` (R6) remains a 518 source finding and is now evidenced by 548's live
  verification and PR #4 control evidence consumed by 518. No closed record edited; nothing
  cancelled; nothing accepted.
- **Documentation obligations.** 547: evidenced `no_impact_reason` (the whole-second delivery timing
  rule is already documented in `docs/06-backend/testing.md`; the fix aligns the recovery path with
  it). 548: `affected` paths declared for `.agents/skills/validate-implementation/SKILL.md` (and
  its reference `references/review-design.md`, `findings-and-tasks.md` only if conflicting),
  `.codex/agents/validator.toml`, `.opencode/agents/validator.md`,
  `docs/99-reference/agent-verification-playbook.md`,
  `docs/00-overview/development-process.md`, `docs/06-backend/testing.md`,
  `docs/00-overview/decision-register.md`. Objective-level (OBJ-033) obligation for this EXTEND is
  declared here: the merge-gate contract, reviewer launcher contract and 518 control evidence
  become recorded in those documents; no other document changes.
- **Preserved decisions and constraints.** Batch 512 constraints, PERF-R12 through PERF-R22,
  thresholds, noise rules, floors, budgets, the protected reference and manifest, closed records
  513-546, existing requirements and authority stand and are not reopened; no threshold, reference,
  manifest, rule or authority change; no status or milestone state change; no acceptance; no
  implementation code written by this EXTEND. `.github/CODEOWNERS`, the ruleset and GitHub settings
  are not changed by repository work.
- **Split rationale.** Two independent units kept separate (`Parallel execution` and `Independent
  reviewability`): disjoint file sets (recovery service/test vs docs and agent instructions),
  different task types and different reviewers' evidence; no decision cycle because the Product
  Owner decision is already recorded and no ruling is unmade. Not merged; 547 and 548 each have
  their own oracle.
- **Pending decisions, blockers and handoff.** No unmade ruling blocks either member. 547 has no
  dispatch blocker (`depends_on: []`; the recovery path and its existing test exist at `23d46730`).
  548 has no dispatch blocker (`depends_on: 516` is closed done at `02923fee`). Verify the live
  ruleset/CODEOWNERS read-only during 548; if a live fact differs from the note, the implementor
  stops and reports to the Tech Lead. Remaining external gates for 518: `VI-512-hosted-02` (R5,
  Maintainer receipt for run `51261882462` or equivalent controlled failure/recovery) and
  `R513-HOSTED-ACTIONS` (Product Owner hosted actions and read-only `GH_READ_TOKEN`), plus the
  Product Owner-authorized hosted controls required for 544's hosted acceptance and 518's retest.
  Next actions: (1) Tech Lead dispatches 547 (DeepSeek) and 548 (docs-specialist) in parallel;
  (2) the Implementor re-pins `LIVE_REGION_SHA256` (see the render note) in the same commit;
  (3) after both are terminal and the external gates are supplied, dispatch 518 (Codex) at a fresh
  integrated pin, now also verifying the recovery timeout conversion and the merge-gate documents,
  launcher contract, decision-register row and live control evidence without changing any
  threshold, reference, manifest, ruleset or setting.
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md` (547 and 548 in the PERF-04 hierarchy, the batch 512 graphs and the global
  graph; the Now block names next member 547). `uv run --no-sync python .ai/tools/roadmap.py check`
  exits 0 with 0 fail and 57 warnings (the pre-existing baseline). The new `LIVE_REGION_SHA256` is
  `8536af4f85b8529ba3b3da1b3903476d7f48bda8d120a0e04d8b1de325e29fef` (previous
  `9e3b65be5d207fe457ed166963c0adc444de560fb70b422ef95b8a469c02728f`); the planner does not edit
  tests, so the outer Implementor must re-pin it in `tests/test_roadmap_render.py` in the same
  commit. `uv run --no-sync pytest -q --no-cov tests/test_roadmap_render.py` therefore reports one
  expected failure on `test_live_region_bytes_are_pinned_to_the_baseline` until that re-pin; all
  other 40 tests pass.

## REPLAN — 2026-12-27 (F-PR6-REVIEW-MERGE-GATE-01 active merge gate and SHA-pinned publication procedure; observed HEAD 96eecb3c)

- **State, caller and evidence.** Planner attribution: explicit Tech Lead delegation carrying the
  independent PR #6 review `6519764235` from reviewer `mkobot` (state `CHANGES_REQUESTED`,
  submitted `2026-12-27T06:50:23Z`, commit `96eecb3c4453ba5001dba53bd7eec0e40a034492`, PR
  `https://github.com/manicko/mkobi/pull/6`). Observed at HEAD
  `96eecb3c4453ba5001dba53bd7eec0e40a034492` (working tree clean). Batch 512 members 513-548,
  540-547 and 522 are closed done; 518 is open and pending; 512 is in-progress. Live facts
  reproduced read-only with `gh api repos/manicko/mkobi/rules/branches/main` and
  `gh api repos/manicko/mkobi/rulesets/30135882`: ruleset `in-required-ci` (`30135882`) is
  active, target branch, `conditions.ref_name.include` `~DEFAULT_BRANCH`, `bypass_actors: []`,
  rules `deletion`, `non_fast_forward`, `required_status_checks`
  (`strict_required_status_checks_policy: true`, `do_not_enforce_on_create: false`) with NINE
  required contexts — the eight existing contexts pinned to GitHub Actions `integration_id`
  15368 (`ci-assurance-static`, `ci-assurance-performance`, `ci-static-and-frontend`,
  `ci-backend-tests`, `ci-postgresql18-parity`, `ci-config`, `ci-deployable-images`,
  `ci-host-contracts`) plus `agent-review` pinned to GitHub App `integration_id` `6375994` — and
  a `pull_request` rule with `required_approving_review_count: 0`,
  `require_code_owner_review: false`, `dismiss_stale_reviews_on_push: false`,
  `require_last_push_approval: false`, `require_extra_approval_for_unattributed_changes: true`,
  `required_review_thread_resolution: false` and `allowed_merge_methods: ["merge"]` (ruleset
  `updated_at` `2026-12-24T12:47:04.718+03:00`). `.github/CODEOWNERS` on `main` is still
  `* @mkobot`, but the ruleset requires no approval. PR #6 head `96eecb3c` has CI run
  `51989072626` attempt 2 with all eight CI jobs `success` and NO `agent-review` check run
  (`mergeStateStatus: BLOCKED`), so the pinned head cannot merge under the live gate. The live
  docs at the observed head still describe eight checks and a required code-owner approval:
  `docs/00-overview/development-process.md` (Merge gate; Required PR assurance gates),
  `docs/06-backend/testing.md` (PR assurance gates (task 516)),
  `docs/00-overview/decision-register.md` (row `PERF-R23`),
  `docs/99-reference/agent-verification-playbook.md` (Recipe 18),
  `.agents/skills/validate-implementation/SKILL.md` (section 9),
  `.agents/skills/validate-implementation/references/review-design.md` and both validator role
  texts. Both role texts also link the missing
  `.agents/skills/validate-implementation/references/pr-review-lane.md` (added by `0d85c9ec`,
  absent from the tree after merge `ccbfb7d6`; `git cat-file -e
  HEAD:.agents/skills/validate-implementation/references/pr-review-lane.md` exits 128); that
  role-text link is outside the docs-link and skill-link check classes, which is why `check` did
  not catch it. Closed 548 documented the gate as live on 2026-12-24 and is cited as lineage;
  its record is not reopened or edited.
- **Finding and disposition.** `F-PR6-REVIEW-MERGE-GATE-01` (owner batch 512, closed 548
  lineage) → `new task` **560** (`.ai/tasks/todo/560-record-the-active-merge-gate-and-the-sha-pinned-agent-review-publication-procedure.yaml`,
  documentation, docs-specialist, priority high, risk medium, `batch_parent: '512'`,
  `depends_on: ['548']`, objective `OBJ-033`, milestone `PERF-04`, `source_findings:
  [F-PR6-REVIEW-MERGE-GATE-01]`). The finding is a reviewer P1 that contradicts the
  merge-gate documentation delivered by closed 548; closed 548 is cited by the new member and
  states why its result is insufficient, and no closed record is edited.
- **New member 560.** Records the active live gate accurately in the operator and agent
  documents without claiming a setting was changed: `docs/00-overview/development-process.md`
  (Merge gate, Required PR assurance gates), `docs/06-backend/testing.md` (PR assurance gates
  (task 516)) and `docs/00-overview/decision-register.md` (append exactly one new append-only
  row `PERF-R24` recording the active gate and the publication procedure; mark the status of
  `PERF-R23` `superseded by PERF-R24` under the register's own supersession rule without
  rewriting its historical decision/rejected/consequence/evidence text; no invented authority).
  Fixes the missing link target: creates
  `.agents/skills/validate-implementation/references/pr-review-lane.md` with the usable
  procedure and resolving links, or points both role texts to an existing authoritative
  section/file; no broken links. Provides a usable SHA-pinned publication procedure: pin the
  review to the PR head SHA; verify the eight other required checks are `success` on that
  exact SHA and the strict up-to-date condition holds; no blocking finding; re-read the head
  immediately before publishing; publish the required `agent-review` check run (GitHub App
  `6375994`) through the GitHub Checks API `POST /repos/manicko/mkobi/check-runs` with
  `name: agent-review`, the exact `head_sha`, `status: completed`, `conclusion: success`
  (approval) or `failure` with blocking findings, and a bounded summary naming verdict, pinned
  SHA, evidence and findings; use the process-local `GH_REVIEW_TOKEN` from the reviewer launcher
  (mapped to process-local `GH_TOKEN` only inside the limited shell and removed in `finally`,
  `gh` CLI only, no new helper or dependency); never print, store or log the token; never push,
  merge, dispatch, rerun, cancel, change settings or secrets; fail closed when the launcher
  was not used, the token is absent or lacks the capability to create a check run attributed
  to App `6375994` (verify the created check run's `app.id` or the HTTP failure), the head
  moved, or any other required check is not `success` on the exact SHA — publish nothing and
  name the exact missing input. Where the available token/scope cannot publish checks, 560
  documents the exact prerequisite (a GitHub App installation token for integration id
  `6375994`, installed on the repository, with `checks: write`, supplied through the same
  launcher variable) and the fail-closed behaviour without inventing credentials or granting
  authority. Updates playbook Recipe 18 (currently `APPROVE`/`REQUEST_CHANGES` review
  submission and eight checks), `SKILL.md` section 9, `review-design.md` and BOTH validator
  role texts `.codex/agents/validator.toml` and `.opencode/agents/validator.md` identically
  (reconciling the two review-lane blocks each role text currently carries into one consistent
  procedure; same rules and wording, only the runtime format differs), and searches all live
  docs/skills/playbook/validator texts for stale eight-check, required-approval or
  CODEOWNERS-required statements and corrects them. The `agent-review` check run is the
  independent verdict mechanism, never a GitHub approval review; a commit status with the same
  context never substitutes; Product Owner still merges and the auto-merge policy is unchanged.
  Documentation and agent-instructions only; no code, product, CI, workflow, settings,
  ruleset, CODEOWNERS, threshold, reference or manifest change.
- **Edges and unchanged records.** Added task edge `548 -> 560`; 518 is amended to add `560`
  to `depends_on` (`560 -> 518`) and `verifies`, and `F-PR6-REVIEW-MERGE-GATE-01` to
  `source_findings` (original lists kept verbatim in its `amendments` `superseded`; executor,
  pass criteria, steps, evidence, `tests_to_run` and `documentation_impact` unchanged).
  `batch_context.updates` appended on 512 at `96eecb3c...`; no other parent field changed.
  Closed 513-548, 540-547 and 522 records, the objective ledger, statuses, milestone state and
  the append-only register history (beyond the `PERF-R23` status mark and the appended
  `PERF-R24` row by 560) are untouched; nothing is reopened; no acceptance is recorded.
- **Preserved decisions and constraints.** Batch 512 constraints, `PERF-R12` through
  `PERF-R23` (560 appends `PERF-R24` without rewriting any existing row text), thresholds,
  noise rules, floors, budgets, the protected reference and manifest, authority, closed
  records and 518 requirement fields stand and are not reopened. The agent reviewer remains
  independent and the Product Owner merges; the auto-merge policy is unchanged. Nothing is
  changed on GitHub (ruleset `30135882`, `.github/CODEOWNERS`, settings, credentials or App
  installation) by this plan or by 560; no new dependency is added.
- **Split rationale.** One independently executable unit (`documentation`, docs-specialist)
  with its own oracle (the corrected documents, register row and resolving procedure), kept
  whole because every file states the same active-gate facts and one publication procedure and
  splitting them would let the documents disagree. Not a decision cycle: the live gate is an
  observed fact set by the Product Owner-owned repository setting and the reviewer requested
  the recording; no ruling is unmade, only the credential prerequisite and fail-closed
  behaviour are documented. Not merged with the PR #6 review P2 (OBJ-034/MNT-02
  `worktree-close` `git ls-remote` failure): different target, milestone and owner; it is
  routed to a separate MNT-02 planning request and not absorbed here.
- **Pending decisions, blockers and handoff.** No unmade ruling blocks 560; its only
  prerequisite is closed 548 (`depends_on: ['548']`), so it is dispatchable. The publication
  credential capability is a verification item inside 560, not a new decision: where the
  installed review token cannot create a check run attributed to App `6375994`, the task
  records the exact prerequisite and fail-closed behaviour, and the Product Owner (owner of
  GitHub settings and credentials) supplies it; nothing is invented or granted here. 518 waits
  on 560 in addition to its existing external gates (`R513-HOSTED-ACTIONS`, Product Owner;
  `VI-512-hosted-02`, Maintainer; the Product Owner-authorized hosted controls). Next
  actions: (1) Tech Lead dispatches 560 (docs-specialist); (2) the Implementor re-pins
  `LIVE_REGION_SHA256` (value below) in the same commit; (3) the PR #6 review P2 is routed to
  the separate MNT-02 planning request; (4) after 560 closes, 518 re-verifies the active
  merge-gate documents, register row and SHA-pinned publication procedure. PR #6 head
  `96eecb3c` carries no `agent-review` check, so it cannot merge under the live gate until the
  corrected procedure is applied to an updated head by the Product Owner's process; agents
  never push, merge or dispatch, and no hosted evidence is assumed.
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render`
  updated `docs/ROADMAP.md` (560 in the PERF-04 hierarchy, the batch 512 internal-order graph,
  the open-task graph and the Now block, which reads "512 in progress; next member 560 - Record
  the active merge gate and the SHA-pinned agent-review publication procedure"; PERF-04 now
  has 3 open tasks: 512, 560, 518); a second render reports the Now block and milestone tree
  already current. `uv run --no-sync python .ai/tools/roadmap.py check` exits 0 with 0 fail and
  62 warnings (the pre-existing baseline at the observed head; the OBJ-033 stale planned-stage
  continuity warning is one of them, unchanged and not repaired here). The new
  `LIVE_REGION_SHA256` is `09c8d514da9b1660c8555beeb590fea86f5a0af0ccb3d175ff8b5b7a338a89bd`
  (previous `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`); the planner
  does not edit tests, so the outer Implementor must re-pin it in `tests/test_roadmap_render.py`
  in the same commit. Until that re-pin, `tests/test_roadmap_render.py` reports the expected
  one failure on `test_live_region_bytes_are_pinned_to_the_baseline`.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T548["548 · docs-specialist · done"]
    T560["560 · docs-specialist · pending"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · PO · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T548 --> T560
    T560 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T548,T560,T518 task
    class GHR,G2 gate
```

## EXTEND — 2026-12-27 (R512-REVIEWER-DESKTOP-01 independent reviewer launcher Codex Desktop mode; observed HEAD 954003d1)

- **State, caller and evidence.** Planner attribution: explicit Tech Lead delegation carrying the
  approved Product Owner/user development plan of 2026-12-27 for the independent reviewer launcher.
  Observed at HEAD `954003d1d48d102fd02591dabe7cf9ff589a7fd2` (working tree clean, one local commit
  ahead of `origin/main` `83e0dc29`; that commit closed 561, MNT-02). Batch 512 members `513`-`561`
  and `522` are closed done; `518` is open and pending; `512` is in-progress. The installed and
  versioned launcher contract is in `docs/99-reference/agent-verification-playbook.md` Recipe 18:
  the installed copy `%USERPROFILE%\.mkobot\Start-Review.ps1` (present, not committed) accepts
  `-SecretFile` (default `%USERPROFILE%\.mkobot\review-token.dpapi`), `-Runner` with
  `ValidateSet('codex','opencode')` (default `codex`) and the remaining arguments, decrypts the
  DPAPI secret file (`%USERPROFILE%\.mkobot\review-token.dpapi`, present) into a process-local
  `GH_REVIEW_TOKEN`, runs `& $Runner @RunnerArgs` and removes the variable in `finally`; there is
  no Desktop mode. The validate-implementation `SKILL.md` section 9, `references/review-design.md`,
  `references/pr-review-lane.md` and both validator role texts require the launcher and fail closed
  without it. Local observation at planning (read-only, no token printed): Codex CLI `0.180.0`
  exposes `codex app` (launch Desktop), `codex app-server daemon start|restart|stop` and
  `codex app-server generate-json-schema`; the Desktop app is installed (`26.1218.6710.0`); a
  background app-server daemon can already be running; the generated app-server schema
  (`.ai/tmp/codex-schema`) exposes `env` overrides for `command/exec` and LocalShellAction but no
  reliable thread-wide/per-session env override for all agent commands, so process-tree environment
  inheritance is the candidate mechanism; an already-running Desktop started before the launcher
  may not inherit the new environment. `GH_REVIEW_TOKEN` may be a GitHub App installation token
  for App `6375994` (the active `agent-review` publication, register row `PERF-R24`). Closed `548`
  and `560` documented the existing single-runner launcher contract and are cited as lineage; their
  records are not edited. OBJ-034/MNT-02 plan 113 and task 551 are not touched.
- **Requirement (approved plan, authoritative; Russian original).** "Доработать механизм запуска
  независимого ревьюера mkobot. Сейчас поддерживается только Codex CLI. Необходимо поддержать
  также **Codex Desktop**.
  - Использовать существующий `Start-Review.ps1` с выбором режима `Desktop` или `CLI`.
  - Сохранить существующий механизм хранения и расшифровки токена через DPAPI.
  - Обеспечить доступность `GH_REVIEW_TOKEN` внутри локальной сессии Codex Desktop, включая
    выполняемые агентом команды.
  - Учесть уже запущенный Desktop, который может не наследовать новое окружение.
  - Не сохранять токен в глобальных переменных Windows, конфигурации проекта или логах.
  - Обновить документацию и критерии проверки.
  **Критерий приёмки:** агент в Codex Desktop и CLI может выполнить авторизованную проверку GitHub
  от имени mkobot без ручной передачи токена. При отсутствии токена сохраняется fail-closed.
  Не менять архитектуру ревью, правила согласования и права доступа. Не создавать дополнительные
  сервисы." English rendering: "Extend the launch mechanism of the independent reviewer mkobot.
  Today only Codex CLI is supported. Codex Desktop must also be supported.
  - Use the existing `Start-Review.ps1` with a choice of mode `Desktop` or `CLI`.
  - Preserve the existing token storage and decryption mechanism through DPAPI.
  - Make `GH_REVIEW_TOKEN` available inside the local Codex Desktop session, including commands
    executed by the agent.
  - Account for an already-running Desktop that may not inherit the new environment.
  - Do not store the token in global Windows variables, project configuration or logs.
  - Update the documentation and the verification criteria.
  Acceptance criterion: an agent in Codex Desktop and CLI can perform an authorized GitHub check on
  behalf of mkobot without manual token transfer. When the token is absent, fail-closed remains.
  Do not change the review architecture, approval rules or access rights. Do not create additional
  services."
- **Finding and disposition.** `R512-REVIEWER-DESKTOP-01` (source: the approved Product Owner/user
  development plan of 2026-12-27; owner batch 512) → `new task` **562** (research carrier,
  `.ai/tasks/todo/562-determine-the-codex-desktop-reviewer-launcher-environment-mechanism.yaml`)
  and **563** (implementation carrier,
  `.ai/tasks/todo/563-add-a-codex-desktop-mode-to-the-reviewer-launcher-contract.yaml`). The
  evidence is not yet proven that process-tree environment inheritance reaches a Codex Desktop
  session started through the launcher and how an already-running Desktop must be handled, so the
  approved plan calls for a bounded research/spike carrier first and an implementation carrier
  depending on its verdict; 563 is authored now but is released only by 562's recorded verdict (see
  *Pending decisions, blockers and handoff*).
- **Research member 562.** One question: which launch/restart mechanism makes the launcher's
  process-local `GH_REVIEW_TOKEN` available inside a local Codex Desktop reviewer session —
  including the commands the agent runs — while an already-running Desktop that may not inherit the
  new environment is handled deterministically, and with no write to a global Windows environment
  variable, project configuration, argv or log. Alternatives compared with evidence: (1) the
  launcher starts Desktop (`codex app` or the Desktop executable) as its child so the Desktop
  process tree inherits the launcher process environment; (2) a launcher-owned
  `codex app-server daemon start|restart|stop` whose environment carries the variable; (3) any
  app-server protocol `env` override for agent-run commands (record its coverage limit from the
  schema); (4) another documented process-local mechanism; (5) no viable mechanism (`no-go`). For
  an already-running Desktop: detect and fail closed with exact operator instructions to fully exit
  and relaunch through the launcher; a launcher-owned restart of a process the launcher started;
  attaching to an instance that cannot receive the variable is refused. Never kill an unowned
  process without explicit operator action and never write a global variable or configuration.
  Evidence: a non-destructive local probe with a dummy environment variable only (for example
  `MKOBOT_LAUNCHER_PROBE=dummy-<random>`), never the real `GH_REVIEW_TOKEN` and never decrypting or
  reading the DPAPI secret; cleanup in `finally`; scratch under `.ai/tmp`; the installed launcher,
  the DPAPI file, Codex/Desktop configuration, project configuration and GitHub settings are not
  modified. Deliverable `.ai/research/562-codex-desktop-reviewer-launcher.md` carries the exact
  recommended `Start-Review.ps1` design (`-Mode CLI|Desktop`, `-Runner` preserved for CLI, the same
  DPAPI secret, order of parameters, behaviour with an already-running Desktop, exact fail-closed
  messages), trade-offs, compatibility impact, residual risks, one acceptance check that proves the
  boundary holds, the `research_verdict` (`go|go-with-changes|no-go`) and one `residual_items`
  entry per material finding with a disposition, owner and detail. `research`, DeepSeek, priority
  high, risk medium, `depends_on: []`, `batch_parent: '512'`, objective `OBJ-033`,
  `roadmap_milestone: PERF-04`, `source_findings: [R512-REVIEWER-DESKTOP-01]`; evidenced
  `no_impact_reason` (research only; the durable report is in `.ai/research` and 563 owns the
  documents).
- **Implementation member 563.** Released only by 562's verdict: `go`, or `go-with-changes` after
  the named adjustments are recorded as an attributed amendment on 563 and independently reviewed;
  a `no-go` cancels 563 by the authorised actor with authority, reason, date and the source verdict
  id and leaves `OBJ-033` active. It implements the exact mechanism and already-running-Desktop
  handling recommended by 562: the versioned `Start-Review.ps1` contract uses the existing script
  with `-Mode CLI|Desktop` (validated set, default `CLI` preserving existing invocations), keeps
  `-SecretFile`, `-Runner` `ValidateSet('codex','opencode')` for CLI and the remaining arguments,
  keeps the same DPAPI storage/decryption, makes `GH_REVIEW_TOKEN` available inside the local Codex
  Desktop session including the commands the agent runs, removes the variable/helper state on exit,
  handles an already-running Desktop deterministically (never silently proceeding without the
  token), fails closed with the typed message when the DPAPI secret is absent/unreadable, the
  mode/runner is invalid or the Desktop mechanism cannot start or attach, keeps a session started
  without the launcher without a token and fail-closed, and never writes the token to a User or
  Machine environment variable, project or Codex configuration, argv, log, transcript, report or
  artifact. No new service, dependency, helper script, workflow or credential store; no review
  architecture, approval rule, access right, `PERF-R24` publication procedure or merge-gate change.
  Documentation updated in lockstep: playbook Recipe 18 (launcher and credential contract
  paragraph, the complete versioned launcher block, procedure steps and usage examples for `CLI`
  and `Desktop`, fail-closed cases including the existing Desktop, explicit verification criteria);
  `.agents/skills/validate-implementation/SKILL.md` section 9; `references/review-design.md`;
  `references/pr-review-lane.md`; both validator role texts `.codex/agents/validator.toml` and
  `.opencode/agents/validator.md` reading identically after TOML decoding / format normalisation;
  `docs/00-overview/development-process.md` Merge gate; one appended append-only `PERF-R25` row in
  `docs/00-overview/decision-register.md` (no existing row edited). Verification criteria and proof:
  operator install and byte-equivalence parity of `%USERPROFILE%\.mkobot\Start-Review.ps1` (not
  committed, never committed) with the versioned Recipe 18 block; CLI-mode proof (default `codex`,
  `-Runner opencode` retained) and Desktop-mode proof that an agent session through the launcher
  executes an authenticated read-only GitHub API verification as mkobot without manual token
  transfer (no check run, review, settings change or other GitHub write); absent-token and
  absent-secret fail-closed controls in both modes; secret-hygiene proof after the runs (User and
  Machine environment, project/Codex configuration, process command lines, logs, transcripts,
  reports, diff; variable removed on exit); existing-Desktop control matching 562's route;
  documentation checks. `implementation`, DeepSeek, `verification_owner: Codex`, priority high, risk
  medium, `depends_on: ['562']`, `batch_parent: '512'`, objective `OBJ-033`,
  `roadmap_milestone: PERF-04`, `source_findings: [R512-REVIEWER-DESKTOP-01]`.
- **Edges and unchanged records.** Added task edge `562 -> 563` (the research gate; 562 has no task
  prerequisites). `518` is amended to add `562` and `563` to `depends_on` (`562 -> 518`,
  `563 -> 518`) and `verifies`, and `R512-REVIEWER-DESKTOP-01` to `source_findings` (original
  lists kept verbatim in its `amendments` `superseded`; executor, pass criteria, steps, evidence,
  `tests_to_run` and `documentation_impact` unchanged). `batch_context.updates` appended on `512`
  at `954003d1...`; no other parent field changed. Closed `513`-`561` and `522` records, `548` and
  `560`, the objective ledger, statuses, milestone state and the append-only register history are
  untouched; nothing is reopened; no acceptance is recorded.
- **Preserved decisions and constraints.** Batch 512 constraints, `PERF-R12` through `PERF-R24`,
  thresholds, noise rules, floors, budgets, the protected reference and manifest, authority, closed
  records and `518` requirement fields stand and are not reopened. The review architecture is not
  changed: independent agent reviewer, `agent-review` GitHub App `6375994`, Product Owner merges,
  the nine-context strict `in-required-ci` gate and zero required approvals; DPAPI storage and
  decryption stay; no global Windows environment variable, project configuration or log ever holds
  the token; no new service, dependency or credential store; no GitHub setting, ruleset or
  `.github/CODEOWNERS` change. No implementation code is written by this EXTEND.
- **Documentation obligations.** Task 563 declares `affected` paths: `docs/99-reference/agent-verification-playbook.md`
  (Recipe 18), `.agents/skills/validate-implementation/SKILL.md` (section 9),
  `.agents/skills/validate-implementation/references/review-design.md`,
  `.agents/skills/validate-implementation/references/pr-review-lane.md`,
  `.codex/agents/validator.toml`, `.opencode/agents/validator.md`,
  `docs/00-overview/development-process.md` (Merge gate) and `docs/00-overview/decision-register.md`
  (appended `PERF-R25`). Task 562 declares an evidenced `no_impact_reason` (research only; the
  report is in `.ai/research`).
- **Split rationale.** Two units: a research carrier (562) and an implementation carrier (563), for
  **risk containment** and **independent reviewability** — the approved plan requires the
  Codex Desktop environment-inheritance and already-running-Desktop mechanics to be proven before
  any documentation/contract change, and the launcher contract would otherwise encode an
  unverified mechanism; 563 depends on 562 as the research gate. Not a decision cycle: 562 answers
  one technical question with a verdict and residual dispositions, and 563 delivers the contract
  and the proof. Not merged: a single task would have to publish both the investigation and a
  design whose mechanism is not yet settled. Not split further: 563's playbook, skill, reference,
  role-text, development-process and register edits state one launcher contract and one credential
  boundary and must be accepted or rejected together.
- **Pending decisions, blockers and handoff.** No unmade product ruling blocks 562; its
  `depends_on` is empty, so the Tech Lead may dispatch it (DeepSeek). 563 has no task
  prerequisite other than 562 and is **not dispatchable** until 562 closes with `go` (verdict and
  every material finding disposition recorded) or `go-with-changes` (named adjustments recorded as
  an attributed amendment on 563 and independently reviewed). The research verdict is the only
  gate; the Product Owner action `R513-HOSTED-ACTIONS`, the Maintainer item `VI-512-hosted-02` and
  the Product Owner-authorized hosted controls remain 518's outstanding external gates. 518 waits
  on 562 and 563 in addition to its existing prerequisites. Next actions: (1) Tech Lead dispatches
  562 (DeepSeek); (2) the Tech Lead records 562's verdict and, on `go-with-changes`, the attributed
  amendment and independent review; (3) Tech Lead dispatches 563 (DeepSeek) once the gate is
  satisfied (on `no-go`, the authorised actor cancels 563); (4) the Implementor re-pins
  `LIVE_REGION_SHA256` (value below) in the same commit; (5) after 563 closes, 518 re-verifies the
  launcher modes and proofs. Agents never push, merge or dispatch; no hosted or live evidence is
  assumed.
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md` (562 and 563 in the PERF-04 hierarchy, the batch 512 internal-order graph, the
  open-task graph and the Now block, which reads "512 in progress; next member 562 - Determine the
  Codex Desktop reviewer launcher environment mechanism"; PERF-04 now has 4 open tasks: 512, 518,
  562, 563); a second render reports the Now block and milestone tree already current.
  `uv run --no-sync python .ai/tools/roadmap.py check` exits 0 with 0 fail and 62 warnings (the
  pre-existing baseline at the observed head). The new `LIVE_REGION_SHA256` is
  `a62ec35367fc27006f3168d326f3c6c021159d7087073e76ef97a6df5a247fd7` (previous
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`); the planner does not edit
  tests, so the outer Implementor must re-pin it in `tests/test_roadmap_render.py` in the same
  commit. Until that re-pin, `tests/test_roadmap_render.py` reports the expected one failure on
  `test_live_region_bytes_are_pinned_to_the_baseline`.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T562["562 · DeepSeek · pending"]
    T563["563 · DeepSeek · pending"]
    T560["560 · docs-specialist · done"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · PO · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T560 --> T518
    T562 --> T563
    T562 --> T518
    T563 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T560,T562,T563,T518 task
    class GHR,G2 gate
```

## RECONCILE — 2026-12-27 (R512-REVIEWER-DESKTOP-01: 562 go-with-changes adjustments recorded on 563; observed HEAD f2352d4a)

- **Caller, operation and evidence.** Planner attribution: explicit Tech Lead delegation carrying the
  completed research task 562 report `.ai/research/562-codex-desktop-reviewer-launcher.md`
  (494 lines; untracked at observation, committed with 562's closure and not edited by this run).
  Operation `REPLAN`/`RECONCILE` under the research gate protocol. Observed at HEAD
  `f2352d4abd4f8f89fd53d88798af06a9588a3a27` (working tree clean except that report; 562 still
  pending its implementor closure; 518 open and pending; 512 in-progress; closed `513`-`561`, `522`,
  `548` and `560` records not edited). 562 returned `research_verdict: go-with-changes` from a
  dummy-variable local probe (`MKOBOT_LAUNCHER_PROBE=dummy-<random>`; no real `GH_REVIEW_TOKEN`
  read, decrypted or printed; installed launcher and DPAPI file unchanged; scratch removed).
- **Verdict and required adjustments (from the report, recorded verbatim as the amendment).**
  `R562-1` adopt the `chatgpt-desktop.exe` App Execution Alias child launch for Desktop mode;
  reject `codex app` (protocol activation returns without a child or environment transport);
  discover and wait up to about 30 seconds for the launched package `ChatGPT.exe` process tree (the
  alias stub exits early) and fail closed when no new package process appears; wait on the
  launched tree; cleanup in `finally`. `R562-2` detect an already-running package `ChatGPT.exe`
  by executable path (`WindowsApps\OpenAI.Codex_*\app\ChatGPT.exe`, `Win32_Process`) before
  decrypting or setting the token; fail closed non-zero with the PIDs and the exact instruction to
  fully exit Desktop (tray/Quit) and rerun `-Mode Desktop`; never kill or attach to an unowned
  Desktop; `codex doctor` `running=false` is not a reliable detector; fail closed when the alias
  is missing or no new package process appears. `R562-3` the shared app-server daemon breaks the
  process-local boundary (environment fixed at daemon start, detached, no per-client isolation;
  observed daemon PID 8980); `-Runner codex` CLI must run `& $Runner --no-daemon @RunnerArgs`;
  `opencode` unchanged; never restart or stop the shared daemon. `R562-4` the Desktop local stdio
  app-server inherits `process.env`; fail closed when `CODEX_APP_SERVER_USE_LOCAL_DAEMON` is set;
  durable/remote/cloud Desktop threads are out of scope; verify no `*TOKEN*` shell policy exclude;
  document the limitation. `R562-5` the live fresh-Desktop operator proof was not executed in 562
  (an unowned Desktop PID was running and no Desktop UI automation exists); 563 verification and
  the operator must run a fully exited Desktop, the launcher, and a local-thread read-only
  authenticated GitHub check and record the outputs and cleanup; the independent reviewer (518)
  verifies. `R562-6` the isolated `thread/shellCommand` returned `{}` without a marker
  (inconclusive); the agent-command environment path rests on exact-version source and the
  `command/exec` probe; 563 acceptance must assert the effective shell policy. `R562-7` preserve
  the named parameter order, the DPAPI path and `-Runner` semantics (reject `-Runner`/`RunnerArgs`
  in Desktop mode; `-Mode CLI|Desktop` default `CLI`; `-SecretFile` same; same DPAPI decrypt;
  token process-local and removed in `finally`), bound the token lifetime to the waited Desktop
  tree, keep secret hygiene (no global/config/argv/log), and update Recipe 18, SKILL section 9,
  review-design, pr-review-lane, both validator role texts identically after TOML decoding, the
  development-process Merge gate, and append exactly one `PERF-R25` row; no review architecture,
  approval, access rights, `PERF-R24` or GitHub settings change.
- **Amendment applied to 563 (unstarted; attributed, original requirements inspectable).** Task
  `563` (`.ai/tasks/todo/563-add-a-codex-desktop-mode-to-the-reviewer-launcher-contract.yaml`)
  keeps its original description, acceptance criteria AC1-AC7, evidence, tests, out-of-scope and
  documentation obligations unchanged and appends: five attributed `amendments` entries
  (`actor: tech-lead`, `2026-12-27`; fields `acceptance_criteria`, `description`,
  `source_findings` with the previous list verbatim in `superseded`, `acceptance_evidence`,
  `blocked_by`); a description block recording the verdict and the `R562-1`..`R562-7` adjustments;
  acceptance criteria AC8 (Desktop alias child launch, package `ChatGPT.exe` discovery/wait,
  already-running-Desktop preflight before decryption with the exact message, typed rejection of
  `-Runner`/`-RunnerArgs` in Desktop mode; selects AC2's detect-and-fail-closed alternative and
  refuses its launcher-owned-restart example), AC9 (CLI `--no-daemon`, `opencode` unchanged, never
  restart or stop the shared daemon), AC10 (`CODEX_APP_SERVER_USE_LOCAL_DAEMON` fail-closed,
  local-thread-only scope, durable/remote/cloud excluded, `shell_environment_policy` risk), AC11
  (lockstep documentation content, the extended rejected-alternatives list, exactly one appended
  `PERF-R25` row) and AC12 (operator-run fresh-Desktop acceptance record with cleanup proof, the
  existing-Desktop and session-without-the-launcher negative controls, the effective shell-policy
  assertion, the honest 562 live-Desktop limitation and independent verification by 518);
  `source_findings` appended with `R562-1`..`R562-7`; two `acceptance_evidence` lines for the new
  criteria; and a `blocked_by` entry (owner Tech Lead) recording the required independent review
  of the amended requirements before dispatch. The research-gate `depends_on` 562 stays recorded.
- **Amendment applied to 518.** Task `518`
  (`.ai/tasks/todo/518-independently-verify-continuous-assurance-and-regression-controls.yaml`)
  gains one attributed amendment (`actor: tech-lead`, `2026-12-27`, `field: acceptance_criteria`)
  stating that 518 also independently verifies the amended 563 requirements and the recorded
  operator-run proof under the 562 `go-with-changes` verdict; its `depends_on`, `verifies`,
  `source_findings`, pass criteria, steps, evidence, tests and documentation impact are unchanged
  and no edge is added (its already-recorded `562`/`563` prerequisites and `verifies` cover it).
  The amendment also keeps the research-gate closure valid: the closure helper refuses a
  `go-with-changes` closure with an open dependent that lacks an attributed amendment for the
  same field (`GO-WITH-CHANGES-UNAMENDED`), so 563 and 518 both carry `acceptance_criteria`.
- **Residual dispositions (recorded now; written on 562's closure by the implementor).**
  `R562-1` → `reopen 563`; `R562-2` → `reopen 563`; `R562-3` → `reopen 563`; `R562-4` →
  `reopen 563`; `R562-5` → `reopen 563`; `R562-6` → `reopen 563`; `R562-7` → `reopen 563`. Open
  task 563 is the task amended in place by this RECONCILE; owners are the 563 implementor
  (`DeepSeek`) and, for the operator-run acceptance in `R562-5`/`R562-6`, the 563 verification
  owner (`Codex`) together with the operator. The report's own disposition labels
  (`adopt-and-implement`, `adopt-and-document`, `defer-to-operator-acceptance`, `verify-in-563`)
  are not in the documented closed vocabulary; they map to `reopen 563` for all seven items. 562's
  closure must additionally dispose its own source finding `R512-REVIEWER-DESKTOP-01`.
- **Edges and unchanged records.** No task dependency edge changed: `562 -> 563` (research gate),
  `562 -> 518` and `563 -> 518` stay as recorded; the new `blocked_by` on 563 is an external
  review gate, not a task edge. `512`'s `batch_context.updates` gained one append-only
  revision-stamped entry for this RECONCILE; no other parent field changed. No status, milestone
  state, objective ledger entry, closure or acceptance changed; closed `513`-`561`, `522`, `548`
  and `560` records are not edited; 562's record is not edited by this run (its `research_verdict`,
  `residual_items` and closure belong to the implementor). No new task id was created.
- **Documentation obligations.** Unchanged in paths and owners: task 563 keeps its `affected`
  entries (`docs/99-reference/agent-verification-playbook.md` Recipe 18,
  `.agents/skills/validate-implementation/SKILL.md` section 9, `references/review-design.md`,
  `references/pr-review-lane.md`, `.codex/agents/validator.toml`, `.opencode/agents/validator.md`,
  `docs/00-overview/development-process.md` Merge gate, `docs/00-overview/decision-register.md`
  appended `PERF-R25`); the added content (daemon rejection and `--no-daemon`, alias launch and
  already-running message, local-thread scope and `CODEX_APP_SERVER_USE_LOCAL_DAEMON`
  fail-closed, extended rejected alternatives, cleanup proof and revised verification criteria) is
  carried by AC11 and the description block. Task 562 keeps its evidenced `no_impact_reason`.
- **Preserved decisions and constraints.** Batch 512 constraints, `PERF-R12` through `PERF-R24`,
  thresholds, noise rules, floors, budgets, the protected reference and manifest, DPAPI storage and
  decryption, the review architecture (independent agent reviewer, `agent-review` GitHub App
  `6375994`, Product Owner merges, the nine-context strict `in-required-ci` gate, zero required
  approvals), approval rules, access rights, the merge gate, rulesets and `.github/CODEOWNERS`
  stand and are not reopened. No new service, dependency, helper, credential store, workflow,
  token, source code, test or documentation implementation was written by this RECONCILE; no
  GitHub action, push or dispatch was performed.
- **Pending decisions, blockers and handoff.** Pending operation: none open. No unmade product
  ruling blocks this work (`R513-HOSTED-ACTIONS` owner Product Owner, the Maintainer item
  `VI-512-hosted-02` and the Product Owner-authorized hosted controls remain 518's outstanding
  external gates, unchanged). **Blocker on 563:** dispatch is blocked until (1) the Tech Lead has
  an independent validator review the amended requirements recorded here (the review requirement
  is recorded in 563's `blocked_by`; the planner records the requirement only and accepts nothing)
  and removes that gate, and (2) 562 is closed with `research_verdict: go-with-changes`, its
  `residual_items` for `R562-1`..`R562-7` and `R512-REVIEWER-DESKTOP-01` disposed `reopen 563`,
  and an attributed closure amendment whose `field` is `acceptance_criteria` (the field both open
  dependents 563 and 518 carry; a different field would be refused as
  `GO-WITH-CHANGES-UNAMENDED` at 562's closure). Until then 563 is not dispatchable. After 562
  closes, the rendered `Now` block will read 512 blocked on member 563's external review gate
  until the Tech Lead removes it.
- **Next actions.** (1) Tech Lead dispatches an independent validator to review the amended 563
  requirements at this revision; on a clean review the Tech Lead removes 563's `blocked_by`
  gate. (2) DeepSeek implementor closes 562: commit the untracked report
  `.ai/research/562-codex-desktop-reviewer-launcher.md`, record `research_verdict: go-with-changes`,
  one `residual_items` entry per `R562-1`..`R562-7` plus `R512-REVIEWER-DESKTOP-01` disposed
  `reopen 563` (owner and detail naming 563), and the attributed `acceptance_criteria` closure
  amendment, then move 562 to `done/`. (3) The Implementor re-pins
  `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` from
  `a62ec35367fc27006f3168d326f3c6c021159d7087073e76ef97a6df5a247fd7` to
  `b889837afb0001d8e77b445c3518868843ded289cc992f98b9e383a25a99e3fd` in the same commit as these
  planning changes (planner cannot edit tests; until then
  `test_live_region_bytes_are_pinned_to_the_baseline` reports the expected one failure). (4) Tech
  Lead dispatches 563 (DeepSeek) once both the review gate and the 562 closure are satisfied; the
  implementor delivers the launcher contract, the lockstep documentation and the operator-run
  proofs with the recorded limitation. (5) After 563 closes, 518 (Codex) independently verifies
  the amended requirements and the recorded operator proof. Agents never push, merge or dispatch;
  no hosted or live evidence is assumed.
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` regenerated
  `docs/ROADMAP.md` (563's external `blocked_by` review gate added to the PERF-04 hierarchy
  diagram, the batch 512 internal-order diagram and the global task graph; the `Now` block is
  unchanged and still reads "512 in progress; next member 562 - Determine the Codex Desktop
  reviewer launcher environment mechanism"); a second render reports the generated regions already
  current. `uv run --no-sync python .ai/tools/roadmap.py check` exits 0 with 0 fail and the
  pre-existing 62 warnings. `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py`
  passes (33 passed). `uv run --no-sync pytest -q --no-cov tests/test_roadmap_render.py` reports
  1 failed (only `test_live_region_bytes_are_pinned_to_the_baseline`, expected until the re-pin
  above) and 40 passed. The new `LIVE_REGION_SHA256` is
  `b889837afb0001d8e77b445c3518868843ded289cc992f98b9e383a25a99e3fd` (previous
  `a62ec35367fc27006f3168d326f3c6c021159d7087073e76ef97a6df5a247fd7`); the planner does not edit
  tests, so the outer Implementor must re-pin it in the same commit.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T562["562 · DeepSeek · pending"]
    T563["563 · DeepSeek · pending"]
    T560["560 · docs-specialist · done"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · PO · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    G3["independent review of amended 563 requirements · Tech Lead · open"]
    T560 --> T518
    T562 --> T563
    T562 --> T518
    T563 --> T518
    G3 -.-> T563
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T560,T562,T563,T518 task
    class GHR,G2,G3 gate
```

## RECONCILE — 2026-12-27 (R512-REVIEWER-DESKTOP-01: independent review of the amended 563 requirements passed; the satisfied blocked_by review gate removed; observed HEAD e89200cc)

- **Caller, operation and evidence.** Planner attribution: explicit Tech Lead delegation carrying
  the independent validator verdict `INDEPENDENT_REVIEW_PASSED` (memo
  `.ai/tasks/validation/562-amended-563-requirements-review.md`, 110 lines, read at revision
  `e89200ccd648cb991cc6430907565052ec19a37c`; untracked at observation, committed by the 562
  implementor with 562's closure and not edited by this run). Operation `RECONCILE` under the
  research gate protocol. Observed at HEAD `e89200ccd648cb991cc6430907565052ec19a37c` (working
  tree clean except that memo and the untracked report
  `.ai/research/562-codex-desktop-reviewer-launcher.md`, 494 lines; 562 still pending its
  implementor closure; 518 open and pending; 512 in-progress; closed `513`-`561`, `522`, `548`
  and `560` records not edited).
- **Independent review verdict (recorded here; accepts nothing).** The independent Validator
  review of 563's amended requirements under 562's `go-with-changes` verdict passed: no blocking
  finding, no spec deviation, no weakening or removal, no stale disposition, no broken gate, no
  boundary violation. It confirms `R562-1`..`R562-7` carried faithfully into the description
  block, AC8-AC12 and the appended evidence; the original requirements and AC1-AC7 unchanged and
  inspectable; the five attributed tech-lead amendments valid under
  `check_task_move._valid_amendment`; 518's matching `acceptance_criteria` amendment valid and
  needed for 562's closure (`GO-WITH-CHANGES-UNAMENDED` avoidance); the `blocked_by` gate
  effective and 518 blocked transitively. Eight advisory clarity notes (`A1`-`A8`) carry no
  rework gate; state warnings `W1` (stale live-region pin) and `W2` (562 closure preconditions)
  are recorded below. The review is advisory to the research gate only: it dispatches nothing,
  closes nothing and records no acceptance.
- **Minimal repair on 563 (satisfied external gate removed; attributed).** Task `563`
  (`.ai/tasks/todo/563-add-a-codex-desktop-mode-to-the-reviewer-launcher-contract.yaml`): the
  single `blocked_by` entry (independent review of the amended requirements, owner Tech Lead) is
  removed; its exact text is preserved verbatim in a sixth, planner-attributed (`actor:
  planner`, `2026-12-27`, `field: blocked_by`, `superseded`) amendment whose rationale records
  the `INDEPENDENT_REVIEW_PASSED` verdict, the memo path and the revision. The `blocked_by` key
  is absent from the header (the loader defaults an absent gate to empty; precedent: 517). The
  research gate `depends_on: ['562']` stays recorded and unsatisfied, so the task remains
  blocked: the readiness probe reads 562 `ready`; 563 `pending` with `unsatisfied=('562',)` and
  no `external_blockers`; 518 `pending` with `unsatisfied=('562', '563')`; 512 `in_progress`.
  Unchanged and inspectable: description (original requirement plus the 2026-12-27 amendments
  block), acceptance criteria AC1-AC12, acceptance evidence, `tests_to_run`, `out_of_scope`,
  `documentation_impact`, `source_findings` (including the appended `R562-1`..`R562-7`), the
  five tech-lead amendments, `priority`/`risk`/`executor`/`verification_owner`/`batch_parent`
  and `status: pending`. No status, criterion, edge, evidence or documentation-obligation change
  was made to 563 by this RECONCILE.
- **Remaining dispatch prerequisite (owner: 562 implementor, `DeepSeek`).** 562 must close as
  this protocol requires: commit the untracked report
  `.ai/research/562-codex-desktop-reviewer-launcher.md`; record `research_verdict:
  go-with-changes`; record one `residual_items` entry for each of `R562-1`..`R562-7` **and** for
  562's own source finding `R512-REVIEWER-DESKTOP-01` (else `check_task_move.py`
  `UNDISPOSED-FINDING`), each disposed `reopen 563` with owner and detail; add an attributed
  closure amendment with `field: acceptance_criteria` only, the field both open dependents (563
  and 518) carry, because `_unamended_dependents` would refuse any other field as
  `GO-WITH-CHANGES-UNAMENDED`; and move 562 to `done/`. The review memo
  `.ai/tasks/validation/562-amended-563-requirements-review.md` is the independent-review
  evidence and is committed by the implementor in the same closure, not edited by planning. The
  report's own labels (`adopt-and-implement`, `adopt-and-document`,
  `defer-to-operator-acceptance`, `verify-in-563`) must not be copied as dispositions; they map
  to `reopen 563`.
- **Edges and unchanged records.** No task dependency edge changed: `562 -> 563` (research gate),
  `562 -> 518` and `563 -> 518` stay as recorded; the removed `blocked_by` entry was an external
  gate, never a task edge. `512`'s `batch_context.updates` gained one append-only
  revision-stamped entry for this RECONCILE; no other parent field changed. The 562 record, the
  518 record and every other task record are untouched; no new task id was created; no status,
  milestone state, objective ledger entry, closure or acceptance changed; closed `513`-`561`,
  `522`, `548` and `560` records are not edited.
- **Documentation obligations.** Unchanged in paths and owners: 563 keeps its eight `affected`
  entries (Recipe 18, SKILL section 9, review-design, pr-review-lane, both validator role texts,
  development-process Merge gate, appended `PERF-R25` row); 562 keeps its evidenced
  `no_impact_reason`. The review's advisory `A6` notes that 563's `action` summaries still
  describe pre-verdict content and that the implementor may extend each while editing (no
  amendment required; AC11 and the description block are authoritative). No documentation
  implementation is written by this RECONCILE.
- **Preserved decisions and constraints.** Batch 512 constraints, `PERF-R12` through `PERF-R24`,
  thresholds, noise rules, floors, budgets, the protected reference and manifest, DPAPI storage
  and decryption, the review architecture (independent agent reviewer, `agent-review` GitHub App
  `6375994`, Product Owner merges, the nine-context strict `in-required-ci` gate, zero required
  approvals), approval rules, access rights, the merge gate, rulesets and `.github/CODEOWNERS`
  stand and are not reopened. 563's amendments AC8-AC12 and the five tech-lead amendments stay
  in force verbatim. No new service, dependency, helper, credential store, workflow, token,
  source code, test or documentation implementation was written; no GitHub action, push,
  dispatch or closure was performed; 562, 563 and 518 stay open and pending.
- **Pending decisions, blockers and handoff.** Pending decisions unchanged:
  `R513-HOSTED-ACTIONS` (owner Product Owner) and the Maintainer item `VI-512-hosted-02` remain
  518's outstanding external gates. **Remaining blocker on 563:** `depends_on` 562 unsatisfied —
  562 must close with the `go-with-changes` verdict, the residual dispositions and the closure
  amendment above (owner: 562 implementor). No other blocker exists on 563: its external review
  gate is removed and no remaining `blocked_by` entry exists. After 562 closes, 563 reads
  internally ready in batch 512 and may be dispatched by the Tech Lead; 518 stays blocked until
  563 closes.
- **Next actions.** (1) DeepSeek implementor closes 562 per the preconditions above, committing
  the report and the review memo with it. (2) Tech Lead verifies 562's closure record and
  dispatches 563 (DeepSeek) with the recorded requirement set; the implementor delivers the
  launcher contract, the lockstep documentation and the operator-run proofs with the honest
  live-Desktop limitation, addressing advisory notes `A1`-`A8` where they clarify the delivered
  text. (3) After 563 closes, 518 (Codex) independently verifies the amended requirements and
  the recorded operator proof. Agents never push, merge or dispatch; no hosted or live evidence
  is assumed.
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render`
  regenerated `docs/ROADMAP.md`: the external blocker node `g_external_563_0` and its `blocker`
  class definition are removed from the PERF-04 hierarchy diagram and from the batch 512
  internal-order diagram; nothing else in the file changed and the `Now` block is unchanged
  ("512 in progress; next member 562 - Determine the Codex Desktop reviewer launcher environment
  mechanism"); a second render reports the generated regions already current.
  `uv run --no-sync python .ai/tools/roadmap.py check` exits 0 with 0 fail and the pre-existing
  62 warnings. `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` passes (33
  passed). `uv run --no-sync pytest -q --no-cov tests/test_roadmap_render.py` passes (41 passed,
  no failure): the re-rendered live region hashes to
  `a62ec35367fc27006f3168d326f3c6c021159d7087073e76ef97a6df5a247fd7`, the value already pinned in
  `tests/test_roadmap_render.py`, so removing the external gate restores the pinned baseline and
  no re-pin of `LIVE_REGION_SHA256` is owed; the previous RECONCILE's pending re-pin obligation
  (to `b889837afb0001d8e77b445c3518868843ded289cc992f98b9e383a25a99e3fd`) is discharged by this
  render.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T562["562 · DeepSeek · pending"]
    T563["563 · DeepSeek · pending"]
    T560["560 · docs-specialist · done"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · PO · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T560 --> T518
    T562 --> T563
    T562 --> T518
    T563 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T560,T562,T563,T518 task
    class GHR,G2 gate
```

## REPLAN — 2026-12-27 (R512-REVIEWER-ON-DEMAND-01)

**Finding and authority.** At main `912b94643827406259c624f60c9fee7b6eaaa1f2`, the already-open normal local
Codex Desktop shell reported `Test-Path Env:GH_REVIEW_TOKEN` false. The variable was absent at Windows
process, user and machine scope. The legacy DPAPI file exists; its contents were not read. The earlier
review-shell probe authenticated a PAT as `mkobot` but installation/repositories returned HTTP 403.
Task 563 delivered the special launcher, with normal Desktop and real App-token proof still deferred.
A read-only check of the live main rules confirmed the required `agent-review` context is pinned to App
`6375994`. PR #7 has already merged and cannot serve as the live open-PR publication control. The Product
Owner now requires the regular local Codex Desktop and OpenCode review paths with no special launch.
The Codex Desktop package and installed `codex` and `opencode` entry points exist on the host. Evidence for
OpenCode uses its normal installed entry point and records the actual mode.

**Disposition and design boundary.** R512-REVIEWER-ON-DEMAND-01 → reopen 563 through new
[implementation member 564](../tasks/todo/564-acquire-review-credentials-on-demand.yaml),
owned by DeepSeek. The closed 560/562/563 records remain unchanged and resolve the prerequisite edges
`560 → 564`, `562 → 564` and `563 → 564`. Use the 562 environment findings rather than repeating
launcher research. Create a single narrow review operation: plain review request → trusted local
command → verified App issuer → repository-scoped short-lived credential → allowed GitHub calls. Both
clients use this command and one protected credential source. Credential delivery no longer depends
on client process inheritance. The trade-off is one-time App credential enrollment when a verified
issuer is unavailable. The old launcher stays optional for explicitly requested legacy compatibility. There is one implementation slice
because command, process scope and operating instructions are one user path. Existing independent
verification member 518 independently owns the live and negative evidence, avoiding a sibling gate.

**Dispatch and evidence.** The 564 implementation can begin with mocked issuance and read-only
preflight. Append `564 → 518` and retain every previous dependency. When the operator has configured
the existing issuer or enrolled the App credential, Codex verifies operation-local token presence and
cleanup and scoped authenticated repository/PR reads from the already-open ordinary Codex Desktop chat
and the normal installed OpenCode entry point. Record an unavailable client or authorization as named missing
evidence; proof in one client does not prove the other. Distinguish that proof from a hosted write. If live write evidence is needed, the Product Owner
must designate an open PR and authorize publication; do not test against merged PR #7 or publish
merely because 564 is ready. 518 records the exact missing credential or authorization and owner
if affected live evidence remains pending.

**Documentation obligation for OBJ-033.** Task 564 adds one append-only successor to PERF-R25 for
credential transport in both clients and updates Recipe 18, the development-process merge subsection, the
validate-implementation lane and both validator role texts around one routine action. PERF-R24 stays
in force: independent review pins the verdict to the exact PR head, checks required CI and verifies App
6375994; the Product Owner merges through the PR and no repository rule changes. No credential, code,
remote change or milestone transition is made during this replan. See GitHub's
[installation-token guidance](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app)
and [check-run API](https://docs.github.com/en/rest/checks/runs#create-a-check-run).

```mermaid
flowchart LR
    T560["560 · documentation · done"]
    T562["562 · DeepSeek · done"]
    T563["563 · DeepSeek · done"]
    T564["564 · DeepSeek · ready"]
    T518["518 · Codex · pending"]
    T560 --> T564
    T562 --> T564
    T563 --> T564
    T564 --> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    class T560,T562,T563,T564,T518 task
```

## REPLAN — 2026-12-28 (F-PR9-REVIEW-HEAD-SHA-01 and F-PR9-REVIEW-APP-JWT-02; observed HEAD 53d7365c)

- **State, caller and evidence.** Planner attribution: explicit Tech Lead delegation carrying the two
  blocking `P1` findings of the independent PR #9 review at head
  `53d7365c95baeede6fecef73ead718d87da52350` (reported 2026-12-28; PR #9 is OPEN at that head, base
  `main` at `0176c88fe6fbf16af50904408c4dc48fcc83fe7c`, tree clean, eight CI contexts `success`).
  Batch 512 member `564` is closed `done` (record
  [`.ai/tasks/done/564-acquire-review-credentials-on-demand_DONE.yaml`](../tasks/done/564-acquire-review-credentials-on-demand_DONE.yaml),
  delivery `ea724b0cc4cee6b2caa33c7b8dff74c5d2fec289`, closure/validation and PR #9 head
  `53d7365c`); `512` is `in-progress`; `518` is open and pending. The validation report
  [`.ai/tasks/validation/564-on-demand-review-credentials-batch.md`](../tasks/validation/564-on-demand-review-credentials-batch.md)
  (ACCEPTED WITH ADVISORIES at `c7f6893d`) recorded advisory `ADV-3`, which predicted the second
  finding; its other advisories are not absorbed here.
- **Finding evidence at the observed HEAD.** (1) `F-PR9-REVIEW-HEAD-SHA-01` (reviewer wording, Russian
  original): «publish может одобрить коммит, который ревьюер не проверял. Команда берёт текущий HEAD
  при запуске и проверяет, что он не менялся до публикации. Если HEAD обновился между ревью и
  запуском publish, вердикт для старого SHA попадёт на новый коммит при зелёном CI. Сделайте
  --head-sha обязательным и сверяйте его с HEAD PR перед публикацией. review_command.py:601–625».
  At `53d7365c` `.ai/tools/review_command.py` `run_publish` obtains the head from
  `_publication_target(github.pull_request(token, pr), pr)` at publish time and the only head check
  is the within-publish re-read that raises `HeadMovedError`; `build_parser`'s publish subcommand
  accepts only `--pr`, `--conclusion` and `--summary` — no head SHA argument exists. (2)
  `F-PR9-REVIEW-APP-JWT-02` (reviewer wording, Russian original): «preflight и publish не смогут
  получить installation token через gh. Код передаёт JWT приложения через GH_TOKEN. … CLI
  отправляет Authorization: token, а GitHub для JWT приложения требует Authorization: Bearer. Уже
  первый GET /app использует неверную схему. review_gh.py:258–275». At `53d7365c`
  `.ai/tools/review_gh.py` `SubprocessGhTransport.run` sets
  `child_environment["GH_TOKEN"] = token`; `ReviewGitHub.get_authenticated_app`,
  `get_repository_installation` and `mint_installation_token` route the JWT through that path and
  `AppIssuer.acquire` calls them. GitHub documentation: a GitHub App JWT requires
  `Authorization: Bearer`; installation access tokens accept Bearer or token; `gh` 2.106.1 with
  `GH_TOKEN` sends `Authorization: token`.
- **Finding and dispositions.** `F-PR9-REVIEW-HEAD-SHA-01` → `new task` **565**
  ([`.ai/tasks/todo/565-require-the-reviewed-head-sha-for-agent-review-publication.yaml`](../tasks/todo/565-require-the-reviewed-head-sha-for-agent-review-publication.yaml),
  implementation, DeepSeek, verification owner Codex, priority high, risk medium,
  `depends_on: ['564']`, `batch_parent: '512'`, objective `OBJ-033`, milestone `PERF-04`,
  `source_findings: [F-PR9-REVIEW-HEAD-SHA-01]`). `F-PR9-REVIEW-APP-JWT-02` → `new task` **566**
  ([`.ai/tasks/todo/566-send-app-jwt-requests-with-the-bearer-authorization-scheme.yaml`](../tasks/todo/566-send-app-jwt-requests-with-the-bearer-authorization-scheme.yaml),
  implementation, DeepSeek, verification owner Codex, priority high, risk high,
  `depends_on: ['565']`, `batch_parent: '512'`, objective `OBJ-033`, milestone `PERF-04`,
  `source_findings: [F-PR9-REVIEW-APP-JWT-02]`). Closed `564` cannot be reopened or edited, so it is
  cited as lineage by both members and each states why its result is insufficient: 564 preserved the
  within-publish head re-read but never bound the published verdict to the SHA the reviewer judged,
  and it sent every credential-bearing request through the `gh` child, whose `GH_TOKEN` transport
  uses the `token` scheme GitHub rejects for a GitHub App JWT.
- **New member 565.** A `--head-sha` argument is mandatory for `publish` (the exact 40-hex SHA the
  reviewer reviewed; a missing, empty or malformed value is a usage error refused before any
  credential). Before publication `publish` compares it with the pull request head read from the API
  and fails closed, publishing nothing, when the head differs from the reviewed SHA; a verdict never
  publishes onto a head SHA the reviewer did not review. When they match, every 560 check is bound
  to that same SHA: the strict up-to-date proof, required CI on the exact SHA (GitHub Actions
  `integration_id` 15368), the immediate pre-publication head re-read, the check-run `head_sha`, the
  created check run verification for App `6375994`, name and SHA, the bounded summary and the token
  containment checks stay in force. One bounded change in `.ai/tools/review_command.py`, tests in
  `tests/test_review_command.py` (positive and negative controls; the existing publish tests are
  deliberately updated to the mandatory argument and the changes are enumerated), and the seven
  documentation/role surfaces in lockstep.
- **New member 566.** The App-JWT-authenticated requests (`GET app`,
  `GET repos/manicko/mkobi/installation`, `POST app/installations/{id}/access_tokens`) send
  `Authorization: Bearer <jwt>`; installation-access-token operations keep working behind the same
  credential boundary and secret hygiene (secrets never in argv, output, logs, disk caches or
  environment outside the operation). The transport mechanism that delivers the Bearer header is an
  implementation choice inside the credential boundary, bound by the fixed allowlist, the
  operation-local credential, the bounded timeout, the sanitized fail-closed mapping and the
  no-secret-on-argv rule; any production module the command loads joins the trusted command
  provenance (`TRUSTED_MODULES` in `review_command.py`). Offline tests in
  `tests/test_review_command.py` and `tests/test_review_credentials.py` prove the Bearer scheme with
  a mocked transport and positive and negative controls; the six documentation/role surfaces state
  the delivered transport truthfully. No research gate: the finding carries the settled evidence.
- **Documentation obligation for OBJ-033.** The two rework members update the normative and
  role-instruction surfaces in lockstep, without a decision-register append: `pr-review-lane.md`
  (procedure steps 5-6), `review-design.md` (pull-request review lane step 5), the
  validate-implementation `SKILL.md` (section 9), the playbook Recipe 18, the development-process
  Merge gate (565) and both validator role texts reading identically. They state the reviewed head
  SHA binding of `publish` (565) and the `Authorization: Bearer` scheme for App-JWT-authenticated
  requests with the unchanged operation-local installation-token path (566). `PERF-R24`, `PERF-R25`
  and `PERF-R26` are append-only and stay as recorded — `PERF-R26` remains the recorded ruling and
  no row is appended — `docs/06-backend/testing.md` is not changed, and no milestone or objective
  state is written.
- **Edges and unchanged records.** Added task edges `564 -> 565`, `565 -> 566` (serialization: the
  two members share `tests/test_review_command.py` and the same documentation/role surfaces),
  `565 -> 518` and `566 -> 518`; `518` is amended to add `565` and `566` to `depends_on` and
  `verifies`, to append `F-PR9-REVIEW-HEAD-SHA-01` and `F-PR9-REVIEW-APP-JWT-02` to
  `source_findings` (original lists kept verbatim in its `amendments` `superseded`) and to append
  one verification step; its executor, pass criteria, evidence, `tests_to_run` and
  `documentation_impact` are unchanged. `batch_context.updates` is appended on `512` at
  `53d7365c95baeede6fecef73ead718d87da52350`; no other parent field changes. Closed 513-564
  records, 522 fields, the objective ledger, statuses and milestone state are untouched; nothing is
  reopened; no acceptance is recorded; no implementation code is written by this REPLAN.
- **Preserved decisions and constraints.** Batch 512 constraints stand: no new external dependency,
  service, daemon or workflow; no gate weakening; no threshold, pin, limit, protected-reference,
  exception-manifest or manifest change; production code is king; secret hygiene; no push, merge,
  dispatch, settings, CODEOWNERS or ruleset change; the old `Start-Review.ps1` launcher stays
  optional legacy compatibility; the documentation/role surfaces stay in lockstep; the `PERF-R24`
  App `6375994` merge gate and the SHA-pinned publication checks are preserved and not weakened.
  Register rows are append-only: `PERF-R24`, `PERF-R25` and `PERF-R26` are not rewritten, `PERF-R26`
  remains the recorded ruling, and no register row is appended. The validation-report advisories
  `ADV-1`, `ADV-2` and `ADV-4` to `ADV-9` are not absorbed; the other PR #9 review remarks are
  outside this scope. Implementation lane DeepSeek, verification owner Codex; the live client proof
  and any live check run stay with `518` and the Product Owner. Split from the two findings: each
  finding is one independently executable unit with its own oracle (a reviewer can accept or reject
  the head binding and the Bearer scheme separately) and each has its own risk containment (the CLI
  check versus the credential transport), so they are not merged; they share files and are therefore
  serialized, not parallel.
- **Blockers and next actions.** No unmade ruling blocks the work; 565 is dispatchable (only
  prerequisite closed 564) and 566 follows 565. Next actions: (1) Tech Lead dispatches 565 (DeepSeek,
  one Implementor lane); (2) after 565 closes, dispatches 566; (3) the Implementor re-pins
  `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` in the same commit as the render; (4) after
  both members are terminal, 518 independently verifies the head binding and the Bearer scheme and
  keeps its existing external gates (`R513-HOSTED-ACTIONS`, Product Owner; `VI-512-hosted-02`,
  Maintainer; the Product Owner-authorized hosted controls). The live proof boundary is unchanged:
  no secret read, no live GitHub call and no remote write in this planning run.
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md`: the PERF-04 rows (open tasks 2 -> 4, the Now block reads "512 in progress;
  next member 565 - Require the reviewed head SHA for agent-review publication"), the PERF-04
  hierarchy, the batch 512 internal-order graph (565, 566 open; edges `565 -> 518`, `565 -> 566`,
  `566 -> 518`) and the open-task graph. `uv run --no-sync python .ai/tools/roadmap.py check`
  exits 0 with `0 fail, 63 warn`, the pre-existing warning set at the observed head (unchanged, not
  repaired here). `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` -> 33 passed.
  The new `LIVE_REGION_SHA256` is
  `ac379c861a21bccaf6c7a4d6de13f471571609e54c8f93f5ef6c92460d85eae0` (previous
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`): until the pin is updated,
  `tests/test_roadmap_render.py` reports the expected one failure on
  `test_live_region_bytes_are_pinned_to_the_baseline` (40 passed, 1 failed). The planner edits no
  test; the outer Implementor re-pins `tests/test_roadmap_render.py` in the same commit as the
  render.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T564["564 · DeepSeek · done"]
    T565["565 · DeepSeek · pending"]
    T566["566 · DeepSeek · pending"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · Product Owner · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T564 --> T565
    T565 --> T566
    T564 --> T518
    T565 --> T518
    T566 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T564,T565,T566,T518 task
    class GHR,G2 gate
```

## REPLAN — 2026-12-28 (F-PR9-REVIEW-TLS-KEYLOG-03; observed HEAD 81d5b496)

- **State, caller and evidence.** Planner attribution: explicit Tech Lead delegation carrying the
  additional `P2` finding of the independent PR #9 review at remote head
  `53d7365c95baeede6fecef73ead718d87da52350` (reported 2026-12-28, blocking because the reviewer
  asked for it before merge: "Оба P1 закрыты, но P2 я бы исправил до мержа"; PR #9 is OPEN; local
  HEAD `81d5b496b32592a86d74aede23127f17fda6024d`, tree clean). Prior rework members `565` and `566`
  are closed `done` (565: implementation `6a131f82`, closure `bb026bf5`; 566: implementation
  `f3bdb609`, closure `5fb2927e`); `512` is `in-progress`; `518` is open and pending. The validation
  report [`.ai/tasks/validation/565-566-pr9-review-rework.md`](../tasks/validation/565-566-pr9-review-rework.md)
  (`ACCEPTED WITH ADVISORIES`) recorded advisory `F1` — the default HTTPS connection factory was not
  covered offline — which is the substantive form of this TLS-keylog risk.
- **Finding evidence at the observed HEAD.** `F-PR9-REVIEW-TLS-KEYLOG-03` (reviewer wording,
  Russian original): «Если процесс унаследует SSLKEYLOGFILE, ssl.create_default_context() включит
  запись ключей TLS-сессии на диск, в том числе для запросов с JWT приложения. Для этого
  транспорта стоит создавать TLS-контекст без журналирования ключей, сохранив проверку
  сертификата и имени хоста.» At `81d5b496` `.ai/tools/review_gh.py`
  `SubprocessGhTransport._default_https_connection` builds the App-JWT HTTPS connection with
  `ssl.create_default_context()`. In the project Python 3.13 interpreter (`.venv`): with
  `SSLKEYLOGFILE` set, `ssl.create_default_context().keylog_filename` equals the path; clearing
  `keylog_filename = None` returns `None` with `verify_mode == ssl.CERT_REQUIRED` (2) and
  `check_hostname is True`; a fresh `ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)` has
  `keylog_filename is None`. Python documentation: `ssl.create_default_context()` sets
  `keylog_filename` from `SSLKEYLOGFILE` when it is present in the environment.
- **Finding and disposition.** `F-PR9-REVIEW-TLS-KEYLOG-03` → `new task` **567**
  ([`.ai/tasks/todo/567-disable-tls-session-key-logging-in-the-app-jwt-https-transport.yaml`](../tasks/todo/567-disable-tls-session-key-logging-in-the-app-jwt-https-transport.yaml),
  implementation, DeepSeek, verification owner Codex, priority high, risk medium,
  `depends_on: ['566']`, `batch_parent: '512'`, objective `OBJ-033`, milestone `PERF-04`,
  `source_findings: [F-PR9-REVIEW-TLS-KEYLOG-03]`). Closed `566` cannot be reopened or edited, so it
  is cited as lineage and the new member states why its result is insufficient: 566 delivered the
  Bearer App-JWT HTTPS transport with the default TLS context, which inherits key logging from an
  inherited `SSLKEYLOGFILE`, and no offline test pinned the TLS context the transport builds.
- **New member 567.** The App-JWT HTTPS transport creates its TLS context without TLS key logging
  (`keylog_filename is None`, never writes TLS session keys to a keylog file) even when the process
  inherits `SSLKEYLOGFILE`; certificate verification (`CERT_REQUIRED`), hostname verification
  (`check_hostname = True`), system/default CA loading, the fixed host `api.github.com` and the
  bounded timeout stay in force; no new dependency, no new production module and no weakening of any
  other transport or credential check (installation-token `gh` child transport, allowlist scheme
  binding, operation-local credential, trusted command provenance, secret hygiene and the 565/566
  publish checks unchanged). Proven by an offline test in `tests/test_review_command.py` that
  exercises the production default connection factory with `SSLKEYLOGFILE` forced into the
  environment (positive: the context the transport builds has key logging disabled with
  `CERT_REQUIRED`, `check_hostname` True and default CAs loaded; negative: `ssl.create_default_context()`
  under the same environment would enable key logging). One bounded change in
  `.ai/tools/review_gh.py` and the offline controls.
- **Documentation obligation for OBJ-033.** Evidenced `no_impact_reason`: none of the eight
  documentation/role surfaces state anything about the TLS context, TLS key logging or
  `SSLKEYLOGFILE`, so disabling key logging introduces no normative drift and makes no documented
  claim false; the documented contract stays "fixed host `api.github.com` with default TLS
  verification" and the Bearer scheme for App-JWT requests. Both validator role texts stay identical
  (unchanged); `docs/06-backend/testing.md` and the decision register are unchanged (`PERF-R24`,
  `PERF-R25`, `PERF-R26` stay as recorded; no row appended, rewritten or superseded).
- **Edges and unchanged records.** Added task edges `566 -> 567` and `567 -> 518`; `518` is amended
  to add `567` to `depends_on` and `verifies`, to append `F-PR9-REVIEW-TLS-KEYLOG-03` to
  `source_findings` (original lists kept verbatim in its `amendments` `superseded`) and to append one
  verification step; its executor, pass criteria, evidence, `tests_to_run` and `documentation_impact`
  are unchanged. `batch_context.updates` is appended on `512` at `81d5b496`; no other parent field
  changes. Closed `564`, `565` and `566` records, `522` fields, the objective ledger, statuses and
  milestone state are untouched; nothing is reopened; no acceptance is recorded; the held/excluded
  tasks (`210`, `252`, `316`, `362`, `382`, `414`, `435`, `551`) are untouched; no implementation
  code is written by this REPLAN.
- **Preserved decisions and constraints.** Batch 512 constraints stand: no new external dependency,
  service, daemon or workflow; no gate weakening; no threshold, pin, limit, protected-reference,
  exception-manifest or manifest change; production code is king; secret hygiene (no TLS session
  keys on disk, no secret/JWT in argv, output, logs or caches); no push, merge, dispatch, settings,
  CODEOWNERS or ruleset change; the old `Start-Review.ps1` launcher stays optional legacy
  compatibility; the documentation/role surfaces stay in lockstep; the `PERF-R24` App `6375994`
  merge gate and the SHA-pinned publication checks are preserved and not weakened. Register rows are
  append-only: `PERF-R24`, `PERF-R25` and `PERF-R26` are not rewritten, `PERF-R26` remains the
  recorded ruling, and no register row is appended. The validation-report advisories `F1`, `F2` and
  `ADV-A` to `ADV-D` are not absorbed except where strictly part of this fix (the offline control
  pins the TLS context of the production default factory as the finding requires). Implementation
  lane DeepSeek, verification owner Codex; the live client proof and any live check run stay with
  `518` and the Product Owner.
- **Split rationale.** One independently executable unit: a single bounded transport/TLS change with
  its own oracle (the TLS context of the App-JWT HTTPS connection has key logging disabled and
  certificate plus hostname verification enabled). No research gate — the finding carries the settled
  evidence — and no second slice: the code change and its offline oracle are one acceptance.
- **Blockers and next actions.** No unmade ruling blocks the work; `567` is dispatchable (its only
  prerequisite, closed `566`, is terminal). Next actions: (1) Tech Lead dispatches `567` (DeepSeek,
  one Implementor lane); (2) the Implementor re-pins `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` in the same commit as the render; (3) after `567` is terminal,
  `518` independently verifies the TLS key-logging fix and keeps its existing external gates
  (`R513-HOSTED-ACTIONS`, Product Owner; `VI-512-hosted-02`, Maintainer; the Product Owner-authorized
  hosted controls).
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md`: the PERF-04 rows (open tasks 2 -> 3, the Now block reads "512 in progress;
  next member 567 - Disable TLS session key logging in the App-JWT HTTPS transport"), the PERF-04
  hierarchy (member `t_567`), the batch 512 internal-order graph (`t_567 --> t_518`) and the
  open-task graph (`t_567 --> t_518`). `uv run --no-sync python .ai/tools/roadmap.py check` exits 0
  with `0 fail, 63 warn`, the pre-existing warning set at the observed head (unchanged, not repaired
  here). `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` -> 33 passed. The new
  `LIVE_REGION_SHA256` is
  `07803a14e3ba592b0535a9acd5f8e283c39c76b2e7d7aca7cc9a7b3b934a9a88` (previous
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`): until the pin is updated,
  `tests/test_roadmap_render.py` reports the expected one failure on
  `test_live_region_bytes_are_pinned_to_the_baseline` (40 passed, 1 failed). The planner edits no
  test; the outer Implementor re-pins `tests/test_roadmap_render.py` in the same commit as the
  render.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T566["566 · DeepSeek · done"]
    T567["567 · DeepSeek · pending"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · Product Owner · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T566 --> T567
    T567 --> T518
    T566 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T566,T567,T518 task
    class GHR,G2 gate
```

## REPLAN — 2026-12-28 (F-567-GATE-VERIFY-FLAGS-01; observed HEAD 88b1b22d)

- **State, caller and evidence.** Planner attribution: explicit Tech Lead delegation carrying the
  blocking `major` finding of the prepared-PR `worktree-finish main` test stage at tip
  `88b1b22dff575a0533b55f7a918831b57b6b2002` (observed 2026-12-28, tree clean, branch
  `worktree/mkobi-misty-pixel-73a051f6`, PR #9 OPEN with remote branch head `81d5b496`). Batch 512
  member `567` is closed `done` (record
  [`.ai/tasks/done/567-disable-tls-session-key-logging-in-the-app-jwt-https-transport_DONE.yaml`](../tasks/done/567-disable-tls-session-key-logging-in-the-app-jwt-https-transport_DONE.yaml),
  implementation `7f9a2166a921e32583108e942a0f1bfa2e090b7d`, closure
  `cb773d106684fec6386b95741a3f33bd56b95087`, validation report
  [`.ai/tasks/validation/567-pr9-tls-keylog-rework.md`](../tasks/validation/567-pr9-tls-keylog-rework.md)
  `ACCEPTED WITH ADVISORIES` at `cb773d10`); `512` is `in-progress`; `518` is open and pending.
  Because the prepared-PR gate fails, the branch is not verified and cannot be handed to the
  Product Owner until the failure is fixed.
- **Finding evidence at the observed HEAD.** `F-567-GATE-VERIFY-FLAGS-01`: the full Python test
  suite fails in the `test-app` container (Python 3.12, `python:3.12-slim-bookworm`,
  `docker/Dockerfile` python-common stage; `pyproject.toml` `requires-python = ">=3.12"`) —
  `stage=test result=failed exit=12`, summary `1 failed, 6529 passed, 271 skipped, 1 deselected`;
  the `check` stage passed (`exit=0`) — on
  `tests/test_review_command.py::TestAppJwtBearerTransport::test_default_https_connection_context_disables_key_logging_with_verification`
  at the assertion `assert context.verify_flags == default_context.verify_flags`: the production
  context has `VERIFY_X509_STRICT | VERIFY_X509_TRUSTED_FIRST | VERIFY_X509_PARTIAL_CHAIN`
  (557088) while `ssl.create_default_context()` in Python 3.12 has only
  `VERIFY_X509_TRUSTED_FIRST` (32768). Root cause: Python 3.13's
  `ssl.create_default_context()` adds `VERIFY_X509_PARTIAL_CHAIN | VERIFY_X509_STRICT` (verified
  in the host `.venv` 3.13.14 CPython source), Python 3.12 does not; the 567 test compared the
  production context's flags with the same-interpreter `create_default_context()` flags and
  therefore passes only on the 3.13 host, not on the 3.12 container. The production code in
  `.ai/tools/review_gh.py` `SubprocessGhTransport._default_https_connection`
  (`ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)`, `CERT_REQUIRED`, `check_hostname = True`,
  `verify_flags |= VERIFY_X509_PARTIAL_CHAIN | VERIFY_X509_STRICT`,
  `load_default_certs(Purpose.SERVER_AUTH)`) is correct and deterministic; the defect is the
  environment-sensitive assertion in the test.
- **Finding and disposition.** `F-567-GATE-VERIFY-FLAGS-01` → `new task` **568**
  ([`.ai/tasks/todo/568-make-the-app-jwt-tls-context-flag-assertion-portable-across-python-versions.yaml`](../tasks/todo/568-make-the-app-jwt-tls-context-flag-assertion-portable-across-python-versions.yaml),
  implementation, DeepSeek, verification owner Codex, priority high, risk medium,
  `depends_on: ['567']`, `batch_parent: '512'`, objective `OBJ-033`, milestone `PERF-04`,
  `source_findings: [F-567-GATE-VERIFY-FLAGS-01]`). Closed `567` cannot be reopened or edited, so
  it is cited as lineage and the new member states why its result is insufficient: 567 delivered
  the correct production TLS context and its offline controls, but the `verify_flags` parity
  assertion in the control it added compares against the same interpreter's
  `ssl.create_default_context()`, so it holds only on the 3.13 host and fails on the Python 3.12
  container the suite runs in; the closure evidence was gathered on the 3.13 host only.
- **New member 568.** The same-interpreter equality on `verify_flags` in
  `TestAppJwtBearerTransport.test_default_https_connection_context_disables_key_logging_with_verification`
  is replaced by an environment-independent assertion that still proves the production context's
  flags are the same-interpreter stdlib default context's flags plus
  `ssl.VERIFY_X509_PARTIAL_CHAIN | ssl.VERIFY_X509_STRICT` (for example
  `context.verify_flags == default_context.verify_flags | ssl.VERIFY_X509_PARTIAL_CHAIN | ssl.VERIFY_X509_STRICT`,
  which is identity on 3.13 and adds the two stricter flags on 3.12). Every claim the 567
  controls make is kept: key logging disabled (`keylog_filename is None` and no keylog file
  written for the transport path even with `SSLKEYLOGFILE` set in the environment, with the
  negative control that `ssl.create_default_context()` under the same environment enables key
  logging and writes the file), `verify_mode == ssl.CERT_REQUIRED`, `check_hostname is True`,
  default CA store loaded, host `api.github.com`, timeout `5.0` and the unchanged request headers
  with `Authorization: Bearer <jwt>`; the replacement assertion carries a meaningful control
  (a context missing either stricter flag fails the same comparison, so the assertion is not
  tautological on either interpreter). No production behaviour change in `.ai/tools/review_gh.py`
  is required unless a test-only fix cannot express it; the diff evidence stays in
  `tests/test_review_command.py` only. The test is not removed, skipped, xfailed or marked and
  the environment is not widened. Full gate evidence (the container Python 3.12 test run plus the
  prepared-PR `worktree-finish main` run) is required after the fix.
- **Documentation obligation for OBJ-033.** Evidenced `no_impact_reason`: none of the
  documentation or role surfaces states anything about the TLS verify flags, TLS context
  construction, `verify_flags`, `VERIFY_X509_*` or `SSLKEYLOGFILE` (a repository grep across
  `docs/`, `.agents/`, `.codex/`, `.opencode/` and `AGENTS.md` returns no transport-TLS wording;
  the only TLS statements in `docs/` are the nginx production-edge TLS and test-only TLS notes),
  so making the test assertion interpreter-independent introduces no normative drift and makes no
  documented claim false; the documented contract stays "fixed host `api.github.com` with default
  TLS verification" and the Bearer scheme for App-JWT requests. Both validator role texts stay
  identical (unchanged); `docs/06-backend/testing.md` and the decision register are unchanged
  (`PERF-R24`, `PERF-R25`, `PERF-R26` stay as recorded; no row appended, rewritten or
  superseded).
- **Edges and unchanged records.** Added task edges `567 -> 568` and `568 -> 518`; `518` is
  amended to add `568` to `depends_on` and `verifies`, to append `F-567-GATE-VERIFY-FLAGS-01` to
  `source_findings` (original lists kept verbatim in its `amendments` `superseded`) and to append
  one verification step; its executor, pass criteria, evidence, `tests_to_run` and
  `documentation_impact` are unchanged. `batch_context.updates` is appended on `512` at
  `88b1b22dff575a0533b55f7a918831b57b6b2002`; no other parent field changes. Closed `564`, `565`,
  `566` and `567` records and their validation reports, `522` fields, the objective ledger,
  statuses and milestone state are untouched; nothing is reopened; no acceptance is recorded; the
  held/excluded tasks (`210`, `252`, `316`, `362`, `382`, `414`, `435`, `551`) are untouched; no
  implementation code is written by this REPLAN.
- **Preserved decisions and constraints.** Batch 512 constraints stand: no new external
  dependency, service, daemon or workflow; no gate weakening (no skip, xfail or mark and no
  environment widening); no threshold, pin, limit, protected-reference, exception-manifest or
  manifest change; production code is king and is not changed unless strictly needed; secret
  hygiene; no push, merge, dispatch, settings, CODEOWNERS or ruleset change; the legacy
  `Start-Review.ps1` launcher stays unchanged; the documentation/role surfaces stay as recorded
  (the 567 fix has an evidenced `no_impact_reason`, and this test-only correction does too); the
  `PERF-R24` App `6375994` merge gate and the SHA-pinned publication checks are preserved and not
  weakened. Register rows are append-only: `PERF-R24`, `PERF-R25` and `PERF-R26` are not
  rewritten, `PERF-R26` remains the recorded ruling, and no register row is appended. The
  rework-validation advisories `F-V1`, `F-V2`, `A-V1`, `A-V2`, `F1`, `F2` and `ADV-A` to `ADV-D`
  are not absorbed except where strictly needed; the held/excluded tasks stay excluded.
  Implementation lane DeepSeek, verification owner Codex; the live client proof and any live
  check run stay with `518` and the Product Owner.
- **Split rationale.** One independently executable unit: a single bounded test/assertion fix
  with its own oracle — the 567 control passes on Python 3.12 and 3.13 without weakening its
  claims, and the full container gate plus the prepared-PR `worktree-finish main` run then pass.
  The production context and its offline controls are one acceptance, so there is no second
  slice and no research gate.
- **Blockers and next actions.** No unmade ruling blocks the work; `568` is dispatchable (its only
  prerequisite, closed `567`, is terminal). Next actions: (1) Tech Lead dispatches `568` (DeepSeek,
  one Implementor lane); (2) the Implementor re-pins `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` in the same commit as the render; (3) the prepared-PR
  `worktree-finish main` run re-runs after the fix and both its `check` and `test` stages pass;
  (4) after `568` is terminal, `518` independently verifies the portable assertion and keeps its
  existing external gates (`R513-HOSTED-ACTIONS`, Product Owner; `VI-512-hosted-02`, Maintainer;
  the Product Owner-authorized hosted controls).
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md`: the PERF-04 rows (open tasks 2 -> 3, the Now block reads "512 in progress;
  next member 568 - Make the App-JWT TLS context flag assertion portable across the container and
  host Python"), the PERF-04 hierarchy (member `t_568`), the batch 512 internal-order graph
  (`t_568 --> t_518`) and the open-task graph (`t_568 --> t_518`). `uv run --no-sync python
  .ai/tools/roadmap.py check` exits 0 with `0 fail, 63 warn`, the pre-existing warning set at the
  observed head (unchanged, not repaired here). `uv run --no-sync pytest -q --no-cov
  tests/test_planning_docs.py` -> 33 passed. The new `LIVE_REGION_SHA256` is
  `c8773cd74b81d75f73a65f63e0fecd6a7acbc261e9fe9c45619b832eb2435887` (previous
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`): until the pin is updated,
  `tests/test_roadmap_render.py` reports the expected one failure on
  `test_live_region_bytes_are_pinned_to_the_baseline` (40 passed, 1 failed). The planner edits no
  test; the outer Implementor re-pins `tests/test_roadmap_render.py` in the same commit as the
  render.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T567["567 · DeepSeek · done"]
    T568["568 · DeepSeek · pending"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · Product Owner · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T567 --> T568
    T568 --> T518
    T567 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T567,T568,T518 task
    class GHR,G2 gate
```

## EXTEND — 2026-12-29 (F-PR9-CI-CONFIRMATION-WALL-BUDGET-01; observed HEAD 3ca4f403)

- **State, caller and evidence.** Planner attribution: explicit Tech Lead delegation carrying the
  blocking `major` finding `F-PR9-CI-CONFIRMATION-WALL-BUDGET-01` from the hosted PR #9
  `ci / ci-assurance-performance` run `52360506946` at head
  `3ca4f403459cacd3917c4c30fdb9bb12f2d385bd` (observed 2026-12-28/29; branch
  `worktree/mkobi-misty-pixel-73a051f6`, tree clean; PR #9 OPEN with remote branch head
  `81d5b496`). Batch 512 member `568` is closed `done` (record
  [`.ai/tasks/done/568-make-the-app-jwt-tls-context-flag-assertion-portable-across-python-versions_DONE.yaml`](../tasks/done/568-make-the-app-jwt-tls-context-flag-assertion-portable-across-python-versions_DONE.yaml)),
  its lineage task `539` is closed `done` (implementation `bb3f86d0`, closure
  `1f9951d81dba257718fe2b66ca3e628dd1de0955`, reworked by closed `542` and `543`); `512` is
  `in-progress`; `518` is open and pending. The required `ci-assurance-performance` gate fails
  on PR #9, so the branch is not verified and cannot be handed to the Product Owner until the
  confirmation is executable within `pr_bounded`.
- **Finding evidence at the observed HEAD.** Run `52360506946` (artifacts downloaded at
  `.ai/tmp/pr9-perf/attempt-{1,2,3}/{report.json,routing.json,cleanup.json,event.json}`) —
  job `ci-assurance-performance` on `ubuntu-24.04`, `timeout-minutes: 15`, step `Bounded
  performance gate` (`pwsh -NoProfile -File ./Makefile.ps1 performance-gate`), job duration
  attempt 1 = 478 s, attempt 2 = 473 s, attempt 3 = 638 s. Attempts 1 and 2 (artifacts
  `assurance-performance-52360506946-1` id `18076553578` and
  `assurance-performance-52360506946-2` id `18081641887`) ended exit `2` with
  `regression_verdict.reason_code = confirmation_wall_budget_insufficient`,
  `regression_confirmation.reason = wall_budget_insufficient_for_confirmation`:
  `budget.attempt_1_elapsed_wall_seconds` `457.294` / `451.715`, `max_wall_seconds 900`,
  `remaining_after_attempt_1_seconds` `442.706` / `448.285`, `required_seconds` `487.294` /
  `481.715` (= attempt-1 elapsed + `safety_margin_seconds 30.0`),
  `sufficient_for_attempt_2 false`. The guard
  `.ai/tools/performance_regression.py::_confirmation_budget_decision`
  (`estimate = attempt_elapsed + REGRESSION_CONFIRMATION_BUDGET_SAFETY_MARGIN_SECONDS`;
  `sufficient = remaining > 0 and remaining >= estimate`) therefore needs attempt-1 elapsed
  `<= 435 s` to fit a full second attempt (`900 - 435 = 465 >= 435 + 30`). Attempt 3
  (`assurance-performance-52360506946-3`, id `18082664816`) had attempt-1 elapsed `342.659 s`
  (`remaining 557.341`, `required 372.659`, sufficient) -> attempt 2 `[candidate, base]` in
  `271.987 s` -> `confirmed_regression` (exit 1) for `read_3x:full_dashboard`,
  `read_3x:options_only` and six counters. The candidate diff `0176c88f..3ca4f403` (29 files)
  contains no `src/`, `docker/`, `frontend/`, `Makefile.ps1`, `.github/`, benchmark or
  routing-map change; the selector decided `runtime_required` (`reason_code:
  unmapped_or_cross_cutting`, scenarios `baseline_1x`, `read_3x`). The attempt-3
  `confirmed_regression` on runtime-identical code is recorded as an observation only and is
  not absorbed here (see the scope below).
- **Finding and disposition.** `F-PR9-CI-CONFIRMATION-WALL-BUDGET-01` → `new task` **569**
  ([`.ai/tasks/todo/569-make-the-ci-assurance-performance-confirmation-rerun-fit-the-pr-bounded-wall-budget.yaml`](../tasks/todo/569-make-the-ci-assurance-performance-confirmation-rerun-fit-the-pr-bounded-wall-budget.yaml),
  implementation, DeepSeek, verification owner Codex, priority high, risk high,
  `depends_on: ['539']`, `batch_parent: '512'`, objective `OBJ-033`, milestone `PERF-04`,
  `source_findings: [F-PR9-CI-CONFIRMATION-WALL-BUDGET-01]`). Closed `539` cannot be reopened
  or edited, so it is cited as lineage and the new member states why its result is
  insufficient: the delivered counterbalanced confirmation keeps the full bounded suite for
  attempt 2, so at the observed attempt-1 elapsed (`~450-460 s`) the `+30 s` estimate
  (`487.294 s`) exceeds the remaining `442.706 s` and the guard refuses, making the gate return
  `confirmation_wall_budget_insufficient` (exit 2) on a reproduced matched-boundary exceedance;
  two full attempts fit only when attempt 1 happened to be short (`342.659 s` in attempt 3).
  Duplicate test: same primary symbols (`.ai/tools/performance_regression.py` confirmation
  functions) but a different objective (fit the 900 s budget, narrow attempt 2) and a different
  change, so `539`/`542`/`543` stay as recorded and the difference is stated in 569.
- **Tech Lead `PERF-R22` re-entry ruling (made 2026-12-29; the "согласуй с Tech Lead по
  PERF-R22" decision; may not be reopened).** The re-entry condition recorded in the `PERF-R22`
  row is met: confirmation could not fit the 900 s budget twice (attempts 1 and 2 at
  `3ca4f403`). As Tech Lead with design authority under the Product Owner regression-detection
  requirement, the ruling authorizes, in this order: (1) wall-time reduction that preserves
  measurement validity and comparability — fresh isolated stacks per arm and per attempt, the
  same cells/scenarios/shapes, the same sample counts and warmups, the same
  scenario/fixture/measurement semantics and comparators, no shared-stack measurement — plus
  the requested time decomposition (build, stack start, data preparation, measurement,
  cleanup), reducing only overhead that does not change the measurement; (2) if the reproduced
  attempt-1 elapsed still cannot fit two full attempts within 900 s, attempt 2 on `pr_bounded`
  may be narrowed to the cells/shapes/gated counters that exceeded in attempt 1
  (exceeded-scenario-only confirmation) — still `[candidate, base]` on fresh isolated stacks,
  same comparators/thresholds/sample counts/warmups, the unchanged adjudication
  (`combined_ratio = sqrt((1+r1)*(1+r2))` against the unchanged strict `> +10 %` boundary;
  a gated counter confirmed only when the same counter exceeds its unchanged boundary in both
  attempts; unchanged attempt-2 validity/noise/hard-check rules), non-exceeded scenarios
  recorded as not re-measured with their attempt-1 disposition standing, an adapted budget
  guard that keeps the **30 s reserve** and the fail-closed
  `confirmation_wall_budget_insufficient` (inconclusive, exit 2), attempt 1 unchanged (full
  bounded suite, `base → candidate`), and both cells measured when attempt 1 exceeds in both;
  (3) unchanged and not reopenable: the strict `> +10 %` boundary, the 15 % `pr_bounded` noise
  rule and 5 % reference/qualification rule, the CPU 5.0 pp floor, the memory 32 MiB floor,
  relative-only counters, the protected reference and its gating state (`PERF-R18`), the
  publication-stage advisory, routing/envelope/no-pass rules, the workflow job
  `timeout-minutes: 15`, handles, permissions and retention, the 900 s envelope maximum, the
  mandatory check, the `542` fixed-reference veto and the `543` per-read absolute targets; no
  active regression check is disabled or made advisory.
- **New member 569.** Reproduce the observed runs at `3ca4f403` from the two reports, decompose
  the elapsed wall time into build (image build), stack start/readiness, data preparation,
  measurement and cleanup with its source (report field, arm result timing such as
  `timings.setup.image_build_ms` / `stack_ready_ms` / `migrate_ms`, or job/step duration) and
  make the decomposition available report-only (bounded, sanitized, gating false) for future
  runs; reduce only overhead that does not change the measured work; when the reduction is not
  enough, apply the narrowed attempt 2 and the adapted conservative budget guard with the 30 s
  reserve and the fail-closed `confirmation_wall_budget_insufficient`; keep the unchanged
  adjudication, attempt-1 shape and every invariant of the ruling. Owned surfaces:
  `.ai/tools/performance_regression.py` (confirmation trigger, budget guard, attempt loop,
  adjudication, report record), `.ai/tools/qualification_runner.py` only if an overhead
  reduction or an approved cell/scenario selection needs it (`SCENARIO_GROUPS` is the closed
  approved selection vocabulary), `tests/test_performance_regression.py` (and
  `tests/test_qualification_runner.py` when the runner changes), `docs/06-backend/testing.md`
  and the appended `PERF-R27` row. Not changed: `Makefile.ps1`, `.github/workflows/ci.yml`,
  the scenario/fixture modules, the manifest and the protected reference — the runner executes
  the scenario from each arm's origin checkout (`cwd=plan.origin`,
  `MKOBI_QUALIFICATION_ORIGIN`), so a scenario edit would apply asymmetrically to the base arm
  on a PR lane and would change the measured work. The implementor's tests cover confirmed
  exceedance, rescinded exceedance and insufficient budget under the narrowed scope; the user's
  Russian original task text and acceptance criteria are preserved verbatim in 569's
  `description` and `acceptance_criteria`.
- **Documentation obligation for OBJ-033.** `docs/06-backend/testing.md` section
  "Counterbalanced bounded regression confirmation (PERF-R22)" updated for the re-entry ruling
  (time decomposition evidence, narrowed attempt-2 scope, adapted budget guard with the 30 s
  reserve, unchanged invariants) keeping the anchor
  `#counterbalanced-bounded-regression-confirmation-perf-r22` resolvable (it is linked from the
  `PERF-R22` row), and one **append-only `PERF-R27` row** appended to
  `docs/00-overview/decision-register.md` in the "Performance and single-pass processing"
  table after `PERF-R26`, naming `PERF-R22` as the ruling it re-enters, with the rejected
  alternatives (weakening a gate or lowering a threshold; sharing a stack between arms or
  attempts; accepting inconclusive confirmation in perpetuity; a larger host job or mandate; a
  longer timeout), owner `tech-lead`, the authority statement and the evidence (run
  `52360506946` attempts 1-3 at `3ca4f403`). Register rows are append-only: `PERF-R22` through
  `PERF-R26` are not rewritten or marked superseded. The two validator role texts, the
  `.agents/` skills, the development process and the playbook are not affected.
- **Edges and unchanged records.** Added task edge `539 -> 569` (closed lineage prerequisite,
  as `567 -> 568` recorded it) and `569 -> 518`; `518` is amended to add `569` to `depends_on`
  and `verifies`, to append `F-PR9-CI-CONFIRMATION-WALL-BUDGET-01` to `source_findings`
  (original lists kept verbatim in its `amendments` `superseded`) and to append one verification
  step; its executor, pass criteria, evidence, `tests_to_run` and `documentation_impact` are
  unchanged. `batch_context.updates` is appended on `512` at
  `3ca4f403459cacd3917c4c30fdb9bb12f2d385bd`; no other parent field changes. Closed `513`-`568`
  records (including `539`, `542`, `543`), `522` fields, the objective ledger, statuses and
  milestone state are untouched; nothing is reopened; no acceptance is recorded; the
  held/excluded tasks (`210`, `252`, `316`, `362`, `382`, `414`, `435`, `551`) are untouched.
- **Scope not absorbed.** Reopening or editing closed `539`, `542`, `543` or any closed record;
  the attempt-3 `confirmed_regression` on runtime-identical code (a separate observation for a
  later Tech Lead disposition); the impact-routing map extension for `.ai/tools/review_*.py`,
  `.agents/`, `.codex/`, `.opencode/`, `tests/` (a separate decision); the validation
  advisories `F-V1`, `F-V2`, `A-V1`, `A-V2`, `F1`, `F2` and `ADV-*`; any
  threshold/noise-rule/floor/reference/manifest/workflow/settings/ruleset/CODEOWNERS change;
  any remote write or live GitHub traffic; any weakening of an active regression check.
- **Preserved decisions and constraints.** Batch 512 constraints stand: no new external
  dependency, service, daemon or workflow; no gate weakening; no threshold, noise-rule, floor,
  pin, limit, protected-reference, exception-manifest or manifest change; production code is
  king; secret hygiene; no push, merge, dispatch, settings, CODEOWNERS or ruleset change; the
  live proof stays with `518` and the Product Owner; `PERF-R24`, `PERF-R25` and `PERF-R26` stay
  as recorded (append-only). Implementation lane DeepSeek, verification owner Codex.
- **Split rationale.** One independently executable unit (decision cycle held whole): the
  classification is a single bounded change to the confirmation mechanics in
  `.ai/tools/performance_regression.py` (plus `qualification_runner` only when needed), its
  tests and its two documentation surfaces, with its own oracle — at the reproduced exceedance
  the confirmation starts and completes in `candidate → base` order within 900 s with no
  weakened gate, and the three test outcomes hold. Splitting "overhead reduction" from
  "narrowed attempt 2" would split one decision and one consequence (whether description (2)
  of the ruling applies is decided by measurement (1)) and leave the intermediate task with no
  acceptance, and both slices would edit the same module; the refusal is recorded. No research
  gate: the finding carries the settled evidence and the Tech Lead ruling settles the design.
- **Blockers and next actions.** No unmade ruling blocks the work; `569` is dispatchable (its
  only prerequisite, closed `539`, is terminal). Next actions: (1) Tech Lead dispatches `569`
  (DeepSeek, one Implementor lane); (2) the Implementor re-pins `LIVE_REGION_SHA256` in
  `tests/test_roadmap_render.py` in the same commit as the render; (3) the Tech Lead runs the
  authorised PR #9 hosted re-run after the fix lands (agents never push, merge or dispatch) and
  records whether the confirmation starts and completes within 900 s; (4) after `569` is
  terminal, `518` independently verifies the re-entry ruling and keeps its existing external
  gates (`R513-HOSTED-ACTIONS`, Product Owner; `VI-512-hosted-02`, Maintainer; the
  Product Owner-authorized hosted controls).
- **Validation and render note.** `uv run --no-sync python .ai/tools/roadmap.py render` updated
  `docs/ROADMAP.md`: the PERF-04 rows (open tasks 2 -> 3, the Now block reads "512 in progress;
  next member 569 - Make the ci-assurance-performance confirmation rerun fit the pr_bounded
  wall budget"), the PERF-04 hierarchy (member `t_569`), the batch 512 internal-order graph
  (`t_569 --> t_518`) and the open-task graph (`t_569 --> t_518`); a second render reports the
  generated regions already current. `uv run --no-sync python .ai/tools/roadmap.py check` exits
  0 with `0 fail, 63 warn`, the pre-existing warning set at the observed head (unchanged, not
  repaired here). `uv run --no-sync pytest -q --no-cov tests/test_planning_docs.py` -> 33
  passed. The new `LIVE_REGION_SHA256` is
  `eba0ff94b1331ba6eb2802846b871b50481d0ee42fd2aecb38f65032f1710715` (previous
  `d3bf1bc5095021b21b1c3c47726029588f667decb123f449ecb4a6a43e60e79d`): until the pin is updated,
  `tests/test_roadmap_render.py` reports the expected one failure on
  `test_live_region_bytes_are_pinned_to_the_baseline` (40 passed, 1 failed). The planner edits no
  test; the outer Implementor re-pins `tests/test_roadmap_render.py` in the same commit as the
  render.

```mermaid
flowchart LR
    B["512 · DeepSeek · in-progress"]
    T539["539 · DeepSeek · done"]
    T569["569 · DeepSeek · pending"]
    T518["518 · Codex · pending"]
    GHR["R513-HOSTED-ACTIONS · Product Owner · open acceptance prerequisite"]
    G2["VI-512-hosted-02 · Maintainer · open"]
    T539 --> T569
    T569 --> T518
    GHR -.-> T518
    G2 -.-> T518
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class B,T539,T569,T518 task
    class GHR,G2 gate
```

