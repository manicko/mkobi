# T2.4 — Benchmark harness scaffolding (CB-1 … CB-4a)

**Status: built, not executed.** No container was started, no ingestion ran, no
database was written, no `docker compose up`, no pytest against a service, no
`.ps1` executed. What ran on this host is static and service-free only: `py_compile`,
`ruff`, PowerShell's *parser*, unit-level self-tests of the span model against the
vendored recorder, a synthetic-cgroup exercise of the sampler, a read-only
`docker compose config`, and the pre-flight (read-only by construction). §10 lists
each one with its result.

Scope: `.ai/audit/pipeline_report_02/t2.4/**` only. Nothing under `src/`,
`tests/`, `docker/` or `alembic/` was modified, and nothing here is imported by
production code.

Consumed inputs: `t2.2-experiment-plan.md` §A/§C/§E, `t2.0-prerequisites.md` §6
and R1–R3, `t2.3-plan-validation.md` (§4.2, §5.1, §5.2, §6.3), `t2.3b-platform-fidelity.md`
(P7, P10, §2, §7.3, §8, §9 R9), `pipeline_report_02.md` §6,
`t1.4-verification-results.md` §2/§9, `tests/dashboard_packages/pipeline_evidence.py`
(the recording surface is vendored, see §2.5), `docker/docker-compose.yml`,
`docker/docker-compose.b07.override.yml`, `.ai/tmp/codex-182-live/docker-compose.stage.yml`.

## 1. Files

| File | Role | Queue step |
|---|---|---|
| `shim/sitecustomize.py` | interpreter-startup gate; activates the probe | S02 (CB-1) |
| `shim/worker_probe.py` | span stack: inclusive + **self** time, **two clocks**, per-pid JSON dump | S02 (CB-1) |
| `shim/probe_recorder.py` | **vendored** recording surface of Task 1's `Recorder` (no `tests/` dependency) | S02 |
| `shim/test_recorder_parity.py` | differential test: vendored vs reference recorder, field-identical | S02 |
| `shim/test_span_model.py` | service-free self-test: self-time, thread/task split, restore, two clocks | S02 |
| `cgroup_sampler.py` | cgroup v2 series: cpu.stat, memory.stat, `VmHWM`/`VmRSS`, derived rates | S03 (CB-2) |
| `bench/docker-compose.bench.yml` | disposable production-shaped stack (`mkobi-t2`, 18890), **probe code on a named volume** | S01 (CB-4a) |
| `bench/bench.override.yml` | candidate image only — the one legal difference between arms | S04 / E-14 |
| `bench/Dockerfile.candidate` | `FROM mkobi/codex-review:182` + `COPY src/ /app/src/` | S04 |
| `bench/run_full.py` | 35-member driver over the documented REST contract | S04 (CB-3) |
| `bench/preflight.py` | dataset / envelope / stack / **path classes** / disk / ports / quiescence gate | S00, S06 |
| `bench/quiescence.ps1` | **Windows-side** quiescence gate: host CPU idle, vhdx handles, interval | S00, S10–S15 |
| `bench/mount_control.py` | **S00b** positive control: host bind vs container-local, ≥10× per open | S00b |
| `bench/run_step.ps1` | one step: preflight → quiescence → up → path classes → driver → probe dump → `docker cp` | S10–S15 |

## 2. In-worker instrumentation (CB-1)

### 2.1 How it is injected

`sitecustomize.py` sits on the worker's `PYTHONPATH`, so CPython's `site` module
imports it during startup — before `python -m mkobi.rq_worker_wrapper` imports any
`mkobi` module, and therefore before any patched call site is resolved.

Activation requires **both**:

1. `MKOBI_PROBE_DIR` set (this is the inert switch: unset ⇒ the file returns
   without importing anything);
2. `MKOBI_PROBE_FORCE=1` **or** a `sys.argv` entry containing
   `MKOBI_PROBE_MATCH_ARGV` (default `rq_worker_wrapper`).

Gate 2 exists because the container healthcheck runs `python -c …` in the same
container with the same environment; without it the probe would install seams and
write a document every 10 s.

### 2.2 Measured seams

Task 1's publication set (`.ai/audit/pipeline_report_01/t1.4/campaign/test_pipeline_evidence.py`
`PUBLICATION_PATCHES`) plus the seams Task 2's attribution identity needs:

| Label | Call site | Kind | Rows |
|---|---|---|---|
| `prepare_batch` | `mkobi.workers.ingestion_batch_worker` | sync | — |
| `publish_prepared` | same module | async | — |
| `store_prepared` | same module | async | — |
| `rebuild_options` | same module | async | — |
| `renew_publication` | same module | async | — |
| `stop_heartbeat` | same module | async | — |
| `chunk_read` | same module, `iter_prepared_graph_chunks` | generator (one timed item per `next()`) | records per chunk |
| `save_aggregates` | `StorageManager.save_aggregates` | async | `len(aggregates)` |
| `claim_execution` | `IngestionBatchRepository.claim_execution` | async | — (A_claim, §C.3) |
| `write_set_based` | `StorageManager._write_set_based` | async | `len(aggregates)` |
| **`validate_aggregates`** | `StorageManager._validate_aggregates` (`manager.py:260`) | sync | `len(args[1])` |
| **`validate_graphs_exist`** | `StorageManager._validate_graphs_exist` (`manager.py:645`) | async | `len(graph_ids)` |
| **`canonicalize_dims`** | `manager._canonicalize_dims` (module level, write surface) | sync | 1 |
| `stored_coverage` | `package_batch._stored_coverage` | sync | 1 |
| `aggregate_record` | `package_batch.aggregate_record` | sync | 1 |
| `metrics_definition` | `package_batch.metrics_definition` | sync | — (control C7, HYP-04) |
| `db.commit` | `sqlalchemy.ext.asyncio.AsyncSession.commit` | async | — (HYP-10) |

**Why the three bold rows were added** (T2.3 §4.2, blocking): `_validate_aggregates`
validates every row in Python *before* `db.execute` (`manager.py:260 → :671-691`,
called at `:636`), so 7.1 M validations would otherwise be absorbed by `R2` — the
one term with no attribution duty. `_validate_graphs_exist` is the plan's
`C_gcheck` leaf, and `_canonicalize_dims` is the per-row write-surface copy
(`manager.py:582`) that `HYP-13`/`C_doc` needs. `validate_aggregates` and
`validate_graphs_exist` are per-call (893 samples each); `canonicalize_dims` is
per-row and therefore coalesced (§2.4).

Every wrapper captures the callable **before** patching, calls it through, and
returns its untouched result. `deactivate()` / `restore()` put back the exact
descriptor object (`inspect.getattr_static`), so a `staticmethod` stays a
`staticmethod`. The self-test asserts identity restore for plain, static,
classmethod, async and both new manager methods.

Two deliberate deviations from `pipeline_evidence.install()`:

* `install()` has no entry hook, so it cannot produce a span stack. `worker_probe`
  does its own descriptor-preserving `setattr`, reproducing `install()`'s proven
  restore semantics rather than copying the module.
* The **inclusive** store is the vendored `probe_recorder.Recorder` (§2.5): every
  non-per-row span is `record(...)`-ed and its `summary()` is merged into the
  document.

### 2.3 The self-time model

```
inclusive = now − frame.wall0
self      = inclusive − Σ(direct children's inclusive)      (clamped at 0)
```

Two stacks, never mixed:

* **sync stack** — one per OS thread (`threading.local`), pushed by the sync
  wrappers and by each advance of the generator seam;
* **task stack** — one per `asyncio.Task` (`WeakKeyDictionary`), pushed by the
  `async def` wrappers, so a span suspended across an `await` is never visible to
  another coroutine on the same thread.

A frame stores its parent **object** at push and the exact list it was pushed on,
so the pop is O(1) and cannot remove the wrong stack.

Parent resolution at push:

1. top of the current thread's sync stack;
2. otherwise, **on the process main thread only**, top of the current task's stack.

Rule 2 is the `asyncio.to_thread` account. The event loop runs on the process main
thread here (`process_ingestion_batch` uses `asyncio.run`), so a span pushed on a
non-main thread is a *threaded* span and `asyncio.current_task()` is never called
— which also keeps the per-row seams off an exception path that would cost
microseconds × 7.1 M rows. A blocking call made from inside a coroutine does find
its task parent and is charged to it.

**Known limitation (the one that matters).** A threaded span is *not* subtracted
from the task awaiting it. The awaiting coroutine's self-time therefore contains
the wall of its `to_thread` child. That is correct for wall attribution (the task
was blocked) and it is why each span records `stacks` (`sync` / `task`) and
`parents`: the two trees are reported separately and **must not be summed**. The
plan's identity (§C.1) is enforced level by level, never by adding a parent to a
child. Second limitation: a span in a task created by `asyncio.create_task` starts
with an empty stack, so its wall is not subtracted from its creator and, when it
overlaps, the sum of self-times can exceed wall — reported, not hidden.

### 2.4 Memory, and the per-row seams

`aggregate_record`, `_stored_coverage`, `metrics_definition` and now
`canonicalize_dims` fire once per published row (7.1 M each). Storing a sample
tuple per call would cost ~2 GB on a 5 GiB worker, so those four are
**coalesced**: count, inclusive/self totals, max, depth and row totals only —
and they never enter the inclusive recorder at all. Everything else keeps
individual samples, and a bounded per-call series is emitted for `save_aggregates`,
`write_set_based`, `chunk_read`, `renew_publication` and `db.commit` (the level-3
vector; cap `MKOBI_PROBE_SERIES_MAX`, default 200 000, truncation counted).

`MKOBI_PROBE_ROW_SEAMS=0` disables all four per-row seams — the escape hatch if
the measured overhead approaches F14's ceiling (+11–21 %).

### 2.5 The recorder is vendored, and parity-tested

T2.3 §5.1/§5.2 blocks every delivery route for Task 1's recorder: `tests/` is not
in the production stage (`Dockerfile:231-254`), a bind mount of it is an unmeasured
perturbation of the class T14 §11.5 priced at 18.7×, and a `COPY` changes the image
id, which `V-d` voids. The shim is therefore **self-contained**:

* `shim/probe_recorder.py` reproduces the recording surface only (`record`,
  `record_invocation`, `calls`, `rows`, `summary`, `reset`, the same dataclass
  fields), and `summary()` returns the same keys, the same values and the same
  ordering — so a Task 1 report and a Task 2 report stay comparable field by field.
* `shim/test_recorder_parity.py` replays one event sequence (9 samples over 5
  names, 3 generator invocations, a zero-row sample, a name whose `calls` must
  come from `invocations`) through **both** classes and compares
  `summary`, `calls`, `rows`, `invocations`, `samples` and `reset()` state.

Result on this host: **PASS** — 5 names, 9 samples, 0 problems (see §10). Inside
the measured image the test prints `SKIP` and exits 0 with a stated reason, because
the reference module is not there to compare against; it is a host/CI guard.

The compose file no longer mounts `tests/dashboard_packages` and no longer sets
`MKOBI_PROBE_EVIDENCE_DIR`; `preflight.py` fails if either reappears.

### 2.6 The second clock

Every span reads `time.perf_counter()` (`CLOCK_MONOTONIC`) **and**
`time.clock_gettime(CLOCK_MONOTONIC_RAW)`. WSL2 `CLOCK_MONOTONIC` has been measured
4.7–8 % slow against `CLOCK_MONOTONIC_RAW`/QPC (t2.3b P10), and a 5 % rate error over
a 2,096 s run is 105 s — the size of the campaign's confirm band and half of `G1-d`'s
window.

Each span carries `raw_wall_total_s` and `timebase_ratio`; the document carries

```json
"timebase": {
  "clock": "CLOCK_MONOTONIC_RAW", "available": true,
  "monotonic_s": …, "raw_s": …, "ratio": …,
  "band": [0.998, 1.002], "suspect": false,
  "spans_out_of_band": [],
  "method": "sum(raw)/sum(mono) over all closed spans; per-span ratio too"
}
```

`suspect` is true when the document ratio **or** any span ≥ 50 ms leaves the band,
and the offending spans are named. Spans shorter than 50 ms are excluded from the
per-span list: a ratio read over 3 ms is noise, not evidence. On a platform with no
`CLOCK_MONOTONIC_RAW` (Windows has none) `available` is false and the ratio is not
asserted — the probe never invents a timebase verdict it cannot support.

### 2.7 Output and loss modes

One document per process, written by `atexit`, atomically (`.tmp` + `os.replace`),
**never during a measured span**:

```
<MKOBI_PROBE_DIR>/probe-<batch>-<pid>-<UTC start>.json
```

`<batch>` comes from, in order: the UUID the worker observed while processing
(`admission.id` / `claim.batch_id`, read outside the span), then
`MKOBI_PROBE_BATCH_FILE`, then `MKOBI_PROBE_BATCH_ID`, then `unbound`.

Document: `schema`, `reason`, `process`, `batch`, `install` (activated, per-seam
errors, descriptor kinds), `spans` (inclusive **and** self totals, `self_share`,
`depth_max`, `stacks`, `parents`, `negative_self`, `errors`, `raw_wall_total_s`,
`timebase_ratio`), `timebase`, **`path_classes`** (§2.8), `series`,
`series_truncated`, `open_frames`, `notes`, `loss_modes`.

Loss modes, stated in the document itself:

* **SIGKILL / OOM-kill / `docker kill -s KILL`** — nothing runs; that process's
  document is lost. Nothing is written mid-span by design, so there is no partial
  file to recover.
* an exit that reaches neither `atexit` nor `os._exit` (a C extension calling
  `_exit(2)` directly) also loses it;
* a forked RQ work-horse is covered by `os.register_at_fork` (stack/recorder reset,
  role `work-horse`) plus an `os._exit` shim — only for routes that go through `os`.

`SIGTERM`/`SIGINT` dump and then re-raise/re-exit (`128+signum`); verified, the
handler writes the document once and exits 143.

### 2.8 Path classes (F19/V-d)

Every measured path must be `overlay`/`ext4`/`tmpfs`; `v9fs`, `drvfs`,
`fuse.virtiofs`, `cifs` and `9p` are refused, because a host mount round-trips
per operation (~2.888 ms vs 10.7 µs, t2.3b §3.2) and would dominate the two
highest-ranked hypotheses (HYP-04: 7.1 M `metrics.json` opens; HYP-05: 11–19
re-reads per member).

The exit document carries a `path_classes` block:

```json
"path_classes": {
  "admissible_fstypes": ["ext4", "overlay", "overlayfs", "tmpfs"],
  "refused_fstypes": ["9p", "cifs", "drvfs", "fuse.virtiofs", "v9fs"],
  "method": "mountinfo longest-prefix match (equiv. stat -f -c %T) + os.stat st_dev",
  "paths": {
    "probe_code":    {"fstype": "ext4", "st_dev": 45, "admissible": true, ...},
    "probe_output":  {...}, "staging_root": {...},
    "upload_dir":    {...}, "db_data_dir":  {"exists": false, "reason": "..."}
  },
  "inadmissible": [], "unknown": [], "verdict": "clean"
}
```

Five labels: `probe_code` (`/opt/probe`), `probe_output` (`/opt/probe-out`),
`staging_root` (captured from the `BatchStaging` the worker was handed),
`upload_dir`, `db_data_dir`. `verdict` is `inadmissible` if any recorded class is
refused, `unknown` if any path could not be seen from inside this container, and
`clean` only when all five are admissible. `unknown` is **not** a pass: the
postgres data directory is usually invisible from the worker's namespace, and
that is recorded as `exists: false` with a reason, never as a silent zero.

`stat -f -c %T` is reproduced without a subprocess: the longest matching mount
point in `/proc/self/mountinfo` names the filesystem, and `st_dev` comes from
`os.stat`. On a platform without mountinfo (Windows) `fstype` is `null` and the
entry is `unknown` — the probe never reports a class it did not read.

## 3. cgroup v2 sampler (CB-2)

```
python .ai/audit/pipeline_report_02/t2.4/cgroup_sampler.py \
  --cgroup-path /sys/fs/cgroup --out <run>/cgroup --interval 1.0 \
  [--worker-pid N] [--postgres-pid N] [--duration 0] [--require]
```

Inputs: `--cgroup-path`, or `--pid`, or `--container NAME` (via
`docker inspect --format {{.State.Pid}}`), plus `/proc/<pid>/cgroup` and the
cgroup2 mount from `/proc/self/mountinfo`.

Outputs: `<out>/cgroup-samples.jsonl` (one object per tick, `t_mono` + `t_utc` +
raw counters + per-tick `rates`) and `<out>/cgroup-summary.json` (first/last,
whole-window rates, footprint registers, sampler self-cost).

**Sampled:** `cpu.stat` (all keys; `usage_usec`, `nr_periods`, `nr_throttled`,
`throttled_usec` named), `cpu.max`, `cpu.pressure` (both lines, see below),
`memory.stat`, `memory.current`, `memory.events`, `io.stat`, and
`/proc/<pid>/status` for the worker and the postmaster.

**Memory: what is and is not a footprint measure.** `memory.current` and
`memory.peak` both cover "page cache **and** anonymous memory", and `memory.peak`
can only be reset by writing to it — impossible on a read-only `/sys/fs/cgroup`,
so it accumulates across B1–B3 (t2.3b §1.2/§7.3, `pipeline_report_02` §6.2).
Therefore:

* `memory.peak` is **not read at all**;
* `memory.current` survives only as `memory.current_raw_cache_inclusive`, a
  labelled raw counter;
* the footprint proxies are `memory.stat.anon` (cgroup anonymous memory) and
  `VmHWM`/`VmRSS` per process (`worker` and `postgres` registers, each with
  `available` and a `reason` when it cannot be resolved);
* `memory.stat.file`, `pgscan`, `pgsteal`, `pgscan_direct`, `pgsteal_direct` are
  recorded and differenced as the cache-state fingerprint that t2.3b FP-3 needs
  to refuse a paired comparison made in two different cache states.

**CPU pressure is kept but demoted.** `cpu.pressure` `full` is *defined* as zero
for CPU ("CPU full is undefined at the system level … set to zero for backward
compatibility"), so a detector using it can never fire (t2.3b §2, X-3). The field
is still read, marked `full_known_zero_for_cpu: true` and `role:
"diagnostic_only"`, and the actual throttling signal is `cpu.stat`:
`throttled_share = Δthrottled_usec / Δusage_usec` (G1-f), `throttle_ratio =
Δnr_throttled / Δnr_periods`, with `throttle_authority: "cpu.stat"` in every
sample and rate row so no consumer can mistake the pressure file for the gate.

**Path discovery on Docker Desktop (Windows/WSL2).** The daemon's cgroup tree is
inside the `docker-desktop` WSL2 VM, so `/sys/fs/cgroup` from PowerShell is not it
and `--container/--pid` cannot work from Windows. Two routes work: run the sampler
**inside the measured container** with `--cgroup-path /sys/fs/cgroup` (with a
private cgroup namespace that path *is* the container's cgroup) — its CPU is then
charged to the measured cgroup, which is why `sampler_cost.cpu_share` is always
written and S03's 1 % abort criterion applies to it; or a helper container with
`--pid=host -v /sys/fs/cgroup:/host-cgroup:ro`.

**Process register limit.** Inside the worker's own PID namespace the worker is
discoverable (cmdline scan for `rq_worker_wrapper`), but **postgres is not** — it
is another container. The postmaster needs a second sampler inside the db container,
or `--pid=host` plus `--postgres-pid`. Unresolvable registers record
`available: false` with that reason, never a zero.

**Fallback when the path is unavailable.** `cgroup-summary.json` with
`available: false`, the exact `reason`, the `tried` list and a `fallback` note;
exit **0** by default, **3** with `--require`.

## 4. Benchmark stack (CB-4a)

`bench/docker-compose.bench.yml` — derived from base + B07 + the previous stage
definition, with: project `mkobi-t2`; own `postgres_data`/`app_data`/`redis_data`;
**no** `build:`, **no** `../src`; no `nginx` (production profile); `app` on
`127.0.0.1:18890` only; control image `mkobi/codex-review:182` (overridable via
`BENCH_IMAGE`); B07 managed bounds on app **and** rq-worker; worker 4 CPU / 5 GiB no
swap, db 2 CPU / 2 GiB no swap; db carries `shared_preload_libraries=pg_stat_statements`,
`pg_stat_statements.track=all`, `log_min_duration_statement=0`.

Read-only mounts added for the harness: **none on a measured path.** The probe
code lives in the named volume `probe_code`, seeded once by the one-shot
`probe-seed` service and mounted read-only at `/opt/probe`; probe documents go to
the named volume `probe_out` at `/opt/probe-out`. Both are the docker root (ext4
in the VHDX) — the admissible class. The host binds exist **only** on
`probe-seed`, which performs no part of a measurement and exits before the worker
starts (`rq-worker` has `depends_on: probe-seed: service_completed_successfully`,
so a run cannot start uninstrumented). `pyyaml`-free static reasoning about this
is `preflight.py`'s `path_classes` check, and the empirical confirmation is the
`path-classes.json` receipt `run_step.ps1` takes inside the worker and the db
container.

`../alembic` + `../alembic.ini` remain bind-mounted for parity with the base file.
Nothing under `alembic/` is read during ingestion, but the honest claim is still
**"no `../src` mount"**, never "no `../` mounts" (T20 R11) — and now, additionally,
"no host mount on any path the measurement reads".

`bench/bench.override.yml` changes the image on `migrate`, `app` and `rq-worker`
only, from `BENCH_CANDIDATE_IMAGE`; the Dockerfile to build it is
`bench/Dockerfile.candidate`. Both render correctly under `docker compose config`.

Nothing starts this stack.

### 4.1 S00b — the mount-class positive control

An invariant is only worth what its detector can see, so `mount_control.py` proves
the detector discriminates: it creates 64 × 4 KiB files in a container-local
volume and in a host bind, times `open+read+close` over both, and **fails** below

```
median(host per open) / median(local per open) >= 10          (--min-ratio)
```

```
docker compose -p mkobi-t2 -f …/docker-compose.bench.yml --profile control \
  run --rm mount-control
```

It runs only under `--profile control`, never during a measured step, and its
whole purpose is the host bind it carries — that bind is the independent variable,
not a delivery mechanism. A *negative* result ("the detector does not
discriminate") is the finding, and the floor is not lowered to make it pass:
t2.3b §3.2 records that Docker Desktop has changed attribute-cache timeouts across
releases, so the ratio is re-established per campaign rather than assumed.

## 5. 35-member driver (CB-3)

```
python .ai/audit/pipeline_report_02/t2.4/bench/run_full.py \
  --base-url http://127.0.0.1:18890 \
  --out <run>/driver --run-tag B1 \
  --poll-interval 2 --poll-deadline 2400
```

HTTP is not re-implemented: the request sequence (login → `packages/theiss/apply`
→ batch create → 35 × upload → finalize → poll to a terminal state with
`time.perf_counter` → `package-query`) is executed by
`.ai/audit/pipeline_report_01/t1.4/campaign/e2e/client.py` as a child process,
exactly as the Task 1 runner does. Token refresh is inherited from that client's
401 re-login loop; so is its limitation (a 401 outside the poll loop aborts).
This driver never starts a worker.

Outputs in `--out`: `result.json`, `client.json`, `driver.log`.

`result.json` carries: `ok`/`failures`, ids, member count and names, **input
identity** (per-member sha256, total bytes, deterministic aggregate digest + the
inputs needed to check F13), terminal status, `counts`, `rows.match` against
7,112,420, `phases` (`finalize_to_terminal_s`, `poll_delay_subtracted_s`,
`t_e2e_s`), `charts`, `polling`, `health`. The write count (893) and the per-graph
row vector are recorded as `observable_from_http: false` — they come from the
oracle export (§F O2/O3).

Exit codes: 0 ok, 1 assertion failed, 2 tooling/health failure, 3 no client document.
`--dry-run` validates member resolution, digests and the child command without HTTP.

## 6. Quiescence

Two halves, because neither can see the other's domain.

### 6.1 In-guest: `preflight.py`

```
python .ai/audit/pipeline_report_02/t2.4/bench/preflight.py \
  [--json <run>/preflight.json] [--disk-path <docker root>] [--min-free-gib 70]
```

| Check | Refuses when |
|---|---|
| `dataset` | not 35 files / 352 112 434 B / **4 212 736 734 B expanded** / largest 11 827 524 B. Expanded bytes are the gzip ISIZE trailer |
| `envelope` | any B07 managed bound differs from `docker/docker-compose.b07.override.yml` on `app` or `rq-worker`, or the worker/db `mem_limit`/`memswap_limit` differ |
| `stack` | `../src` mount; **a `tests/dashboard_packages` mount or `MKOBI_PROBE_EVIDENCE_DIR`**; no `probe-seed` service; publishing 18880–18882; missing 18890; missing image/probe wiring |
| **`path_classes`** | **any measured path is a host bind.** `/opt/probe`, `/opt/probe-out`, `/app/data` and `/var/lib/postgresql` must each be served by a named volume; with `--path-classes <receipt>`, every recorded `fstype` must be `overlay`/`ext4`/`tmpfs`, and the probe root may not be `unknown` |
| `disk` | free bytes < 70 GiB |
| `ports` | 18890 bound, or 18880–18882 bound (the reference stack then is not stopped) |
| `quiescence` | a `mkobi-t2*`/`mkobi-t22*`/`mkobi-t20*`/`mkobi-e2e*` container is **running**, or a `mkobi-082-review182` container is **running**. Stopped reference containers are reported, not failed (F15) |

Exit 0 pass, 1 assertion failed, 2 a check could not be evaluated (docker
unreachable, dataset missing) — fail closed, never skip.

Verified failure modes (static, no container): a `../shim:/opt/probe` bind makes
`path_classes` fail with the exact source; a receipt recording `probe_code` as
`9p` fails; a receipt with an unprovable probe root fails; an `overlay`/`ext4`
receipt passes.

### 6.2 Host-side: `bench/quiescence.ps1`

The in-container sampler **cannot see Windows processes** (t2.3b X-5), so
`D.3.4`/`G.4.6`/`V-g` are unenforceable from inside the VM. This script is the
host gate and it writes the evidence it used:

```
pwsh -File .ai/audit/pipeline_report_02/t2.4/bench/quiescence.ps1 -Step S11 \
  -OwnedContainers 'mkobi-t2-db-1','mkobi-t2-redis-1' \
  [-FirstStep] [-LedgerPath …] [-LastStepEndUtc …]
```

| Check | Refuses when |
|---|---|
| `containers` | any `mkobi`/`mkobi-test`/`mkobi-t2`/`mkobi-082-review182` container is **running** and is not in `-OwnedContainers`; docker unreachable ⇒ exit 2 |
| `host_idle` | any 1 s sample of `Win32_Processor.LoadPercentage` in a continuous `-MinHostIdleSeconds` (default 60) window exceeded `-MaxIdleCpuPercent` (default 10) |
| `docker_vhdx` | a transient offender (vssadmin, wbadmin, diskshadow, defrag, Optimize-Vhd, robocopy, 7z, Compact, backup, OneDrive) runs, or the vhdx's length/`LastWriteTimeUtc` changed across a `-VhdxProbeSeconds` window, or no vhdx is observable |
| `since_previous_step` | < `-MinSinceLastStepMinutes` (default 15) since the last `finished_utc` in the campaign ledger, or no ledger and no `-LastStepEndUtc` and no `-FirstStep` |

Receipt (`-Out`, default `.ai/tmp/t24-evidence/<step>/quiescence.json`): every
check with `ok`/`detail`/`data`, the CPU sample vector, the vhdx before/after
observations, the ledger source, and an explicit `limitations` list (point-in-time
assertion; NTFS last-access may be disabled, so `access_changed` is advisory;
`MsMpEng` is recorded, not failed). Exit 0 pass, 1 fail, 2 tooling.

## 7. The authorised command sequence (not run)

```powershell
# S00/S06 + the host gate + S00b control. The dev stack must already be stopped (§9).
docker compose -p mkobi down            #  <- operator action, not this harness
python .ai/audit/pipeline_report_02/t2.4/bench/preflight.py --json .ai/tmp/t24-evidence/S00/preflight.json
pwsh -File .ai/audit/pipeline_report_02/t2.4/bench/quiescence.ps1 -Step S00 -FirstStep

# S01/S00b — stack up (probe-seed copies the probe into a named volume first),
# then prove the mount-class detector discriminates before trusting it.
docker compose -p mkobi-t2 `
  -f .ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml `
  --env-file <private bench env> up -d
docker compose -p mkobi-t2 --profile control `
  -f .ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml `
  run --rm mount-control          # must report ratio >= 10

# one-line, disposable database only
docker compose -p mkobi-t2 exec db psql -U postgres -d bidb -c "CREATE EXTENSION IF NOT EXISTS pg_stat_statements"

# S03 — sampler inside the measured container (that path IS its cgroup); the
# postmaster register needs a second sampler in the db container.
docker compose -p mkobi-t2 exec -d rq-worker /app/.venv/bin/python `
  /opt/probe/cgroup_sampler.py --cgroup-path /sys/fs/cgroup `
  --out /opt/probe-out/cgroup --interval 1 --require

# S10/S11 — every step, in order, with the runtime path-class receipt:
pwsh -File .ai/audit/pipeline_report_02/t2.4/bench/run_step.ps1 -Step B1 -RunTag B1 `
  -EnvFile <private bench env> -Control
```

`run_step.ps1` is the glue for the probe lifecycle: it stops the worker (which is
what makes the probe write its exit document) and then `docker cp`s
`/opt/probe-out` out of the container **before** any `down -v`, because the
evidence lives in a named volume, not on a host path. It also writes
`path-classes.json` (`stat -f -c %T` inside the worker and inside the db) and
re-runs `preflight --path-classes` on it, so an inadmissible class stops the step
instead of surfacing after a 35-minute run.

Join keys: `result.json.batch_id` ↔ the probe document's `batch.id`; the probe's
`timebase.ratio` must be inside `[0.998, 1.002]` or the run is void; the probe's
`path_classes.verdict` must be `clean` (or every `unknown` explained); the
sampler's `t_mono` window brackets the driver's phases.

## 8. Nothing outside `.ai/` was touched

`git status --porcelain` shows only pre-existing dirt (the files t2.0 §2 already
listed: `.ai/plans/*`, `.ai/research/*`, `.ai/tasks/done/*`, `.opencode/…`, one
frontend test) plus the untracked `.ai/audit/pipeline_report_02/` this work lives
in. No `src/`, `tests/`, `docker/` or `alembic/` file was created, edited or moved;
in particular `tests/dashboard_packages/pipeline_evidence.py` is read-only to this
task, which is exactly why §2.5 vendors it.

## 9. Current host state — action required before any load step

Measured at build time with read-only `docker ps`:

* the reference stack `mkobi-082-review182-*` is **present but stopped** (5
  containers, 0 running) — correct, and it must stay that way (F15);
* a **foreign development stack is running**: `mkobi-app-1`,
  `mkobi-rq-worker-1`, `mkobi-db-1`, `mkobi-redis-1`, `mkobi-test-test-db-1`,
  `mkobi-test-test-redis-1`, plus `qdrant`; `mkobi-frontend-1` and
  `mkobi-migrate-1` are exited.

**The `mkobi` dev stack must be stopped before any load-generating step.** It is a
co-resident CPU/I/O consumer in the same WSL2 VM: it steals vCPU time, it warms and
evicts the one shared page cache (t2.3b P1/FP-3), and it is invisible to the
in-container sampler. `preflight.py` correctly flags it — the `quiescence` check
reports it as `foreign_running` (host-interference risk, i.e. the V-g signature) —
and `quiescence.ps1` fails the `containers` check for the same reason. Neither is a
false positive: the V-g two-signature rule exists precisely so a steady host tax
cannot hide inside an A/A/A triple (t2.3 §6.3).

## 10. What was executed while building this

| Check | Result |
|---|---|
| `py_compile` on all nine Python files | pass |
| `ruff check --isolated --select E,F,W,I,B,UP,SIM` (line length 100) | pass |
| `shim/test_recorder_parity.py` (vendored vs `pipeline_evidence.Recorder`) | **PASS** — 5 names, 9 samples, 0 problems, including `reset()` state |
| `shim/test_span_model.py`: exact nesting self-time; two concurrent tasks do not charge each other; `to_thread` child has no parent while the awaiting task absorbs its wall; descriptor restore by identity for plain/static/classmethod/async **and both new manager methods**; row-hook table (`args1`/`args2`/`graphs`/`one`) and the presence of the three new seams; timebase verdict; per-row coalescing | pass (7 checks) |
| `activate()` with a missing `mkobi` package | returns `False`, writes a document with `install.error` per seam, exit 0 |
| Double `activate()`; SIGTERM handler | idempotent; dumps once and exits 143 |
| Inert path (no `MKOBI_PROBE_DIR`) | imports nothing, writes nothing |
| `cgroup_sampler.py` against a synthetic cgroup (with a decoy `memory.peak` present) | 4 samples; `memory.peak` never read; `memory.stat`/`current_raw_cache_inclusive`/`cpu.pressure.full_known_zero_for_cpu`/`throttle_authority` all correct; unavailable path returns `available: false` + exit 3 with `--require` |
| `run_full.py --dry-run --members 2` | member resolution, digests, child command rendered; no HTTP |
| `preflight.py` on this host | 7/7 pass (with the foreign-stack warning) |
| `preflight.py` **negative** path-class tests | a `../shim:/opt/probe` bind fails with the exact source; a receipt recording `probe_code` as `9p` fails; a receipt with an unprovable probe root fails; an `overlay`/`ext4` receipt passes |
| `test_span_model.py` path-class check | `overlay`→admissible, `9p`→refused, absent path→`exists:false`, every kept class in the admissible set, block carries all five labels (verdict here: `unknown`, i.e. no mountinfo on Windows — the honest answer) |
| `docker compose config` (bench, bench+candidate, `--profile control`) | renders; `probe_code`→`/opt/probe`, `probe_out`→`/opt/probe-out`, `probe-seed` present and depended on, `mount-control` gated behind the `control` profile; no host bind on any measured path |
| `quiescence.ps1`, `run_step.ps1` | **parsed only** (`[Parser]::ParseFile`, 0 errors). Not executed: they sample host CPU, probe the vhdx and drive containers |

## 11. UNVERIFIED

Everything below needs a container, a Windows host probe, or a future tree. Each
is also stated in the module docstring that owns it.

**Closed by the path-class change (no longer listed):** that the probe was
delivered over an inadmissible class, and that the harness had no way to notice.
The delivery is now a named volume seeded by a one-shot service, the invariant is
asserted statically *and* on a runtime receipt, and the detector itself is proven
by S00b — so "we do not know whether the probe path was a bind mount" is no
longer an open question. What remains open about it is item 1 below.

1. **That a named volume's mountinfo `fstype` is literally `ext4` on this Docker
   Desktop.** The admissible set accepts `overlay`/`overlayfs`/`ext4`/`tmpfs`, but
   the name this daemon reports for a volume mount was never observed. If it
   reports something else (e.g. a `fuse` variant), the runtime receipt fails
   closed and the set must be extended deliberately — not guessed at now.
2. **That the `probe-seed` copy yields a shim the `app` user can read.** The
   command does `mkdir -p` + `cp -a` + `chmod -R a+rX` as root into a fresh
   volume; the intent is right, the runtime permission outcome is unobserved.
3. **That `docker cp` retrieves the exit document** from the stopped worker's
   volume. `run_step.ps1` depends on it; `docker cp` from a stopped container is
   documented behaviour but was not exercised.
4. **That the S00b control actually shows ≥ 10×.** Never run. A negative result is
   a legitimate finding about the *detector*, not a reason to lower the floor.
5. **That `stat -f -c %T` inside the db container reports the volume class.**
   `run_step.ps1` records it; the db side of `path-classes.json` is unproven, and
   the probe deliberately records `db_data_dir` as `exists: false` from the
   worker's namespace rather than guessing.
6. **That `staging_root` is captured on a real run.** It comes from a
   `BatchStaging` argument; a run that fails before `prepare_batch` yields
   `unknown` for that label, which is correct but untested end to end.
7. **`sitecustomize` is actually imported first** in `mkobi/codex-review:182`. A
   competing `sitecustomize`/`usercustomize` earlier on `sys.path` would silently
   shadow this one, and the probe cannot detect that it was shadowed. `PYTHONPATH`
   now carries only `/opt/probe/shim`, which removes one class of shadowing, not all.
8. **RQ's work-horse exit route** reaches the `os._exit` guard or the inherited
   `atexit`. `os.register_at_fork` is known to run; which exit path
   `main_work_horse` takes in this RQ version was not observed.
9. **That the vendored recorder never diverges.** The parity test is the guard and
   it can only run where `tests/` exists — never inside the measured image, where it
   prints `SKIP`. A divergence introduced in a future edit is caught on the host/CI,
   not in-container.
10. **The real overhead of this seam set at 7.1 M rows**, now with one more per-row
    seam (`canonicalize_dims`) and a second clock read per span. The per-row seams
    are coalesced and can be disabled; the percentage is unmeasured.
11. **Whether the two clocks are actually readable/consistent in the target
    container.** `CLOCK_MONOTONIC_RAW` exists on Linux; the observed ratio in that
    kernel/VM pair was not measured here (Windows has no such clock, so the local
    run exercised only the "unavailable" branch plus an injected one).
12. **`AsyncSession.commit` is the only commit entry point** the worker reaches at
    this revision; a subclass override in the image would not be patched.
13. **Which cgroup files the worker container exposes** (`memory.stat` keys,
    `cpu.max`, `cpu.pressure`, `cpu.stat.local`). Missing files are reported per
    sample; which ones are missing is unknown, and `cpu.stat.local` (the only file
    that includes *inherited* throttling) may be absent.
14. **That the postmaster is resolvable** in the topology the operator chooses. Only
    the failure path is implemented and exercised; the success path never ran.
15. **The sampler's own CPU cost** at 1 Hz, and therefore whether S03's 1 % abort
    criterion is met — measurable with `--duration` and `sampler_cost.cpu_share`.
16. **Whether `quiescence.ps1` behaves as parsed.** It was syntax-checked, never
    executed. Unproven in particular: the vhdx discovery paths on this Docker
    Desktop version, whether `Win32_Processor.LoadPercentage` tracks a Defender
    scan, and whether a real Docker Desktop vhdx is stable over a 5 s window while
    containers are running from a *previous* step (it should be quiescent, but this
    was not observed).
17. **`chart.code` equals `charts.json[].id`.** Count and uniqueness are hard
    assertions; equality is recorded as `declared_alignment` and does not fail a run
    until confirmed once.
18. **The F13 digest construction.** The plan names the value `d8340def…4564` but
    not its algorithm; the harness emits the digest inputs and marks
    `f13_verified: null` with the reason.
19. **`counts.aggregate_rows` equals the persisted row count at 35 members.** HTTP
    cannot prove persistence; `verify_e2e.py` plus the oracle export does.
20. **The 70 GiB threshold applies to the filesystem that actually backs
    `postgres_data`** (t2.3b X-7: in-VM `df` reports the sparse VHDX). `--disk-path`
    must be pointed at the Windows volume; `quiescence.ps1` records the vhdx itself.
21. **That `pg_stat_statements` can be created in this image's `postgres` 18** and
    that `log_min_duration_statement=0` does not change the measured statement path
    beyond what A.2 declares.
22. **`docker compose config` is not a runtime validation.** Port conflicts, cgroup
    limits and healthcheck behaviour are still unproven; S05's 1-member smoke run
    exists to detect them.
