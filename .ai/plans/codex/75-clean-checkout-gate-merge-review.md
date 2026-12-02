# Clean-checkout gate branch review

Reviewed 2026-12-02. This record concerns test infrastructure integration, not
qualification of the parallel owner's import architecture or performance work.

## Decision

**Recommend merging `fix/clean-checkout-gate` into `feat/react`.** No required
production or architectural correction was found in the branch. Do not replace
the integration checkout with the older branch, and do not claim the old full
suite qualifies the newer integration source. No branch was merged by this review.

| Reference | Verified value |
| --- | --- |
| Integration HEAD | `9e4d5690d2810dc5e24483c9d6c609a0dfd35aaa` |
| Fix HEAD | `4962bb3da70fe408cc15cdfeedd803cc90d018f5` |
| Common ancestor | `d2de8fcc449c0bca4b9455359dec217f2521072e` |
| Divergence | 21 integration-only commits; 4 fix-only commits |
| Simulated merge tree | `976ca3f7e397d7bcf8e8d19cc0febcf2972e3abb`; no conflicts |

The current integration branch includes bounded graph/dashboard metadata reads,
the managed legacy-query refusal, dashboard deletion/processing-log retention
and a newer migration head. These must remain intact. The fix changes tests,
the API inventory generator/command and documentation; it changes no production
service, schema, storage writer, processing policy or runtime dependency.

The EOL normalization is already present on `feat/react` as `0a7b3dfa`; the two
tips' PDF-plan test bytes compare equal. Its separate fix-branch commit therefore
requires no second frontend edit. Normal integration preserves both histories.

## Architecture and test quality

- A tracked, callable inventory generator replaces an ignored manual script and
  derives operations from the actual application. This supports API parity and
  avoids a second application registry. The added package-catalog record is real.
- Missing historical browser recordings are optional provenance, not evidence
  that the current nginx policy is broken. Current template assertions and both
  real nginx entrypoint checks survive; the branch does not change CSP itself.
- Two non-blocking follow-ups are real: an explicitly configured invalid
  `MKOBI_CSP_BASELINE_DIR` silently skips verification, and
  `test_baseline_policy_has_no_image_blob` checks a fixed literal rather than a
  load-bearing behavior. Neither changes application security enforcement.
- No caching, higher timeout, relaxed coverage floor, index removal or business
  behavior change is introduced. Generator typing/formatting cleanup alone does
  not justify holding this repair or opening a broad refactor.

## Independent evidence

Codex generated a read-only snapshot of the simulated merged tree and used the
existing test image `sha256:606d09e8296ac7e697c8592473eaebb430a8a7ff49d8ba5ef2320346d37f656f`.
No database or Redis connection was required, and no existing stack was changed.

| Check | Result |
| --- | --- |
| Agent-entry/inventory and nginx modules, isolated Linux container | 13 passed, 4 skipped: 2 absent historical recordings, 2 host-Docker live checks |
| Entire nginx module on Windows host | 12 passed, 2 absent-provenance skips; both live entrypoint checks executed |
| Generator CLI against merged source and inventory | `--check` exits 0 with the documented test environment |
| Deliberately nonexistent explicit evidence directory | 2 skipped, exit 0; confirms fail-open test configuration |
| PowerShell syntax | 0 parser errors |
| Ruff on generator and the two affected test modules | Clean |
| Branch diff whitespace | Clean |
| Owned review-container inventory after execution | Empty |

The independent container run mounts the merged tree read-only at `/review`,
uses the image's Python dependencies, `HOME=/tmp`, `ENV=test`, a synthetic JWT
secret, a temporary writable directory and no network. Pytest runs the two named
modules with coverage disabled; this is focused integration validation, not a
replacement for the complete covered gate. Host nginx checks use the same
merged snapshot without the repository conftest and execute real Docker nginx.

Codex also inspected the retained fix-branch logs: backend **3,592 passed,
41 skipped, 1 deselected**, coverage **85.33%**, exit 0; frontend log coverage
**88.23 / 82.17 / 88.79 / 90.74**, exit 0. The branch's full report at
`4962bb3d:.ai/plans/codex/74-test-baseline-refresh.md` attributes its backend to
`56385857` and frontend to `0aa17c69`. Those are historical candidate results;
the 21 newer integration commits prevent carrying them to `9e4d5690` or the
simulated merge as a fresh full-suite verdict. This review did not repeat either
complete suite or validate the newer retention migration through this branch.

Local reproduction and logs: `.ai/tmp/codex-199-merge-review.py` and
`.ai/tmp/codex-199-merge-review/` (ignored, not portable acceptance artifacts).
The tables above preserve the actual result; future evidence must record the
then-current candidate rather than treating this temporary tree as a branch.

## Next work and boundaries

[199](../../tasks/todo/199-harden-csp-provenance-and-refresh-integrated-gate.yaml)
is ready for DeepSeek: harden explicit provenance configuration, replace the
tautology with a falsifiable policy check, reconcile 107/108 from existing
evidence, and record the complete gate once on an attributable candidate that
contains both current integration and the fix. Codex owns final review.

Keep the default missing historical recordings optional; do not manufacture
browser provenance or commit private ignored files. No broad test architecture
rewrite, worker-default change, PowerShell image installation or repeated
benchmark is needed. The managed-interaction phase instrumentation remains an
open investigation, not an observed failure of its 80-second test budget.
TQ-03 still needs CI-maintainer runner/PR inputs and subsequent paired samples;
neither merging this branch nor finishing 199 closes that hosted gate.

The Theiss functional milestones remain 16/16 accepted on their recorded
baselines. Parallel architecture/performance plans and dirty files were preserved.

## Integrated-gate evidence (task 199)

Final record, 2026-12-02, on candidate `5ce132aa` (branch `codex/199-integrated-gate`),
which carries both the fix branch and the integration lineage. This is the complete gate
measured on the final candidate and it supersedes the earlier `e9d534c9` reading; every
other section of this review is unchanged. Raw logs are operator-local under
`.ai/tmp/199-integrated-gate/` in the candidate worktree (git-ignored); they are referenced
by filename and are not portable acceptance artifacts.

| Reference | Value |
| --- | --- |
| Integration `feat/react` | `9e4d5690d2810dc5e24483c9d6c609a0dfd35aaa` |
| Fix branch | `4962bb3da70fe408cc15cdfeedd803cc90d018f5` |
| Merge commit | `c6a0ea0f`; tree `976ca3f7e397d7bcf8e8d19cc0febcf2972e3abb` (equals the simulated merge; no conflicts) |
| Final candidate under test | `5ce132aa` — `fix(tests): name the evidence path for undecodable CSP evidence` |

`5ce132aa` changes only `tests/test_nginx_edge_listener.py`: recorded evidence that cannot be
decoded now fails with the variable and path named, and one regression test covers it. It
touches no production module, schema, frontend source or runtime dependency, so the single
extra test is the only behavioural difference against `e9d534c9`.

### Backend complete covered gate — failed

`backend-gate.log`, serial, coverage enabled, project `mkobi-199`:

| Measure | Result |
| --- | --- |
| Tests | 3,646 passed, 41 skipped, 1 deselected, 2 failed |
| Coverage | 85.43% |
| pytest time | 1628.47 s (27:08) |
| Launcher time | 1642.6 s |
| Exit code | 1 |

Earlier reading, for comparison only: the `e9d534c9` run had the same two failures with
3,645 passed and one fewer test.

Both failures are in `tests/dashboard_packages/test_audience_index_migration.py`:
`test_upgrade_creates_a_valid_index_and_downgrade_removes_it` (line 247) and
`test_upgrade_is_a_no_op_when_the_valid_index_already_exists` (line 285). Each fails on
`assert await _version(engine) == _REVISION` with `'000000000005' == '000000000003'`.

Attribution (`attribution-9e4d5690-audience-migration.log`): the unmodified integration
revision `9e4d5690` fails the same module identically, 2 failed and 4 passed in 7.19 s.
`git diff --stat 9e4d5690..e9d534c9 -- tests/dashboard_packages/test_audience_index_migration.py alembic/`
is empty. The test was last changed by `93914b79`; `9e4d5690` moved the head to
`000000000005` without updating it. This is an inherited integration-branch defect, not a
task-199 regression. The combined gate is therefore **not green**, and the failed
criterion is recorded here exactly as observed.

### Migration validation — passed

`migration-check.log`, isolated project `mkobi-199-mig`: `alembic upgrade head` applied
`000000000000 → 1 → 2 → 3 → 5`, exit 0; `alembic check` printed
"No new upgrade operations detected.", exit 0. The migration inputs are identical at
`5ce132aa`, whose only change is a test module. Teardown removed only this project's
containers, volumes and network.

### Frontend — passed, measured at `e9d534c9`

The frontend inputs of `5ce132aa` are byte-identical to those of `e9d534c9`, because that
commit changes only the Python nginx test module; the result below therefore carries over to
the final candidate without a re-run.

| Check | Result |
| --- | --- |
| Covered Vitest (`frontend-test.log`) | 94 files, 1,841 tests passed, 184.66 s, exit 0 |
| Coverage | statements 88.23%, branches 82.17%, functions 88.79%, lines 90.74% (floors 42 / 47 / 31 / 42) |
| ESLint (`frontend-lint.log`) | exit 0, 49.0 s |
| Production build (`frontend-build.log`) | `tsc -b && vite build`, exit 0, 25.1 s (Vite 7.33 s) |
| Slowest interaction | "loads candidates beyond 200 …", 27.99 s against its 80 s budget |

There is no separate `typecheck` script; `tsc -b` runs inside `build`.

### Focused and host validation — passed

Measured on `5ce132aa`; the host runs used Python 3.14.0, pwsh 7,
`UV_PROJECT_ENVIRONMENT=C:\py_dev\mkobi\.venv` and `--no-sync`.

| Check | Result |
| --- | --- |
| nginx and agent-entry modules in the test image (`mkobi-199u`) | 28 passed, 4 skipped, 3.95 s; the 4 skips are the two absent operator-local provenance halves and the two host-Docker live checks |
| Host PowerShell complement, `test_makefile_dev_env_guard.py` and `test_makefile_test_shadow.py` (`host-checks.log`) | 34 passed, 96.55 s, exit 0 |
| Host edge module `test_nginx_edge_listener.py` (`host-checks.log`) | 27 passed, 2 skipped, 5.01 s, exit 0; both live entrypoint checks executed |
| `.\Makefile.ps1 api-inventory -Check` | exit 0, recorded on `e9d534c9`; the generator is untouched by the later test-only commit |

Provenance matrix, 8 fixture cases, logs under `.ai/tmp/199-integrated-gate/logs/`:
unset with absent evidence skips at exit 0; a valid directory yields 2 passed; an
empty or whitespace override, nonexistent directory, file-as-directory, missing file,
malformed JSON and wrong-content JSON each yield a nonzero pytest verdict naming the
variable and path; the unreadable file is covered by a monkeypatched unit test.

Fail-closed proof: the pre-fix helper with an explicit missing directory produced
1 passed and 2 skipped at exit 0. The same module plus only the new regression test
failed with `NameError` at exit 1. A valid-directory control passed. Deleting the
checker's `img-src` rule made the new policy test fail.

`5ce132aa` closes the undecodable case: evidence that cannot be decoded now fails with the
variable and the path named, and the pre-fix helper reported the raw codec error instead.

### Isolation and ownership

| Project | Host ports (DB / Redis / app) |
| --- | --- |
| Gate `mkobi-199` | 25434 / 26381 / 28001 |
| Migration `mkobi-199-mig` | 25436 / 26383 / 28003 |
| Attribution `mkobi-199-repro` | 25435 / 26382 / 28002 |

The focused image run used its own project, `mkobi-199u`. Every run tore down its own
containers, project-scoped volumes and network; the operator's development and test
databases were never used or migrated. Test image `mkobi-test-test-app` /
`mkobi-199-test-app`
`sha256:606d09e8296ac7e697c8592473eaebb430a8a7ff49d8ba5ef2320346d37f656f`.

### Open items

- The two inherited audience-migration failures block a green combined gate. A
  minimal, Codex-scoped correction is to assert against the actual Alembic head
  (`ScriptDirectory.from_config(config).get_current_head()`) or that the audience
  revision is applied, rather than pinning `_REVISION`. Task 199 does not authorize
  that edit.
- The 41 skips at the final candidate are 34 pwsh-gated cases that remain host-only by
  design, 5 Docker-gated live checks and 2 provenance halves that skip only when the
  evidence is genuinely absent and the variable is unset.
- `TQ-03` still needs the CI-maintainer runner/PR inputs and paired samples;
  `FE-RECHECK-001` instrumentation is still open.

This record claims no hosted or CI acceptance.
