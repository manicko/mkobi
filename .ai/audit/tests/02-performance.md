---
phase: 02-performance
executed: 2026-11-12
executor: test-engineer
problems-only: true
findings: 5
by-severity:
  CRITICAL: 0
  HIGH: 3
  MEDIUM: 2
  LOW: 0
---

# Phase 02 — Findings

## Summary

The serial Linux backend run collected 3,184 cases, passed 3,170 with 13 skipped and one release deselection, and reached 84.08% coverage. It took 32:59 from launch using a writable coverage path. Managed dashboard tests accounted for 63.7% of recorded case time, including 229.10 seconds in seven setups of one managed batch rehearsal. The full frontend run on `c2868c85` took 3:12 and failed on two 30-second dashboard interaction timeouts. A Windows service-free slice passed 132 cases in 15.61 seconds and a focused frontend contract passed 33 cases in 4.09 seconds. The later `a911e54b` candidate passed the full frontend recheck. [Frontend gate recheck](10-frontend-gate-recheck.md).

## Findings

### PERF-003 — The default Linux coverage target can fail after the tests pass

**Severity** — HIGH

**Zone** — “Backend coverage entry point”

**Observation** — The Linux image runs pytest from `/app` as uid 100. The directory is root-owned with mode 755. The Makefile sends the pytest cache to `/tmp` and leaves the coverage data path at its default. A one-test coverage probe passed its assertion then exited 3 because coverage could not open its SQLite data file under `/app`. The same probe with a unique writable coverage path under `/tmp` exited 0.

**Evidence** — `.ai/tmp/test-feedback-audit-2026-11-12-coverage-wiring.log` records both exits and `coverage.exceptions.DataError`. The probe suppressed the repository floor for the one-case diagnostic. The full audit command retains the 65% floor and explicitly sets `COVERAGE_FILE=/tmp/.coverage`. [Makefile coverage target](../../../Makefile.ps1:305), [test image](../../../docker/Dockerfile:169).

**Consequence** — With the current image permissions and no coverage path override, the documented `test-all` command cannot deliver a usable coverage verdict. The audit full profile exercises coverage through the workaround.

**Recommendation** — Set a writable per-run coverage data location in the covered container entry point. Keep the same source scope and 65% floor. Verify the default command, a deliberate below-floor run, artifact ownership, and the serial fallback before making the command authoritative.

### PERF-004 — Seven cases each repeat a complete managed batch rehearsal during setup

**Severity** — HIGH

**Zone** — “Managed dashboard backend integration”

**Observation** — The function-scoped `rehearsed` fixture executes a complete managed batch scenario for each case, including real login, package setup, uploads, worker processing, publication, cancellation, load, clear and cleanup. The seven setup phases total 229.10 seconds in the current covered profile, or 99.7% of the module's recorded test time.

**Evidence** — The current durations log records the seven setup phases at 27.85–36.24 seconds each. The JUnit total for the module is 229.808 seconds. A historical no-coverage prefix probe recorded 137.40 seconds for the same seven setup phases under different conditions. [Rehearsal fixture](../../../tests/dashboard_packages/test_theiss_v2_managed_batch_rehearsal.py:137), [historical profile](03-historical-gate-evidence.md).

**Consequence** — Tests that inspect distinct observations from a completed scenario repeatedly pay almost four minutes of setup in the current covered gate. The setup also dominates a whole-file focused check.

**Recommendation** — Time the scenario steps and identify assertions that read only immutable outputs. Pilot one owned rehearsal that produces immutable observations for compatible assertions, or retain one complete journey plus focused proofs for behavior that needs independent mutation. Preserve publication, cancellation, reset, reconciliation and cleanup checks. Prove standalone selection and DB ownership before promoting any fixture change.

### PERF-005 — Two managed dashboard interaction timeouts block the current full frontend verdict

**Severity** — HIGH

**Zone** — “Frontend complete coverage gate”

**Observation** — The current full frontend run completed 72 of 73 files successfully. Two cases in the paged candidate and action group hit their 30-second deadlines. Vitest exited 1 and emitted no coverage summary.

**Evidence** — `.ai/tmp/test-feedback-audit-2026-11-12-full-frontend.log` and its JSON result record both failures after the backend run finished. A two-case recheck passed at 26.827 and 24.358 seconds per test with coverage off and one worker. Both exercise a large candidate-selection workflow in [ManagedDashboardView tests](../../../frontend/src/features/dashboards/__tests__/ManagedDashboardView.test.tsx:387). The existing timeout budget is documented in [Vitest configuration](../../../frontend/vite.config.ts).

**Consequence** — The current full frontend run supplies no successful complete verdict or verified frontend coverage result. Historical successful runs establish earlier behavior under different conditions.

**Recommendation** — Compare matched covered runs with the same inventory and different bounded worker settings. Time render and interaction stages and simplify redundant setup or repeated queries while retaining the beyond-200 case, idempotent union, deselect and clear behavior. Establish repeatable full coverage before treating the frontend gate as recovered.

### PERF-001 — Historical no-coverage runs leave the complete coverage gate without a comparable baseline

**Severity** — MEDIUM

**Zone** — “Backend runtime baseline”

**Observation** — The latest documented task 059 backend runs use the no-coverage `test` command, and `test-all` enables coverage explicitly.

**Evidence** — The test entry points pass different pytest arguments. The current audit reached test execution with pytest 9.1.0, Python 3.12.15, and pytest-cov 7.1.0. [Commands](../../../Makefile.ps1), [historical evidence](03-historical-gate-evidence.md).

**Consequence** — Historical timings establish the cost of the ordinary backend full suite. Quantifying the additional cost of instrumentation requires paired same-revision comparisons.

**Recommendation** — Use the current run as the first covered baseline and obtain a matched no-coverage control when evaluating coverage overhead.

### PERF-002 — One bootstrap timeout test spends about 29 extra seconds waiting for its synthetic command

**Severity** — MEDIUM

**Zone** — “Backend subprocess timing”

**Observation** — The test's current shell command took 30.014 seconds through the real bootstrap helper. An `exec` form of the same synthetic timeout command took 1.007 seconds and produced the same typed timeout and exit 124.

**Evidence** — A single A/B probe in the running Linux test image used the actual `_owned_shell` test helper and `run_bootstrap_shell`, with `sh -c 'sleep 30'` and `sh -c 'exec sleep 30'`. The probe used no DB or Redis. The durations are consistent with a shell descendant keeping the capture pipe open after the timeout, and the process tree was not traced. [Current test](../../../tests/dashboard_packages/test_theiss_installed_release_check.py:4235).

**Consequence** — The test currently pays roughly 29 seconds of avoidable wait for an equivalent assertion at the shell deadline boundary.

**Recommendation** — Use the `exec` form only in this synthetic test input, retain the real GNU timeout path and typed-result assertions, and verify the focused case plus adjacent deadline and cleanup tests in Linux.

## Distribution

Four findings concern the Linux backend gate and one affects the Windows frontend gate. PERF-004 has the largest backend module cost. PERF-003 and PERF-005 directly affect complete coverage verdicts.

## Cross-Finding Analysis

PERF-001 and PERF-003 share a missing reliable covered baseline through the documented entry point. PERF-002, PERF-004 and PERF-005 are independent workload or stability findings.

## Roadmap

1. Repair and verify the documented covered command before relying on it in a complete gate. This addresses PERF-003.
2. Diagnose the two frontend timeouts and obtain repeatable complete frontend coverage on the exact candidate. This addresses PERF-005.
3. Apply the verified input-only timeout change and remeasure the exact test and adjacent subprocess scenarios. This closes PERF-002.
4. Use the serial covered result as the comparison for runner optimization. Obtain a matched no-coverage control if quantifying coverage overhead. This addresses PERF-001.
5. Profile the rehearsal's internal phases and test equivalent fixture ownership and coverage. This addresses PERF-004.

## Rollout Safety

Verify the repaired entry point as the non-root image user. Require the same coverage source scope, expected collection and threshold enforcement as the explicit Compose invocation. Restore the explicit writable-path command if a wrapper change breaks the verdict or artifact ownership.

## Appendices

The profile used Compose `test-app` with `--no-deps` after verifying dedicated PostgreSQL 18 and Redis 7.4. The development stack uses a separate project and network. Runtime evidence is in `.ai/tmp/test-feedback-audit-2026-11-12-coverage.log` and `.ai/tmp/test-feedback-audit-2026-11-12-coverage.xml`. The starting Git revision was `c2868c85` and the worktree already included a modified sizing CLI test. The local logs are scratch artifacts.

```powershell
docker compose -p mkobi-test -f docker/docker-compose.test.yml run --rm -T --no-deps `
  -e REDIS__DB=14 -e COVERAGE_FILE=/tmp/.coverage `
  -e MKOBI_TEST_RUN_ID=testfeedbackaudit6d3bb4a1 `
  --volume "C:/py_dev/mkobi/.ai/tmp:/audit-output" test-app pytest `
  -o cache_dir=/tmp/pytest_cache --cov=src/mkobi --cov-report=term-missing `
  --durations=100 --durations-min=0.1 `
  --junitxml=/audit-output/test-feedback-audit-2026-11-12-coverage.xml
```

The launcher stopwatch started immediately before Compose and stopped at its exit, excluding prior service health checks. The audit used Redis DB 14 after checking it was unused. One test uses a separate Redis URL with a PID-specific key that it deletes during teardown. The command above records the audit's resource identifiers. Use the [covered command example](07-execution-strategy.md#commands-available-today) for a new run.

After exit, the audit-owned test database and one-shot container were absent. The reserved Redis database retained 54 RQ job hashes and two registry keys after the suite. The engineer verified there were no remaining clients, removed those 56 audit-owned keys and verified that the reserved database was empty. Shared Redis state was left in place.

### Current serial backend profile

| Measure | Observed result |
| --- | --- |
| Launcher and pytest | 1,978.570 seconds from Compose invocation, 1,965.05 seconds inside pytest. |
| Result | Exit 0. 3,184 collected, 3,183 selected, 3,170 passed, 13 skipped, one release deselected, 41 warnings. |
| Coverage | 84.08% across 12,959 statements, with 2,063 missed. The 65% floor passed. |
| JUnit aggregate | 1,912.615 seconds for per-case setup, call and teardown combined. 1,239 managed package cases totaled 1,218.280 seconds, or 63.7%. The other 1,944 cases totaled 694.335 seconds. |
| Other pytest time | 52.435 seconds between pytest wall time and summed case durations. This includes collection, reporting and other lifecycle work. |
| Top 100 reported phases | 33 setup entries totaled 323.73 seconds, 67 call entries totaled 465.76 seconds, and no teardown entry reached the top 100. This is a ranked slice of phases. |
| Expected exclusions | Three Docker CLI checks and ten PowerShell checks skipped in the Linux test image. The installed-artifact case requires explicit release selection and operator inputs. |

| Slowest modules by summed case time | Cases | Seconds |
| --- | ---: | ---: |
| `test_theiss_v2_managed_batch_rehearsal.py` | 7 | 229.808 |
| `test_dashboard_query_calculations.py` | 104 | 145.540 |
| `test_batch_publication.py` | 24 | 134.264 |
| `test_batch_recovery.py` | 15 | 93.053 |
| `test_theiss_installed_release_check.py` | 224 | 66.360 |
| `test_theiss_measure_sources.py` | 45 | 63.978 |

The highest individual test calls were recovery busy/failure/retry (41.00 seconds), the full agent parity scenario (40.97), the synthetic bootstrap timeout (30.02) and the admin collection pagination case (20.86). The profile covers the worktree and resources described above. The historical default run used different inputs and no coverage. The time difference cannot isolate instrumentation, PostgreSQL, Redis, other I/O, or contention effects.

### Current full frontend profile

The Windows profile used Node 24.15.0, npm 11.12.1 and Vitest 4.1.7. The Poppler executables `pdfinfo`, `pdffonts` and `pdftotext` were on PATH. The backend profile had finished before this run started. The current worker settings, timeouts and coverage floors stayed in effect. Only reporter and report-path options changed.

```powershell
npm --prefix frontend run test -- --coverage.reportsDirectory=C:/py_dev/mkobi/.ai/tmp/test-feedback-audit-2026-11-12-frontend-coverage --reporter=default --reporter=json --outputFile.json=C:/py_dev/mkobi/.ai/tmp/test-feedback-audit-2026-11-12-full-frontend.json
```

| Measure | Observed result |
| --- | --- |
| Launcher and Vitest | 191.538 seconds from npm invocation, 186.12 seconds inside Vitest. |
| Result | Exit 1. 72 passed files, one failed. 1,180 passed cases, two failed. Coverage verdict unavailable. |
| Worker phase aggregates | Transform 45.66 seconds, setup 60.76, imports 699.59, tests 441.76, environment 477.58. These are sums across parallel workers. |
| Longest reported files | ManagedDashboardView 141.476 seconds, PDF inspection 70.787, ManagedDashboardFilters 26.071, PNG inspection 23.292, ManagedBatchUploadModal 20.143. |

The failed cases in `ManagedDashboardView.test.tsx` were “loads candidates beyond 200 without chart requests, then selects a late candidate and deselects an excluded valid value” and “commits the sorted complete union, repeats idempotently, permits individual deselection and clears exactly.” Both were reported as 30-second timeouts. The complete log and JSON result are in `.ai/tmp`.

The focused recheck passed both cases in 26.827 and 24.358 seconds, with 67 other cases in the file excluded by name selection. It took 76.302 seconds from invocation and 72.01 seconds inside Vitest. The union case emitted a React `act` warning. The command below changes scope, workers and coverage together, so it establishes that the two tests can pass under lighter conditions. A matched comparison is required to isolate the contribution of each change. Raw log `.ai/tmp/test-feedback-audit-2026-11-12-frontend-timeout-recheck.log`.

```powershell
npm --prefix frontend run test -- src/features/dashboards/__tests__/ManagedDashboardView.test.tsx --coverage.enabled=false --maxWorkers=1 --reporter=default -t 'loads candidates beyond 200|commits the sorted complete union'
```

### Service-free native slice

On Windows with Python 3.14.0, the engineer explicitly set the test environment, pointed PostgreSQL and Redis at loopback port 1, and set `MKOBI_TEST_REDIS_URL=redis://127.0.0.1:1/0`. The command below passed all 132 cases in 6.22 seconds inside pytest and 15.61 seconds of launcher wall time. This is one observed invocation of a proof slice. The full Windows collection and general feature-check latency have a broader scope.

```powershell
uv run --no-sync pytest -q --no-cov -o cache_dir=.ai/tmp/test-feedback-audit-fast-cache tests/test_time_utils.py tests/test_validators.py tests/test_pydantic_models.py tests/test_graph_service.py tests/test_layout_service.py
```

Local output is in `.ai/tmp/test-feedback-audit-2026-11-12-fast-native.log`. The small slice overlapped the backend coverage profile on the same host.

### Focused frontend and collection controls

The existing command `npm --prefix frontend run test -- src/shared/types/__tests__/enums.test.ts --coverage.enabled=false` passed 33 tests in 2.38 seconds inside Vitest and 4.09 seconds from invocation. This one-file check establishes the cost of a narrow frontend contract example.

A separate Linux `--collect-only` control in the same image used `--cov=src/mkobi --cov-report= -q`, a separate token and unusable service endpoints. It selected 3,183 of 3,184 cases and exited 0. Pytest reported 35.27 seconds and launcher wall time was 50.18 seconds. The main run was active, so both numbers are contended controls. The coverage banner reflects imports during collection and supplies no test coverage verdict.

### Covered command diagnostic

From `/app` in the Linux test image, the engineer ran a single service-free node with coverage and an explicitly zero floor for this diagnostic. With `COVERAGE_FILE` unset, it passed its test and exited 3 on the data-file write. With `COVERAGE_FILE=/tmp/.coverage-audit-probe`, the same command passed and exited 0. The probe flags were `-q -o cache_dir=/tmp/pytest_cache_audit_probe --cov=src/mkobi --cov-fail-under=0 --cov-report= tests/test_time_utils.py::TestTimeUtilsInit::test_init_default_timezone`. No production or runner files were edited.

### Operation-level probes

In a separate Linux interpreter in the active test image without coverage instrumentation, the median production cost-12 bcrypt hash took 238.35 ms (222.07–263.49 ms, seven samples) and verify took 240.65 ms (230.13–262.29 ms, seven samples). Clearing and rebuilding settings took a median 15.11 ms (10.34–86.38 ms, 50 samples). The main run was active during these probes. The root `test_user` fixture hashes its synthetic password on each invocation, and the global config fixture rebuilds settings at setup and teardown. These are operation costs. Quantifying aggregate savings requires fixture call counts and a matched isolated run. [Root fixtures](../../../tests/conftest.py).
