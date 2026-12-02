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

[199](../../tasks/done/199-harden-csp-provenance-and-refresh-integrated-gate_DONE.yaml)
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
which carries both the fix branch and the integration lineage. The backend gate was measured
at `5ce132aa`; the migration and frontend checks were carried from `e9d534c9`, with the
justification given in their sections. This record supersedes the earlier `e9d534c9` reading;
every other section of this review is unchanged. Raw logs are operator-local under
`.ai/tmp/199-integrated-gate/` in the candidate worktree (git-ignored); they are referenced
by filename and are not portable acceptance artifacts.

| Reference | Value |
| --- | --- |
| Integration `feat/react` | `9e4d5690d2810dc5e24483c9d6c609a0dfd35aaa` |
| Fix branch | `4962bb3da70fe408cc15cdfeedd803cc90d018f5` |
| Merge commit | `c6a0ea0f`; tree `976ca3f7e397d7bcf8e8d19cc0febcf2972e3abb` (equals the simulated merge; no conflicts) |
| Final candidate under test | `5ce132aa` — `fix(tests): name the evidence path for undecodable CSP evidence` |

`5ce132aa` changes only `tests/test_nginx_edge_listener.py`, in exactly two ways: the evidence
read failure now catches `UnicodeError` alongside `OSError` (`except (OSError, UnicodeError)`)
so undecodable evidence fails with the variable and path named, and one regression test writes
invalid UTF-8 bytes and asserts that message. Those two deltas — the handler branch and the
added test — are the only behavioural difference against `e9d534c9`; no production module,
schema, frontend source or runtime dependency is touched.

### Commands used

Host-port environment: gate project `mkobi-199` publishes DB 25434 / Redis 26381 / app 28001;
migration project `mkobi-199-mig` publishes DB 25436 / Redis 26383 / app 28003.

Backend complete gate and migration checks:

```bash
docker compose -p mkobi-199 -f docker/docker-compose.test.yml build test-app
docker compose -p mkobi-199 -f docker/docker-compose.test.yml up -d --wait --wait-timeout 240 test-db test-redis
docker compose -p mkobi-199 -f docker/docker-compose.test.yml run --rm --no-deps -e COVERAGE_FILE=/tmp/.coverage test-app pytest --cov=src/mkobi --cov-report=term-missing

docker compose -p mkobi-199-mig -f docker/docker-compose.test.yml run --rm test-migrate
docker compose -p mkobi-199-mig -f docker/docker-compose.test.yml run --rm test-migrate alembic check
```

Frontend, from the repository root:

```bash
npm --prefix frontend ci --no-audit --no-fund
npm --prefix frontend run test -- --coverage.reportsDirectory=<dir> --reporter=default --reporter=json --outputFile.json=<file>
npm --prefix frontend run lint
npm --prefix frontend run build -- --outDir <dir>
```

Host checks, with `UV_PROJECT_ENVIRONMENT=C:\py_dev\mkobi\.venv`:

```bash
uv run --no-sync pytest -q --no-cov tests/test_makefile_dev_env_guard.py tests/test_makefile_test_shadow.py
uv run --no-sync pytest -q --no-cov tests/test_nginx_edge_listener.py -rs
```

### Backend complete covered gate — failed

`backend-gate.log`, serial, coverage enabled, project `mkobi-199`, measured at `5ce132aa`:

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

### Migration validation — passed, measured at `e9d534c9`

`migration-check.log`, isolated project `mkobi-199-mig`: `alembic upgrade head` applied
`000000000000 → 1 → 2 → 3 → 5`, exit 0; `alembic check` printed
"No new upgrade operations detected.", exit 0. The log was produced at `e9d534c9`, and the
migration inputs are identical at `5ce132aa`, whose only change is the Python nginx test
module, so the result carries over to the final candidate. Teardown removed only this
project's containers, volumes and network.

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

The image and host rows below were measured on `5ce132aa`; the host runs used Python 3.14.0,
pwsh 7, `UV_PROJECT_ENVIRONMENT=C:\py_dev\mkobi\.venv` and `--no-sync`.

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

Fail-closed proof, cited from the logs under `.ai/tmp/199-integrated-gate/logs/`:

| Proof | Log | Result |
| --- | --- | --- |
| Pre-fix module with `MKOBI_CSP_BASELINE_DIR` set to an absent directory | `proof-old-helper.log` | 2 skipped, exit 0 |
| Same setting with the fixed module | `proof-old-helper.log` | 2 failed, exit 1; each message names `MKOBI_CSP_BASELINE_DIR` and the evidence path |
| Checker's `img-src` branch removed | `proof-mutation.log` | 1 failed, 4 passed, 24 deselected, exit 1; `the export checker must report the removed img-src blob: allowance; got []` |

Together these show that an explicit but absent evidence directory used to pass silently and
now fails closed, and that the replacement policy test is falsifiable rather than tautological.

`5ce132aa` closes the undecodable case: evidence that cannot be decoded now fails with the
variable and the path named, and the pre-fix helper reported the raw codec error instead.

`.ai/tmp/199-integrated-gate/logs/` also retains earlier standalone runs made before
`5ce132aa`: `host-nginx-edge.log` (26 passed, 2 skipped), `host-pwsh-complement.log`
(34 passed in 49.70 s) and `matrix-*.log` (28 collected). They are kept for audit; the
canonical results are `host-checks.log` and `backend-gate.log` at the final candidate, and
none of these files was removed.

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

## Codex acceptance of task 199 and remaining merge gate

Reviewed the final delivery `55535270` on 2026-12-02. **199 accepted**, including
the explicit failed-gate reporting branch of its acceptance criteria. **TQ-01's
current integration qualification remains red; merge verdict: HOLD pending 201.**
The initial recommendation above was preliminary and does not override this
verdict. No shared branch has been merged by this review.

The tracked evidence now exists in the candidate, and its integration copy
matched SHA-256 `6ac2b79e2c3b811bd06678e2033105953d122ef127774bb701d34d8bc5925fe4`
before this reviewer appendix. Only the nginx test changes between `e9d534c9`
and `5ce132aa`; the two later commits add evidence only. The final UTF-8 error
handler, falsifiable positive/negative policy checks and original exact
provenance assertions are present. Records 107/108 add only supported status
and historical evidence; criteria are preserved. No production or migration
change appears in the delivery against input `9e4d5690`.

Independent Codex checks on the final candidate:

| Check | Result |
| --- | --- |
| Host PowerShell complement | 34 passed in 54.85 s |
| Full host nginx module | 27 passed, 2 default-provenance skips in 12.51 s; both live checks executed |
| Retained full backend log | 3,646 passed, 41 skipped, 1 deselected, 2 failed; 85.43%; exit 1, as reported |
| Source attribution | Failing audience module and migration inputs unchanged by 199; assertions expect 003 after upgrade to current head 005 |
| Branch state | `feat/react` is now `3859bcad`; 199 is based on `9e4d5690`, excluding task 198's source and test changes |
| Simulated latest combination | `17e8a80bfaf3bea12d077d16aadc86b2ea597912`, no conflicts before planning updates |
| Isolated latest-combination focused run | 28 passed, 4 declared skips in 5.86 s; inventory CLI check exits 0 |
| Latest-combination bad explicit evidence path | Both provenance cases fail, exit 1, naming variable and path as required |

The two newer integration commits introduce the scalar config-read
consolidation and two tests. No fresh complete-gate verdict is transferred
to that newer source. The 199 migration/frontend evidence can cover its
test-only/doc-only successors where inputs are unchanged; it cannot qualify
later changed backend source by assertion.

**Architecture decision for [201](../../tasks/done/201-isolate-audience-migration-revision-and-qualify-current-gate_DONE.yaml):**
make the audience-index rehearsal target its named revision 003 from parent
002, retaining exact version, index, rollback and refusal assertions. Do not
merely change the expected value to the evolving head; that retains coupling
to unrelated future migrations. Check the entire latest migration chain and
ORM drift separately through the existing full-head validation. The official
[Alembic upgrade API](https://alembic.sqlalchemy.org/en/latest/api/commands.html#alembic.command.upgrade)
supports a specific revision target; its
[script-directory API](https://alembic.sqlalchemy.org/en/latest/api/script.html)
provides the actual current head for the separate full-chain check (retrieved
through Context7 during this review).

201 is ready for DeepSeek with 199 accepted; it must combine the latest pinned
integration and accepted candidate without resetting shared branches. Codex
reviews the fixed tests and complete-gate result immediately afterward and
then gives the merge verdict. This is a concrete implementation prerequisite,
not an external blocker or an action waiting for the user to trigger validation.
Parallel architecture/performance task 200 remains with its existing owner.

Reviewer logs are retained under `.ai/tmp/codex-201-review/` for the isolated
latest-combination probe, and `codex-host-pwsh.log` / `codex-host-edge.log` under
the candidate's `.ai/tmp/199-integrated-gate/`. All review containers are removed;
the candidate worktree is preserved for its owner and the next implementation.

## Qualified combined candidate (task 201)

Recorded 2026-12-02 for
[201](../../tasks/done/201-isolate-audience-migration-revision-and-qualify-current-gate_DONE.yaml).
The failed combined result recorded in the task-199 sections above is **historical** from
here on: it describes `5ce132aa` before the audience rehearsal was decoupled from the
evolving global head, and nothing in it is rewritten or withdrawn. This section supersedes
its verdict for the combined source measured below. **The combined candidate `97ddbede`
passes the complete covered backend gate**, which satisfies the condition the task-199 HOLD
was waiting on. This record states the qualification result only; the merge decision remains
with Codex. No shared branch was merged by this record, and it claims no hosted or CI
acceptance.

| Reference | Verified value |
| --- | --- |
| Integration `feat/react` | `3859bcad30dc8552a127d72ff8ad8572ba1ef842` (includes task 198's scalar projection) |
| Accepted candidate `codex/199-integrated-gate` | `55535270fcb45da89bf018f574e9c03df90bde9d` |
| Merge commit / tree | `e5adb72d` / `17e8a80b` |
| Fix commit / tree | `97ddbede` / `45792d1d` |

The pin above is the source the candidate was built from. `feat/react` has since advanced to
`a441e6a1` — `docs(plan): accept task 199 and scope migration gate repair` — and
`git diff --name-status 3859bcad..a441e6a1` shows it touches only `.ai/plans/*` and
`.ai/tasks/*`, so the source qualification is unaffected. The merge verdict must be recorded
against the current tip `a441e6a1`, not against the pin.

### The change, and why the failure is not integration's

Five `_upgrade(migration, "head")` targets in
`tests/dashboard_packages/test_audience_index_migration.py` became
`_upgrade(migration, _REVISION)`, so the rehearsal climbs to its own revision
`000000000003` from parent `000000000002` instead of whatever the global head happens to
be. The "current head" test was renamed to `…links_to_its_parent…`, which is what it
actually asserts, and one docstring was corrected. Every assertion was kept: the upgrade
path still asserts `await _version(engine) == _REVISION`, and both refusal paths still
require `version == _PARENT` together with the absent or INVALID index state. No fixture,
`alembic/` or `src/` file changed, and no xfail, skip or deselection was introduced. The
commit touches one file, seven insertions and seven deletions.

The audience test was byte-identical to its state at integration `9e4d5690` before the fix:
`git diff 9e4d5690..e5adb72d -- tests/dashboard_packages/test_audience_index_migration.py`
is empty. Neither input touched it; the expectation simply went stale when the migration head
advanced to `000000000005`, which is why the module failed at the merge commit and at
`9e4d5690` alike.

### Measured results at `97ddbede`

Isolated PostgreSQL, owned project `mkobi-201` (ports 25440 / 26390 / 28010):

| Check | Result |
| --- | --- |
| Audience module, six tests (`postfix-final-97ddbede.log`) | 6 passed in 6.20 s, exit 0 |
| Observed revision sequence (`postfix-audience-sequence.log`) | `002 → 003 → 002 → 003`; both refusal paths keep `version == _PARENT` and the absent/INVALID index state |
| Pre-fix reproduction at `e5adb72d` (`prefix-audience-module.log`) | 2 failed, 4 passed in 6.50 s, exit 1; the same two test ids; `assert '000000000005' == '000000000003'` |
| Related modules `tests/test_migration_index_policy.py`, `tests/test_migration_lock.py`, `tests/test_dashboard_deletion_retention.py` (`related-migration-tests.log`) | 17 passed in 11.17 s, exit 0 |
| `ruff check` on the edited test (`lint.log`) | "All checks passed!", exit 0 |

### Latest head and drift, on a separate owned database

Project `mkobi-201-mig` (ports 25441 / 26391 / 28011), fresh database,
`migration-check.log`:

| Measure | Result |
| --- | --- |
| `alembic heads` | `000000000005 (head)` |
| `alembic upgrade head` path | `000000000000 → 1 → 2 → 3 → 5`, exit 0 |
| `alembic_version.version_num` | `000000000005` |
| `alembic check` | "No new upgrade operations detected.", exit 0 |

The whole chain and ORM drift are still validated against the real head, while the module
no longer couples to it: no literal `005` is hard-coded in the test. The numbering gap is
intentional: revision `000000000004` was superseded by `9e4d5690` ("harden the cascade
migration and pin the new head"), which is why the chain steps from `000000000003` straight
to `000000000005`.

### Complete serial covered backend gate — passed

`backend-gate.log`, serial, coverage enabled, project `mkobi-201-gate` (ports
25441 / 26391 / 28011), image `mkobi-201-gate-test-app` built from the candidate:

| Measure | Result |
| --- | --- |
| Tests | 3,650 passed, 41 skipped, 1 deselected, 0 failed |
| Coverage | 85.45% |
| pytest time | 1794.66 s (29:54) |
| Launcher time | 1811.1 s |
| Exit code | 0 |

The 41 skips are the declared set and were not widened: 34 pwsh-gated cases that remain
host-only by design, 5 Docker-gated live checks and 2 CSP provenance halves. Scoped
teardown removed only this project's containers, volumes and network; no other stack and
no operator database was touched.

### Reused task-199 results

These were not measured again. They carry over to `97ddbede` because their inputs are
byte-identical to the task-199 candidate, and the proofs are empty diffs:

| Area | Proof | Inherited result |
| --- | --- | --- |
| Frontend | `git diff e9d534c9..97ddbede -- frontend/` empty | 94 files, 1,841 tests; coverage 88.23 / 82.17 / 88.79 / 90.74; lint 49.0 s; build 25.1 s |
| Host checks | `git diff 5ce132aa..97ddbede -- Makefile.ps1 tests/test_makefile_dev_env_guard.py tests/test_makefile_test_shadow.py tests/test_nginx_edge_listener.py docker/` empty | PowerShell complement 34 passed in 96.55 s; host nginx 27 passed, 2 skipped in 5.01 s with both live checks executed |

### Disclosed pre-existing condition

`ruff format --check` with the pinned ruff 0.15.17 (`uv.lock`) and
`[tool.ruff.format] preview = true` reports seven hunks on the edited file
(`format-work.log`, `hunks-work.txt`). The identical seven hunks are reported for the
pre-fix blob at `e5adb72d`, and the same command over the tracked tree reports 291 files
that would be reformatted. Black is the project formatter and `ruff format` is not a gate,
so this is recorded as a pre-existing, repo-wide condition — not as a defect introduced by
this change.

### Isolation and retained logs

| Project | Host ports (DB / Redis / app) | Purpose |
| --- | --- | --- |
| `mkobi-201` | 25440 / 26390 / 28010 | audience module and pre-fix reproduction |
| `mkobi-201-mig` | 25441 / 26391 / 28011 | latest head and drift |
| `mkobi-201-gate` | 25441 / 26391 / 28011 | complete covered gate |

`mkobi-201-mig` and `mkobi-201-gate` reused the same free port triple because the runs were
sequential. The retained `migration-check.log` carries no `ps` or port line, so the ports
cannot distinguish the two runs; the project names and project-scoped volumes do.

Raw logs are operator-local under the candidate's `.ai/tmp/201-migration-gate/` and
git-ignored; they are referenced by filename and are not portable acceptance artifacts:
`backend-gate.log`, `migration-check.log`, `postfix-final-97ddbede.log`,
`postfix-audience-module.log`, `postfix-audience-sequence.log`,
`prefix-audience-module.log`, `related-migration-tests.log`, `lint.log`,
`format-work.log`, `format-head.log`, `hunks-work.txt`, `hunks-head.txt`.

### Where this record lives

The task-199 sections are identical in both copies. The task-201 section is recorded only in
the candidate copy; the copy committed on `feat/react` (`a441e6a1`, blob `a783e5ce`) ends
with the task-199 sections, and the integration checkout carries this section as a
working-tree change. No whole-file equality between the two copies is claimed.

### Open items

- `TQ-03` still needs the CI runner/PR inputs and paired samples; this record does not
  close that hosted gate.
- `FE-RECHECK-001` instrumentation is still open.
- 34 pwsh-gated cases remain host-only; inside the container they are declared skips, not
  failures.
- The ruff-format condition above stays open as repo-wide formatting cleanup, outside this
  task's scope.

This record claims no hosted or CI acceptance.

## Codex acceptance of task 201 and final merge verdict

Reviewed delivery `3bbe1f75` against integration `a441e6a1` on 2026-12-02.
**201 accepted; TQ-01 accepted on qualified source `97ddbede`; merge APPROVED.**
This supersedes the earlier HOLD verdict, not the historical red measurements.
The shared integration branch is not merged yet and is not claimed to have
executed the qualified code before integration.

Codex independently ran the six audience cases and the existing migration
policy, lock and retention modules on a new owned PostgreSQL/Redis project:
**23 passed in 15.91 s**. The run used candidate `3bbe1f75`, whose runtime/test
inputs match `97ddbede`, image
`sha256:0df3afa214a9a3db0b71b91740379d10bce89f466c6cd42e0e6873e872167936`,
project `mkobi-codex201-review`, ports 25449/26399/28019 and existing test limits.
Raw commands/logs are in `.ai/tmp/codex-201-independent.py` and
`.ai/tmp/codex-201-independent/`; owned services, volumes and network were removed.
Other stacks, including the parallel task-200 project, were untouched.

The full gate log confirms **3,650 passed / 41 skipped / 1 deselected / zero
failures**, **85.45%** coverage and **exit 0** at `97ddbede`. Codex inspected
that log rather than repeating the 29m54s complete gate. Source review confirms
the five named-revision targets, unchanged behavioral assertions and no added
skip/xfail. The complete-head/drift record remains independent and green at
005. The frontend and host input comparisons used to carry 199 evidence are
empty; the two documentation successors do not change measured source inputs.

### Integration resolution and operational state

The delivery's claim that merging against `a441e6a1` has no conflicts is
incorrect. `git merge-tree --write-tree --name-only feat/react
codex/201-qualified-gate` reports exactly two documentation conflicts:

- `.ai/plans/codex/75-clean-checkout-gate-merge-review.md` (add/add);
- `.ai/plans/codex/theiss-roadmap.md` (content).

There is no production, migration, test or dependency conflict. The reviewed
integration-only commit is planning metadata; qualification of the source is
unaffected. The current integration copies of these two documents now retain
the complete 199 and 201 evidence, historical failures and this final acceptance.
At the reviewed tips, preserve those reconciled integration versions for the
two conflicted documents; do not replace the entire checkout or discard the
qualified migration-test fix. The ledger merges automatically and its current
summary has also been updated. Recheck tips if a different source commit lands.

A normal merge was attempted only in an owned disposable review worktree.
Automatic approval review rejected the operation because it requires approval
while this session's approval policy is Never. No merge process started, no
shared branch was merged, and the clean disposable worktree was removed.
The remaining integration action belongs to a permitted Git operator; it is
not a new coding task or a failed test gate.

No additional implementation task is justified by the duplicate historical
assertions or non-gated formatter differences. Parallel task 200 remains with
its existing owner. TQ-03 still waits for the confirmed runner/PR inputs and
subsequent paired samples; FE-RECHECK-001 remains a separate deferred measurement.

### Authorized Codex merge task

The user explicitly requested a Codex merge task after this acceptance.
[202](../../tasks/done/202-merge-qualified-test-gate-into-feat-react_DONE.yaml) owns the
local `codex/201-qualified-gate` to `feat/react` merge, the two documentation
resolutions and integration-status updates. The source is approved at
`3bbe1f75`; qualified runtime/test inputs are `97ddbede`. It is blocked only by
the execution session's Git permission, not by a new product decision or test
implementation. Reuse accepted gate evidence when merge inputs remain identical;
new tests are warranted only by changed inputs or an actual concern. No push,
deployment or branch deletion is authorized.

## Integration record (task 202)

Completed 2026-12-02. The approved qualified branch is integrated into `feat/react` as a normal
non-fast-forward merge commit. This section records the integration itself; it does not re-decide
tasks 199 or 201 and it rewrites no earlier measurement above.

| Reference | Value |
| --- | --- |
| Merge commit | `0a995c93b730d650d4f095a1fc165945e9cd134f` — `Merge qualified test gate (199, 201) into feat/react` |
| First parent (target `feat/react`) | `3982a27573698484b3a06af60036ab5bbfeacb71` |
| Second parent (source `codex/201-qualified-gate`) | `3bbe1f75bf6b76850bd22f980a718001f699d213` |
| Reviewed target tip | `1f05e166`, advanced to `3982a275` |
| Qualified runtime/test revision | `97ddbede` |
| Ancestors of the merge | `3bbe1f75`, `4962bb3d` (fix tip), `3859bcad`, `1f05e166`, `3982a275`, `97ddbede` |

`git merge-base --is-ancestor` returns success for every revision in the ancestry row, so the
fix branch, the qualified candidate, the reviewed target and the advanced target are all
reachable from `0a995c93`; both histories are preserved rather than flattened.

### Target delta before integration

The reviewed target tip was `1f05e166`. The target then advanced to `3982a275` through three
planning-only commits — `dbf8a17d`, `a3755527` and `3982a275` — whose file list covers only
`.ai/plans`, `.ai/research` and `.ai/tasks`. No runtime, test, migration, dependency or tooling
input changed in that delta, so it did not invalidate the qualified source.

### Conflict resolutions

Exactly the two conflicts predicted by the task-201 acceptance appeared, plus one automatic
merge:

| Path | Kind | Resolution |
| --- | --- | --- |
| `.ai/plans/codex/75-clean-checkout-gate-merge-review.md` | add/add | Kept the newer reconciled target content |
| `.ai/plans/codex/theiss-roadmap.md` | content | Kept the newer reconciled target content |
| `.ai/plans/43-test-improvement-execution.md` | automatic | Retained both the 2026-12-02 review paragraph and the refreshed `56385857` / `0aa17c69` rows (3,592 / 85.33 / 1,840) |

Both resolutions keep the target version because at those tips it already contained all candidate
evidence, the Codex acceptance sections and the current task links. Nothing from the candidate
side was discarded: the qualified migration-test fix and the 199 hardening are present through
the source parent, and the review copy now carries the full 199/201 record. No whole-merge
ours/theirs preference was applied and no other path conflicted.

### Input equality against the qualified revision

```bash
git diff --stat 97ddbede..0a995c93 -- src tests alembic docker frontend pyproject.toml uv.lock Makefile.ps1 .ai/tools .ai/context AGENTS.md docs
```

The command produces no output and exits 0, so every verification input of the merged tree equals
the qualified revision. The only differences against `97ddbede` are planning and status records
(`43`, `72`, `75`, the roadmap, research 197 and 200, done 199/200/201 and todo 202, the last of
which this record commit closes).

### Focused checks on the merged tree

Run on project `mkobi-202-check`, host ports 25450 / 26395 / 28020, with an image built from the
merge commit:

| Check | Result |
| --- | --- |
| `tests/dashboard_packages/test_audience_index_migration.py`, `tests/test_agent_entry_documentation.py`, `tests/test_nginx_edge_listener.py` | 34 passed, 4 skipped in 11.59 s, exit 0 |
| `python .ai/tools/generate_api_inventory.py --check` | "API inventory is current", exit 0 |

The four skips are the two absent provenance halves and the two host-Docker live checks — the
same declared conditions recorded for the earlier candidates, not new exclusions. Scoped teardown
removed only that project's containers, volumes and network.

### Reused qualified gate and inherited evidence

Because the inputs are identical, the complete result at `97ddbede` was reused rather than
repeated:

- Complete serial covered backend gate: **3,650 passed, 41 skipped, 1 deselected, 0 failed,
  85.45% coverage, exit 0**.
- Frontend: 94 files and 1,841 tests at 88.23 / 82.17 / 88.79 / 90.74 coverage; lint and build
  green.
- Host PowerShell complement: 34 passed. Host live edge module: 27 passed, 2 skipped.

### Operational statements

Nothing was pushed and nothing was deployed. No branch was deleted and no history was rewritten;
the merge commit was not amended. The earlier approval-policy rejection recorded above remains
part of the history of this work — it is not a live blocker, and it did not change the approved
verdict or any measured result.
