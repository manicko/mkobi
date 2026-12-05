# Receipt — Adopt the qualified Polars 2.2.0 pin (task 249)

**Verdict:** the exact pin `polars==2.2.0` is adopted. The frozen install resolves
`polars 2.2.0`, the scoped suites are green on the new lock, and the bounded
`_18`/`_19` managed replay reproduces the 239 output exactly and stays far below
the 5 GiB worker cap. One conventional commit carries the change.

**Labels.** **Measured** — read in this session from the lock, a container, the
API or a test run (reproducible with the recorded command). **Recorded** —
transcribed from task 239's qualification record; not re-measured while writing
this file. Every number below is local to this checkout / this machine.

---

## 1. Tested revision and change

| Fact | Value |
| --- | --- |
| Base revision | `d3723f687b77021dd6ed8ee100fcfa2562114f52` (`worktree/mkobi-eager-moon-b15a2c2e`) |
| Change | `pyproject.toml` `"polars>=0.20.16"` → `"polars==2.2.0"`; `uv.lock` regenerated |
| Commit | one commit `chore(deps): pin polars 2.2.0` (this change; task file moved to `done/`) |
| Scope | no source, test, import-path or other dependency change |

The working tree was clean except for this change (plus the pre-existing
untracked `.ai/plans/85-multi-task-batch-210-252.md`, not committed).

---

## 2. Lock before / after (Measured)

| Artefact | Before | After |
| --- | --- | --- |
| `pyproject.toml` Polars entry | `"polars>=0.20.16"` | `"polars==2.2.0"` |
| `pyproject.toml` SHA-256 | `FCDEF23C8CD3704367653C7F94E421F3D53118ABD537AB1B0C36D1DBA7FB7F64` | `27963D1969D6AABA3F4C3FC0FB7AF7BC7E41BF6C9936191619F095DCFC9048A9` |
| `uv.lock` SHA-256 | `FE68AC136C288DD9208390A178F510C137743E3A8C6386C544766E72E8CCFEC7` | `2325DBB6198330DD2EF7087A6C22506CFB199241AFA5EE9C45A0CCFACBDDB70E` |

Regeneration command (uv **0.11.16**, taken from the pinned dev image; the host
uv 0.11.28 was **not** used):

```
docker run --rm --entrypoint /root/.local/bin/uv \
  -e HOME=/tmp -e UV_CACHE_DIR=/tmp/uvcache \
  -v "C:/py_dev/mkobi/.worktrees/eager-moon:/repo" -w /repo \
  mkobi/app:local-mkobi-eager-moon-b15a2c2e lock
# Resolved 78 packages in 2.14s
# Updated polars v1.41.2 -> v2.2.0
# Updated polars-runtime-32 v1.41.2 -> v2.2.0
```

Full diff scope (Measured): `uv.lock` 16 insertions / 16 deletions, `pyproject.toml`
1/1. The only package blocks that move are `polars` and `polars-runtime-32`
(`1.41.2` → `2.2.0`), plus the `requires-dist` specifier line. No other package,
version, hash or index entry changed.

### Resolver contract (red → green)

Red evidence was taken in an isolated worktree checked out at `d3723f68`, with
only that copy's `pyproject.toml` set to `polars==2.2.0`:

```
$ uv lock --check            # uv 0.11.16
Resolved 78 packages in 2.16s
The lockfile at `uv.lock` needs to be updated, but `--check` was provided. To update the lockfile, run `uv lock`.
exit 1
```

Note (Measured): `uv sync --frozen` under uv 0.11.16 does **not** validate the
manifest against the lock — it installs the locked `polars 1.41.2` and exits 0.
The resolver contract is therefore `uv lock --check`, which is the failing gate
recorded above. After regeneration on this tree, `uv lock --check` exits 0:

```
$ uv lock --check
Using CPython 3.12.15 interpreter at: /usr/local/bin/python3
Resolved 78 packages in 4ms
exit 0
```

### Wheel coverage (Measured from `uv.lock`)

`polars 2.2.0` top-level wheel is `polars-2.2.0-py3-none-any.whl`. The dependent
`polars-runtime-32 2.2.0` provides the required platform wheels:

- `polars_runtime_32-2.2.0-cp311-abi3-win_amd64.whl` — Windows host;
- `polars_runtime_32-2.2.0-cp311-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl`
  — `python:3.12-slim-bookworm` container;
- plus macOS x86_64/arm64, musllinux x86_64/aarch64 and win_arm64.

The `cp311-abi3` tag makes the runtime valid on CPython 3.11+; the top-level
package is pure-Python (`py3-none-any`). Justified runtime entry: the single
`polars-runtime-32` dependency is the only runtime package Polars 2.2.0 declares.

---

## 3. Interpreter identity (authoritative = container)

| Interpreter | Version | Role |
| --- | --- | --- |
| Container `python:3.12-slim-bookworm` | CPython **3.12.15** | **authoritative** — built the images and ran every scoped suite/replay |
| Worktree `.venv` | 3.13.14 | not used for the measured runs |
| Host Python | 3.14.0 | not used for the measured runs |

The frozen install in the built images resolved `polars 2.2.0` under CPython
3.12.15 (Measured: `import polars; polars.__version__ == "2.2.0"` inside both the
`app` and `rq-worker` images and inside the `test-app` image).

---

## 4. Isolated environment (Measured)

`pwsh -NoProfile -File ./Makefile.ps1 stack-info`:

| Fact | Value |
| --- | --- |
| Checkout | `C:\py_dev\mkobi\.worktrees\eager-moon` (isolated worktree) |
| Dev project | `mkobi-eager-moon-b15a2c2e` |
| Test project | `mkobi-test-eager-moon-b15a2c2e` |
| Image tag | `local-mkobi-eager-moon-b15a2c2e` |
| Ports | app 27422, db 27423, frontend 27424, test-db 27425, test-redis 27426, test-app 27427 |
| Docker engine / Compose | 29.9.2 / v5.6.1 |
| Shared stack `mkobi` / `mkobi-test` | not started, stopped, rebuilt or reused; left healthy/untouched |

Images (Measured with `docker image inspect .Id`):

| Image | Id | Polars |
| --- | --- | --- |
| `mkobi/app:local-mkobi-eager-moon-b15a2c2e` (new lock) | `sha256:046cbe687ef045416f2aa56522948f883223d94d63b5594873b105c48d93afd9` | 2.2.0 |
| `mkobi/rq-worker:local-mkobi-eager-moon-b15a2c2e` (new lock) | `sha256:e68ac97bc3486f9b37b1ea2be11998c048823f063a7d3a39ce9ea1e5fb46b73a` | 2.2.0 |
| `mkobi/migrate:local-mkobi-eager-moon-b15a2c2e` (new lock) | `sha256:3bb691ed5441edfece8e30fd5393701ea4902899a2725440bd121f425f1444d2` | — |
| `mkobi-test-eager-moon-b15a2c2e-test-app` (new lock) | `sha256:8a2397ec87db05ad1aad56f1058174a6715ab09b14e632676ab21a7cf3323f87` | 2.2.0 |
| `mkobi/app:local-mkobi-eager-moon-b15a2c2e` (base lock, pre-flight) | `sha256:3f805ab56c7008989ece12c7c0c62d08562e9ee906cf0ebfaf9be85bda45d318` | 1.41.2 |

The base-lock `app` image and a base-lock `test-app` image built from a clean
`d3723f68` checkout supplied the 1.41.2 arm.

---

## 5. Fixtures (Measured before staging)

| Fixture | Path | SHA-256 | Bytes |
| --- | --- | --- | --- |
| `_18` | `C:\py_dev\mkobi\data\tmp_uploads\theiss\data\data_table_20261023-114606_18.csv.gz` | `5BF0F7C377767C1D4982412C07899DBBB9A95872A7F28C03F353B2199C63D5F2` | 10,079,750 |
| `_19` | `C:\py_dev\mkobi\data\tmp_uploads\theiss\data\data_table_20261023-114606_19.csv.gz` | `38ADD8E083EB27E6B4A77E069FD6244BA137847834C9552C1FE93945F32C426A` | 9,470,501 |

Hashes were re-read with `Get-FileHash -Algorithm SHA256` before staging and
again inside the replay script; both match.

---

## 6. Scoped suites (Measured, same command both arms)

Command (run in the isolated `test-app`; `-p` project is the worktree's own):

```
docker compose -p mkobi-test-eager-moon-b15a2c2e -f docker/docker-compose.test.yml \
  run --rm --no-deps -e COVERAGE_FILE=/tmp/.coverage test-app \
  pytest -o cache_dir=/tmp/pytest_cache \
  tests/test_data_csv_loader.py tests/test_data_worker.py \
  tests/dashboard_packages/test_theiss_preprocessing.py \
  tests/dashboard_packages/test_batch_preparation.py
```

| Arm | Polars | Result |
| --- | --- | --- |
| Baseline (previous lock) | 1.41.2 | **184 passed** in 27.21 s, exit 0 |
| New lock | 2.2.0 | **184 passed** in 25.58 s, exit 0 |

Both green; no 2.2.0-only failure, so no test was weakened. Logs:
`.ai/tmp/249/scoped-baseline-1.41.2.log`, `.ai/tmp/249/scoped-new-2.2.0.log`.

---

## 7. Bounded managed replay (Measured, one serial run per arm)

Only `_18`/`_19`, B07 overlay (`docker/docker-compose.b07.override.yml`): worker
`mem_limit == memswap_limit == 5368709120` (5 GiB, no swap), 4 CPU,
`MANAGED_BATCH__MAX_MEMBERS=35`, `MANAGED_BATCH__JOB_TIMEOUT_SECONDS=2400`.
Each arm ran on a fresh dashboard in its own isolated project; the worker was
recreated before each arm so `memory.peak` is per-run.

| Metric | 1.41.2 arm (local, Measured) | 2.2.0 arm (local, Measured) | 239 record (Recorded) |
| --- | --- | --- | --- |
| Publication state | `completed`, gen 1, rev 1 | `completed`, gen 1, rev 1 | both arms equal |
| Source rows | 200,000 | 200,000 | — |
| Eligible / excluded | 161,684 / 38,316 | 161,684 / 38,316 | — |
| Aggregate rows | **571,683** | **571,683** | **571,683** |
| Member `_18` aggregate | 308,305 | 308,305 | — |
| Member `_19` aggregate | 264,494 | 264,494 | — |
| Blank numeric diagnostics | none | none | — |
| Incoming dates | 2025-04-01 … 2025-07-31 (122 dates) | same | — |
| Charts / rows served | 11 / 684 | 11 / 684 | — |
| Coverage | observed 2025-04-01…2025-07-31, 122 dates, no gaps | identical | — |
| Wall (finalize → settled) | 90.328 s | 94.562 s | 102.961 s → 80.228 s (Recorded) |
| Peak worker cgroup `memory.peak` | 668,413,952 B | 673,398,784 B | — |
| Peak vs cap 5,368,709,120 B | 12.45 % | 12.54 % | — |
| Worker PID-1 `VmHWM` | 113,052 KiB | 117,756 KiB | — |

Chart keys (both arms, identical order): `annual-brand-volume`,
`annual-brand-share`, `brand-year-comparison`, `weekly-brand-comparison`,
`duration-mix`, `ad-type-mix`, `distribution-mix`, `prime-mix`,
`position-mix`, `channel-mix`, `weekly-weight-scatter`.

### Numeric A/B comparison (Measured)

Both published dashboards were re-queried through the public API and compared
element-by-element.

- Numeric pairs compared: **2,097**
- Maximum relative difference: **2.9504436664260404e-15**
- Mismatches beyond tolerance: **0**
- Structural differences: **0**
- Tolerance: **`math.isclose(rel_tol=1e-9, abs_tol=1e-9)`** — the existing float
  tolerance from the task-184 harness
  (`.ai/research/184-managed-publication-profile/reproduce.py:953-967`); the
  187 A/A noise floor recorded by 239 is `2.84e-14`, above this run's maximum.

The 239 comparison (`max relative difference 5.7e-16`) is **Recorded**, not
re-measured here; this local A/B (2.95e-15) is the measured counterpart and sits
inside the same tolerance. The 239 wall times are **Recorded**; this session's
wall times are measured `finalize → settled` and are reported for completeness,
not as a pass/fail gate. The output (counts, keys, coverage) and resource (peak
memory) criteria are met on the new lock.

Evidence: `.ai/tmp/249/preflight-base.json`, `.ai/tmp/249/replay-new-2.2.0.json`,
`.ai/tmp/249/compare-base-new.json`.

---

## 8. Rollback

Revert the single commit, or restore both files from the parent revision and
re-sync:

```
git revert <task-249-commit>          # or: git checkout d3723f68 -- pyproject.toml uv.lock
uv sync --frozen                       # rebuild the images afterwards
```

Previous manifest constraint: `"polars>=0.20.16"`.
Previous `uv.lock` SHA-256: `FE68AC136C288DD9208390A178F510C137743E3A8C6386C544766E72E8CCFEC7`.
Rebuild the `app`, `rq-worker`, `migrate` and `test-app` images after rollback so
the containers reinstall `polars 1.41.2`.

---

## 9. Acceptance check

| Criterion | Result |
| --- | --- |
| Frozen install resolves Polars 2.2.0 and scoped checks are green | **Met** — images import `polars 2.2.0`; 184/184 passed on both locks |
| The managed replay meets the 239 output and resource criteria | **Met** — 571,683 aggregate rows, 11 charts/684 rows, identical coverage; 2,097 numeric pairs within 2.95e-15; peak 673,398,784 B ≪ 5,368,709,120 B |
| The receipt identifies revision, image, lock, fixture and rollback | **Met** — sections 1, 2, 4, 5, 8 |

Local-only evidence: lock regeneration, scoped suites, replay, memory, rollback.
No hosted action and no registry write were performed.
