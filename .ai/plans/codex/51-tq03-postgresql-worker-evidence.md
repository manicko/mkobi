# TQ-03 evidence — bounded PostgreSQL test worker counts (task 111)

Signed: Implementor (task 111), 2026-11-13T14:05Z
Milestone: `TQ-03` (row: `.ai/plans/codex/theiss-roadmap.md`, "Measured optimization
and focused PR feedback")
Task: `.ai/tasks/done/111-benchmark-postgresql-test-workers_DONE.yaml`
Source: `.ai/audit/tests/08-test-improvement-plan.md` Phase 3A
Precedent: `.ai/plans/codex/47-tq03-frontend-worker-evidence.md` (task 108, the
frontend counterpart), tasks 106 and 110 (the worker-safety foundation)

This record follows the 059/plan-47 convention: concise evidence is committed under
`.ai/plans/codex/` and the raw logs stay in git-ignored `.ai/tmp/` (`.gitignore:259`).

Recommendation: **adopt `-n 2 --dist loadfile` as an advisory per-PR override for this
four-file scope; keep the repository default serial.** `-n 2` was 31.9% faster than
serial (mean 53.30 s vs 78.26 s) with the smallest spread of any configuration
(0.3%), exact test-ID parity, and no resource risk. `-n 4` is *slower* than `-n 2`
(mean 57.96 s) because `test-db` saturates its one-CPU cap. No `addopts`, CI, or
configuration change is made by this task.

## 1. Scope and verdict

- Status: **evidence complete, scope representative**.
- No source, test, or configuration file was changed. `pyproject.toml`, the test
  compose file, and every one of the four scoped test files match `bc97a348`
  byte-for-byte (after line-ending normalisation; see §2.2 for the two snapshot
  files that do not).
- All 9 timing samples exited `0` with **170 passed** each. The four verification
  runs (two `-v` participation runs, the scope collection, and the A3 independence
  re-run) also exited `0`.
- The measured scope is the task's declared four files, run with `--dist loadfile`
  and `-q --no-cov`.

## 2. Tested revision and isolation

| Item | Value |
|---|---|
| Repository | `C:\py_dev\mkobi` |
| Branch at measurement | `feat/react` |
| Measured test bytes at revision | `bc97a3481e5617601799381cb2633709d1cb9c2d` — `docs(task): correct the 113 skip-cause evidence note` |
| Isolated checkout | `.ai\tmp\task111-postgresql-workers\source` — an **extracted snapshot**, not a `git worktree` (it has no `.git` of its own) |
| Checkout provenance (see §2.2) | the four measured test files, `tests/conftest.py`, `pyproject.toml`, and `docker/docker-compose.test.yml` match `bc97a348`; `docker/Dockerfile` predates `85657b30` and `Makefile.ps1` is an older revision |
| Compose project | `mkobi-test-tq111`, isolated from the shared `mkobi-test` |
| Host ports | `TEST_DB_HOST_PORT=25434`, `TEST_REDIS_HOST_PORT=26381`, `TEST_APP_HOST_PORT=28001` |
| Image | `mkobi-test-test-app:latest` → `b8ea91c51c1c` (one image for every sample; see §2.1) |
| Runtime in image | Python 3.12.15, pytest 9.1.0, pytest-xdist 3.8.0, pytest-cov 7.1.0 |
| `test-db` limits | `NanoCpus=1000000000` (1 CPU), `Memory=1073741824` (1 GiB) — read from the container |

Isolation caveat, recorded honestly: the snapshot materialises the same tracked
bytes with `core.autocrlf=true`, so files are CRLF where the working copy is LF.
Content is identical after line-ending normalisation for the files listed in §2.2,
and the executed command is constructed from those paths, not from line endings.

### 2.1 First run rebuilt the image

The first `docker compose run` rebuilt `mkobi-test-test-app` from the snapshot's
`docker/Dockerfile` (`test` target), replacing the previously tagged `026e011fb4d1`
with `b8ea91c51c1c`. A second run did **not** rebuild (warm build cache), so every
one of the nine timing samples and the verification runs used the single, identical
image `b8ea91c51c1c`. The runtime versions are unchanged from the pre-rebuild image
(pytest 9.1.0, xdist 3.8.0).

The `*.meta.json` files do **not** carry an image field. The single-image claim rests
on two independently checkable facts: the build timestamp (`b8ea91c51c1c` created
13:50:00) precedes the first sample, and `b8ea91c51c1c` is still the surviving
`:latest` tag after the matrix with no rebuild between samples.

### 2.2 Checkout provenance, narrowed to what was verified

The record does not claim the whole snapshot is at `bc97a348`. Verified directly
against the revision:

| File | Relation to `bc97a348` |
|---|---|
| the four measured test files | identical (after line-ending normalisation) |
| `tests/conftest.py` | identical |
| `pyproject.toml` | byte-identical |
| `docker/docker-compose.test.yml` | byte-identical |
| `docker/Dockerfile` | **predates `85657b30`** (no Git install in the test stage) |
| `Makefile.ps1` | **an older revision** (no `Get-ShadowCheckoutRoot`, 1774 lines vs 1978) |

Neither mismatch affects the matrix: `Dockerfile` influences only the build, and the
measured commands were constructed by `measure.ps1`, not by `Makefile.ps1`. None of
the 170 measured tests imports anything from the two differing files. The claim this
record supports is therefore: **the measured test bytes and the pytest/compose
configuration are at `bc97a348`; the image was built from a snapshot whose
`docker/Dockerfile` predates `85657b30`.**

## 3. Quiet-host gate

The benchmark measures *contention on the PostgreSQL service*, so a competing CPU
load makes wall times unattributable. The gate was re-checked after the user removed
the foreign `mko-bazuna` stacks and the stale `mkobi-test-tqpilot` stack.

### 3.1 State before the measurement window

| Observation | Value |
|---|---|
| `docker compose ls -a` | `code_base` (1 svc), `mkobi` dev (5 running) — no foreign bot stack, no second test stack |
| Dominant containers | `mkobi-frontend-1` 62–68% (Vite HMR/watchers), `mkobi-app-1` 24–28%, `mkobi-rq-worker-1` 0–50% (periodic `BLMOVE`) |
| Host load (10×3 s) | avg **47.4%**, max **60%** |

`mkobi-frontend-1` was variable, not steady-state. The record's own quiet-host gate —
no competing CPU load during sampling, so wall times are attributable to worker count
— was therefore not met at this point. (This is a statement about the state observed
in this window; it does not claim anything about the plan-47 pre-flight condition,
which recorded an in-flight `com.docker.build` at audit time.) The user's instruction
for this window explicitly authorised stopping the `mkobi` dev containers.

### 3.2 Action taken (exact commands)

```
docker compose -p mkobi stop app rq-worker frontend db redis
```

Restoration after teardown (§9):

```
docker compose -p mkobi start db redis app rq-worker frontend
```

Foreign projects were **not** touched: `code_base` and a foreign service ran throughout.

### 3.3 State during the measurement window

| Observation | Value |
|---|---|
| Running containers | a foreign service only (1–2% CPU), plus `code_base` |
| Host load (12×3 s) | avg **7.9%**, max **17%**, min **3%** |
| Per-sample load (`load_before` → `load_after`) | recorded in every `*.meta.json`; range 1–13% throughout |

The remaining load is the agent environment (VS Code, Kilo, Docker Desktop) which
cannot be stopped and is steady across every configuration. Gate **passed**.

## 4. Effective settings held constant

| Setting | Value | How held constant |
|---|---|---|
| Entry point | `docker compose -p mkobi-test-tq111 … run --rm --no-deps test-app pytest …` | one command for every variant |
| Scope | the four `files:` from the task | no path added or removed |
| Discovery | `--dist loadfile` | explicit for every worker count |
| Reporting / coverage | `-q --no-cov` | coverage disabled identically in all nine samples |
| Image | `b8ea91c51c1c` | warm build cache meant no rebuild after the first run; verified unchanged after the last sample |
| PostgreSQL | fresh `mkobi-test-tq111-test-db-1`, 1 CPU / 1 GiB | one stack for the whole matrix |
| Redis | fresh `mkobi-test-tq111-test-redis-1` | one stack for the whole matrix |
| `addopts` | unchanged (`--import-mode=importlib -ra -v --strict-markers -m 'not release' --cov-fail-under=65`) | no repo file modified |
| Variant | serial = no flags; `-n 2`, `-n 4` appended | command line only |

### 4.1 Commands executed

```
pytest <four files> -q --no-cov                                   # serial
pytest <four files> -q --no-cov -n 2 --dist loadfile              # 2 workers
pytest <four files> -q --no-cov -n 4 --dist loadfile              # 4 workers
```

Order was randomised to blunt warm-up bias:

| Order | Configuration | Sample |
|---|---|---|
| 1 | serial | S1 |
| 2 | 2 workers | S1 |
| 3 | 4 workers | S1 |
| 4 | serial | S2 |
| 5 | 4 workers | S2 |
| 6 | 2 workers | S2 |
| 7 | serial | S3 |
| 8 | 2 workers | S3 |
| 9 | 4 workers | S3 |

No sample overlapped another. Wall time is measured around the whole
`docker compose run` invocation (container start, pytest, teardown).

### 4.2 Non-timed verification runs

| Purpose | Command | Result |
|---|---|---|
| Per-worker participation (`-n 4`) | `pytest <four> --no-cov -n 4 --dist loadfile -v` | exit 0, 170 tests |
| Per-worker participation (`-n 2`) | `pytest <four> --no-cov -n 2 --dist loadfile -v` | exit 0, 170 tests |
| Independence of the two added files | `pytest options entity_scope --no-cov -n 2 --dist loadfile -q` with `MKOBI_TEST_RUN_ID=indep111` | exit 0, 45 tests |
| Scope collection | `pytest <four> -q --no-cov --co -q` | 170 tests collected |

## 5. Wall time and spread

Wall time in seconds, measured around the whole `docker compose run`.

| Configuration | Samples (s) | Exits | Min | Max | Mean | Spread (max−min) | Spread % of mean |
|---|---|---|---|---|---|---|---|
| serial | 77.96, 78.05, 78.79 | 0,0,0 | 77.96 | 78.79 | **78.26** | 0.84 | 1.1% |
| `-n 2` | 53.26, 53.41, 53.25 | 0,0,0 | 53.25 | 53.41 | **53.30** | **0.16** | **0.3%** |
| `-n 4` | 58.41, 57.06, 58.41 | 0,0,0 | 57.06 | 58.41 | **57.96** | 1.35 | 2.3% |

| Comparison | Mean saving | Relative | Speed-up |
|---|---|---|---|
| `-n 2` vs serial | **24.96 s** | 31.9% | **1.47×** |
| `-n 4` vs serial | 20.30 s | 25.9% | 1.35× |

- **`-n 2` is the best configuration**: fastest mean, by far the tightest spread
  (0.16 s). There is no outlier in any sample: every `-n 2` sample (53.25–53.41 s)
  is faster than every `-n 4` sample (57.06–58.41 s), and every `-n 4` sample is in
  turn faster than every serial sample (77.96–78.79 s). The three configuration
  ranges are disjoint.
- **`-n 4` is slower than `-n 2`** despite twice the parallelism. This is not noise —
  all three `-n 4` samples exceed all three `-n 2` samples. See §7 for the mechanism
  (the database is the bottleneck).
- No sample produced a failure, an error, or a timeout.

Order effect: the three `-n 4` samples were taken at positions 3, 5 and 9 and were
the slowest of their neighbours in all cases, so a warm-up explanation does not
account for the gap.

## 6. Test identity and outcome parity

| Configuration | Files | Tests | Passed | Failed | Distinct test IDs (file + nodeid) |
|---|---|---|---|---|---|
| serial | 4 | 170 | 170 | 0 | 170 (collection) |
| `-n 2` | 4 | 170 | 170 | 0 | 170 (`parity-w2.txt`) |
| `-n 4` | 4 | 170 | 170 | 0 | 170 (`parity-w4.txt`) |

Parity was computed as a full `file::nodeid → status` map:

- `-n 2` vs `-n 4`: **0 differences** (`Compare-Object` over 170 IDs, diff count 0).
- Every sample in every configuration reports `170 passed` — no skip, xfail, or
  failure anywhere. An empty/partial run would have shown a different count.

Collected test IDs per file (from `--co`), which also explains the `-n 4` split:

| File | Tests |
|---|---|
| `test_dashboard_query_calculations.py` | 104 |
| `test_dashboard_query_entity_scope.py` | 30 |
| `test_batch_repository.py` | 21 |
| `test_dashboard_query_options.py` | 15 |
| **Total** | **170** |

## 7. Worker participation and resources

### 7.1 Participation

`--dist loadfile` assigns whole files to workers. Observed distributions:

| Configuration | Workers created | Per-worker counts | File → worker |
|---|---|---|---|
| `-n 2` | `created: 2/2 workers` | gw0 = 104, gw1 = 66 | calculations → gw0; entity_scope + batch_repository + options → gw1 |
| `-n 4` | `created: 4/4 workers` | gw0 = 30, gw1 = 104, gw2 = 21, gw3 = 15 | entity_scope → gw0, calculations → gw1, batch_repository → gw2, options → gw3 |

Both distributions sum exactly to the per-file counts (104+66 = 170; 30+104+21+15 =
170). No worker was idle and no file was split across workers.

### 7.2 Database resources (polls at ~1.5 s during a representative run)

| Configuration | `test-db` CPU avg | CPU max | Memory avg | Memory max | `pg_stat_activity` max |
|---|---|---|---|---|---|
| serial | 31.6% | 44.9% | 96.3 MiB | 100.6 MiB | 2 |
| `-n 2` | **44.8%** | 74.9% | 99.8 MiB | 107.8 MiB | 3 |
| `-n 4` | **45.1%** | **101.4%** | 100.2 MiB | **122.9 MiB** | 3 |

The mechanism is visible: `test-db` is capped at **1 CPU**. `-n 4` drives it to
101.4% (i.e. its hard ceiling) and holds ~45% across the run, while only completing
the same 170 tests. Beyond `-n 2` the added workers queue on the single database
core, so they add connection and context-switch overhead without adding throughput.
Memory stays comfortable at every configuration (< 123 MiB of 1 GiB).

The engine-versus-wall contrast makes the same point checkable at a glance (pytest's
own `in <n>s` duration inside the measured wall time):

| Configuration | pytest-reported duration | Wall time | Overhead |
|---|---|---|---|
| `-n 2` | ~48 s (48.02 s) | ~53 s (53.26 s) | ~5.2 s |
| `-n 4` | ~53 s (53.17 s) | ~58 s (58.41 s) | ~5.2 s |

The container overhead is the same, so the entire ~5 s difference is engine time.
A second worker pair should have bought throughput; instead it bought nothing,
because the single `test-db` CPU was already saturated.

Connection counts never exceed 3 (one per worker plus the session's own), far below
`max_connections = 100`. Worker databases are per-process
(`bidb_test_<token><gwn>`), so each worker's count is its own.

## 8. Per-run database cleanup

Every sample and every verification run left **no run-owned database**:

| Check | Result | Evidence |
|---|---|---|
| `SELECT datname FROM pg_database WHERE datname LIKE 'bidb_test%'` after all runs | `bidb_test` only — the bare provisioning database created by the compose file (`POSTGRES_DB`), never used by a test run | every sample's `*.meta.json` `leftover_dbs` |
| `bidb_test_<token>*` (serial) | none | every sample's `*.meta.json` `leftover_dbs` |
| `bidb_test_<token>gw0…gw3` (`-n 2`, `-n 4`) | none | every sample's `*.meta.json` `leftover_dbs` |
| Explicit token check (`indep111`) | `count(*) = 0` | `logs/a3-independence-rerun.log` |
| Redis `rq:*` keys after the matrix | none (`DBSIZE 0`) | `logs/a3-independence-rerun.log` |

Each worker's session-scoped `setup_test_database` registered its own guarded drop
and executed it at `pytest_sessionfinish`; the controller registered none, as
documented in `docs/06-backend/testing.md`.

The `indep111` and Redis checks were originally run as ad-hoc commands whose output
was not captured. They were **re-run with logging** against a fresh
`mkobi-test-tq111` stack on 2026-11-13T13:25:48Z: 45 tests on `-n 2 --dist loadfile`,
exit 0, then `bidb_test` the only remaining database, `count(*) = 0` for `indep111`,
no `rq:*` keys, `DBSIZE 0`. Full before/after capture in
`logs/a3-independence-rerun.log`. The stack was removed with its volumes afterwards.

## 9. Teardown and restoration

| Step | Command | Verified |
|---|---|---|
| Stop isolated stack | `docker compose -p mkobi-test-tq111 -f docker/docker-compose.test.yml -f <scratch>/reuse-image.yml down -v` (with `TEST_DB_HOST_PORT=25434`, `TEST_REDIS_HOST_PORT=26381`, `TEST_APP_HOST_PORT=28001`) | containers, network, and both named volumes removed |
| Leftover check | `docker ps -a --filter name=mkobi-test-tq111`, `docker network ls`, `docker volume ls`, `docker images --filter reference=mkobi-test-tq111*` | **no containers, no networks, no volumes, no images** |
| Restore dev stack | `docker compose -p mkobi start db redis app rq-worker frontend` | all five services `Up (healthy)` again; `mkobi-migrate-1` re-ran and exited 0 |
| Foreign projects | untouched throughout | `code_base` and a foreign service still running |

The shared `mkobi-test` stack was not running when the window began and was not
touched; the isolated stack used its own project name, ports, network, and volumes.

## 10. Scope independence (the two files added beyond 106's pair)

Task 106 qualified `test_batch_repository.py` + `test_dashboard_query_calculations.py`.
Task 111 adds `test_dashboard_query_options.py` and `test_dashboard_query_entity_scope.py`.
Both were verified:

| Check | Evidence |
|---|---|
| DB-backed, not mocked | `test_dashboard_query_calculations.py`, `test_dashboard_query_options.py` and `test_dashboard_query_entity_scope.py` declare `pytestmark = pytest.mark.usefixtures("setup_test_database")`; `test_batch_repository.py` is DB-backed through its `package_env` fixture, which itself depends on `setup_test_database` |
| No dependency on a sibling file in the set running first | they import shared helper modules (`tests.dashboard_packages.query_fixtures`, `tests.dashboard_packages.test_package_lifecycle.package_env`), never another scoped test file |
| Independent under parallelism | run alone as a pair with `-n 2 --dist loadfile` under a distinct token (`indep111`): 45 passed (15 + 30), exit 0, both token databases dropped (`logs/a3-independence-rerun.log`) |
| Expected participation | options = 15 tests, entity_scope = 30 tests, each assigned wholesale to one worker by `loadfile` (§7.1) |
| All four together | 170 passed in every configuration, with no cross-file interference |

## 11. Recommendation (grounded in §5-§8)

1. **Do not change the repository default.** `addopts` in `pyproject.toml` still has
   no `-n`; `.\Makefile.ps1 test` and `test-all` remain serial. Acceptance
   criterion 4 requires the recommendation to date be restricted to the measured scope.
2. **For Codex review: consider `-n 2 --dist loadfile` as an opt-in/per-PR override
   for this four-file scope.** It is 31.9% faster than serial, has the tightest
   spread measured (0.3%), exact parity, and needs no resource headroom — `test-db`
   reaches only 75% of its one-CPU cap.
3. **Do not use `-n 4` for this scope on this database service.** It is *slower*
   than `-n 2` (all three samples) and pins `test-db` at its 1-CPU ceiling. The
   speed-up `TQ-03` can claim for PostgreSQL-backed work is bounded by the
   database service's CPU, not by host core count.
4. **The recommendation is restricted to the measured scope.** It says nothing about
   the full suite, the real-broker lane, or browser-stage lanes. A further covered
   pilot (e.g. a wider `dashboard_packages` directory or the full suite) is a
   separate task and is **not** recommended by this evidence — the 1-CPU `test-db`
   ceiling suggests the gain will not scale with more workers.
5. **Raise `test-db`'s CPU cap before widening the scope.** Any future worker pilot
   should first measure whether a higher `cpus:` limit moves the `-n 4` result;
   otherwise it will keep reproducing the same ceiling.

Draft follow-up for the roadmap (not created here): an opt-in `test-select -n 2`
convenience flag would expose the measured-better setting without changing the
default, keeping the Agent-First rule satisfied (the same callable logic via a flag).

**Open for Codex: adopt `-n 2 --dist loadfile` as a per-PR opt-in for this four-file
scope — yes/no.**

## 12. Checks run

| Check | Result |
|---|---|
| Measured test bytes vs `bc97a348` | the four test files, `tests/conftest.py`, `pyproject.toml`, `docker/docker-compose.test.yml` match (§2.2); `docker/Dockerfile` predates `85657b30`, `Makefile.ps1` is older — neither is in the measured import graph |
| Image ID before and after the matrix | `b8ea91c51c1c`, unchanged after the first build |
| 9/9 timing samples | exit 0 |
| 4/4 verification runs (including the A3 re-run) | exit 0 |
| ruff / mypy | **not run — no Python file was created or modified**; the deliverables are this record and a Markdown documentation section |
| Scope collection | 170 tests |

## 13. Honesty notes (limits of this evidence)

- Three samples per configuration is the task's floor. The `-n 2` result is robust
  (spread 0.16 s, 31.9% margin), and the `-n 4` regression is robust (all three
  samples slower than all three `-n 2` samples). No formal significance test is
  claimed; at this effect size and spread it would not change the recommendation.
- The dev stack was stopped for the window. Every configuration shared the same
  quiet state, so the comparison is internally consistent; absolute wall times on a
  busy host would be higher for all three.
- The first `run` rebuilt the image (§2.1). The rebuild used the snapshot's
  `docker/Dockerfile`, which predates `85657b30` (§2.2); the cached layers were reused
  afterwards and it is the single image for all nine samples. Absolute times are
  therefore for image `b8ea91c51c1c`, not the earlier tag.
- The snapshot's `docker/Dockerfile` and `Makefile.ps1` are not at `bc97a348`. Neither
  is in the measured import graph, and the measured commands came from `measure.ps1`,
  but the build context of the image is therefore not the pinned revision as a whole
  (§2.2).
- Wall time includes `docker compose run` container start and teardown, so it is an
  upper bound on pytest's own duration (which the logs report: e.g. 72.55 s inside a
  77.95 s sample). The overhead is the same shape in every configuration.
- The `pytest-cache` warning (`could not create cache path /app/.pytest_cache`) is
  present in every sample equally; it is a container-permission artefact, not a
  configuration difference.
- Resource polls ran at ~1.5 s intervals while `docker stats --no-stream` and
  `psql` themselves consumed a little CPU; they are representative, not exact
  integrals.

## 14. Retained logs and artifacts

All under `.ai/tmp/task111-postgresql-workers/` (git-ignored, not committed):

| Path | Content |
|---|---|
| `logs/{serial,w2,w4}-s{1,2,3}.console.log` | full console output of each timing sample |
| `logs/{serial,w2,w4}-s{1,2,3}.meta.json` | per-sample metadata: command, exit code, wall seconds, load before/after, connection counts, leftover databases, `db_stats`. **No image field** — the single-image claim rests on the tag history and build timestamp (§2.1) |
| `logs/participation-w2-v.log`, `logs/participation-w4-v.log` | full `-v` participation runs |
| `logs/parity-w2.txt`, `logs/parity-w4.txt` | `file::nodeid|status` maps used for §6 |
| `logs/resources-{serial,w2,w4}.json` | per-poll `test-db` CPU/memory and connection counts for §7.2 |
| `logs/a3-independence-rerun.log` | logged re-run of the `indep111` independence check with before/after database, `rq:*` and `DBSIZE` capture (§8, §10) |
| `logs/collection.txt` | `--co` output, 170 tests |
| `logs/wall-summary.json` | derived wall-time table |
| `logs/host-state-before-stop.txt`, `logs/host-state-after-stop.txt` | host state around the dev-stack stop (§3) |
| `measure.ps1`, `poll-resources.ps1` | the harnesses used |
| `reuse-image.yml` | the image pin for the isolated stack |
| `source/` | the extracted snapshot used for the run (§2, §2.2) |

`logs/wall-summary.json` and the `*.meta.json` files are the machine-checkable
source for every table above; the human tables were produced from them.
