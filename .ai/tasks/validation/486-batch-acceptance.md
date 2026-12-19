# Integrated batch acceptance report — batch 486 (MD-01, OBJ-027)

- **Batch parent:** 486 · Deliver Managed-only Dashboard Template Packages · milestone MD-01 · objective OBJ-027 · executor `tech-lead`
- **Accepted / tested revision:** `427e5d13577de209650062d014e73b085e74223f` (HEAD; `git rev-parse HEAD` confirmed; `git status --porcelain` empty before this report was written)
- **Behavioral revision:** `537c345129a333c055f8c43c1163df4369741ce3` — task 494's verification pin. `git diff --name-only 537c345129a333c055f8c43c1163df4369741ce3..HEAD` is exactly 494's closure bookkeeping: `.ai/tasks/todo/494-verify-managed-template-cutover.yaml` removed; `.ai/tasks/done/494-verify-managed-template-cutover_DONE.yaml` added; `.ai/tasks/validation/494-managed-template-cutover.md` added; `docs/ROADMAP.md` re-rendered; `tests/test_roadmap_render.py` re-pins `LIVE_REGION_SHA256` to the re-rendered region (`c969154a…` → `ba1b8aa1…`). No production code, test behavior or other documentation changed in that range.
- **Plan:** `109-managed-dashboard-template-cutover.md`
- **Date:** 2026-12-19
- **Lane:** fresh, independent Validator — not the batch executor (`tech-lead`), not the member implementors (`DeepSeek`), not the task 494 verifier (`Codex`). Read-only on tracked source, tests, tasks, roadmap and Git; only this report and lane notes under `.ai/tmp/validate-impl/486/` were written.
- **Verdict:** **ACCEPTED WITH ADVISORIES** — every parent criterion C1–C4 is ACCEPTED at the pinned revision; no blocking finding remains; parent batch 486 closure is authorized (see [Closure authorization](#closure-authorization)). Advisories and unrun bounds are listed in [Warnings, bounds and advisories](#warnings-bounds-and-advisories) and do not block OBJ-027 delivery.

## 1. Member and batch conditions

Membership is derived from `batch_parent: '486'` (no member list is stored). The closure helper `.agents/skills/implement-multiple-tasks/scripts/check_task_move.py` was loaded read-only and evaluated over the settled corpus at HEAD; all 13 member records returned `[]`.

| # | Condition (helper code) | Result | Evidence |
| --- | --- | --- | --- |
| 1 | Every member terminal, none in `todo/` (`BATCH-MEMBER-OPEN` / `BATCH-MEMBER-REOPENED`) | **HOLDS** | 13 members: 487, 488, 489, 490, 491, 492, 493, 494, 499, 500, 501, 502, 503. All sit in `.ai/tasks/done/` with `status: done`, `closure.state: done`, complete `closed_by` / `closed_at` / `revision` / `evidence`. None is in `todo/`; none is `cancelled`. Helper returns `[]` for each member. |
| 2 | Every parent criterion mapped exactly once (`BATCH-CRITERION-UNMAPPED`) | **HOLDS by §Closure authorization** | Parent 486 has four criteria; the recommended closure carries exactly one `AC1:`…`AC4:` evidence entry each. Helper simulation over the proposed closure returns `[]` with this report present. |
| 3 | Independent acceptor (`BATCH-SELF-ACCEPTANCE`) | **HOLDS** | Parent `executor` is `tech-lead`; this Validator writes the acceptance and the Implementor records `closed_by: validator` (acceptance roles `validator` / `maintainer`). Helper returns `[]`. |
| 4 | Durable validation report cited (`BATCH-VALIDATION-ARTEFACT-MISSING`) | **HOLDS** | `.ai/tasks/validation/494-managed-template-cutover.md` and this `.ai/tasks/validation/486-batch-acceptance.md` exist; the closure evidence names this report path. Helper returns `[]`. |
| 5 | Every research/audit member disposed (`BATCH-MEMBER-UNDISPOSED`) | **HOLDS** | Sole research member 487 (`type: research`) records `research_verdict: go-with-changes` and disposes `TRR-R14`, `B3-SEED-IDENTITY`, `B3-OPERATOR-ATTESTATION`, `F487-RELEASE-SEAMS`, `F487-GENERIC-SURFACE` in `residual_items` with `reopen 491`, `reopen 491`, `pending_decision` (owner `repository maintainer`, decision request and unblocked task 491 path stated), `reopen 488`, `reopen 492`; `source_findings` (`TRR-R14`) is covered. Its report `.ai/research/487-template-cutover-preflight.md` exists (commit `f69a3946`, an ancestor of HEAD). No audit member exists. Helper returns `[]`. |
| 6 | Verifier independence (`BATCH-VERIFIER-NOT-INDEPENDENT`) | **HOLDS** | Member 494 (`executor: Codex`, `type: verification`) verifies 488–493 and 499–503, all `executor: DeepSeek`; 487 is not in `verifies`. Helper returns `[]`. The prior validation report lane (task 494) is also distinct from this fresh Validator. |
| 7 | Cancelled members authorised (`BATCH-CANCELLED-UNAMENDED`) | **HOLDS** | No member is cancelled; no `AMENDMENT:` entry is required. |
| 8 | No member open after parent recorded done (`BATCH-MEMBER-REOPENED`) | **HOLDS** | Parent is still in `.ai/tasks/todo/` with `status: in-progress` and no closure block; no member is open. Helper returns `[]` during-move and settled. |

The parent record currently retains its original `acceptance_criteria` and `batch_context` unchanged (only lifecycle fields may change at closure; the previous replan amendment is recorded in the task history).

## 2. Parent acceptance criteria AC1–AC4 (mapped positionally)

Criterion order is the parent's four `acceptance_criteria` entries; the prior 494 report's per-criterion table covers the same positions with 494's own wording. No claim below exceeds the observed 494 command results or the spot checks run by this Validator at HEAD.

### AC1 — C1

**Criterion (parent text):** "C1: The shared validator and reviewed registry prove a scaffolded package and every eligible release in source and the actual wheel."

**Decision: ACCEPTED.**

- 494 executed `.\Makefile.ps1 template-compliance` at `537c3451` → **exit 0**, `156 passed in 129.07s`, including `test_built_wheel_isolated_imports_and_resources` and `test_built_wheel_missing_installed_resource_fails_same_probe`, plus all registry/source/installed-layout/scaffold selections.
- 494 executed `.\Makefile.ps1 template-compliance --negative-control missing-resource` → **exit 1**, `8 failed, 148 passed`; first failure `tests/dashboard_packages/test_template_compliance.py::test_built_wheel_isolated_imports_and_resources` at line 434, `FileNotFoundError: …/built-wheel0/site-packages/mkobi/dashboard_packages/demo/metrics.json`.
- 494 executed `.\Makefile.ps1 test-select tests/dashboard_packages/test_resource_contracts.py tests/dashboard_packages/test_package_provisioning_api.py tests/dashboard_packages/test_agent_parity_scenarios.py` → **exit 0**, `124 passed in 83.26s`; includes scaffold determinism, overwrite/reserved-key refusal, scaffolded-package admission and registry/source/wheel resource rules for both releases.
- 494 executed `uv lock --check --offline` → **exit 0**, `Resolved 75 packages`; setuptools/wheel dev pins consistent.
- Correction 503 (`3e548f57`, closure `537c3451`) added the real built wheel to the mandatory compliance selection. Fresh Validator at HEAD confirmed: `src/mkobi/dashboard_packages/{theiss,demo}` package bytes unchanged across `3aae34fb..HEAD`; registry admission returns Theiss `2.0.0` (`date_only`, digest `e327c7ed…`) and Demo `1.0.0` (`date_only`, digest `e7493f41…`); `pyproject.toml` declares `setuptools>=61.0` / `wheel>=0.37.1`, `namespaces = true` and package-data wildcard `"*" = ["*.json"]`; the named built-wheel tests exist in `test_template_compliance.py`.

### AC2 — C2

**Criterion (parent text):** "C2: A distinct managed demo provides deterministic synthetic data. Theiss retains its managed behavior and shows exact-date risk with cancel and acknowledged continuation."

**Decision: ACCEPTED.**

- 494's `124 passed` selection (row 3) includes `test_demo_fixture_publishes_and_queries_through_shared_path` (Demo publishes and queries both declared charts with deterministic rows/coverage) and Theiss full parity (`test_agent_parity_full_chain`).
- 494's `147 passed` selection (row 4; `test_template_release_migration.py`, `test_batch_date_overlap.py`, `test_app_role_grants_artefact.py`, `test_starter.py`) includes disjoint ranges, intersecting bounds without a common date, shared exact-date warning (`date_overlap`, `confirmation_required=true`), cancel leaving aggregate/revision unchanged, confirmed append advancing the revision, and digest/revision/generation/lock fences for Theiss and Demo.
- 494's rendered suite `.\Makefile.ps1 fe-test-fast DashboardManagement.test.tsx dashboardPackageApi.test.ts DashboardPackagePicker.test.tsx dashboardCreation.test.ts BatchProgress.test.tsx ManagedBatchUploadModal.test.tsx` → **exit 0**, `6 files, 144 tests passed`, including the date-warning copy with **Append anyway** / **Cancel upload** and controller actions.
- 494's `.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx managedDashboardInteractionContract.test.tsx` → **exit 0**, `2 files, 151 tests passed`, including the real Demo binding (draft edit issues zero chart reads/plot renders; Apply issues one applied-only read after per-control validity; stale/reset fences; backend `context_slots`) and Theiss DIA-1–DIA-5 regressions.
- Correction 501 (`13393bd5`, closure `5a974209`) shares the date-only period-source contract in `src/mkobi/dashboard_packages/models.py` (`chart_matches_base_grain`, `chart_is_period_source`, `resolve_period_source_chart`, `validate_date_only_period_source`) across admission, worker and query. Fresh Validator confirmed those helpers exist at HEAD; package resource bytes/digests for Theiss/Demo are unchanged.
- Bound: the actual `agent-browser` / Plotly visual layout sample was **not** run (rendered evidence is Vitest/jsdom component-level only, as recorded in the 494 report); recorded in §Warnings.

### AC3 — C3

**Criterion (parent text):** "C3: Every newly persisted dashboard has a trusted release at first write. An empty database or the exact approved disposable fixture can cut over to the demo. Any other retained dashboard stops the cutover before mutation. Blank creation disappears from API and Admin."

**Decision: ACCEPTED.**

- 494's migration/role selections (`124 passed`, `147 passed`, and the correction oracle runs) cover real PostgreSQL tests: fresh install, upgrade from pre-000014, existing-014 database, owner guard/immutability (42501), runtime-role read-only privileges, fail-closed cutover preflight (unexpected/multiple dashboards, pending Generic jobs, malformed attestation, downgrade refusal) and first-write package-apply release binding/rollback.
- 494's disposable worktree stack: `test-migrate` ran `alembic upgrade head && python -m mkobi.db.starter --reconcile-release-grants mkobi_app` → upgraded `000000000014 -> 000000000015` and reconciled; `alembic check` → `No new upgrade operations detected.`; final `.\Makefile.ps1 migration-check` → exit 0.
- 494's live PostgreSQL 19 probes (row 12): catalog owner `postgres`; runtime `mkobi_app` had `SELECT` only, with `INSERT`/`UPDATE`/`DELETE`/`TRUNCATE` denied; as `mkobi_app` after `set_config('mkobi.template_release_authority','migration',true)` `INSERT` failed `permission denied for table dashboard_template_releases`; as migration owner `INSERT` succeeded in a rolled-back transaction and `UPDATE`/`DELETE` failed `dashboard_template_releases rows are immutable` (42501); stored rows remained exactly `demo:1.0.0` and `theiss:2.0.0`; runtime `SELECT` succeeded.
- 494's OpenAPI/contract evidence: `.\Makefile.ps1 test-select tests/test_openapi.py` → `29 passed`; `fe-test-fast apiDtoContract.test.ts managedDashboardContractProjection.test.ts` → `15 passed`; `npm --prefix frontend run check` → `Generated API contract is current`.
- Retired/rejected paths: 494's provisioning API selection includes `test_generic_create_route_and_service_are_retired_without_mutation`, `test_http_retired_create_entry_points_have_no_side_effects`, `test_http_template_create_unauthorized_refuses_without_mutation` and `test_no_unbound_creation_api_or_callable`; rendered Admin template-only creation/refusal/error/retry is in the `144 passed` suite.
- Corrections 499 (`38e9e5b8`, closure `ad1ca22d`), 500 (`03cba628`, closure `22a300f0`) and 491 (`953fe150`, closure `e4a518cc`) are reflected in the migration, grants artefact and tests verified above; `000000000014` carries revision-local `FROZEN_RELEASE_ROWS` and `000000000015` carries function DDL only; `docker/init-scripts/shared/app-role-grants.sql` contains the idempotent post-target-table `REVOKE INSERT, UPDATE, DELETE, TRUNCATE` + `GRANT SELECT` block.
- Fresh Validator at HEAD confirmed `000000000015_enforce_template_release_owner_guard.py` imports the shared guard function DDL only, and the 014 revision defines `FROZEN_RELEASE_ROWS` locally.

### AC4 — C4

**Criterion (parent text):** "C4: The existing required CI checks template compliance. Codex independently validates the pinned result with bounded representative evidence."

**Decision: ACCEPTED.**

- 494's executed evidence at `537c3451`: baseline `.\Makefile.ps1 template-compliance` **exit 0** (`156 passed`) and deliberate `--negative-control missing-resource` **exit 1** (`8 failed, 148 passed`) with an attributable `FileNotFoundError` for installed `demo/metrics.json` at `test_template_compliance.py:434`.
- 494's CI inspection: `.github/workflows/ci.yml` keeps one required step `Template compliance` in `ci-backend-tests` with `if: always()` and `run: pwsh -NoProfile -File ./Makefile.ps1 template-compliance`, workflow-level `permissions: contents: read`, and no new job/secret/network/branch-rule change. Fresh Validator inspected `.github/workflows/ci.yml` at HEAD and confirmed the step and read-only permissions are present.
- 494 is the independent Codex validation (`executor: Codex`), with durable report `.ai/tasks/validation/494-managed-template-cutover.md` at the pinned revision, mapping its four criteria to bounded evidence; it records all corrections attributed to 499–503, and the bounded unrun items (full aggregate `check`, full backend/frontend suites, hosted CI, actual browser sample, operator wheelhouse B2).
- Task 494's closure (`427e5d13`, `closed_by: validator`, revision `537c3451`) is recorded in `.ai/tasks/done/494-verify-managed-template-cutover_DONE.yaml`.
- Fresh Validator at HEAD confirmed the transfer of the 494 pin (diff is closure bookkeeping only, §head) and re-ran bounded structural checks: `roadmap.py check` exit 0 (0 fail, 51 pre-existing warnings); render pin equals region digest `ba1b8aa117bfe26db51d2ee18c768f6471c5aec041add8b7d6e57a5a86e81f49` and `tests/test_roadmap_render.py` **41 passed**; `tests/test_check_task_move.py` **49 passed**; registry digest/version probes as in AC1.

## 3. Correction replay attribution (tasks 499–503, all at the same behavior pin)

| Task / implementation commit / closure commit | Requirement | Verified outcome at `537c3451` (494) and at HEAD |
| --- | --- | --- |
| 499 / `38e9e5b8` / `ad1ca22d` | R1: actual runtime-role read-only privileges vs migration/release principal | `SELECT`-only runtime grants; owner/membership admission guard; forward function-only revision `000000000015`; reconciliation in grant artefact/exports/test-tier/migrate service; fail-closed startup; real-role tests and live PostgreSQL probes passed. |
| 500 / `03cba628` / `22a300f0` | R2: revision-pinned migration release projection | `000000000014` carries revision-local `FROZEN_RELEASE_ROWS`; online/offline tests compare to independent `release_projection_v14_fixture.json`; no live resolver/authority; exact-match no-op and `IncompatibleReleaseProjection` conflict refusal with state unchanged. |
| 501 / `13393bd5` / `5a974209` | R4: shared date-only source contract | Shared period-source helpers in `dashboard_packages/models.py`; admission/worker/query tests cover reordered and superset charts, refusal diagnostics, real Theiss/Demo; resource bytes/digests unchanged. |
| 502 / `22243acc` (+ docs `a305c748`) / `9561dd97` | R7: draft/apply for non-entity managed templates and Doc premise | Shared `useManagedDraftControls`; repaired `ManagedV1DashboardView` uses backend `context_slots`; real Demo binding negative control (zero draft chart reads/plot renders; Apply one applied-only read; stale/reset fences); 151 rendered tests passed; `docs/07-frontend/architecture.md` records current Demo participation and removes the obsolete V1 premise. |
| 503 / `3e548f57` / `537c3451` | R3: built-wheel artifact in mandatory compliance | Mandatory `template-compliance` builds real wheel offline and probes Theiss/Demo from isolated install; missing-resource control fails with named diagnostic; `setuptools`/`wheel` locked dev deps; CI step and read-only permissions preserved. |
| 494 / report at `537c3451` / closure `427e5d13` | Independent re-verification after corrections | Report accepts its C1–C4 at `537c3451` with bounded evidence; no blocking finding. |

R5 (`VI-486-quality-03`) remains advisory; R6/414, gate 382 and task 504 are outside this gate. Prior findings VI-486-quality-01/E494-01 (499), quality-02 (500), D-02 (501), gate382-03/04 (502) and D-01 (503) are resolved or accepted with the limitation recorded in §Warnings.

## 4. Documentation obligations

No documentation blocker found in the tree at HEAD.

| Document | Obligation | Evidence observed |
| --- | --- | --- |
| `docs/90-adr/adr-009-dashboard-template-package.md` | Package authoring, registry admission, release obligations; release authority, frozen projection, period-source contract, mandatory wheel check, B2 boundary | Records typed manifest/capabilities (`required_capabilities`, `append_policy`), reviewed `TrustedPackageAnchor` / hook boundary, immutable release digest, catalog environment scope, Demo identity/fixture, scaffold checklist, date-only period-source contract, immutable `dashboard_template_releases` projection/frozen snapshot, owner-based admission and read-only runtime role, first-write package apply/refusal/preflight/deployment sequence, built-wheel mandatory compliance with negative controls and `B2` blocked boundary. |
| `docs/11-guides/create-dashboard.md` | Required template selection and demo data path | Rewritten around template-first workflow: required **Dashboard template** picker and loading/empty/unavailable-error/available states, refusal to create without template, Demo available only in development/test, `append_policy` date-only and date-warning behavior, scaffold/release authoring steps (`python -m mkobi.dashboard_packages scaffold <key>`). |
| `docs/07-frontend/upload-ui.md` | Date-mode APPEND decisions and copy | Records exact represented-date warning (`Some dates in this upload already exist in the dashboard. Appending may double-count data for those dates.`), **Append anyway** / **Cancel upload**, digest/revision/generation binding, and informational/key compatibility. |
| `docs/07-frontend/architecture.md` | Current Demo participation and interaction section | Documents the non-entity V1 host participation under the shared draft/applied engine and backend `context_slots`, removes the obsolete "no shipped V1 binding" premise, and records the repair-vs-V2 rationale (commit `a305c748`). |
| `docs/09-database/schema-core.md`, `docs/10-deployment/deployment.md`, `docs/06-backend/testing.md` | Schema, deployment, testing records | Describe `template_release_id` FK/index, `dashboard_template_releases` immutability/owner guard/read-only runtime role, `000000000014`/`000000000015` cutover and reconciliation (`alembic -x attested_dashboard_id=…` + `--reconcile-release-grants mkobi_app`), downgrade refusal, and the built-wheel `template-compliance` gate vs operator-gated wheelhouse `B2`. |
| `docs/ROADMAP.md` / `tests/test_roadmap_render.py` | Closure render and pin | `roadmap.py check` → exit 0, `0 fail, 51 warn` (pre-existing items, includes docs-link check); rendered region digest `ba1b8aa1…` equals `LIVE_REGION_SHA256`; `tests/test_roadmap_render.py` → 41 passed. |
| `.ai/tasks/validation/486-batch-acceptance.md` | One integrated acceptance report (plan 109) | This durable report. |

## 5. Implementation and closure diff review

- `git diff --name-only 537c345129a333c055f8c43c1163df4369741ce3..HEAD`: five bookkeeping paths only (494 todo removed, 494 DONE added, 494 validation report added, `docs/ROADMAP.md`, `tests/test_roadmap_render.py` live hash pin). The test change is the constant re-pin required by the roadmap region rendered at the closure commit; no runtime behavior changed.
- `git diff --name-only 3aae34fb..HEAD`: 56 paths, all attributable to 499–503 implementations, their documentation obligations, closures and roadmap/pin bookkeeping; none is an unrelated source change. 56 includes the 5 paths of the 494 closure bookkeeping; `3aae34fb..537c3451` contains 53 paths.
- Package resource bytes under `src/mkobi/dashboard_packages/theiss` and `src/mkobi/dashboard_packages/demo` are unchanged across `3aae34fb..HEAD`; the only `dashboard_packages` source change is `models.py` (+76 lines, task 501). Registered versions remain Theiss `2.0.0` and Demo `1.0.0`; both declare `append_policy: date_only`.
- Migration scope at HEAD: `000000000014` carries only `FROZEN_RELEASE_ROWS`/projection/trigger DDL; `000000000015` carries function DDL only. No role/grant DDL was added to Alembic; grants remain in `docker/init-scripts/shared/app-role-grants.sql` and the reconciliation/export paths. No package data or dependency drift beyond the locked `setuptools`/`wheel` dev pins recorded in `pyproject.toml`/`uv.lock`.
- The docs-only follow-up commit `a305c748` for task 502 lands after 502's closure commit `9561dd97`; its content is the rationale paragraph quoted in 502's closure evidence and it changes no production file, task record or lifecycle state. Benign sequencing observation only.

## 6. Fresh Validator checks executed at HEAD (`427e5d13`)

- `git rev-parse HEAD` → `427e5d13577de209650062d014e73b085e74223f`; `git status --porcelain` → empty before this report; branch `worktree/mkobi-stellar-lagoon-ae74ab72`.
- `git diff --name-only 537c3451..HEAD` and `git diff --stat 537c3451..HEAD` → only the five bookkeeping paths listed under the behavioral revision above.
- `uv run --no-sync python .ai/tools/roadmap.py check` → **exit 0**, `verdict: 0 fail, 51 warn`.
- `uv run --no-sync python -c "from mkobi.dashboard_packages.registry import load_package_release; …"` → Theiss `2.0.0` `date_only` `e327c7ed1e18e873bdb3d90a8d1c07324feef71ae475ba72ed42131df4690494`; Demo `1.0.0` `date_only` `e7493f4179ffeabd87f4ddaf5feeef429d0fb4b242659ba13aadef24a14eee60`.
- Region digest vs `LIVE_REGION_SHA256`: both `ba1b8aa117bfe26db51d2ee18c768f6471c5aec041add8b7d6e57a5a86e81f49`; `render_pin_findings('HEAD')` → `[]`.
- `uv run --no-sync python -m pytest tests/test_roadmap_render.py -q` → **41 passed** in 19.56s.
- `uv run --no-sync python -m pytest tests/test_check_task_move.py -q` → **49 passed** in 77.25s.
- Closure helper simulation over the settled corpus: `closure_findings` returned `[]` for each of the 13 members and for the recommended parent-486 closure block quoted below (extracted from this report; during_move and settled), with this report present. `render_pin_findings('HEAD')` → `[]`.
- Inspected `.github/workflows/ci.yml` (`Template compliance` step, `if: always()`, `pwsh -NoProfile -File ./Makefile.ps1 template-compliance`, `permissions: contents: read`), `pyproject.toml`, `docker/init-scripts/shared/app-role-grants.sql`, `alembic/versions/000000000014…`, `000000000015…`, `src/mkobi/dashboard_packages/models.py` period-source helpers, and the task/closure records listed in §1.
- No tracked source, test, task file, roadmap or Git history was modified by this Validator. The 494 suites were not re-executed here; their results are attributed to the 494 report at the behavior-equivalent revision `537c3451`

## Warnings, bounds and advisories

Non-blocking, recorded without inventing speculative work:

1. **Bounded evidence inherited from 494 (run at `537c3451`, behavior-identical to HEAD).** The full aggregate `.\Makefile.ps1 check` (including full `fe-test` and full backend `test-all`), hosted CI execution and an actual `agent-browser`/Plotly visual layout sample were not run. Rendered evidence is Vitest/jsdom component rendering only; no visual/layout compliance is claimed.
2. **Operator wheelhouse B2 remains blocked.** `MKOBI_RELEASE_WHEELHOUSE` and `MKOBI_RELEASE_ARTIFACT_ID` are unset and the `release` marker is deselected by default; the operator-gated offline wheelhouse harness is not claimed passed. The mandatory built-wheel check added by 503 covers the real wheel build/probe without those inputs.
3. **R5 advisory (`VI-486-quality-03`).** Retired graph-management guidance remains in the chart-limit copy in `DashboardPackageService.apply`; it was not in the correction scope and does not affect C1–C4. Owner: future cleanup/tech-lead.
4. **R6 / task 414.** Cancelled prerequisite 413 cannot satisfy 414; maintainer authority is required for a substitute or explicit criterion disposition. Outside this gate.
5. **Gate 382 and task 504 (DAI-01).** Outside this gate; 382 awaits accepted 486 and task 504 and retains its own revalidation/performance verdict (R8). Not reviewed or decided here.
6. **Compose migrate literal role.** `docker/docker-compose*.yml` migrate commands pass the literal shipped runtime role `mkobi_app`, while Python reconciliation/startup use configured `database.user`; a custom runtime role fails closed at startup. Non-blocking deployment coupling (advisory owner: deployment maintenance).
7. **Shared guard-function constant.** `000000000015` imports the shared `CREATE_GUARD_FUNCTION_SQL` constant; future guard changes must be delivered as a new forward revision rather than editing the shared constant. Non-blocking maintainability advisory.
8. **Prior report count discrepancy.** 494's report says "all 42 changed files" in `3aae34fb..537c3451`; the actual path count is 53 (56 through `427e5d13`). The attribution conclusion (all belong to 499–503 or closures) is verified correct.
9. **Docs follow-up ordering.** 502's rationale commit `a305c748` follows its closure commit `9561dd97`; docs-only and consistent with 502's closure evidence, no lifecycle or behavioral effect.

## Required fixes

None. No member rework is required; no gate condition failed.

## Closure authorization

The Implementor is authorized to record parent batch **486** closure with `closed_by: validator`:

- Change only lifecycle fields on `.ai/tasks/todo/486-deliver-managed-dashboard-template-cutover.yaml` (`status: done` and the `closure` block), then move it to `.ai/tasks/done/486-deliver-managed-dashboard-template-cutover_DONE.yaml` in one conventional commit that also commits this report.
- Regenerate `docs/ROADMAP.md` and re-pin `LIVE_REGION_SHA256` in `tests/test_roadmap_render.py` in the same commit if the rendered region changes; at HEAD before closure the region digest already equals the pin (`ba1b8aa1…`). The helper's `render_pin_findings` returned `[]` at HEAD.
- Use a closure block matching:

```yaml
closure:
  state: done
  closed_by: validator
  closed_at: 2026-12-19
  revision: 427e5d13577de209650062d014e73b085e74223f
  evidence:
    - >-
      AC1: C1 accepted at 537c345129a333c055f8c43c1163df4369741ce3 (HEAD 427e5d13 differs only by 494 closure bookkeeping): template-compliance exit 0 (156 passed, incl. built-wheel isolated import/resources and missing-resource probes); --negative-control missing-resource exit 1 (8 failed, 148 passed, FileNotFoundError demo/metrics.json at test_template_compliance.py:434); scaffold/registry/parity selection 124 passed; uv lock --check --offline exit 0; HEAD registry admission confirms Theiss 2.0.0 date_only e327c7ed… and Demo 1.0.0 date_only e7493f41… with pyproject wildcard/pins. Report .ai/tasks/validation/494-managed-template-cutover.md C1.
    - >-
      AC2: C2 accepted at 537c3451: Theiss parity and Demo fixture publication/query of both charts in 124 passed; disjoint, intersect-without-common-date, exact-date warning/digest/revision/Cancel-unchanged/Append-confirmed tests in 147 passed; rendered date-warning copy Append anyway/Cancel upload in 144 passed; real Demo binding draft zero chart reads/plot renders, Apply applied-only once after validity and stale/reset fences plus Theiss regressions in 151 passed; shared period-source helpers verified at HEAD. Actual browser visual sample unrun (bounded). Report .ai/tasks/validation/494-managed-template-cutover.md C2.
    - >-
      AC3: C3 accepted at 537c3451: fresh/upgrade/existing-014 real-role and immutable release tests in 147/165 passed selections; migrate service upgraded 000000014->000000015 and reconciled mkobi_app, alembic check/migration-check exit 0; live PostgreSQL 19 probes owner postgres, runtime mkobi_app SELECT only (INSERT/UPDATE/DELETE/TRUNCATE 42501 incl. GUC set), owner INSERT allowed, UPDATE/DELETE immutable 42501, rows demo:1.0.0 and theiss:2.0.0; fail-closed disposable preflight/refusals; OpenAPI current (test_openapi 29 passed, npm run check); retired Generic routes 404/405 and no unbound create/callable (provisioning API 36 passed); rendered Admin template-only creation/refusal/retry in 144 passed. Report .ai/tasks/validation/494-managed-template-cutover.md C3.
    - >-
      AC4: C4 accepted at 537c3451: mandatory template-compliance baseline exit 0 (156 passed) and deliberate negative control exit 1 (8 failed, 148 passed, attributable installed demo/metrics.json FileNotFoundError at test_template_compliance.py:434); existing ci-backend-tests Template compliance step (if: always(), pwsh -NoProfile -File ./Makefile.ps1 template-compliance) with permissions contents: read preserved; task 494 independent Codex report maps C1-C4 to bounded evidence; fresh Validator at HEAD confirmed the CI step, roadmap check exit 0/0 fail/51 pre-existing warnings, render pin match (test_roadmap_render.py 41 passed, test_check_task_move.py 49 passed) and clean closure-helper simulation. Report .ai/tasks/validation/494-managed-template-cutover.md C4.
    - >-
      Durable integrated acceptance report: .ai/tasks/validation/486-batch-acceptance.md at 427e5d13577de209650062d014e73b085e74223f (all four criteria accepted; no required fixes; advisories and unrun bounds recorded).
```

**Signed handoff:** fresh **Validator** — independent of the batch executor (`tech-lead`), implementors (`DeepSeek`) and task 494 verifier (`Codex`) — examined revision `427e5d13577de209650062d014e73b085e74223f` (clean tree before this report; behavior-verified at `537c345129a333c055f8c43c1163df4369741ce3`) and **accepts all parent criteria AC1–AC4**. Parent batch 486 integrated acceptance is authorized; the Implementor records closure with `closed_by: validator`. No tracking source, tests, task files, roadmap or Git history were modified by this Validator.
