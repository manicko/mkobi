# Independent verification report — task 494 (Managed-only dashboard template cutover)

- **Task:** 494 · milestone MD-01 · objective OBJ-027 · batch parent 486
- **Pinned revision:** `537c345129a333c055f8c43c1163df4369741ce3` (`git rev-parse HEAD`; confirmed before and after; `git status --porcelain` empty)
- **Reviewed range:** `3aae34fb..537c3451` — correction members 499–503 and their closures within batch 486, on top of the prior audit at `373f4d33` / replan at `3aae34fb`
- **Date:** 2026-12-19
- **Role:** independent Validator (not the implementing lane); read-only on tracked source/tests/tasks/roadmap/Git. Only this report and untracked lane logs under `.ai/tmp/validate-impl/486/` were written.
- **Verdict:** **ALL CRITERIA C1–C4 ACCEPTED at the pinned revision.** No blocking finding. Parent batch 486 integrated acceptance is authorized; the Implementor records closure.

## Executed evidence at the pin

| # | Command | Observed result |
|---|---|---|
| 1 | `.\Makefile.ps1 template-compliance` | **exit 0** — `156 passed in 129.07s`. Includes `test_built_wheel_isolated_imports_and_resources PASSED` and `test_built_wheel_missing_installed_resource_fails_same_probe PASSED`, plus all registry/source/synthetic and focused compliance selections. |
| 2 | `.\Makefile.ps1 template-compliance --negative-control missing-resource` | **exit 1** — `8 failed, 148 passed`. First failing test `tests/dashboard_packages/test_template_compliance.py::test_built_wheel_isolated_imports_and_resources` at line `434`, `FileNotFoundError: [Errno 2] No such file or directory: '.../built-wheel0/site-packages/mkobi/dashboard_packages/demo/metrics.json'`. Remaining failures are the expected synthetic missing-resource controls. |
| 3 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_resource_contracts.py tests/dashboard_packages/test_package_provisioning_api.py tests/dashboard_packages/test_agent_parity_scenarios.py` | **exit 0** — `124 passed in 83.26s`. Includes scaffold determinism/admission, Theiss full parity chain, Demo publish/query, package apply authorization/OpenAPI, retired Generic routes, template refusal matrix. |
| 4 | `.\Makefile.ps1 test-select tests/dashboard_packages/test_template_release_migration.py tests/dashboard_packages/test_batch_date_overlap.py tests/test_app_role_grants_artefact.py tests/test_starter.py` | **exit 0** — `147 passed in 116.32s`. Includes real-role fresh/upgrade/existing-014 tests, frozen projection online/offline and conflict tests, Demo/Theiss date-overlap tests, artefact/globals/migrate-command tests, startup fail-closed tests. |
| 5 | `.\Makefile.ps1 fe-test-fast ManagedDashboardView.test.tsx managedDashboardInteractionContract.test.tsx` | **exit 0** — `2 files, 151 tests passed` (~208.67s). Includes real Demo-shaped binding negative control, draft/apply, stale/reset fences, published `context_slots` contract, and Theiss regressions. |
| 6 | `.\Makefile.ps1 fe-test-fast DashboardManagement.test.tsx dashboardPackageApi.test.ts DashboardPackagePicker.test.tsx dashboardCreation.test.ts BatchProgress.test.tsx ManagedBatchUploadModal.test.tsx` | **exit 0** — `6 files, 144 tests passed`. Rendered Admin required-template creation/refusal/error/retry, rendered date warning copy with **Append anyway** / **Cancel upload** and server actions. |
| 7 | `.\Makefile.ps1 test-select tests/test_openapi.py` | **exit 0** — `29 passed`. Committed OpenAPI document current; deterministic generated contract checks pass. |
| 8 | `.\Makefile.ps1 fe-test-fast apiDtoContract.test.ts managedDashboardContractProjection.test.ts` | **exit 0** — `2 files, 15 tests passed`. |
| 9 | `npm --prefix frontend run check` | **exit 0** — `Generated API contract is current` (`api.ts`, `constraints.ts`). |
| 10 | `.\Makefile.ps1 lint`; `.\Makefile.ps1 typecheck`; `.\Makefile.ps1 fe-lint`; `npm --prefix frontend run build`; `.\Makefile.ps1 roadmap-check` | All **exit 0**: Ruff/"All checks passed!" + 407 formatted; mypy "Success: no issues found in 166 source files"; ESLint clean; production build succeeded (9.89s); roadmap 0 fail, 51 pre-existing warnings. |
| 11 | Migration/release path on disposable worktree stack: `test-up`, then `docker compose -p mkobi-test-stellar-lagoon-ae74ab72 -f docker/docker-compose.test.yml run --rm --no-deps test-migrate` (runs `alembic upgrade head && python -m mkobi.db.starter --reconcile-release-grants mkobi_app`), then `... test-migrate alembic check` | Migrate **exit 0**: upgraded `-> 000000000014 -> 000000000015` and reconciled. `alembic check` **exit 0**: `No new upgrade operations detected.` Final `.\Makefile.ps1 migration-check` **exit 0**. |
| 12 | Live PostgreSQL 19 role probes on the migrated test DB (owner/migration vs runtime `mkobi_app`) | Catalog owner `postgres`; `information_schema.role_table_grants`: `mkobi_app=SELECT` only (owner `postgres` holds DDL/DML/grant option); `has_table_privilege('mkobi_app', ..., 'SELECT'|'INSERT'|'UPDATE'|'DELETE'|'TRUNCATE')` = `t|f|f|f|f`. As `mkobi_app` after `set_config('mkobi.template_release_authority','migration',true)`: INSERT failed `ERROR: permission denied for table dashboard_template_releases` (exit 1). As migration owner: INSERT probe succeeded in rolled-back transaction; UPDATE/DELETE failed `ERROR: dashboard_template_releases rows are immutable` (42501). Rows remained exactly `demo:1.0.0` and `theiss:2.0.0`; runtime SELECT succeeded. |
| 13 | `uv lock --check --offline` | **exit 0** — `Resolved 75 packages`; `setuptools`/`wheel` dev pins in `pyproject.toml` and `uv.lock` are consistent. |
| 14 | CI inspection: `.github/workflows/ci.yml` at HEAD | `ci-backend-tests` contains `- name: Template compliance` with `if: always()` and `run: pwsh -NoProfile -File ./Makefile.ps1 template-compliance`; workflow-level `permissions: contents: read` preserved; commit 3e548f57 touches no workflow file. |

Notes on bounded run:
- Full aggregate `.\Makefile.ps1 check` was **not executed** (it includes the full frontend suite and is too heavy for this bounded verification window). Its sub-gates were executed individually as in rows 9–11 (lint, typecheck, fe-lint, production build, migration-check with the worktree database prepared by the migrate service); full `fe-test` and full backend `test-all` remain unrun.
- A first standalone `.\Makefile.ps1 migration-check` reported `Target database is not up to date.` because the standalone target does not run the migrate prepare step (only the aggregate `check` passes `-PrepareWorktree`). After running the migrate service command (row 11), `alembic check` and `.\Makefile.ps1 migration-check` passed. This is a precondition/operational observation, not a product defect.
- **Actual browser sample unrun:** no isolated frontend/backend surface was available without starting or mutating the shared dev stack at `:8010` or tracked files; the test compose `test-app` service is one-shot pytest with no served SPA. No `agent-browser` session was started and no real-browser/Plotly-geometry evidence is claimed. Rendered behavior was instead verified through the rendered Vitest/jsdom component suites (rows 5–6), as the task permits. The rendered evidence covers Admin template creation (required picker, refusal without template, single apply POST, error/retry) and the Demo date warning copy plus both operator actions via the real batch view model.

## Per-criterion decisions

| Criterion | Decision | Evidence mapping |
|---|---|---|
| **C1** Registered releases load in an actual installed artifact, and a generated package has a reproducible reviewed registration route. | **ACCEPTED** | `template-compliance` built the real wheel once from a temporary copy and the isolated `-S` probe loaded Theiss 2.0.0 and Demo 1.0.0 with import origin and every manifest-declared resource under the installed tree (passed in row 1; missing `demo/metrics.json` control failed explicitly in row 2). Scaffold determinism, overwrite refusal, reserved-key refusal, and scaffolded-package admission/preparation passed in row 3 (`test_scaffold_*`, `test_scaffold_output_is_admitted_by_shared_registry_and_prepares_sample`). `uv lock --check` confirms offline build backend pins. |
| **C2** Demonstrate one valid Managed import/query through each package, and verify exact dates, warning copy and both operator actions through typed APIs and a bounded rendered sample. | **ACCEPTED** | Theiss full parity chain (`test_agent_parity_full_chain`) and Demo publish/query of both charts with exact deterministic rows/coverage (`test_demo_fixture_publishes_and_queries_through_shared_path`) passed (row 3). Typed overlap tests passed: disjoint ranges, intersect-without-common-date, shared exact date warning (`overlapping_dates` equal to fixture dates), digest fence refusal, Cancel leaving revision/data unchanged, confirmed Append advancing revision, for Theiss and Demo (row 4). Rendered warning copy (`Some dates in this upload already exist in the dashboard…`) with **Append anyway** / **Cancel upload** and controller actions passed in `ManagedBatchUploadModal.test.tsx` and `BatchProgress.test.tsx` (row 6). Real Demo binding draft edit issued zero chart reads / zero plot renders before Apply, Apply issued one applied-only read after validity, stale/reset fenced; Theiss regressions passed (row 5). Browser/visual layout is the documented unrun limit above. |
| **C3** Confirm fresh/upgrade DB enforcement and fail-closed disposable cutover. Exercise generated API contract, authorization and rendered Admin creation. There is no unbound create or Generic fallback. | **ACCEPTED** | Real PostgreSQL tests passed for fresh head, upgrade from pre-000014, and an existing 000014 database with legacy GUC guard/broad grants; runtime role ends with SELECT only and 42501 on INSERT/UPDATE/DELETE/TRUNCATE even with GUC set; migration owner admits INSERT and immutable rules hold; ordinary app writes still succeed outside the catalog (row 4). Independent live DB probes reproduced the same state on the migrated stack (row 12); migrate service upgrade + reconciliation and `alembic check` passed (row 11). Disposable cutover/refusal cases passed (attested disposable replaced; unexpected multiple/retained dashboards, non-terminal logs/batches, pending jobs, malformed attestations refuse before mutation; downgrade refusal). Generated API contract current (`test_openapi.py` 29 passed; `npm run check` current; package apply OpenAPI typed contract tests passed). Authorization and refusal matrix passed; no unbound create or Generic route/callable (`test_generic_create_route_and_service_are_retired_without_mutation`, `test_http_retired_create_entry_points_have_no_side_effects`, `test_http_template_create_unauthorized_refuses_without_mutation`, `test_no_unbound_creation_api_or_callable`). Rendered Admin creation/refusal/retry passed (row 6). |
| **C4** Mandatory CI rejects one deliberate compliance failure and accepts the baseline. Map every verdict to evidence and return any defect to its owning task. | **ACCEPTED** | Baseline `template-compliance` exit 0 (156 passed) and deliberate `--negative-control missing-resource` exit 1 (8 failed/148 passed) with attributable `FileNotFoundError` for `demo/metrics.json` at `test_template_compliance.py:434` (rows 1–2). CI inspection confirms the existing required `ci-backend-tests` job runs the same command with `if: always()` and preserved read-only permissions (row 14). Existing selection covers architecture dependency direction, persistence/unbound provisioning, callable/API behavior and both registered releases. No defect needed routing to a member; no new finding. |

## Correction replay attribution (same pin `537c3451`)

| Correction requirement | Owning task / commit | Verified at pin |
|---|---|---|
| Mandatory built-wheel check with one deliberate installed-artifact failure | 503 / `3e548f57` (closure `537c3451`) | `test_built_wheel_isolated_imports_and_resources` and `test_built_wheel_missing_installed_resource_fails_same_probe` pass in the mandatory command; negative control exit 1 names `mkobi/dashboard_packages/demo/metrics.json`; `ci.yml` step/permissions unchanged; locked `setuptools`/`wheel` dev deps verified by `uv lock --check` and successful image test run. |
| Both deployed role paths: runtime role vs migration/release principal | 499 / `38e9e5b8` (closure `ad1ca22d`) | Real-role tests (`test_fresh_install_reconciles_runtime_role_read_only_release_catalog`, `test_upgrade_from_pre_release_revision_gains_read_only_catalog_grants`, `test_existing_release_revision_database_gains_owner_guard_and_grants`, `test_release_rows_are_immutable_and_admitted_only_by_migration_authority`) passed. Live DB: owner `postgres`, runtime `mkobi_app` SELECT-only, GUC INSERT denied 42501, owner INSERT allowed, owner UPDATE/DELETE immutable. Migrate service command runs upgrade + `--reconcile-release-grants mkobi_app`; startup verification fails closed; grants/revokes appear after broad grants in `app-role-grants.sql` and `Export-ClusterGlobals`; no role/grant DDL under Alembic (static artefact tests passed). |
| Revision-pinned migration projection | 500 / `03cba628` (closure `22a300f0`) | Revision 000014 contains revision-local `FROZEN_RELEASE_ROWS`; online and offline tests pass under monkeypatched varied/throwing live registry and compare to independent `release_projection_v14_fixture.json`; offline SQL contains frozen literals and no `set_config`/authority; exact-match reapply is no-op, conflicting identity/content raises `IncompatibleReleaseProjection` with state unchanged. |
| Date-only source contract shared by admission and runtime | 501 / `13393bd5` (closure `5a974209`) | Single helpers in `models.py` used by `validate_references`, `detect_append_overlap`, and `_market_rank_source`; admission matrix (reordered accepted, superset beside exact base accepted, superset-only refused with diagnostic, missing/wrong date field or parser refused) passed; real Theiss/Demo resolvable period source and reordered worker/query tests passed; Demo overlap/cancel/confirm test passed. No package resource bytes/digests changed. |
| Real Demo and Theiss draft/apply behavior | 502 / `22243acc` + docs `a305c748` (closure `9561dd97`) | Shared `useManagedDraftControls` engine; non-entity V1 host derives requests from `applied`, reads `context_slots` only from responses, fail-safe slots, no `entity_scope` field or capability added to Demo. 151 frontend tests passed including negative control (zero chart reads/plot renders on draft, one applied read after validity), stale option/chart answers and reset-epoch fencing, contract tests for declarative revalidation, Theiss DIA-1–5 regressions. `docs/07-frontend/architecture.md` removes the obsolete "no shipped V1 binding" premise and records the rationale. |

Closure records `499`–`503` in `.ai/tasks/done/` are consistent with their implementation commits, documented evidence, and the verified behavior; closure bookkeeping changes are limited to DONE/todo YAML, `docs/ROADMAP.md`, and the pinned render hash in `tests/test_roadmap_render.py` (roadmap check 0 failures).

## Findings

### Approved findings (new)
None.

### Prior findings re-verified (mapped to owning correction)

| ID | Owning task | Status at pin | Evidence |
|---|---|---|---|
| VI-486-quality-01 / VI-486-E494-01 | 499 | Resolved / accepted | ACL + owner trigger, reconciliation, fail-closed startup, real-role tests and live PostgreSQL probes above. |
| VI-486-quality-02 | 500 | Resolved / accepted | Frozen revision-local rows, independent fixture, varied-registry online/offline test. |
| VI-486-D-02 | 501 | Resolved / accepted | Shared period-source contract, admission refusal diagnostics, worker/query resolution tests. |
| VI-486-gate382-03 | 502 | Host correction resolved / accepted for OBJ-027 | Demo binding draft/apply negative control and contract tests passed; gate 382's own revalidation remains owned by 382/504 outside 494. |
| VI-486-gate382-04 | 502 | Documentation premise corrected / accepted | `docs/07-frontend/architecture.md` updated; 382 retains final verdict. |
| VI-486-D-01 | 503 | Resolved / accepted | Actual built wheel in mandatory compliance; missing-resource installed-artifact control; CI step unchanged. |
| VI-486-quality-03 (R5) | 492 advisory | Not in correction scope | Remains advisory; not a blocker for 494. |
| VI-486-gate382-05 / VI-486-queue-01 (R6/R8) | 504/382; maintainer/414 | Outside this gate | Not reviewed or decided by 494; capacity/maintainer inputs remain separate. |

### Rejected findings
None raised by this verification; the previously reported R1–R4/R7 defects no longer apply at `537c3451`.

### Merged findings
None.

## Rollout analysis

- **Ordering/dependencies:** `499 → 500 → 494` and `501/502/503 → 494` are complete at HEAD; all prerequisite closures exist and are valid. No circular or hidden dependency found.
- **Migration safety:** `000000000014` is now self-contained (frozen rows) and preserves append-only conflict behavior; `000000000015` installs the owner-based guard for databases already at `000000000014` and carries only function DDL. Role/grant reconciliation is guarded on `to_regclass`, idempotent, present after broad grants in init/globals artifacts, runs after `alembic upgrade head` in every shipped/test migrate path, in test-tier recreation, and is verified at startup fail-closed. Fresh, upgrade-from-pre-014, and already-014 states passed.
- **Rollback/backup:** downgrade of 000014 still refuses with retained dashboards and restores the empty parent; downgrade of 000015 intentionally keeps the owner guard (old session-GUC guard is not restored). Honest residual remains: a relation owner/superuser can still alter ownership or disable triggers (documented); runtime SQL paths cannot. Globals restore block re-applies read-only release grants after `pg_restore`.
- **Compatibility/scope:** No compatibility layer or Generic fallback added; Demo manifest stays `required_capabilities: ["measure_selection"]`; Theiss remains V2/entity-scope. Operator wheelhouse B2 remains conditionally blocked and was not claimed. No unrelated source changes found in `3aae34fb..HEAD`; all 42 changed files belong to 499–503 or their closures.

## Execution validation

Task 494 targets exist and remain applicable at `537c3451`; the worktree is clean; all required prerequisite closures are valid; the pinned plan and OBJ-027 acceptance criteria are satisfied. **Authorize parent 486 integrated acceptance.** Task files were not modified; the Implementor should record closure through the authorized workflow. Do not treat the unrun browser sample, the unrun full aggregate `check`/full suite, or the blocked operator wheelhouse B2 as passed; they are explicitly bounded limits, not failures of OBJ-027 delivery.

## Warnings

- Actual browser (agent-browser) rendering and Plotly/visual layout sample was not captured; only jsdom/Vitest rendered component evidence exists (Admin creation and date warning). No visual/layout compliance claim is made by 494.
- Full aggregate `.\Makefile.ps1 check`, full `fe-test`, full backend suite, and hosted CI execution were not run in this verification window.
- `docker/docker-compose*.yml` migrate commands pass the literal shipped runtime role `mkobi_app` while Python reconciliation/startup use configured `database.user`; the shipped Compose files pin app/rq-worker to `mkobi_app`, and a custom runtime role fails closed at startup with the remedy message. Non-blocking deployment coupling.
- `000000000015` imports the shared `CREATE_GUARD_FUNCTION_SQL` constant (as 000014 did); future changes to that guard function must be delivered as a new forward revision rather than editing the shared constant, to avoid fresh-install vs migrated-database drift. Non-blocking maintainability note.

## Required fixes

None. No member rework required for C1–C4.

## Advisory recommendations

1. When the guard function next changes, pin its DDL in a new forward revision (owner: future migration task) rather than relying on the shared constant imported by 000015.
2. If deployments may configure a runtime role other than `mkobi_app`, parameterize or document the migrate-service reconciliation argument alongside the shipped Compose role pinning (owner: deployment documentation/maintenance).

## Signed handoff

**Validator** — independent of the implementing lane — reviewed and verified revision `537c345129a333c055f8c43c1163df4369741ce3` (clean tree). C1, C2, C3 and C4 are **ACCEPTED**; correction replay requirements are attributed to 499–503 at the same pin; no defect is returned to any member. Parent batch **486** is authorized for integrated acceptance; the Implementor records closure. Task 494 closure remains for the Implementor/closure process. No source, test, task file, roadmap or Git history was changed.
