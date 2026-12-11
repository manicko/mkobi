# PERF-01 baseline (task 370): the 11-archive managed import and the full-dashboard read

| Field | Value |
| --- | --- |
| Task | `370` — capture the PERF-01 performance baseline |
| Milestone | `PERF-01` |
| Repository | `C:\py_dev\mkobi\.worktrees\neon-pixel` (`worktree/mkobi-neon-pixel-926ae853`) |
| Revision measured | `688d10a023d7f7ff7aabfa3966040d47f932bd2f` (`git rev-parse HEAD`) |
| Revision class | planning-only re-pin of `040dd7f9`; carries **no** PERF-01 implementation commit |
| Measured at | 2026-12-11T20:16Z – 2026-12-11T21:30Z (single sitting, one stack, one revision) |
| Baseline status | **contended, as measured** — the host was not quiesced, by maintainer decision |
| Machine-readable record | `.ai/tmp/370/baseline.json` (+ per-run artefacts under `.ai/tmp/370/`) |

Every number below is labelled **measured** (read from a shipped signal or a
container counter during the run) or **derived** (arithmetic over measured
values). Nothing is extrapolated from another corpus, another envelope or
another revision.

---

## 0. Verdict in one paragraph

On the unmodified implementation, pin `688d10a0`, one 11-member managed batch of
the Theiss corpus (`C:\py_dev\mkobi\data\tmp_uploads\theiss\data`) **completes** in
a median **675.98 s** of total wall (**653.22 – 749.08 s**, n = 3), of which
preparation is **165.5 s** median measured by the worker's own
`preparation_completed.duration_ms` and publication is **489.17 s** median
measured by `publication_committed.store_ms`; the worker's peak RSS is
**405.7 MiB** median of its **512 MiB** limit (**375.2 – 436.3 MiB**). Every run
stores exactly **677,349** rows for **1,044,533** source / **886,198** eligible
rows and publishes revision 1 on attempt 1. The full-dashboard read of all eleven
charts is a median **6,101.6 ms** client / **6,088.0 ms** server for **877,003**
bytes and **3,303** rows, all eleven charts `complete` with `metric_coverage`,
no `OUTPUT_LIMIT`. Two conditions are part of the record rather than hidden:
the corpus is admitted only under a recorded policy (the shipped budgets refuse
it), and the shipped **900 s** managed-job deadline **does** refuse it on this
host under load — one full attempt was lost to it at 900.47 s before the run set
was restarted with a recorded 3600 s deadline. All three reported runs use that
recorded deadline; none of them was near it (max 749.08 s, 21 % of it).

---

## 1. Pin: the measured revision, and the proof it is pre-change

Commands and their exact output (`git` run in the worktree root):

```text
$ git rev-parse HEAD
688d10a023d7f7ff7aabfa3966040d47f932bd2f

$ git status --porcelain -- src tests alembic frontend docker
(empty)

$ git merge-base --is-ancestor 040dd7f9 HEAD ; echo $?
0

$ git diff --stat 040dd7f9..HEAD -- src tests alembic frontend docker
(empty — 0 lines)

$ git log --oneline 040dd7f9..HEAD
688d10a0 plan(PERF-01): record the single-pass rules and author the load-performance set
```

The re-pin the task anticipates, recorded explicitly:

- **Why the base moved** from the plan-time `040dd7f9` to `688d10a0`: the single
  planning/authoring commit `688d10a0` (plan 96, the ten PERF-01 task files,
  roadmaps and documentation). It is code-identical to `040dd7f9`: the diff over
  `src tests alembic frontend docker` is empty and `040dd7f9` is an ancestor.
- **Ancestry against the batch**: the measured revision contains none of the
  implementation commits of `369` – `378`; none of them existed at measurement
  time (`git log --oneline HEAD` is `688d10a0`, `040dd7f9`, `41cd01c4`, …). A tree
  carrying `369` would have shown it here and the run would have been refused.
- **The working tree is not empty, and that is recorded rather than papered
  over.** `git status --porcelain` (all paths) lists seven pre-existing,
  uncommitted modifications, all under `.ai/`, authored before this task ran and
  left untouched by it:

  ```text
   M .ai/plans/96-dashboard-performance-and-single-pass-architecture.md
   M .ai/tasks/todo/370-capture-perf-01-performance-baseline.yaml
   M .ai/tasks/todo/371-execute-canonical-transformation-once-per-member.yaml
   M .ai/tasks/todo/372-vectorise-blank-numeric-diagnostics.yaml
   M .ai/tasks/todo/375-derive-annual-and-weekly-completeness-census.yaml
   M .ai/tasks/todo/376-derive-segment-completeness-and-missing-dimension-counts.yaml
   M .ai/tasks/todo/378-verify-perf-01-before-and-after.yaml
  ```

  These are the authoring revisions of the batch's own task files (the text this
  task was issued against). They are not code, and the code paths
  (`src tests alembic frontend docker`) are empty both at the start and at the
  end of the campaign. Any other reading of "empty `git status --porcelain`" is
  unavailable in this worktree without discarding another lane's work, which
  this task may not do.

**This task changed no code, no test and no setting.** The only repository
writes are this report, the scratch artefacts under `.ai/tmp/370/`, and the
task-file move to `done/`.

---

## 2. Environment (frozen before the first measured run, reused verbatim)

Source: `.ai/tmp/370/env-manifest-v2.json` (**measured**).

| Item | Value |
| --- | --- |
| Host | `DESKTOP-9NDDTM0`, AMD Ryzen 7 250, 16 logical CPUs, 15,645 MiB RAM |
| Engine | Docker `29.9.2`, API `1.56`, Compose `5.6.1` |
| Compose project | `mkobi-neon-pixel-926ae853` (derived from the worktree path) |
| Host ports | app `23372`, dev DB `23373`, frontend `23374` |
| Images | `mkobi/app:local-mkobi-neon-pixel-926ae853` (`0dd1e6915166`), `mkobi/migrate:…` (`c37e592cc710`), `mkobi/rq-worker:…` (`1592425a981f`), `mkobi-neon-pixel-926ae853-frontend:latest` (`df688947b631`) |
| Worker container | `mkobi-neon-pixel-926ae853-rq-worker-1`, `NanoCpus=500000000`, `Memory=536870912`, `MemorySwap=1073741824` |
| App container | `NanoCpus=1000000000`, `Memory=1073741824` |
| DB container | `NanoCpus=1000000000`, `Memory=1073741824` |
| Redis container | `NanoCpus=500000000`, `Memory=268435456` |
| Frontend container | no limits (`NanoCpus=0`, `Memory=0`) — dev Vite server, started by the shipped `up` |
| PostgreSQL | `19.0 (Debian 19.0-2.pgdg12+1)`, `shared_buffers=128MB`, `work_mem=4MB`, `effective_cache_size=4GB`, `jit=off`, `track_io_timing=off`, `max_connections=100` |
| Redis | `8.2-alpine`, healthy, `PING → PONG` (authenticated probe) |
| Corpus | 11 archives, `34,220,706` compressed bytes (**measured**, `.ai/tmp/370/env-manifest-v2.json`) |
| Database at start | fresh volume, migrated, `8,855 kB` |

### 2.1 The exact start command

`.env` was **not** edited. The overrides were passed as process environment
variables to the shipped entry point, which forwards the environment to Compose
and derives the project, ports and image tag from the checkout path
(`Makefile.ps1:220-221,238-254`):

```powershell
$env:MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES='536870912'
$env:MANAGED_BATCH__MAX_AGGREGATE_ROWS='1400000'
$env:MANAGED_BATCH__JOB_TIMEOUT_SECONDS='3600'      # recorded environment input, see §3
.\Makefile.ps1 up
```

which expands to

```text
docker compose -p mkobi-neon-pixel-926ae853 --env-file .env \
  -f docker/docker-compose.yml -f docker/docker-compose.override.yml \
  up -d --wait --wait-timeout 180
```

Resolved in the running containers (**measured**, `docker inspect`): both `app`
and `rq-worker` carry `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES=536870912`,
`MANAGED_BATCH__MAX_AGGREGATE_ROWS=1400000`,
`MANAGED_BATCH__JOB_TIMEOUT_SECONDS=3600`, `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES=134217728`,
`MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES=104857600`,
`MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES=104857600`,
`MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES=536870912`, `MANAGED_BATCH__CHUNK_ROWS=2000`;
the worker memory is the shipped `536870912` bytes and `0.5` CPU.

### 2.2 A cold-start observation that is part of the environment

On the first `up` of the campaign, `up --wait` returned **1**: the `rq-worker`
health probe
(`python -c "from mkobi.rq_worker_wrapper import check_worker_registered…"`,
10 s timeout, `start_period 60 s`) exceeded its timeout while a foreign
worktree's database was at ~90 % CPU. The probe was run by hand inside the
container at that moment and returned `True` in **20.43 s** (**measured**), so
the worker was functional and the *probe budget* was the failure — the health
state is a monitoring artefact of the contention, not a dead worker. After the
deliberate teardown/recreate in §3 the same probe passed inside its budget and
the second `up` returned **0** with all five services `healthy`. Both facts are
recorded because the first is what the contended host looked like.

### 2.3 Contended-host record (per run)

By maintainer decision the host was **not** quiesced. Live foreign projects
during the campaign (`docker compose ls`, **measured**): `code_base`
running(1), `mkobi` exited(6), `mkobi-acceptance-cosmic-eagle-97a59c66`
running(4)+created(1)+exited(1), `mkobi-gentle-planet-f484d788`
running(5)+exited(1), `mkobi-test-gentle-planet-f484d788` running(2), plus this
task's `mkobi-neon-pixel-926ae853` running(5).

| Run | Free RAM at start | Free RAM at end | Foreign load at start | Foreign load at end |
| --- | --- | --- | --- | --- |
| discarded 900 s attempt | 2,051 MiB | — | `gentle-planet-db` **93.6 %** | — |
| T1 run 1 | **935 MiB** | 2,444 MiB | `gentle-planet-db` **102.8 %**, app 0.2 %, worker 0 %, redis 0.7 % | **no foreign container present in `docker stats`** — the neighbouring stack had been stopped or was recreating; our worker idle at 81.3 MiB |
| T1 run 2 | 3,294 MiB | 2,382 MiB | `gentle-planet-frontend` **50.2 %**, `migrate` 71.2 %, db 0.0 % | app 28.2 %, worker **50.4 %**, db **42.2 %**, redis 5.4 % |
| T1 run 3 | 2,254 MiB | 2,176 MiB | worker **53.1 %**, db 0.6 % | db **82.4 %**, app 9.2 % |
| campaign end | 1,809 MiB | — | — | db **103.6 %**, app 19.7 %, redis 0.5 % |

The foreign landscape **changed during the campaign**, and none of the changes
were made by this task: at the start `mkobi` was exited(6) and
`mkobi-acceptance-cosmic-eagle-97a59c66` was running(4); by the end `mkobi` was
running(3) and the acceptance project had no containers left, while
`mkobi-gentle-planet-f484d788` had been recreated (it vanished from
`docker stats` at run 1's end and came back with a `migrate` container for run
2). Other lanes were active on this host throughout. That is the environment the
maintainer chose to measure in, and it is why the run-to-run spread — not any
single number — is the record.

Sample interval for those figures is one `docker stats --no-stream` snapshot per
probe (`env_probe.ps1`), with no smoothing, and free RAM swung between 935 MiB
and 3,294 MiB across minutes. **The baseline is contended.** Every before/after
comparison inherits this variance, and §8 defines the spread that a difference
must exceed to be a finding at all. A quieter host would be a *different
environment*, not a cleaner sample of this one.

---

## 3. The two policy facts (and the third that had to be recorded)

### 3.1 The shipped budgets refuse this corpus — the override is evidence, not a fix

The corpus cannot be admitted at the shipped values (**measured** against
`ManagedBatchSettings` defaults and the corpus manifest):

| Key | Shipped | Corpus requires | Outcome |
| --- | --- | --- | --- |
| `MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES` | 104,857,600 | **451,412,832** | **refuses** at admission |
| `MANAGED_BATCH__MAX_AGGREGATE_ROWS` | 250,000 | **1,361,260** (pre-`369`) | **refuses** during the merge pass |
| `MANAGED_BATCH__MAX_MEMBER_EXPANDED_BYTES` | 104,857,600 | 45,271,621 | admitted at the shipped value |
| `MANAGED_BATCH__MAX_MEMBER_COMPRESSED_BYTES` | 104,857,600 | 3,451,233 | admitted at the shipped value |
| `MANAGED_BATCH__MAX_TOTAL_COMPRESSED_BYTES` | 536,870,912 | 34,220,706 | admitted at the shipped value |
| `MANAGED_BATCH__MAX_INTERMEDIATE_BYTES` | 134,217,728 | 67,114,023 (**observed**) | admitted, 50 % headroom |
| `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` | 900 | 653 – 749 s quiet, **900.47 s refused** under load | **refused once** — §3.3 |
| `WORKER_MEMORY_BYTES` / `WORKER_CPUS` | 536,870,912 / 0.5 | peak RSS 436.3 MiB | **unchanged** |

The aggregate-row figure is the **pre-change double charge**, and the policy was
chosen to admit it deliberately:

```text
683,911  member-pass part rows   (sum of the eleven members' aggregate_rows)
677,349  merged/stored rows      (the batch's aggregate_rows after the merge)
-------
1,361,260  total rows charged by _Budget.charge_rows on the unmodified tree
```

`MANAGED_BATCH__MAX_AGGREGATE_ROWS=1,400,000 ≥ 1,361,260` admits that charge.
A policy sized to 677,349 would be a *different policy before and after* `369`
(after `369` cuts the charge to 677,349) — a confound, not a comparison. `378`
must reuse **this** policy verbatim.

### 3.2 The worker memory limit is a separate setting and did not move

The admission budgets above are logical admission bounds. The worker container
stayed at the shipped **512 MiB / 0.5 CPU** (`HostConfig.Memory=536870912`,
`NanoCpus=500000000`) for every run; the measured whole-corpus peak was
**436.3 MiB**, i.e. 85 % of the limit, with no OOM kill and no swap thrash
observed (§5.2). No B07-style overlay was used, so the two envelopes this
milestone must keep apart (admission budget vs container limit) stayed apart.

### 3.3 `MANAGED_BATCH__JOB_TIMEOUT_SECONDS` fired once — observed, then recorded as an input

This is the finding the audit's §4.6 predicted as the "unmeasured risk", and it
fired before it was the intermediate-bytes budget. **Discarded attempt** (same
pin, same corpus, admission keys only, `up --wait` exit 1 as in §2.2):

| Signal (all **measured**) | Value |
| --- | --- |
| `stages` (durable) | admitting 7.71 s, queued 3.75 s, **preparing 259.86 s**, **finalizing 640.61 s** |
| `preparation_completed.duration_ms` | **241,266.46** (11/11 members) |
| per-member preparation | 32.28, 22.19, 25.61, 20.06, 20.29, 21.71, 20.99, 20.44, 23.52, 23.22, 9.95 s |
| counters | source 1,044,533; eligible 886,198; member-part aggregate 683,911; expanded 451,412,832; intermediate **67,114,002** |
| failure | `TimeoutError` at `asyncio.timeout(deadline)`, cancellation landed inside `publish_prepared → rebuild_options → save_filter_values` (`asyncpg` `executemany`), `settled status=failed duration_ms=900,474.627` |
| peak RSS | **443.1 MiB** of 512 MiB (preparation), ~250–340 MiB during publication |
| outcome | publication rolled back; `aggregated_data` left 0 rows for that dashboard |

Diagnosis, stated as the measurement supports it and no further: preparation was
~1.45× slower than in the reported runs (241 s vs 135–174 s), the watch window
had only 2.05 GB RAM free and a foreign database at 93.6 % CPU, and the 900 s
deadline expired while the single publication transaction was still running.
**Neither the 512 MiB memory limit nor the 128 MiB intermediate-byte budget
refused the corpus** — the observed intermediate total was 67.1 MB.

The remedy is an **explicit, recorded environment input**, not a silent raise
and not a change to any shipped default: the run set was restarted after
`docker compose … down -v` (this project only) and `up` with
`MANAGED_BATCH__JOB_TIMEOUT_SECONDS='3600'`, which is the one value in this
record that differs from the shipped settings because the corpus did not fit
the shipped one under load. It is recorded in the accepted policy of every
reported batch. `378` must reuse **3600 s** verbatim for a like-for-like
comparison, and a system that claims "the shipped 900 s is enough" must
contradict the attempt recorded above.

The accepted policy frozen on each reported batch (**measured**,
`ingestion_batches.accepted_execution_policy`, identical for all three):

```json
{"version": 2, "max_aggregate_rows": 1400000, "max_intermediate_bytes": 134217728,
 "max_total_expanded_bytes": 536870912, "max_member_expanded_bytes": 104857600,
 "execution_duration_seconds": 3600, "max_total_compressed_bytes": 536870912,
 "max_member_compressed_bytes": 104857600}
```

---

## 4. T1 — the eleven-archive managed import (n = 3)

One fresh disposable `theiss` dashboard per run (`package preview → apply` with
no target), one managed batch of **eleven members declared `extension: "csv.gz"`**,
every member uploaded sequentially, then `finalize` and poll to terminal. The
shipped rehearsal helper hardcodes `extension: "csv"` and is refused at creation
for a `.csv.gz` filename, so the declaration is corrected in the harness under
`.ai/tmp/370/` (`baseline_lib.CompressedBatchApi.create_batch`), not in `tests/`.

### 4.1 Run set

| Signal | Run 1 | Run 2 | Run 3 | Median | Min | Max | Spread |
| --- | --- | --- | --- | --- | --- | --- | --- |
| batch | `e224fac7…` | `493df57a…` | `9ed454f6…` | — | — | — | — |
| status / attempts | completed / 1 | completed / 1 | completed / 1 | — | — | — | — |
| **total wall** `created_at→finished_at` (s) | **675.982** | **653.215** | **749.081** | **675.982** | 653.215 | 749.081 | 14.2 % |
| admitting (s) | 5.647 | 4.254 | 5.563 | 5.563 | 4.254 | 5.647 | 25.0 % |
| queued (s) | 0.665 | 7.184 | 9.584 | 7.184 | 0.665 | 9.584 | 124.2 % |
| **preparing** span (s) | 183.034 | 147.995 | 190.535 | **183.034** | 147.995 | 190.535 | 23.2 % |
| **preparation** `duration_ms` (s) | 165.477 | **135.110** | 173.731 | **165.477** | 135.110 | 173.731 | 23.3 % |
| **finalizing** span (s) | 486.636 | 493.781 | 543.399 | **493.781** | 486.636 | 543.399 | 11.5 % |
| **publication** `store_ms` (s) | 477.955 | **489.174** | 530.814 | **489.174** | 477.955 | 530.814 | 10.8 % |
| `options_ms` (s) | 0.328 | 4.500 | 6.001 | 4.500 | 0.328 | 6.001 | 126.1 % |
| `overlap_ms` (s) | 0.106 | 0.005 | 0.048 | 0.048 | 0.005 | 0.106 | 208.0 % |
| uploads, all 11 members (s) | 5.441 | 4.075 | 5.281 | 5.281 | 4.075 | 5.441 | 25.9 % |
| peak worker RSS (MiB) | 436.3 | 405.7 | 375.2 | **405.7** | 375.2 | 436.3 | 15.1 % |

`preparing` is the durable stage span (`preparation_started → preparation_completed_at`);
`preparation` is the worker event's own `duration_ms`, i.e. the same interval
measured inside the process; `finalizing` is `finalization → finished_at`; and
`store_ms` is the publication store sub-step from `publication_committed`. The
gap between the `finalizing` span and `store_ms` (≈ 8–13 s) is the finalizing
marker, the atomic commit and the post-commit settlement. The `queued` span
(`queued_at → preparation_started`) is large and unstable — 0.67 s on a
brand-new stack, 7.18 s and 9.58 s after a previous run — and only three
ingestion jobs ran on the queue (no interleaved cleanup job appears in the
worker log); the cause is **not attributed** here, and the value is reported for
what it is. **Nothing here is a single run**: the baseline for each stage is the
median, with the spread beside it.

### 4.2 Row counters (identical in all three runs, **measured** as emitted)

| Counter | Value | Source |
| --- | --- | --- |
| `source_rows` | **1,044,533** | batch `result.counts` |
| `eligible_rows` | **886,198** | batch `result.counts` |
| `excluded_rows` | **158,335** | batch `result.counts` |
| `aggregate_rows` (stored) | **677,349** | batch `result.counts` |
| member-pass `aggregate_rows` | **683,911** | `preparation_completed` |
| `intermediate_bytes` | **67,113,023 / 67,119,445 / 67,133,344** | `preparation_completed` (runs 1–3) |
| `expanded_bytes` | **451,412,832** | `preparation_completed` |
| stored rows in `aggregated_data` | **677,349** per dashboard | DB, after each run |
| `dashboard_filter_values` rows | 1,085 per dashboard (`audience` 3, `category` 9, `period` 1,070, `profile-year` 3) | DB |

The fixture facts this task was written from are reproduced exactly: 1,044,533
source rows, 886,198 eligible, 677,349 stored, 683,911 member-part keys
(a +0.97 % cross-member overcount), 451,412,832 expanded bytes.

### 4.3 Per-member preparation, so a slow member is visible (s, **measured**)

| Ordinal | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Run 1 | 17.792 | 19.661 | 16.476 | 12.824 | 18.685 | 15.985 | 17.496 | 14.376 | 11.195 | 14.617 | 6.110 |
| Run 2 | 12.118 | 12.942 | 12.744 | 10.103 | 15.278 | 11.396 | 13.100 | 14.912 | 10.578 | 15.201 | 5.899 |
| Run 3 | 14.230 | 14.725 | 17.366 | 17.831 | 16.569 | 13.071 | 14.486 | 18.090 | 16.120 | 20.794 | 10.054 |

Per-member durations are `prepared_at − preparing_started_at` from the member's
own durable instants. Member 10 is the short archive (44,533 source rows vs
100,000); no member is an outlier beyond the host's own variance (the slowest,
20.794 s, is in the noisiest run).

### 4.4 Client-side admission (s, **measured**, loopback from the host)

`login` 0.375–0.543 s; `package apply` (not measured as a stage, inside the
harness); `create batch` 0.129–0.253 s; `finalize` 0.140–0.203 s; uploads
4.075–5.441 s for 34,220,706 bytes (**6.3–8.4 MB/s**) over loopback to the app
service, whose own limit is 1.0 CPU; the worker is idle during the upload phase.
The server-side queue span (`queued_at → preparation_started`) is
0.665–9.584 s; see §4.1 for why it is not attributed.

### 4.5 Publication rate, **derived**

`store_ms` covers `PUBLICATION_ROWS_PER_WRITE = 8000`, i.e.
`ceil(677,349 / 8,000) = 85` write transactions: **5.62 / 5.75 / 6.24 s per
write** derived, median 5.75 s. This is the per-write cost *on this host at
0.5 CPU with the JSONB overlap probe still in the tree*. It is **not** the
bimodal 1.4–1.6 s vs 3.1–3.7 s rate observed in the earlier 357 campaign —
that bimodality remains unmeasured here (no per-flush timing ships), and is
listed as a residual in §9.

---

## 5. Peak worker memory

### 5.1 Method (reproducible)

`docker stats --no-stream --format '{{.Name}}|{{.MemUsage}}|{{.CPUPerc}}'`
against `mkobi-neon-pixel-926ae853-rq-worker-1`, once per iteration in a bounded
PowerShell sampler, ~2–3 s per sample (`rss_sampler.ps1`, ~1,300 ms of that is
`docker stats` itself). Peak = maximum `MemUsage` among samples whose timestamp
falls inside the batch's `created_at … finished_at` window. That is a container
cgroup memory figure, not a `/proc` RSS nor `ru_maxrss`; sample density of
2–3 s can in principle miss a spike shorter than the interval, and the record
says so.

### 5.2 Result

| Run | Peak worker RSS | Peak at (UTC) | Samples in window | Configured limit |
| --- | --- | --- | --- | --- |
| 1 | **436.3 MiB** | 2026-12-11T20:43:12Z | 514¹ | 512 MiB |
| 2 | **405.7 MiB** | 2026-12-11T20:55:57Z | 321 | 512 MiB |
| 3 | **375.2 MiB** | 2026-12-11T21:09:16Z | 368 | 512 MiB |
| discarded 900 s attempt | 443.1 MiB | 2026-12-11T20:21:06Z | (preparation) | 512 MiB |

Median **405.7 MiB**, min 375.2, max 436.3, spread 15.1 % — **79.2 % of the
512 MiB limit at the median**, 85.2 % at the observed maximum. The container was
not OOM-killed and no swap pressure was visible: CPU sat pinned at the 0.5-core
cap (≈ 50 % of a core) while memory oscillated 245–340 MiB during publication.
¹ Run 1's window was sampled by two overlapping sampler processes until the
earlier one expired, so its cadence was < 2 s there.

This is a **major finding of the baseline**: the corpus fits the shipped worker
memory limit with ~70–140 MiB of headroom, and the limit is *not* what bounds
the run. The admission-budget override of §3.1 is likewise irrelevant to memory;
the two numbers must never be quoted as one.

---

## 6. T2 — the full-dashboard managed read (n = 3 runs × 3 reads)

### 6.1 Recorded scope, audience and cache state

| Item | Value |
| --- | --- |
| Request | `POST /api/v1/dashboards/{dashboard_id}/package-query` |
| Charts | `chart_ids` **omitted** → all charts the package serves; **11** returned |
| Audience | **`W 30-50`** (the first value the package's own `audience` option page serves; chosen by discovery, recorded per run) |
| Entity scope | `{"dimension_mode": "brand", "entity_ids": []}` (the package declares `entity_scope_v2`; empty = every brand) |
| Period / date interval | **none requested**; the resolved scope is the package default and is recorded per chart: the two annual charts and `brand-year-comparison` report no explicit interval, `weekly-brand-comparison` resolves **153 ISO weeks** (2024-W01 → 2026-W49) each with its prior-year baseline, and the seven profile-family charts resolve the **profile year 2026-01-01 → 2026-12-31** (`context.reference_date` = `2026-12-11`, `business_timezone` = `UTC`) |
| Advertisers / category / measure / profile year | none requested |
| Options | none requested (discovery is a separate, separately recorded call) |
| Store | the store produced by the T1 run in the same numbered run (3 stores × 677,349 rows) |
| Cache state | **"cold" = the first request issued after the import settled**, with no application-level priming; **"warm-1"/"warm-2" = immediate repeats.** PostgreSQL `shared_buffers` and the OS page cache already hold the freshly written store, and no restart was performed between runs, so no true cold-cache read was produced — producing one would change the environment |

The options-only **audience discovery** call is a `package-query` too, and it is
expensive and highly variable on this host: **1.09 / 14.23 / 10.46 s** server
time (**measured**). It is recorded separately and is **not** part of the
eleven-chart figure; a client that must discover the audience pays it.

The scope explains the payload shape: `weekly-brand-comparison` alone is
**590,770 of the 877,499 bytes** and **1,974 of the 3,303 rows**, because it
resolves 153 ISO weeks × the brands the audience serves. A T2 comparison that
changes the weekly scope is not comparable to this one.

### 6.2 Whole-read (all eleven charts), **measured**

| Run | Read | Client wall (ms) | Server `duration_ms` | Payload bytes | Returned rows | `output_limit_reached` |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | cold | 10,083.369 | 10,072.285 | 877,499 | 3,303 | false |
| 1 | warm-1 | 6,101.575 | 6,087.962 | 877,499 | 3,303 | false |
| 1 | warm-2 | 7,041.232 | 7,031.093 | 877,499 | 3,303 | false |
| 2 | cold | 5,010.821 | 4,998.061 | 876,913 | 3,303 | false |
| 2 | warm-1 | 6,038.465 | 6,026.801 | 876,677 | 3,303 | false |
| 2 | warm-2 | 4,022.767 | 4,011.952 | 877,003 | 3,303 | false |
| 3 | cold | **26,126.857** | **26,083.672** | 877,070 | 3,303 | false |
| 3 | warm-1 | 6,696.293 | 6,683.090 | 875,300 | 3,303 | false |
| 3 | warm-2 | 4,246.107 | 4,235.085 | 875,227 | 3,303 | false |
| **all 9** | | median **6,101.6**, min 4,022.8, max 26,126.9 | median **6,088.0**, min 4,012.0, max 26,083.7 | median 877,003 | 3,303 constant | false |
| **cold only** | | median **10,083.4**, min 5,010.8, max 26,126.9 | median 10,072.3 | | | |
| **warm only** | | median **6,070.0**, min 4,022.8, max 7,041.2 (spread 49.8 %) | median 6,057.4 | | | |

Server and client differ by ~11–43 ms (loopback + JSON decode); the server figure
is the authority for server cost. The 26.1 s cold read in run 3 is a real
observation, not a dropped sample: it is the first read issued ~57 s after that
run's publication commit, at the end of a window whose foreign-stack sample
shows `gentle-planet-db` at 82.4 % CPU. That is coincidence of timing, not a
demonstrated cause — nothing here isolates why this one read was 4–5× the warm
reads — so it is kept in the set and it dominates the "all 9" maximum. The
**warm** spread (49.8 %) is the better read-to-read threshold for T2 and is what
§8 quotes.

### 6.3 Per-chart cost, status and completeness (isolated single-chart requests)

The server ships **no per-chart timer**: `request_duration` emits one record per
request. A chart's share of the wide read therefore cannot be read off the wide
request. To give a *measured* per-chart figure, each chart was also requested
**alone** under the same scope, immediately after the wide reads. These are
per-chart **isolated request** durations, not slices of the wide request (an
isolated request repays per-request fixed cost), and they are labelled so.

| Chart | Rows (`true == returned`) | Payload B | Client ms r1 / r2 / r3 | Median ms | Server ms median | Status | `metric_coverage` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `annual-brand-volume` | 124 | 23,574 | 233.0 / 154.9 / 248.3 | **233.0** | 225.4 | complete | present |
| `annual-brand-share` | 124 | 29,777 | 197.7 / 133.3 / 195.9 | **195.9** | 187.1 | complete | present |
| `brand-year-comparison` | 124 | 23,613 | 231.2 / 357.7 / 241.7 | **241.7** | 233.5 | complete | present |
| `weekly-brand-comparison` | 1,974 | 590,770 | 860.6 / 1,303.6 / 1,208.0 | **1,208.0** | 1,199.8 | complete | present |
| `duration-mix` | 92 | 29,989 | 278.7 / 334.6 / 296.0 | **296.0** | 289.2 | complete | present |
| `ad-type-mix` | 70 | 20,511 | 196.7 / 199.6 / 196.1 | **196.7** | 190.0 | complete | present |
| `distribution-mix` | 60 | 18,231 | 233.9 / 211.0 / 196.2 | **211.0** | 190.0 | complete | present |
| `prime-mix` | 95 | 25,353 | 613.0 / 471.3 / 291.9 | **471.3** | 462.7 | complete | present |
| `position-mix` | 192 | 42,802 | 1,325.5 / 857.4 / 436.0 | **857.4** | 847.5 | complete | present |
| `channel-mix` | 403 | 81,510 | 1,352.1 / 1,376.7 / 1,007.6 | **1,352.1** | 1,341.3 | complete | present |
| `weekly-weight-scatter` | 45 facts, 0 rows (payload in `scatter_points`) | 16,204 | 181.1 / 192.8 / 264.7 | **192.8** | 185.0 | complete | present |

Every chart in every run: `status = complete`, `true_row_count ==
returned_row_count`, `metric_coverage` present, no `unavailable_reason`, no
`output_limit`. **No chart family was refused**; completeness is demonstrated,
not assumed. The isolated per-chart durations span 133–1,377 ms client
(median 264.7 ms, spread 469.8 %). That spread is the contention, not the chart:
a per-chart before/after must be a median of ≥ 3 runs compared against its own
spread, and a 2× move seen in one run is not a finding.

### 6.4 Reading the bytes: the payload is counts-identical, not bit-identical

The same chart over three identically-published stores has identical row counts
and values that differ in the **last floating-point digit** (**measured**):

```text
run 1  rows[0].values.value.value = 136.774578381
run 2  rows[0].values.value.value = 136.77457838100003
run 3  (annotations) stack_total   = 1137.0632646600002   vs 1137.06326466
```

That is summation-order non-determinism in the read path (PostgreSQL aggregate
order), not a data difference: all eleven charts have identical row counts and
every differing value agrees to ~1e-15 relative. It is why the wide payload
varies by 0.3 % (875,227 – 877,499 B) across runs. Any later before/after
comparison of chart **values** must use the parity tolerance already pinned by
`test_theiss_grain_parity` (`rel_tol=1e-6`, `abs_tol=1e-9`) and must not use
byte equality of the payload.

### 6.5 Statement-level split

**Not available on this environment.** `track_io_timing=off`, no
`pg_stat_statements`, and no per-statement logging; enabling any of them would
change a PostgreSQL setting, which this task may not do. The split this record
can state is the one the code and the shipped events expose: `scope_census`
runs once per chart (`_census`, one `SELECT`), plus one aggregate per family;
`374` measures the statement count directly and is the task that will replace
this gap. Nothing about "which statement dominates the read" is claimed here.

---

## 7. The run set is one environment, one revision, one policy

| Requirement | Evidence |
| --- | --- |
| One revision | `git rev-parse HEAD` = `688d10a0…` for every run; no code edited between runs (`git status --porcelain -- src tests alembic frontend docker` empty throughout) |
| One stack | `mkobi-neon-pixel-926ae853`, same images (`docker images` digests unchanged), same container limits, never restarted after §3's recreate |
| One policy | `accepted_execution_policy` **identical** on all three batches (§3.3) |
| Interleaving | T1 run → T2 run on the same store, three times, sequentially; no other managed job, upload or query ran in that stack |
| No foreign change | No other compose project was stopped, restarted or reconfigured by this task |

---

## 8. Significance threshold (what `371`–`378` may call a finding)

Read across the three runs, not from any single pair:

| Stage | Spread observed (n = 3) | A difference below this is **not a finding** |
| --- | --- | --- |
| T1 total wall | 14.2 % | < 14 % |
| T1 preparation (event) | 23.3 % | < 23 % |
| T1 publication `store_ms` | 10.8 % | < 11 % |
| T1 peak RSS | 15.1 % | < 15 % |
| T2 wide read (warm) | 49.8 % | < 50 % |
| T2 per-chart isolated | 469.8 % | < 100 % on a stable chart, and never a single run |

Because the host is contended **by decision**, a before/after difference smaller
than the corresponding row above is reported as **not a finding** — neither as
an improvement nor as a regression. `378` should compare medians of ≥ 3 runs and
quote this table; a stage that beats its own spread is the only defensible claim.

---

## 9. What this baseline measured, derived, and did **not** measure

**Measured (shipped signals / counters):**

- `git rev-parse HEAD`, ancestry and code diff (pin, §1).
- `preparation_completed` `duration_ms`, `source_rows`, `eligible_rows`,
  `aggregate_rows`, `expanded_bytes`, `intermediate_bytes`
  (`workers/ingestion_batch_worker.progress`, ~:842-856).
- `publication_committed` `store_ms`, `options_ms`, `overlap_ms`, `revision`
  (`workers/ingestion_batch_worker.publish_prepared`, ~:517-533).
- Durable `preparation_completed_at` and per-member `preparing_started_at` /
  `prepared_at` (`db/repositories/ingestion_batch_repo.py` ~:431, ~:458), and the
  durable stage span chain (`BatchStatus.stages`).
- `BatchCounts` on the terminal status and `accepted_execution_policy` on the
  batch row.
- Container limits (`docker inspect`) and peak RSS (`docker stats`).
- Request `duration_ms` per `package-query` (server) and client wall clock.
- `dashboard_filter_values` and `aggregated_data` row counts.

**Derived (arithmetic over the above, labelled):** per-write publication seconds
(§4.5), row-count identities, percentages and spreads.

**Not measured, and named as residuals rather than guessed:**

1. **Publication-mode bimodality.** The earlier campaign saw two per-write
   modes (1.4–1.6 s vs 3.1–3.7 s for identical row counts). Here only a derived
   mean per write exists (5.62–6.24 s), because no per-flush timing ships. `373`
   must record the mode it observes against *this* mean, and this baseline cannot
   say which mode any run was in.
2. **The in-container per-row Python share.** CPU is known only at the container
   level (~0.5 core pinned); the split between the polars scan, the
   `map_elements` blank predicate and the `json`/`executemany` overhead is not
   attributable from these signals.
3. **A true cold-cache T2 read.** Not produced: it requires a database restart or
   cache drop, i.e. an environment change. "Cold" here means "first request after
   the import", which is process-cold but cache-warm.
4. **Statement-level read split.** §6.5.
5. **Anything about the 35-archive runs.** Run 141 (2,078.91 s, 541.38 s
   preparation, 4 CPU / 5 GiB) is a different corpus, frame and envelope; it is
   an anchor, never a comparison point for these numbers.
6. **`options_ms` / `overlap_ms` behaviour.** Their spread is large (126 % and
   208 %) on absolute values of 0.3–6.0 s and 5–106 ms. Their *cause* is not
   attributed here; only the values and their spread are recorded.
7. **`MANAGED_BATCH__MAX_INTERMEDIATE_BYTES`:** observed peak 67.1 MB against the
   shipped 134.2 MB — **it did not refuse the corpus**, and no override was
   applied to it.

---

## 10. Symbols relied on (no instrumentation was added)

| Symbol | What this record takes from it |
| --- | --- |
| `mkobi.workers.ingestion_batch_worker.progress` (`~:791`, event `~:842-856`) | `preparation_completed` with `duration_ms` and the preparation totals |
| `mkobi.workers.ingestion_batch_worker.publish_prepared` (`~:382`, events `~:517-533`) | `publication_committed` with `store_ms`, `options_ms`, `overlap_ms`, `revision` |
| `mkobi.db.repositories.ingestion_batch_repo` (`~:431`, `~:458`) | batch `preparation_completed_at`, member `prepared_at` (`member_prepared` events, `_elapsed_ms`) |
| `mkobi.core.request_duration` | one `duration_ms` per HTTP request, matched to T2 requests by order inside the window |
| `mkobi.models.ingestion_batch.BatchStatus` / `BatchStageSpan` | durable stage spans, `created_at`, `finished_at`, `result.counts` |
| `mkobi.models.ingestion_batch.AcceptedExecutionPolicy` | the frozen policy quoted in §3.3 |

All of these ship at `688d10a0`. This task added none and changed none.

---

## 11. Replay: exact commands and artefact index

```powershell
# 1. start (from the worktree root; .env untouched)
$env:MANAGED_BATCH__MAX_TOTAL_EXPANDED_BYTES='536870912'
$env:MANAGED_BATCH__MAX_AGGREGATE_ROWS='1400000'
$env:MANAGED_BATCH__JOB_TIMEOUT_SECONDS='3600'
.\Makefile.ps1 up

# 2. freeze the environment
pwsh -NoProfile -File .ai/tmp/370/env_probe.ps1 -Label manifest-v2

# 3. T1 for run N (env probes, bounded RSS sampler, import, raw logs)
pwsh -NoProfile -File .ai/tmp/370/run_t1.ps1 -Run N

# 4. T2 on the store T1 just produced
uv run --no-sync python .ai/tmp/370/t2_run.py --run N --dashboard <dashboard_id>

# 5. aggregate the run set
uv run --no-sync python .ai/tmp/370/aggregate.py --runs 1 2 3
```

| Artefact | Content |
| --- | --- |
| `.ai/tmp/370/baseline.json` | the full machine-readable record: environment, policy, every run's T1/T2 signals, all summaries and spreads |
| `.ai/tmp/370/env-manifest-v2.json` | the frozen environment (§2) |
| `.ai/tmp/370/env-run{1,2,3}-{start,end}.json` | per-run contention windows (§2.3) |
| `.ai/tmp/370/env-campaign-end.json` | end-of-campaign host state |
| `.ai/tmp/370/run{1,2,3}/t1.json` | terminal `BatchStatus`, stage spans, counters, per-member instants, upload timings |
| `.ai/tmp/370/run{1,2,3}/t2.json`, `t2_payload.json`, `t2_per_chart.json` | wide reads, per-chart reads and their chart facts |
| `.ai/tmp/370/run{1,2,3}/worker-rss.csv` | raw RSS samples (§5.1) |
| `.ai/tmp/370/run{1,2,3}/rq-worker-full.log`, `app-full.log` | raw `docker logs --timestamps` for the run |
| `.ai/tmp/370/app-full-final.log` | app log to campaign end (server `duration_ms` for T2) |
| `.ai/tmp/370/run0-timeout-900/` | the discarded attempt that hit the shipped 900 s deadline (§3.3): durable terminal status, stage spans, poll history, RSS samples, and `observation.json` — the worker stage events and the `TimeoutError` traceback transcribed verbatim before the stack was recreated with the recorded deadline |
| `.ai/tmp/370/compare_charts.py` output (§6.4) | the cross-run value comparison |
| `.ai/tmp/370/{baseline_lib,t1_run,t2_run,resume_t1,aggregate}.py`, `{env_probe,run_t1,rss_sampler}.ps1` | the measurement harness, under scratch only (`src/` and `tests/` untouched) |
| `.ai/tmp/370/tests.log` | the task's `tests_to_run` output (§12) |

---

## 12. Verification run for this task

`tests_to_run` from the task file, executed in this worktree against the
`mkobi-test-neon-pixel-926ae853` stack:

```powershell
.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_stage_events.py tests/dashboard_packages/test_batch_stage_timing.py
```

Result (**measured**): **13 passed in 46.19 s** — three cases in
`test_batch_stage_events.py` (ordered trace, failure/retry ownership, no added
statement or status read) and ten in `test_batch_stage_timing.py` (stage order,
per-attempt reset, dead lease, confirmation pause, span truncation, legacy
payload, invariants, the two-statement overhead budget, the eleven-member
payload bound, and the pre-registered latency arm that correctly reports itself
inconclusive). Full output in `.ai/tmp/370/tests.log`; the test stack was
`mkobi-test-neon-pixel-926ae853` (fresh volumes, `test-app` image built from
this revision). No production code, test or setting was modified, so no other
gate applies.

---

## 13. One-paragraph statement for `378` to reuse

At `688d10a0`, on `mkobi-neon-pixel-926ae853` (worker 512 MiB / 0.5 CPU,
PostgreSQL 19.0 at `shared_buffers=128MB`/`work_mem=4MB`), on a host that is
contended by decision (foreign DB 0–103 % CPU, 935–3,294 MiB free RAM), one
eleven-member managed batch of the 451,412,832-byte Theiss corpus completes in
**675.98 s** median total (653.22–749.08), **165.48 s** preparation
(135.11–173.73) and **489.17 s** publication store (477.96–530.81), stores
**677,349** rows from **1,044,533** source / **886,198** eligible, peaks at
**405.7 MiB** worker RSS (375.2–436.3), and serves the full eleven-chart
dashboard read at audience `W 30-50` in **6,088 ms** server / 877,003 bytes /
3,303 rows, all charts `complete`, on the recorded policy
(`max_total_expanded_bytes=536,870,912`, `max_aggregate_rows=1,400,000`,
`execution_duration_seconds=3600`). Differences below the spreads in §8 are
not findings.
