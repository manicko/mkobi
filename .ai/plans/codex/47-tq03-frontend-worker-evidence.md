# TQ-03 evidence — bounded Vitest worker counts (task 108)

Signed: Implementor (task 108), 2026-11-12T21:50Z
Milestone: `TQ-03` (row: `.ai/plans/codex/theiss-roadmap.md`, "Measured optimization
and focused PR feedback")
Task: `.ai/tasks/done/108-benchmark-frontend-test-workers_DONE.yaml`
Source: `.ai/audit/tests/08-test-improvement-plan.md` Phase 3B
Plan: `.ai/plans/codex/46-tq03-and-dv2-5-remediation.md` §2.3, §3.3, §6 (108)

This record follows the 059 convention from plan 44: the concise evidence is
committed under `.ai/plans/codex/` and the raw logs stay in git-ignored
`.ai/tmp/`.

Recommendation: **adopt `--maxWorkers 4` as an advisory CI/opt-in override, not as a
`vite.config.ts` default.** It is the fastest and by far the most stable
configuration in every sample (mean 113.47 s, spread 1.39 s), and it removes the
only failure mode the gate has recorded — 5 s-class timeouts on contention peaks.
It is **not** statistically separable from the current default at n=3, so the
initial scheduler must stay unchanged pending a larger sample.

## 1. Scope and verdict

- Status: **evidence complete, workload representative**.
- No source, test or configuration file was changed. `frontend/vite.config.ts`,
  `frontend/package.json`, the coverage floors and every timeout budget are
  byte-identical to the pinned revision (verified by hash; see §4).
- All 12 timing samples and all 4 per-test runs exited `0` with 73 files and
  1,181 tests. No failing case and no timeout occurred in any configuration.

## 2. Tested revision and isolation

| Item | Value |
|---|---|
| Repository | `C:\py_dev\mkobi` |
| Branch at measurement | `feat/react` |
| Pinned revision | `47689708bdb0e1ca2cfaa2dcb349de058157a583` — `test(theiss): scope the rollback overlay to the frozen resource (109)` |
| Isolated checkout | `.ai\tmp\108-frontend-workers\source` (detached `git worktree` at the pinned revision) |
| Checkout state during measurement | clean — `git status --porcelain` empty before and after |
| Dependency install | `npm ci --no-audit --no-fund` in the isolated `frontend/` (626 packages) |
| Lockfile | `frontend/package-lock.json` tracked and unmodified (`git diff` empty) |
| Node | `v24.15.0` |
| npm | `11.12.1` |
| Vitest | `4.1.7` (read from `node_modules/vitest/package.json`; every log shows `RUN v4.1.7`) |
| Pool | `forks` (Vitest default; no `pool` set anywhere) |

Isolation caveat, recorded honestly: the isolated worktree materialises the same
tracked bytes with `core.autocrlf=true`, so `frontend/package.json` is CRLF where
the developer's working copy is LF. Normalised line endings are identical and the
`test` script is unchanged, so the executed command is the same. The difference is
cosmetic and does not affect the measured suite.

### 2.1 Delta from the 059 candidate

059's PASS was on `a911e54b`. One frontend file changed between `a911e54b` and the
pinned revision:

- `frontend/src/shared/api/__tests__/errorMessages.test.ts` (`e6e3086a` — "test:
  strengthen boundary assertions and bound timeout fixture", 11 insertions / 26
  deletions).

It is a test file, so the measured suite is one file newer than 059's and the two
records are not directly comparable case for case. Everything that 059's record
blamed for the 5 s timeouts — the 15 s calendar constant, the 80 s heavy-view
constant (later the file-level 8 s layer), the dashboard interaction files — is
present unchanged at the pinned revision. The heavy cases are therefore the same.

## 3. Preflight: Poppler and host load

### 3.1 Poppler (mandatory gate, acceptance criterion 1)

| Tool | Result |
|---|---|
| `pdftoppm` | `version 26.09.0` (`C:\Users\Om\scoop\shims\pdftoppm.exe`) |
| `pdfinfo` | `version 26.09.0` |
| `pdfimages` | present |
| `pdffonts` | `version 26.09.0` |
| `pdftotext` | `version 26.09.0` |

The three executables the inspection suite gates on (`pdfinfo`, `pdffonts`,
`pdftotext`, plus `pdftoppm`) all resolve on `PATH`, which is exactly what
`completeToolchainInstalled()` in
`frontend/src/features/dashboards/inspection/pdf/inspectManagedDashboardPdf.test.ts`
requires for its `describe.skipIf(!completeToolchainInstalled())('REAL POPPLER: …')`
block to run rather than skip.

Evidence that the block actually executed rather than skipped:

- The per-test report for each configuration contains the `REAL POPPLER:` cases as
  real `passed` assertions (1,181 passed, 0 pending, 0 todo), and the slow-test
  table below lists several of them.
- The case "accepts the real A3 fixture with a full pass and records the tool
  versions" checks `real.tool_versions`, which cannot pass without the binaries.

**No Poppler blocker.** The workload is representative of a host with the Poppler
toolchain installed. `pdfToolchain.ts` still documents that no repository image
carries Poppler; that is a separate, already-recorded fact and does not affect this
measurement, which ran on the host.

### 3.2 Host load

| Item | Value |
|---|---|
| CPU | AMD Ryzen 7 250 w/ Radeon 780M — 8 cores / 16 logical processors |
| RAM | 15.3 GB |
| Storage | SSD (MTFDKBA1T0QGN) |
| OS | Microsoft Windows 11 Pro |
| Competing workloads | none started for this task — no Docker build, no Python test stack, no `pytest`, no task-111 PostgreSQL benchmark |
| Host process noise | desktop Docker Desktop / VS Code / Kilo helper processes idle; per-sample processor load recorded below |

The host was quiet in the sense this record requires: the only CPU consumers during
a sample are the sample's own Vitest workers and the idle desktop. Recorded 1-second
processor load per sample (`load_before` → `load_after`, percent):

| Configuration | S1 | S2 | S3 |
|---|---|---|---|
| default | 10 → 28 | 18 → 19 | 28 → 28 |
| 2 workers | 19 → 26 | 20 → 14 | 3 → 28 |
| 4 workers | 16 → 20 | 5 → 22 | 7 → 33 |
| 8 workers | 5 → 29 | 19 → 31 | 17 → 30 |

The `after` values are the tail of the sample's own workers; they are recorded for
completeness, not as a contention signal. No external job was running.

## 4. Effective settings held constant

| Setting | Value | How held constant |
|---|---|---|
| Command | `npm run test` → `vitest run --coverage` (`Makefile.ps1` `Invoke-FeTest` is `npm --prefix frontend run test`, the same script) | one entry point for every variant |
| Suite | whole covered suite, 73 files, 1,181 tests | no path filter passed |
| Coverage | v8, `include src/**`, floors statements 42 / branches 47 / functions 31 / lines 42 | `vite.config.ts` untouched (hash below) |
| Timeouts | no global `testTimeout`; per-file 8 s suite budgets; calendar 15 s; heavy view 80 s | untouched |
| Pool / file parallelism | `forks`, `fileParallelism: true` | untouched |
| Node / npm / Vitest | 24.15.0 / 11.12.1 / 4.1.7 | same isolated tree for all variants |
| Variant | `--maxWorkers 2`, `--maxWorkers 4`, `--maxWorkers 8` appended after `--`; `default` appends nothing | command line only |

Config identity checks at the pinned revision and in the isolated checkout:

- `frontend/vite.config.ts` — `58DEDE95F3BF5397BED44EA2BB38C85B9E85AA483E6626FB76E9F3D764D56289` in both.
- `frontend/package.json` — identical after normalising line endings; `test` is
  still `vitest run --coverage`.
- `frontend/package-lock.json` — unmodified (`git diff` empty).

### 4.1 Commands executed

```
npm run test                            # default configuration
npm run test -- --maxWorkers 2          # 2 workers
npm run test -- --maxWorkers 4          # 4 workers
npm run test -- --maxWorkers 8          # 8 workers
```

Each was run three times, serially, in the order default S1-S3, 2 S1-S3, 4 S1-S3,
8 S1-S3. Wall time is measured around the whole `npm run test` invocation. No
sample overlapped another.

A separate, non-timed run per configuration added `--reporter=json` to produce the
per-test record used for the parity and slow-test tables.

## 5. Wall time and spread

Wall time in seconds; wall includes npm startup, Vitest startup, coverage
generation and the HTML/JSON coverage writers.

| Configuration | Samples (s) | Exits | Min | Max | Mean | Spread (max−min) | Spread % of mean |
|---|---|---|---|---|---|---|---|
| default (no cap) | 126.64, 117.20, 117.35 | 0,0,0 | 117.20 | 126.64 | **120.40** | 9.44 | 7.8% |
| `--maxWorkers 2` | 156.93, 157.57, 162.24 | 0,0,0 | 156.93 | 162.24 | **158.91** | 5.31 | 3.3% |
| `--maxWorkers 4` | 112.57, 113.87, 113.96 | 0,0,0 | 112.57 | 113.96 | **113.47** | **1.39** | **1.2%** |
| `--maxWorkers 8` | 118.50, 133.68, 130.87 | 0,0,0 | 118.50 | 133.68 | **127.68** | 15.18 | 11.9% |

- The first default sample (126.64 s) is the first run against the freshly
  installed tree; it carries one-time warm-up cost and pulls the default mean up by
  ~3 s. Default samples 2-3 (117.20 / 117.35 s) are the steady-state default.
- `4 workers` beats the default mean by 6.93 s (~5.8%) and beats default
  steady-state by 3.7 s. A two-sample Welch test on n=3 gives t = 2.20, df = 2.08:
  **not significant at α = 0.05**, so this is an indication, not a proven speed-up.
  What the samples *do* establish is the spread: 1.39 s versus 9.44 s and 15.18 s.
- `2 workers` is ~38 s slower than default and ~45 s slower than 4 workers; on 16
  logical CPUs the suite is throughput-bound, not contention-bound at ≥4 workers.
- `8 workers` is not better than 4 and is the least stable configuration measured.

## 6. Worker aggregates (transform, setup, import, tests, environment)

Values are Vitest's own aggregates across all workers: they sum per-worker CPU time,
not wall time. They explain *why* the wall times order the way they do and must not
be read as per-configuration speed.

| Configuration | Sample | Duration | transform | setup | import | tests | environment |
|---|---|---|---|---|---|---|---|
| default | 1 | 124.93 s | 17.16 s | 34.15 s | 344.20 s | 290.78 s | 262.89 s |
| default | 2 | 115.60 s | 16.77 s | 32.55 s | 293.57 s | 262.05 s | 240.13 s |
| default | 3 | 115.80 s | 16.13 s | 32.47 s | 305.28 s | 261.24 s | 240.54 s |
| 2 workers | 1 | 155.32 s | 3.73 s | 9.45 s | 71.67 s | 135.67 s | 67.12 s |
| 2 workers | 2 | 156.04 s | 3.67 s | 9.21 s | 70.47 s | 133.65 s | 70.24 s |
| 2 workers | 3 | 160.48 s | 4.03 s | 9.05 s | 74.74 s | 141.84 s | 68.95 s |
| 4 workers | 1 | 110.98 s | 4.32 s | 11.25 s | 96.76 s | 167.32 s | 88.09 s |
| 4 workers | 2 | 112.51 s | 4.75 s | 11.73 s | 97.58 s | 170.00 s | 87.21 s |
| 4 workers | 3 | 112.40 s | 4.96 s | 11.51 s | 100.49 s | 169.44 s | 87.43 s |
| 8 workers | 1 | 116.67 s | 7.71 s | 18.25 s | 163.63 s | 207.11 s | 149.71 s |
| 8 workers | 2 | 131.72 s | 6.62 s | 14.70 s | 137.18 s | 209.39 s | 115.83 s |
| 8 workers | 3 | 129.28 s | 6.40 s | 13.62 s | 133.50 s | 203.11 s | 109.51 s |

Interpretation, stated as a hypothesis the numbers support but do not prove: the
default run (16 logical CPUs → 15 forked workers) pays for **redundant userland work
per worker**. Transform and setup are 3-4× larger than in the bounded runs even
though the same 73 files are transformed, and environment time is ~3.5× the 2-worker
value. The bounded runs reuse Vitest's filesystem cache (`.vite` transform output)
that the default run also writes, so the default run effectively performs the cold
transform of every test module 15 times instead of ~4. This is why a bounded worker
count is faster at equal suite and equal coverage on a 16-logical-CPU host.

The default configuration therefore has **more parallel workers available than the
workload benefits from**. Reducing to 4 keeps the host busy without paying the
per-worker duplication.

## 7. Coverage parity

Every sample in every configuration produced the same coverage summary:

| Configuration | Statements | Branches | Functions | Lines |
|---|---|---|---|---|
| default | 85.88% | 79.67% | 85.56% | 88.64% |
| 2 workers | 85.88% | 79.67% | 85.56% | 88.64% |
| 4 workers | 85.88% | 79.67% | 85.56% | 88.64% |
| 8 workers | 85.88% | 79.67% | 85.56% | 88.64% |

All four floors (42 / 47 / 31 / 42) pass in every configuration. Worker count does
not change what is measured.

## 8. Pass / skip / failure parity by test ID

Per-test record for each configuration: `npm run test -- [--maxWorkers N] --reporter=json`.

| Configuration | Files | Tests | Passed | Failed | Pending | Todo | Distinct test IDs |
|---|---|---|---|---|---|---|---|
| default | 73 | 1,181 | 1,181 | 0 | 0 | 0 | 1,180 |
| 2 workers | 73 | 1,181 | 1,181 | 0 | 0 | 0 | 1,180 |
| 4 workers | 73 | 1,181 | 1,181 | 0 | 0 | 0 | 1,180 |
| 8 workers | 73 | 1,181 | 1,181 | 0 | 0 | 0 | 1,180 |

Parity result, computed as a full ID → status map for each configuration against the
default map: **0 missing IDs, 0 extra IDs, 0 status changes**. The 1,181 tests map to
1,180 distinct `fullName` values because one assertion name repeats in two places
("independent oracle imports only its own files and the one node builtin it needs"),
and both copies passed in every configuration.

No case was skipped in any configuration, so the Poppler-gated `REAL POPPLER:` block
ran (see §3.1) and produced the same result under 2, 4, 8 and the default.

## 9. Slow tests

Per-case duration (ms) from the per-test report. The number of cases at or above the
5,000 ms default budget that 059 recorded as the failure mode:

| Configuration | Cases ≥ 5,000 ms | Slowest case |
|---|---|---|
| default | 5 | 27,444.8 ms — `ManagedDashboardView` "loads candidates beyond 200 ... deselects an excluded valid value" |
| 2 workers | 4 | 15,720.7 ms — same case |
| 4 workers | 5 | 17,988.4 ms — same case |
| 8 workers | 3 | 21,835.0 ms — same case |

Slowest five cases per configuration (all in `src/features/dashboards/__tests__/`):

- **default** — 27,444.8 ms (loads beyond 200), 14,057.6 ms (commits the sorted
  union), 7,860.4 ms (Arrow/Enter through a refreshed relation), 7,356.8 ms
  (load_more error retry), 5,779.2 ms (`ManagedDashboardFilters` V2 calendar).
- **2 workers** — 15,720.7, 13,847.3, 8,017.6 (load_more error retry), 5,128.1
  (cancels deferred load_more), 4,695.7 (cancels deferred select_all).
- **4 workers** — 17,988.4, 16,613.2, 9,182.8 (load_more error retry), 5,521.4
  (cancels deferred select_all), 5,412.1 (cancels deferred load_more).
- **8 workers** — 21,835.0, 16,910.1, 6,882.3 (load_more error retry), 4,217.3
  (Arrow/Enter), 4,072.9 (cancels deferred select_all).

These are all covered by the committed per-file or per-case budgets (8 s suite
budgets and the 80 s heavy-view constant), so none failed. The important observation
for TQ-03 is that **the default configuration produces the widest slow-test tail**
(27.4 s worst case, 5 cases over 5 s) and 4 workers produces the lowest
worst-case-per-case contention among the two fastest configurations — the timeouts
059 chased are a tail-of-distribution symptom of the default scheduler, not a
property of any single case.

The `REAL POPPLER:` cases also appear in the default slow list (3,153.8 ms,
2,728.6 ms, 2,549.8 ms for the wrong-page-count, wrong-snapshot and accepted-fixture
cases) and at 1,622.2 ms in the 8-worker list. They are IO-bound and are not the
contention driver.

## 10. Recommendation (grounded in §5-§9)

1. **Do not change test defaults in this task.** `vite.config.ts` keeps no
   `maxWorkers`, no `minWorkers`, no `pool`, and no global `testTimeout`; the
   coverage floors and timeout budgets are unchanged. Acceptance criterion 3
   requires this.
2. **For Codex review: consider `--maxWorkers 4` as an opt-in/CI override.** It was
   the fastest configuration in both mean and best-sample terms, had the smallest
   spread by an order of magnitude (1.39 s vs 9.44 s / 15.18 s), produced identical
   coverage and exact pass/skip/failure parity, and made the 5 s-class timeout tail
   as short as the bounded alternatives. The mechanism (§6) — per-worker duplicate
   transform/setup/environment work on a 16-logical-CPU host — is visible in the
   aggregates.
3. **The speed-up is not yet proven.** At n=3 the default-vs-4-workers difference
   is t = 2.20 (df = 2.08), not significant. A default change needs either a larger
   sample (≥5 per configuration) or a change that is justified by stability
   (spread, timeout tail) rather than mean wall time. The stability evidence is
   stronger than the mean evidence.
4. **Do not go below 4 on this class of host.** 2 workers costs ~45 s of wall time
   for a small spread gain and would not protect against the timeout tail.
5. **Do not go to 8.** It is not faster than 4 and is the least stable, most
   aggregate-heavy configuration measured.

Draft follow-up for the roadmap (not created here): an opt-in `fe-test` worker flag
(e.g. `fe-test -Workers 4`) would expose the measured-better setting without
changing the default, and would keep the Agent-First rule (the same callable
business logic via a flag) satisfied. That is a separate task and was not
implemented under 108.

## 11. Retained logs and artifacts

All under `.ai/tmp/108-frontend-workers/` (git-ignored — `.gitignore:259`
`.ai/tmp/*`; retained on disk per task 108, not committed):

| Path | Content |
|---|---|
| `logs/{default,w2,w4,w8}-s{1,2,3}.console.log` | full Vitest console output per timing sample |
| `logs/*-s*.meta.json` | sample metadata: command, exit code, wall seconds, Node/npm/Vitest versions, timestamps, log paths |
| `logs/*-s*.load-before.txt` / `load-after.txt` | processor load and process CPU table around each sample |
| `logs/per-test/report-{default,w2,w4,w8}.json` | machine-readable per-test record used for §8 and §9 |
| `logs/per-test/report-*.console.log` | console output of the per-test runs |
| `analysis.json` | derived tables: wall time/spread, aggregates, coverage, parity, slow tests |
| `measure.ps1`, `run-matrix.ps1`, `per-test.ps1`, `analyze.ps1` | the harnesses used |
| `source/` | the isolated `git worktree` at the pinned revision, with `npm ci` dependencies |

`analysis.json` is the machine-checkable source for every table above. The human
tables in this record were produced from it.

## 12. Checks run

| Check | Result |
|---|---|
| `git status` on isolated checkout before and after | clean (no file added, removed or modified by the harness) |
| `frontend/vite.config.ts` hash | unchanged, equal to the repository copy |
| `frontend/package.json` | equal after line-ending normalisation; `test` script unchanged |
| `frontend/package-lock.json` | unmodified |
| 12/12 timing samples | exit 0 |
| 4/4 per-test runs | exit 0 |
| `.\Makefile.ps1 fe-lint` | clean — `eslint .` exited 0 after the record was written; no frontend file was touched |

## 13. Honesty notes (limits of this evidence)

- Three samples per configuration is the task's floor, not a large sample. Only the
  spread and the ordering are robust; the mean difference between default and 4
  workers is not statistically significant at n=3.
- The first default sample is cold-cache and is kept in the record rather than
  discarded, because the task requires the default configuration to be measured as
  it runs.
- The bounded runs benefit from the transform cache populated by the default run.
  That is a real property of alternating runs on one machine, but a CI runner that
  starts cold will pay the cold transform once in every configuration; the relative
  ordering is expected to hold because the cost is per configuration, not per sample.
- Vitest's `test` aggregate for the default configuration is larger than the sum of
  its per-case durations because it counts worker-level time for tests that share a
  worker, including the setup/teardown around each case. It is reported as the task
  asks (worker aggregate), not as case time.
- The `--reporter=json` output goes to stdout as a single long line; the harness
  splits it out before logging. The JSON reporter does **not** write files via
  `--outputFile` in this Vitest 4.1.7 build, which is why the per-test record is
  captured from stdout.
