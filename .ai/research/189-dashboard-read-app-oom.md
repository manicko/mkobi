# Task 189 — Isolate the app OOM observed during the dashboard read replay

**Type:** research. **No production change.** **Signed:** DeepSeek V4.1 Flash, 2026-12-01.
**Evidence:** `.ai/tmp/189-evidence/` (scratch, untracked). **Task file:** `.ai/tasks/done/189-…_DONE.yaml` (closed at `836ec1c7`).

## Revision note (post-validation, rev 2)

Independent validation (`.ai/tmp/validate-189.md`, ACCEPT-WITH-NOTES) accepted the
mechanism and the three-arm design and rejected the **proposed corrective boundary**
as incomplete, together with two of the acceptance criteria. This revision changes
**only** the document; no measurement was re-run, no production file was touched, and
the closed task file is untouched.

| change | why |
|---|---|
| §9 boundary extended to **both** branches of the same endpoint (`get_by_dashboard_id` *and* `get`) and to the sibling entity reads in `graph_repo` | V1 (BLOCKER): `GET /data/aggregated?…&graph_id=…` (`routes/data.py:211`) calls `graph_repo.get()`, whose cascade reaches `Graph.aggregated_data` **and** `Graph.dashboard → Dashboard.aggregated_data` (the whole table). Fixing only `get_by_dashboard_id` leaves the OOM reachable on the same URL. |
| §9 acceptance criteria replaced by the validator's AC1–AC7 (quoted verbatim) | V2 (BLOCKER): the old check (a) — "no `SELECT … FROM aggregated_data` without a `LIMIT`" — **rejects the correct fix**, because the per-graph `SELECT count(*)` is unbounded by design and has no `LIMIT`. V3: the old check measured the **managed** fixture, where the route raises at the first `GraphDataResponse`, so the 20,000-row payload was never exercised. V6: a 0.5 s non-idle-backend sample cannot be a gate. |
| §9 adds the two missed precedents: `user_repo._identity_select` and `dashboard_package_service._GRAPH_DIFF_COLUMNS` | The invariant "never eager-load `aggregated_data`" is already enforced in this codebase four times; the fix follows an established pattern rather than inventing one. |
| §0/§5.3/§6.3 `ClientWrite` restated | V5: the blocked writer is the **app's own asyncpg connection** (app-side backpressure), not the HTTP client. The conclusion is unchanged; the old wording pointed at the wrong component. |
| §5.1 timeout timing restated to the recorded value | V11: the 30 s deadline could not even be **serviced** until 21:01:12; "fired at 21:00:30" was an inference. |
| §9 `__mkobi_coverage` → 404 promoted to an explicit **separate, sequenced** follow-up with code citations | V7/V14: real, code-proven, and out of scope here, but it decides what the fixed endpoint's user-visible outcome is, so it must be named rather than mentioned. |
| Precision fixes: `BEGIN;` pids (V9), "no selectin statement at all" (V10), the anon-ramp interval (V12), arm A's unsampled tail (V13), the mapper-introspection pointer (V8) | Each was a false or over-rounded statement in rev 1. None changes a conclusion. |

Everything else — the arm table, the arm-C attribution proof, the SQL /
`seq_tup_read` mechanism evidence, the sampler validation and its limits, the missing
arm-A `pg_stat_*` deltas, ±0.11 s sampling / ±1 s alignment, the single-input and
cache caveats, and the first-attempt-only rule — is unchanged and stands.

---

## 0. Answer in one paragraph

The app OOM **requires** the unfiltered legacy `GET /api/v1/data/aggregated?dashboard_id=…`.
It does **not** occur on managed-only reads: arm A served the exact 187 capture
(18 requests, 11 charts) in **3.5 s** with anonymous memory peaking at **125.0 MiB**
of the 1 GiB cap, zero swap, zero `memory.events.max`, zero restarts. It **does**
occur with that request alone, no managed read issued at all: arm C sent one
unfiltered legacy GET on a fresh process and anonymous memory went **118.8 MiB →
925.8 MiB in 9.3 s** (+711 MiB in 4.1 s, from 215.1 MiB at t=5.17 to 925.8 MiB at
t=9.28), reached the 1 GiB cap by ~14 s, swapped out up to 1 GiB, thrashed for a
further 163 s and was OOM-killed (`memory.events.oom_kill = 1`, daemon `oom`,
`die exit=137`).
The mechanism is established by direct SQL observation, not inference: the legacy
route's `GraphRepository.get_by_dashboard_id` issues a plain
`select(Graph)`, and the mapper-level `lazy="selectin"` on `Graph.aggregated_data`
turns that into **one unbounded `SELECT … FROM aggregated_data WHERE graph_id IN ($1…$11)`**
which the planner runs as a sequential scan over all 571,683 rows (584 MB of column
data). That statement was the only statement the legacy request ever issued: it was
still `active` at age **172,207 ms** when the process died, and its backend was
blocked in `ClientWrite` — the **application's own** `asyncpg` connection was not
draining the result set while it materialised it (app-side backpressure; the HTTP
client was still waiting and never timed out). The route's 2,000-row-per-graph /
20,000-row-total caps are applied *after* `graph_repo` returns, and it never returns.
The **same endpoint's other branch** — `GET /api/v1/data/aggregated?…&graph_id=…` —
carries the same cascade through `GraphRepository.get()`
(`routes/data.py:211` → `graph_repo.py:41-44` → `Graph.aggregated_data` **and**
`Graph.dashboard → Dashboard.aggregated_data`), so the defect is one endpoint with two
unbounded entry points, not one repository method (§8.3, §9).
The audit's alleged conflict with the fast `ad-type-mix` retry is not a conflict:
that retry was the **managed** route, which contains no `GraphRepository` call at all
and aggregates in SQL with `LIMIT`.

---

## 1. Pinned identity, envelope and fixture

### 1.1 Revision and image

| item | value |
|---|---|
| measured revision | `39e540379ab74742a642cb912b9a16c56166acf7` (working tree) |
| `src/` compared to the 187 candidate | `git diff --stat 29421a82..39e54037 -- src/` → **empty** |
| image under test | `mkobi/187-candidate:29421a82` = `sha256:f12f7ce841e2826e7842b7807a618efaefdf3541782d09bc3ce458bf044d4f13` |
| compose | `.ai/audit/pipeline_report_02/t2.4/bench/docker-compose.bench.yml` + `bench.uninstrumented.yml` (uninstrumented worker, as in 187) |
| project | `mkobi-189` |

The image is the 187 candidate image; 189's `src/` is byte-identical to it, so the
code that ran is the code at HEAD. Nothing was rebuilt.

### 1.2 Envelope (unchanged; **no limit was raised**)

| service | memory | swap | cpu | source |
|---|---|---|---|---|
| `app` | `1073741824` (1 GiB) | memswap `2147483648` ⇒ 1 GiB swap (`memory.swap.max = 1073741824`) | `1000000000` (1.0) | bench compose `deploy.resources.limits`; observed per arm in `containers-*.json` |
| `rq-worker` | `5368709120` | `5368709120` (no swap) | 4.0 | bench compose |
| `db` | `2147483648` | `2147483648` (no swap) | 2.0 | bench compose |
| `redis` | 256 MiB | — | 0.5 | bench compose |

The 1 GiB app cap is the production envelope (`docker/docker-compose.yml:206-212`),
not a bench artefact; the task forbids raising it and it was not raised.

### 1.3 Database settings (declared per arm and asserted before every sequence)

`log_min_duration_statement = -1`, `pg_stat_statements.track = none`,
`track_io_timing = on`. `run_arm.ps1` read them back from `pg_settings` and refused
any mismatch; all three arms printed `571683|11|1|-1|none`.

### 1.4 Fixture — the 187 pair, re-imported, and proven equivalent

| member | compressed bytes | sha256 (this run = 187's `input-before.json`) |
|---|---|---|
| `data_table_20261023-114606_18.csv.gz` | 10,079,750 | `5bf0f7c377767c1d4982412c07899dbbb9a95872a7f28c03f353b2199c63d5f2` |
| `data_table_20261023-114606_19.csv.gz` | 9,470,501 | `38add8e083eb27e6b4a77e069fd6244ba137847834c9552c1fe93945f32c426a` |

One import through the documented HTTP contract (`harness/import_two_members.py`,
which stops after the terminal batch status and issues **no** read):

| quantity | this run | 187 |
|---|---|---|
| `source_rows` | 200,000 | 200,000 |
| `eligible_rows` | 161,684 | 161,684 |
| `excluded_rows` | 38,316 | 38,316 |
| `aggregate_rows` | 571,683 | 571,683 |
| graphs / dashboards | 11 / 1 | 11 / 1 |
| `published_revision` | 1 | 1 |
| `t_e2e` | 77.705 s | 94.011 s (candidate) |

DB facts measured after the import: `count(aggregated_data) = 571,683`, 11 distinct
`graph_id`s (per-graph row counts 45,788 … 83,745, matching 187's `aggregates.csv.gz`
range 47,142 … 83,745), `sum(pg_column_size(aggregated_data)) = 584 MB` (mean
**1,071 B/row**), `pg_total_relation_size('aggregated_data') = 972 MB`.
Dashboard `5796bfbe-4886-4c29-ba82-fddd5dadb534`, batch
`235ad681-a8b4-4247-931b-67aa70e44116`.

### 1.5 Request parameters and order (identical in every arm)

Actor `t24-operator@example.com` (admin, id `83f3744d-2c48-42e6-98d9-ca6d2973cf3a`),
audience `W 30-50` (the first value the audience control served — the code's
`"Adults"` fallback does not apply, the value is not present), entity scope
`{"dimension_mode":"brand"}`, revision 1.

```
1  POST /api/v1/auth/login
2  GET  /api/v1/dashboards/{id}                      (binding read; scalar config)
3* GET  /api/v1/data/aggregated?dashboard_id={id}    (*arms B and C only; no graph_id, no filters)
4  POST /api/v1/dashboards/{id}/package-query  {chart_ids:[], entity_scope, options:[{audience}]}
5  POST … {chart_ids:["ad-type-mix"],               audience, entity_scope}
6..15  the remaining ten charts, one id per request, in sorted(chart_ids) order
16..21 the six remaining option pages, one control per request
```

Order and ids come from the frozen binding, so they are the binding's `sorted()`
order — the same the 187 capture used, `ad-type-mix` first among the charts.

**No request is retried in any arm.** 187's `capture_charts.py` waited for `/health`
and retried once; that retry is removed here, so a first attempt that stalls is
recorded as a stall and not masked by a recovery. Every request carries
`start_utc`, `end_utc`, `elapsed_s`, `http_status`, `bytes`, `error`, `timeout_s`.

---

## 2. Instrumentation, and the control that validated it

### 2.1 App-cgroup sampler (outside the measured cgroup)

A sidecar container started with `--cgroupns=host -v /sys/fs/cgroup:/h:ro` reads
`/h/docker/<app-container-id>/` every 0.2 s and appends one CSV line:

`idx, uptime, epoch_ms, present, cur, peak, max, swapc, swapmax, anon, file, slab, sock, ptab, kstack, shmem, inact_file, act_file, ev_max, ev_oom, ev_oom_kill, cpu_usec`

Why a sidecar rather than `docker exec` (187's three point samples): an exec inside a
1 GiB cgroup under reclaim can be killed or throttled, and it perturbs the counters
it is meant to measure. The sidecar has its own cgroup, survives the app's death, and
records the death itself (`present=0` while the kernel's cgroup directory is gone).

`cur` (`memory.current`) includes page cache and is reported only for completeness.
The discriminating quantities are `anon`, `swapc` (a lower bound on the peak
anonymous footprint — only anon can be swapped) and `ev_oom_kill`.

**Measured interval** (from the series' own `uptime` column, which is the kernel
clock shared by both containers):

| arm | samples | mean | median | p95 | max |
|---|---|---|---|---|---|
| A | 37 | 0.2172 s | 0.22 s | 0.22 s | 0.22 s |
| B | 1 947 | 0.2161 s | 0.22 s | 0.22 s | 0.23 s |
| C | 1 386 | 0.2146 s | 0.21 s | 0.22 s | 0.23 s |

Sampling error is therefore **±0.11 s** on any instant, and 0.23 s worst case. No
malformed CSV row was produced in any arm (0 of 3,370).

**Wall-clock alignment.** The CSV's absolute column was derived as
`epoch_s*1000 + frac(uptime)*1000`, which is wrong (uptime is anchored at boot, not
at a wall second). Absolute alignment of each series is therefore stated as
**±1 s**; *relative* timing inside a series comes from monotonic `uptime` and is
exact. Two independent checks agree within that bound: arm B's cgroup-absent window
starts at `21:03:02.480` against the daemon `oom` at `21:03:02`, and arm C's at
`21:12:37.590` against the daemon `oom` at `21:12:37`.

### 2.2 Known-allocation control (run before any arm)

300 MiB touched in a container with a 1 GiB cap, sampled by the same script:

| quantity | expected | measured |
|---|---|---|
| `anon` | ≥ 300 MiB | **318,660,608 B = 303.9 MiB** (300 MiB + interpreter) |
| `cur` | ≥ 300 MiB | 330,227,712 B = 314.9 MiB |
| `peak` | ≥ 300 MiB | 330,924,032 B = 315.6 MiB |
| `max` | 1 GiB | 1,073,741,824 |
| `swapc` | 0 | 0 |
| `ev_oom_kill` | 0 | 0 |

The sampler reads the app's cgroup accurately, at the right magnitude, and does not
hallucinate a swap or an OOM.

### 2.3 Known-OOM control (negative-result caveat, stated up front)

A container with a **128 MiB** cap and a 400 MiB allocation: `docker inspect` →
`OOMKilled=true Exit=137`, and the sampler recorded the directory going `present=0`
one tick after the last live sample. It **did not** capture
`memory.events.oom_kill = 1`: the kernel deletes the cgroup directory within the
0.2 s tick in which the kill happens, so the counter can be missed.

Consequence for this report: **the daemon `oom` event plus `die exit=137` plus the
container's `RestartCount` delta are the primary evidence**, exactly as the task
requires, and `ev_oom_kill` is corroboration that happened to be caught in arms B
and C (1 in each) because the container restarts immediately and the counters were
sampled in the same tick. The small control is the honest statement of this sampler's
limit.

### 2.4 PostgreSQL activity sampler (bounded, no logging change)

Every 0.3 s, from inside the `db` container, one `pg_stat_activity` read of every
non-idle backend of database `bidb` (`pid`, `usename`, `state`, `wait_event`,
`query_id`, `age_ms`, first 400 chars of the statement). This is why no logging
setting was changed: the arms keep `log_min_duration_statement = -1` and
`pg_stat_statements.track = none` exactly as 187 declared, and the SQL is observed
through the catalog instead. Per-arm `pg_stat_user_tables` / `pg_stat_user_indexes`
counters were read from the host before and after each sequence.

`docker events --filter label=com.docker.compose.project=mkobi-189` ran for the whole
session; `typeperf \Processor(_Total)\% Processor Time` ran at 1 s for the session.

**Host load, whole session:** 1,062 one-second samples, mean **9.81 %**, p90
**17.38 %**, max **33.30 %**. It is reported, not used as a gate.

---

## 3. Corrections to the premises in the task text

| stated premise | correction (measured here) |
|---|---|
| "timed out after 120 s on the unfiltered legacy request" | The 120 s is the **client's** `httpx.Timeout(120)` (`client.py:358`). The server installs no deadline on that route. In arm C the client's timeout was 300 s and the request still ended at 172.4 s — because the **server died**, not because the client gave up. |
| "On the candidate, `memory.current` was already 1,070,194,688 before the capture" | True as a fact about the *candidate* only, and it was sampled **after** the legacy request had been issued and abandoned. There was no baseline series. 189 replaces it with three 0.2 s series (A: 37, B: 1,947, C: 1,386 samples). |
| "the first ad-type-mix capture disconnected when the app was OOM-killed" | Correct. The capture is a **victim**: in arm B the same chart read served **200 in 1.306 s** at t = +0.8 s after the legacy request, and only the reads issued after the cgroup hit its cap stalled (72.1 s → 503; 69.7 s → 200; 37.2 s → disconnect). |
| "the 0.387 s retry conflicts with the cascade theory" (audit §Verdict) | Not a conflict. See §8. |
| "the DB volumes were destroyed ⇒ fresh import required" | Correct and done; the import reproduced 187's counts exactly (§1.4). |

---

## 4. Arm A — managed-only control

Fresh `app` container (`up -d --force-recreate --no-deps app`) on the same published
data. Window `20:58:27.700Z … 20:58:35.520Z`, 37 samples.

| request | status | bytes | elapsed |
|---|---|---|---|
| `options:audience` | 200 | 2,886 | 0.219 s |
| `chart:ad-type-mix` | **200** | 11,906 | **0.214 s** |
| `chart:annual-brand-share` | 200 | 8,591 | 0.116 s |
| `chart:annual-brand-volume` | 200 | 7,658 | 0.085 s |
| `chart:brand-year-comparison` | 200 | 7,713 | 0.150 s |
| `chart:channel-mix` | 200 | 42,728 | 0.203 s |
| `chart:distribution-mix` | 200 | 9,557 | 0.221 s |
| `chart:duration-mix` | 200 | 14,853 | 0.279 s |
| `chart:position-mix` | 200 | 22,272 | 0.245 s |
| `chart:prime-mix` | 200 | 13,973 | 0.206 s |
| `chart:weekly-brand-comparison` | 200 | 55,349 | 0.130 s |
| `chart:weekly-weight-scatter` | 200 | 9,082 | 0.180 s |
| six option pages | 200 ×6 | 2,615–3,709 | 0.082–0.151 s |

**19 requests (login + 18 measured), all first attempts, all 200, 3.5 s wall, slowest 0.279 s.**

App cgroup over the same window:

| quantity | value |
|---|---|
| `anon` max | **131,022,848 B = 125.0 MiB** |
| `peak` | 140,001,280 B = 133.5 MiB |
| `cur` max | 134,631,424 B = 128.4 MiB |
| `swapc` max | **0** |
| `memory.events.max` | **0** |
| `memory.events.oom_kill` | **0** |
| `RestartCount` | **0** (unchanged) |
| daemon `oom` | none |

PostgreSQL: 22 sampling ticks over the sequence, 17 statement rows, 6 distinct
statements touching `aggregated_data`, **all bounded** — `SELECT min(CAST(dims->>'date'
AS DATE)) … WHERE dashboard_id = $2 AND graph_id = $3 AND dims->>'audience' = …`, an
`EXTRACT(isoyear…)`/`EXTRACT(week…)` variant of it, and three
`SELECT count(*) FROM (SELECT … GROUP BY …)` reads. The oldest was **29 ms**. **Zero**
`SELECT aggregated_data.graph_id … FROM aggregated_data WHERE graph_id IN (…)`
statements — the mapper cascade never fired on this arm.

`app.log`: 18 `Managed package query:` lines, zero `Aggregated data request` lines.

**Arm A result: the managed read path does not reproduce the OOM. Not one managed
request even reached 1 % of the cap's headroom beyond idle.**

---

## 5. Arm B — managed sequence with the legacy request inserted

Fresh `app` container. Order: login → dashboard read → **legacy GET issued on a
background thread at `20:59:53.275Z` with its recorded 120 s client timeout, not
awaited** → audience page and the eleven charts + six option pages on the main
thread. Window `20:59:48.110Z … 21:06:48.570Z`, 1,947 samples.

### 5.1 HTTP first attempts (no retries)

| request | start (UTC) | status | bytes | elapsed | note |
|---|---|---|---|---|---|
| `options:audience` | 20:59:53.276 | 200 | 2,886 | 0.820 s | already 4× arm A |
| `chart:ad-type-mix` | 20:59:54.096 | **200** | 11,906 | **1.306 s** | served *while* the legacy request ran |
| `chart:annual-brand-share` | 20:59:55.403 | 200 | 8,591 | 1.018 s | |
| `chart:annual-brand-volume` | 20:59:56.421 | 200 | 7,658 | 1.086 s | |
| `chart:brand-year-comparison` | 20:59:57.506 | 200 | 7,713 | 1.199 s | |
| `chart:channel-mix` | 20:59:58.705 | 200 | 42,728 | 1.809 s | |
| `chart:distribution-mix` | 21:00:00.514 | **503** | 196 | **72.112 s** | body: `"Managed query exceeded its time budget"` |
| `chart:duration-mix` | 21:01:12.627 | 200 | 14,853 | 1.619 s | |
| `chart:position-mix` | 21:01:14.246 | 200 | 22,272 | 69.702 s | |
| `chart:prime-mix` | 21:02:23.948 | 200 | 13,973 | 1.439 s | |
| `chart:weekly-brand-comparison` | 21:02:25.387 | — | 0 | 37.236 s | `RemoteProtocolError` (process died) |
| `chart:weekly-weight-scatter` | 21:03:02.624 | — | 0 | 0.003 s | connection refused |
| six option pages | 21:03:02.628–02.696 | — | 0 | 0.003–0.020 s | connection refused |
| **`legacy_aggregated`** | **20:59:53.275** | **—** | **0** | **120.003 s** | `ReadTimeout` — zero bytes |

The legacy request produced **no response and no error from the server**: no
`Graphs retrieved`, no `Aggregated data retrieved`, no 4xx/5xx line. Its handler
entry line is present (`21:00` slice, `Aggregated data request: … filters=None`).

The 503 on `distribution-mix` is the managed route's own 30 s deadline
(`SERVICE_UNAVAILABLE`, `"Managed query exceeded its time budget"`). The request
started at `21:00:00.514` and the response was logged and delivered at
**`21:01:12.626`**: the deadline could not even be **serviced** until 21:01:12, i.e.
the event loop ran nothing for ~72 s from 21:00:00.5. The recorded value is the log
line at 21:01:12 — the "fired at ~21:00:30" of rev 1 was an inference and is
withdrawn.

### 5.2 App memory and event timeline

| t (s, from series start 20:59:48.1) | anon | swap | cur | `events.max` |
|---|---|---|---|---|
| 0.00 | 119.2 MiB | 0 | 121.9 MiB | 0 |
| 4.33 | 119.2 MiB | 0 | 121.9 MiB | 0 |
| **5.42** (legacy issued at 5.17) | **202.3 MiB** | 0 | 207.1 MiB | 0 |
| 6.51 | 351.2 MiB | 0 | 356.0 MiB | 0 |
| 7.60 | 472.9 MiB | 0 | 477.9 MiB | 0 |
| 8.69 | 652.4 MiB | 0 | 658.2 MiB | 0 |
| 9.78 | 791.9 MiB | 0 | 797.7 MiB | 0 |
| 10.87 | 957.0 MiB | 0 | 964.4 MiB | 0 |
| **11.95** | **1018.1 MiB** | 57.7 MiB | 1023.9 MiB | **767** |
| 13.04 | 1017.3 MiB | 165.4 MiB | 1023.9 MiB | 1,864 |
| 24.95 | 949.7 MiB | 519.6 MiB | 1023.9 MiB | 3,874 |
| 47.71 | 936.3 MiB | 512.1 MiB | 1024.0 MiB | 8,033 |
| 119.9 (client gave up) | 1007.5 MiB | 530.6 MiB | 1023.9 MiB | 29,976 |
| 189.0 | 940.1 MiB | 1000.3 MiB | 1023.9 MiB | 48,096 |
| 194.4 | — | — | — | cgroup absent 21:03:02.480–02.890 |

Arm maxima: `peak` **1,074,147,328 B = 1024.4 MiB**, `anon` **1,067,778,048 B =
1018.3 MiB**, `swapc` **1,072,648,192 B = 1023.0 MiB (swap full)**,
`memory.events.max` **49,338**, `events.oom` **10**, `events.oom_kill` **1**.

Daemon: `oom` 21:03:02, `die exit=137` 21:03:03, `start` 21:03:03,
`health_status: healthy` 21:03:08. `app.RestartCount` **0 → 1**. `rq-worker`
RestartCount 0 → 0, no oom event.

**Attribution inside arm B:** the anon curve is flat at 119.2 MiB until t = 4.33 s and
starts climbing at t = 5.42 s — the legacy request entered the handler at t = 5.17 s.
The six managed requests issued in the same two seconds cost arm A **+6 MiB in
total**; here, over the same kind of window, anon goes 121.9 MiB (t = 4.33 s) →
1018.1 MiB (t = 11.95 s), **+896 MiB in 7.6 s**. The allocation is the legacy
request's.

### 5.3 The one SQL statement that ran

`pg_stat_activity` (0.3 s) resolved the legacy request to a single backend, pid 798,
executing **one** statement from age **99 ms** to age **189,207 ms**:

```sql
SELECT aggregated_data.graph_id AS aggregated_data_graph_id,
       aggregated_data.id AS aggregated_data_id,
       aggregated_data.dashboard_id AS aggregated_data_dashboard_id,
       aggregated_data.dims AS aggregated_data_dims,
       aggregated_data.metrics AS aggregated_data_metrics
  FROM aggregated_data
 WHERE aggregated_data.graph_id IN ($1::UUID, $2::UUID, $3::UUID, $4::UUID,
       $5::UUID, $6::UUID, $7::UUID, $8::UUID, $9…$11)
```

No `LIMIT`. No `dashboard_id` predicate. It was the statement carried in **558
samples** of that backend's activity, and `wait_event` was **`ClientWrite` in 551**
of them (`-` in 7) — the database backend was blocked writing to the **application's
own connection** (`usename = mkobi_app`), i.e. app-side backpressure: the app was not
draining the result set while it materialised it. The only other statement ever
observed on that backend was a single `SELECT users.…` authentication lookup at
connection start: no `BEGIN;` fan-out, no per-graph `LIMIT` read, nothing else. The
request therefore never reached `get_bounded_aggregated_data`, which is the only place
the `max_rows_per_graph` cap is applied.

DB counters for the arm: `seq_scan` on `aggregated_data` **+1**, `seq_tup_read`
**+418,171** of 571,683 (73.2 % of the table).

---

## 6. Arm C — the legacy request alone (the one targeted probe)

Fresh `app` container, **no managed request at all**: login (scalar), then one
`GET /api/v1/data/aggregated?dashboard_id=…`, client read timeout 300 s.
Window `21:09:40.350Z … 21:14:37.510Z`, 1,386 samples.

### 6.1 Outcome

| request | start | status | bytes | elapsed |
|---|---|---|---|---|
| `legacy_aggregated` | 21:09:45.283Z | **none** | **0** | **172.355 s** → `RemoteProtocolError: Server disconnected without sending a response.` |

The client did not time out (300 s would have been 21:14:45); the **server died at
172.4 s**. App log: `Aggregated data request: … filters=None` at 21:09:45, **no**
`Graphs retrieved`, **no** `Aggregated data retrieved`, no 4xx/5xx; the reconciler's
`Reconciler lease renewal failed while idle` at 21:12:33; restart banner 21:12:41.

### 6.2 Memory timeline (the cleanest attribution)

| t (s) | anon | swap | cur |
|---|---|---|---|
| 0.00 | 118.8 MiB | 0 | 121.4 MiB |
| **5.17** (request entered) | **215.1 MiB** | 0 | 221.1 MiB |
| 6.47 | 437.4 MiB | 0 | 443.9 MiB |
| 7.98 | 677.7 MiB | 0 | 683.3 MiB |
| **9.28** | **925.8 MiB** | 0 | 931.8 MiB |
| 14.43 (cap reached) | 996.2 MiB | 348.1 MiB | 1024.0 MiB |
| 24.72 | 931.2 MiB | 543.8 MiB | 1024.0 MiB |
| 76.12 | 1002.0 MiB | 702.9 MiB | 1024.0 MiB |
| 127.53 | 902.3 MiB | 682.2 MiB | 1023.8 MiB |
| 173.81 | 964.7 MiB | 774.1 MiB | 1023.9 MiB |
| 176.81 | 509.6 MiB | 968.0 MiB | 577.6 MiB |
| 177.03 | 55.1 MiB | 105.2 MiB | 81.4 MiB |
| 177.24 | cgroup absent (killed) | | |

**Anonymous memory grew +711 MiB in 4.1 s** (215.1 MiB at t = 5.17 s → 925.8 MiB at
t = 9.28 s), i.e. +807 MiB in 9.3 s from the series start; the cgroup then stayed
pinned at the cap for ~163 s with continuous reclaim (`events.max` 49,611 over the
arm) and up to 968 MiB of swap.

Arm maxima: `peak` **1,074,184,192 B**, `anon` **1,067,745,280 B = 1018.3 MiB**,
`swapc` **1,072,734,208 B = 1023.0 MiB (swap full)**, `events.max` **49,611**,
`events.oom` **3**, `events.oom_kill` **1**.

Daemon: `oom` 21:12:37, `die exit=137` 21:12:37, `start` 21:12:38, healthy 21:12:43.
`app.RestartCount` **0 → 1**. Worker/db/redis untouched.

### 6.3 SQL: the same single statement, all the way to death

520 samples carried the identical `FROM aggregated_data WHERE graph_id IN (…)`
statement on the legacy backend **pid 6828**; observed ages **74 ms → 172,207 ms**;
`wait_event` = `ClientWrite` in **514** of them, `-` in 6 — again the database backend
blocked writing to the application's own connection, i.e. the app was not draining the
result set while it materialised it. **No other statement was ever observed from pid
6828**; the four `BEGIN;` rows in the same window belong to three sibling pool
connections (pids 6962, 7874, 7875) that sat idle-in-transaction — not to the legacy
request.

DB counters: `seq_scan` **+1**, `seq_tup_read` **+434,001** = **75.9 %** of 571,683.
The unbounded read was killed at three quarters of the table.

**Arm C result: the legacy request alone, with no managed read in flight, reaches the
cap, swaps out ~1 GiB, thrashes for ~160 s and is OOM-killed.** The OOM does not
require the capture, and the capture cannot be its cause.

---

## 7. Verdict

| question | verdict | decisive evidence |
|---|---|---|
| Does the OOM require the legacy request? | **YES** | C: one legacy GET, zero managed requests → `oom_kill 1`, daemon `oom`, `die 137`, RestartCount 1 |
| Does it occur on managed-only reads? | **NO** | A: 19/19 first attempts 200 in 3.5 s, anon 125.0 MiB max, swap 0, `events.max` 0, RestartCount 0 |
| Does the managed path amplify it? | **NO, it is a victim** | B: `ad-type-mix` 200 in 1.306 s at +0.8 s; only reads issued after the cap stalled (72.1 s → 503, 69.7 s → 200, 37.2 s → disconnect) |
| Is it a 186/187 regression? | **NO** | `git diff 29421a82..39e54037 -- src/` empty; measured on the 187 candidate image |
| Is it a fixture artefact? | **NO** | 571,683 rows reproduced exactly; the same endpoint answered in 4.661 s at 44,413 rows in the earlier one-member campaign |

**What the evidence excludes:** a managed-read contribution to the pressure (A);
a role for the worker (no worker oom, no restart, no memory event in any arm); a
role for the database (2 GiB / 2 CPU, no db restart, the planner's own choice of a
sequential scan is not a db fault); a regression in 186's diff; and a *server-side*
timeout (no route-level deadline exists; arm C's request ran 172 s past every client
budget).

**Scope of the verdict.** The measured verdict is about the branch that was measured:
the **unfiltered** list branch. The same endpoint's `?graph_id=` branch is included in
the boundary (§9.1) on code-and-mapper evidence only — it was not exercised
(§8.3, §10.11) — because it reaches the same cascade through `Graph.dashboard →
Dashboard.aggregated_data` and fixing the measured branch alone would leave the OOM
reachable on the same URL.

---

## 8. The mechanism, established — and the audit's "conflict" resolved

### 8.1 The trace

| hop | file:line | what it does |
|---|---|---|
| route | `src/mkobi/api/routes/data.py:75-91` | `GET /aggregated`; `dashboard_id` required, `graph_id`/`filters` optional; **no timeout, no disconnect handling** |
| access + admissibility | `routes/data.py:167-206` | scalar `Dashboard` projection + filter validation — cheap, bounded |
| **graph list** | `routes/data.py:293` → `db/repositories/graph_repo.py:74-89` | `select(Graph).where(dashboard_id=…).order_by(Graph.id)` — **no loader options** |
| **graph (single)** | `routes/data.py:211` → `graph_repo.py:41-44` | `select(Graph).where(Graph.id == id)` — **no loader options**; the *other* branch of the same endpoint, same defect class |
| **ORM cascade** | `db/models/graphs.py:89-101` | `Graph.aggregated_data` **and** `Graph.dashboard`, both `lazy="selectin"` at mapper level |
| **second-hop cascade** | `db/models/dashboard.py:119-124`, `:111-117` | the `Dashboard` loaded by `Graph.dashboard` is itself `selectin`-loaded with `Dashboard.aggregated_data` (the **whole** dashboard's rows) and `Dashboard.graphs` → `Graph.aggregated_data` |
| → unbounded read | SQLAlchemy selectin loader | `SELECT aggregated_data.… FROM aggregated_data WHERE aggregated_data.graph_id IN ($1…$11)`, **no LIMIT**; planner chooses a **sequential scan** of 571,683 rows (584 MB of column data) |
| materialisation | `graph_repo.py:83` (`result.scalars().all()`) | one `AggregatedData` ORM instance per row, each with two JSONB dicts ⇒ ~900 MiB of anon for 571 k rows (1,071 B/row of data, ~1.6× that as Python objects) |
| back-reference cascade | `db/models/dashboard.py:87-157`, `aggregated_data.py:105-117` | every one of the 13 relationships on `Graph`/`Dashboard`/`AggregatedData` is also `selectin` (verified by introspecting the mapper in a throwaway container; `logs/mapper-lazy.txt` holds the introspection script, and its output — `Dashboard` 9, `Graph` 2, `AggregatedData` 2, all `lazy=selectin` — is reproduced below) |
| caps (never reached) | `routes/data.py:198, 295, 304`; `config.py:669-671` | `max_rows_per_graph=2_000`, `max_rows_total=20_000`, applied **inside the loop after `graph_repo` returns** |
| per-graph read | `services/data_service.py:296-302` → `aggregated_data_repo.py:311-353` | the bounded `LIMIT` read, with `noload(dashboard)`/`noload(graph)` — **never issued** in arms B and C |
| assembly / response | `data_service.py:303-311`, `routes/data.py:324-338`, `models/data.py:707-719` | never reached |

Mapper introspection output (throwaway container from the pinned image, no database):

```
AggregatedData.dashboard -> Dashboard            lazy=selectin
AggregatedData.graph -> Graph                    lazy=selectin
Dashboard.accesses -> DashboardAccess            lazy=selectin
Dashboard.aggregated_data -> AggregatedData      lazy=selectin
Dashboard.filter_values -> DashboardFilterValue  lazy=selectin
Dashboard.filters -> Filter                      lazy=selectin
Dashboard.graphs -> Graph                        lazy=selectin
Dashboard.layout -> Layout                       lazy=selectin
Dashboard.processing_config -> ProcessingConfig  lazy=selectin
Dashboard.processing_logs -> ProcessingLog       lazy=selectin
Dashboard.users -> User                          lazy=selectin
Graph.aggregated_data -> AggregatedData          lazy=selectin
Graph.dashboard -> Dashboard                     lazy=selectin
```

### 8.2 Is the bound applied before or after hydration?

**After.** Measured, not inferred:

1. `pg_stat_activity` shows the legacy backend executing the whole-table
   `SELECT … FROM aggregated_data WHERE graph_id IN (…)` for **172.2 s** (arm C) and
   **189.2 s** (arm B) — the entire life of the request — and **no other statement
   from that backend at all** (arm C: none on pid 6828; arm B: one `SELECT users.…`
   authentication lookup at connection start).
2. The route's own log line `Graphs retrieved for dashboard_id=…, count: 11`
   (`graph_repo.py:84`) is absent from every arm, so `get_by_dashboard_id` never
   returned.
3. `seq_tup_read` on `aggregated_data` advanced by 434,001 (arm C) / 418,171 (arm B)
   rows — one partial sequential pass, not eleven bounded reads of ≤ 2,000 rows.
4. If the bound were applied first, the eleven bounded reads would have produced
   eleven `LIMIT` statements; zero exist in either arm's sample.

### 8.3 Does a graph fetch hydrate `aggregated_data` regardless of route, or only on specific paths?

**Only on paths that load `Graph` as an ORM entity without loader options** — and
**both branches of the same HTTP endpoint are in that class.**

* `graph_repo.get_by_dashboard_id` (`graph_repo.py:74-89`) — the branch measured here
  (arm B/C). Call sites: `routes/data.py:293`, `data_service.py:441,459`
  (available metrics/dimensions), `graph_service.py:216` (`list_by_dashboard`). It
  fires **one** `SELECT … FROM aggregated_data WHERE graph_id IN ($1…$11)`.
* `graph_repo.get` (`graph_repo.py:30-52`) — **`routes/data.py:211`, the
  `?graph_id=` branch of the same endpoint**, which no arm exercised.
  `select(Graph).where(Graph.id == id)` carries no loader options, so it fires
  `Graph.aggregated_data` for that one graph **and** `Graph.dashboard`; the loaded
  `Dashboard` entity is itself `selectin`-loaded with `Dashboard.aggregated_data`,
  i.e. the whole dashboard's rows. That is **two `aggregated_data` reads, the second
  unbounded by the requested graph id**, so `?graph_id=<one uuid>` reproduces the
  same OOM at the same scale. This is a code-and-mapper conclusion (no measurement
  was taken for it), and the codebase states the cascade from experience:
  `user_repo.py:27-32` — "an unadorned identity select for a user who owns a
  dashboard eagerly materialises that dashboard's whole aggregate set — **two**
  `aggregated_data` reads of 132,104 rows for one login"; and
  `dashboard_package_service.py:45-47` — "Selecting an ORM entity would trigger its
  selectin relationships, materializing retained aggregates
  (`Graph.aggregated_data`) and the dashboards that own them".
* `graph_repo.get_all` (`:209-232`), `get_by_dashboard_ids` (`:94-128`),
  `get_by_name_and_dashboard` (`:234-272`), `update` (`:151-181`) and `delete`
  (`:183-207`) have the same shape — a bare `select(Graph)`, no loader options — and
  therefore the same defect class. Only `get_by_dashboard_id` and `get` are reachable
  from the legacy endpoint today; the rest are one `select` away.
* The managed path (`routes/dashboard_queries.py` → `DashboardQueryService`) contains
  **no** `GraphRepository`/`get_by_dashboard_id` reference at all
  (`grep` over route, service and repo: one hit, `raiseload("*")` at
  `dashboard_query_service.py:595`) and aggregates in SQL with a row budget, one
  chart at a time. Arm A's 22 `pg_stat_activity` ticks contain no unbounded **aggregate**
  statement, and no **aggregate** selectin statement at all (the selectin reads that do
  appear are bounded metadata: `layouts WHERE id IN ($1)`, `users …`).
* The codebase already enforces "never eager-load `aggregated_data`" in **four**
  places, ad hoc — the fix belongs to that pattern, not to a new one:

  | precedent | file:line | shape |
  |---|---|---|
  | dashboard read | `db/repositories/dashboard_repo.py:31-56` (`_UNUSED_RELATIONSHIPS` + `_metadata_only`) | `raiseload(...)` per unused relationship, `selectinload(layout)` only where needed |
  | user identity read | `db/repositories/user_repo.py:24-40` (`_identity_select`) | `select(User).options(raiseload("*"))`; its docstring names this exact two-hop cascade |
  | package diff read | `services/dashboard_package_service.py:45-53` (`_GRAPH_DIFF_COLUMNS`) | column projection instead of an entity, with the same rationale in the comment |
  | aggregate response read | `db/repositories/aggregated_data_repo.py:55-85` (`_response_columns_only`) | `load_only(...)` + `noload(dashboard)`/`noload(graph)` |

  Why `GET /api/v1/dashboards/{id}` — also a `select(Dashboard)` — is cheap, while
  the legacy graph read is fatal, is entirely explained by the first row of that
  table.

### 8.4 Why the fast retry is not evidence against the cascade

The audit suspected a contradiction: a cascade that costs ~900 MiB and 3 minutes, yet
the `ad-type-mix` retry answered in 0.387 s. There is no contradiction:

1. **Different route.** The retry is `POST /api/v1/dashboards/{id}/package-query`,
   which never calls `get_by_dashboard_id` and never hydrates `Graph` entities. Its
   cost is independent of the aggregate *row count* (one chart = one SQL `GROUP BY`
   with `LIMIT`).
2. **Different process state.** In 187 the retry ran **after** the OOM restart, on a
   135 MB process with the legacy request gone. Measured here in arm B, the same
   chart served **200 in 1.306 s** while the legacy request was already running, and
   the two managed reads that returned 200 after the cap (1.619 s, 1.439 s) show the
   same thing: the managed path's own cost is small; what it suffers is **event-loop
   starvation**, not its own allocation.
3. **The stall was a victim effect.** Every managed read issued before the cgroup hit
   its cap succeeded; the ones issued after it were queued behind a single-process
   event loop that was blocked in the legacy request's hydration and reclaim.

The cascade theory is **confirmed**, not refuted, and the fast retry was never
measuring the same code path.

---

## 9. The smallest corrective boundary

Nothing was changed; this is the recommendation for a follow-up implementation task.
Rev 1 proposed a boundary for one repository method; validation showed that is **not
small enough**, because the same endpoint has a second unbounded entry point.

### 9.1 Scope: both branches of the endpoint, not one method

**Boundary: give every entity-returning `Graph` read that a request path can reach the
loader discipline the codebase already uses elsewhere — do not alter any SQL shape, the
response model, or any cap.**

| branch | call site | repository method | what it hydrates today |
|---|---|---|---|
| list (no `graph_id`) | `routes/data.py:293` | `graph_repo.get_by_dashboard_id` (`graph_repo.py:74-89`) | `Graph.aggregated_data` for all dashboard graphs → **the whole table** (measured: this is the OOM) |
| **single (`?graph_id=`)** | **`routes/data.py:211`** | **`graph_repo.get` (`graph_repo.py:30-52`)** | `Graph.aggregated_data` for one graph, **plus** `Graph.dashboard → Dashboard.aggregated_data` → **the whole table** (code-traced, §8.3) |

The fix is the same one-line-class `options(...)` addition in both methods,
and — for the same cost and the same defect class — in the sibling entity reads in the
same file (`get_all`, `get_by_dashboard_ids`, `get_by_name_and_dashboard`, `update`,
`delete`). Either spelling is acceptable: `raiseload(Graph.aggregated_data)` +
`raiseload(Graph.dashboard)` scoped exactly to what no caller reads, or
`raiseload("*")` as the safer long-term default (the `user_repo._identity_select`
precedent). `noload` would be **wrong**: it hides the access instead of refusing it.

**Fixing only `get_by_dashboard_id` leaves the OOM reachable on the same URL**:
`GET /api/v1/data/aggregated?dashboard_id=…&graph_id=<one uuid>` would still hydrate
the whole dashboard through the two-hop cascade in §8.3, and an acceptance test that
exercises only the unfiltered branch would pass while that path still dies. That is
the specific defect of the rev-1 proposal.

It follows an established pattern, not a new one (§8.3): `dashboard_repo._metadata_only`
(`dashboard_repo.py:31-56`), `user_repo._identity_select` (`user_repo.py:24-40`),
`dashboard_package_service._GRAPH_DIFF_COLUMNS`
(`dashboard_package_service.py:45-53`), `aggregated_data_repo._response_columns_only`
(`aggregated_data_repo.py:55-85`).

### 9.2 Compatibility impact

* **Read paths — all four `get_by_dashboard_id` call sites** (`routes/data.py:293`,
  `data_service.py:441,459`, `graph_service.py:216`) touch only scalar `Graph`
  attributes (`id`, `type`, `name`, `config`, `metrics`, `dimensions`); the API route
  returns `list[GraphRead]` (eight scalar fields, `from_attributes`). None reads
  `.aggregated_data`; none reads `.dashboard`.
* **`graph_repo.get` call sites** (`routes/data.py:211`, `graph_service.py:130,149,185`,
  `dashboard_package_service.py:312,321`) also read scalars only. The last two are
  **write** paths (package change application, graph delete) and must be reviewed as
  such: `Graph.aggregated_data` carries `cascade="all, delete-orphan"`
  (`graphs.py:99`) and a delete flush needs the collection. A `raiseload` **query
  option** does not change the mapper default, so the unit of work is unaffected — but
  the task must say so and the reviewer must check it rather than assume it.
* The response cannot change: the served aggregate rows come from a different,
  `LIMIT`-bounded query (`aggregated_data_repo.py:311-353`), and the repository's own
  docstring says the endpoint "serialises the graph's `id`, `type`, `name` and `config`
  from `GraphRepository`" (`aggregated_data_repo.py:68-70`).
* `raiseload` fails **loudly**: attribute access raises `sqlalchemy.exc.InvalidRequestError`
  (a `SQLAlchemyError`, not a `ValueError`), which the route's generic handler maps to
  a 500 — not a silent full-table load, and not a 404.

**Residual risks this boundary does *not* remove (the task must state them):**

1. **The endpoint still answers 404 on managed data.** See §9.4 — separate task.
2. **The route still has no server-side deadline and no disconnect handling**
   (audit F3). Post-fix the exposure is bounded (one bounded read per graph + counts,
   ≤20,000 rows), but a large unmanaged dashboard can still occupy the single event
   loop for seconds after the client has gone. The managed path's
   `asyncio.timeout_at` + transaction-local `statement_timeout`
   (`dashboard_query_service.py:467-543,580-585`) is the pattern to copy. Separate
   task.
3. **The mapper-level `selectin` default remains.** Any future `select(Graph)` without
   options re-opens the defect; AC6 is the guard.

### 9.3 Acceptance criteria for the follow-up task (the validator's corrected set)

> **Quoted verbatim from `.ai/tmp/validate-189.md` §3(c).** These replace rev 1's
> three checks, which were wrong in two ways: check (a) — "no `SELECT … FROM
> aggregated_data` without a `LIMIT`" — rejects a **correct** implementation, because
> the per-graph `SELECT count(*) … AND graph_id = $n` (`aggregated_data_repo.py:362-397`)
> and the dashboard total count are unbounded-by-design and have no `LIMIT`; and
> checks (b)/(c) ran on the **managed** fixture, where the route raises at the first
> `GraphDataResponse`, so the 20,000-row payload they claimed to bound was never
> built. Rev 1's measured numbers in §4–§6 remain the **diagnostic baseline** for
> these gates; the gates themselves are the ones below.

**Fixture and envelope:** the 189 two-member pair re-imported (571,683 rows, 11
graphs, dashboard `5796bfbe…`, revision 1), app **1 GiB / 1 CPU** (unraised), worker
5 GiB, db 2 GiB / 2 CPU, redis 256 MiB; a fresh app process per arm; **first attempts
only — a retry invalidates the arm**; statement capture **on** for the bench stack
(`log_statement='all'` or `pg_stat_statements.track='all'` is acceptable here; the 189
arms kept them off only to match 187's declared state).

**AC1 — statement discipline (deterministic, no sampling).** One
`GET /api/v1/data/aggregated?dashboard_id=<id>` (no `graph_id`, no `filters`) on a
fresh process must produce, in the captured statement log:
- exactly **11** `SELECT … FROM aggregated_data … ORDER BY … LIMIT $n` row reads (one
  per graph), and
- exactly **11** per-graph `SELECT count(*) … AND graph_id = $n` plus **1**
  dashboard-total count,
- and **zero** statements of the selectin shape `FROM aggregated_data WHERE … graph_id
  IN ($1,…)` and **zero** aggregate statements filtered by `dashboard_id` alone.

**AC2 — statement volume (deterministic).** `pg_stat_user_tables` delta for
`aggregated_data` across the request: `seq_scan = 0`; `seq_tup_read < 1,000`. (Do
**not** use "no statement without LIMIT" — V2.)

**AC3 — the incident is gone (the observed case).** Same request on the 571,683-row
managed fixture: HTTP **404** in ≤ 5 s; app `anon` peak < 250 MiB at 0.2 s sampling;
`memory.events.max = 0`; `RestartCount` unchanged; **no** daemon `oom`; no sampler
"container absent" window.

**AC4 — nothing observable changed (functional).** On an **unmanaged** dataset (rows
without `__mkobi_coverage`), `200` body **deep-equal** to the pre-change body for the
same request: `graphs[]` order (`ORDER BY Graph.id`), each
`graph_id/type/name/data/metrics/dimensions/returned_rows/total_rows/rows_truncated/layout/config`,
and the top-level `total_rows`/`truncated`. Capture the pre-change body on a small
instance (≤2,000 rows, below the caps) where the unfixed code can actually answer.
**AC4b — the adjacency that was untested.** The same equality for `?graph_id=<uuid>`
(this is the branch that V1 otherwise leaves unbounded).

**AC5 — bounded worst case of the fixed route.** On the unmanaged dataset scaled to
≥20,000 serveable rows (so `max_rows_total` binds): `200` in < 15 s, app `anon` peak <
400 MiB at 0.2 s sampling, `memory.events.max = 0`, `RestartCount` unchanged. Score
**`anon` (+ `swapc`), never `memory.current`**.

**AC6 — regression pin in the suite (fast, no container).** A test that (i) asserts
`GraphRepository.get_by_dashboard_id` / `get` emit **no** `aggregated_data` statement
(a `before_cursor_execute` listener counting statements, or equivalent), and (ii)
asserts an access to `graph.aggregated_data` raises `InvalidRequestError` on the
returned objects. This is the criterion that stops the next `select(Graph)` from
re-opening the defect.

**AC7 — invariants.** No change to `max_rows_per_graph` / `max_rows_total`, to any
response model, to the route's SQL shape, or to the database schema; no migration; no
container-limit change.

**What would make these flaky, and how I avoided it.**
- *`pg_stat_activity` sampling in the gate* — the original (a): a 0.5 s sample can miss
  a sub-0.5 s statement (e.g. one graph only) and can miss the request entirely.
  Replaced by AC1/AC2.
- *Wall-clock false failures from cache/visibility-map state* — immediately after a
  bulk import the visibility map is unset, so the `count(*)` index-only scans can fall
  back to heap fetches; a tight budget flakes. Keep AC5 generous (15 s) and, if a
  tighter latency number is wanted, take the median of 3 runs on a warmed table;
  assert **shape** (AC1/AC2) as the pass/fail gate, not latency.
- *`memory.current` includes page cache* — a 20 MB upload's cache would look like a
  leak. Gate on `anon`.
- *A stale/short cgroup window* — the sampler must cover the whole request plus the
  drain, and the arm must assert `samples_absent = 0` (189's arm A stopped 0.4 s
  before the last request ended; do not repeat that).
- *Passing vacuously* — AC4/AC4b are the anti-vacuity criteria: a fix that merely
  short-circuits before the loop passes AC1–AC3 and fails AC4b/AC5.

**Sequencing:** T1 (this read-cost fix) **before** T2
(`__mkobi_coverage` → 404 contract, §9.4). Not cosmetic: if T2 makes the legacy
endpoint *succeed* on managed dashboards, the full 20,000-row payload becomes reachable
on the largest dataset — exactly the case AC5 must have bounded first.

### 9.4 Separate follow-up, sequenced after the read-cost fix: `__mkobi_coverage` → 404

Real, code-proven, and **out of scope for 189**:

* `package_batch.aggregate_record` (`package_batch.py:883-902`) is the **single rule**
  that builds every managed record, and line **901** sets
  `metrics[COVERAGE_KEY] = _stored_coverage(...)` for **every** row
  (`COVERAGE_KEY = "__mkobi_coverage"`, `ingestion_batch.py:22`).
* `routes/data.py:306` flattens `{**dims, **metrics}` into `GraphDataResponse.data`,
  whose annotation is `list[dict[str, int | float | str]]` (`models/data.py:660`) and
  therefore cannot hold the coverage `dict`.
* The resulting `ValidationError` (a `ValueError`) is mapped to **404 NOT_FOUND**
  (`routes/data.py:356-361`).

So on every managed dashboard the legacy endpoint pays the read and answers 404 —
pre-fix the whole table, post-fix one bounded read. **This boundary does not change
that**, so the follow-up must not be sold as "the legacy endpoint works again": the
user-visible contract on managed data is unchanged until T2 rules on it (exclude the
reserved key from the flat rows, tolerate `dict` values, or refuse the route for
managed dashboards with a named error). Each option changes an API response and needs
an explicit product decision, which is why it is its own task and why folding it into
T1 would make T1's "nothing observable changes" property (AC4) unverifiable.

---

## 10. Limits of the evidence

1. **One fixture, one scale.** A single two-member pair at 571,683 rows, 11 graphs,
   revision 1. The cost is demonstrably row-proportional (`584 MB` of column data,
   `1,071 B/row`; the earlier campaign measured 4.661 s at 44,413 rows), but no
   second scale was measured here.
2. **One arm per condition.** Each condition was measured once, in sequence, on a
   shared host. Elapsed times across arms are observational: arm A ran at a different
   moment than arms B and C, and host load varied (session mean 9.81 %, max 33.30 %).
3. **Sampler granularity and error.** 0.2 s interval, so **±0.11 s** (0.23 s worst
   case) on any instant. Absolute wall alignment is **±1 s** (see §2.1); relative
   timing is exact. A sub-200 ms spike between two ticks is invisible.
4. **`memory.current` is cache-inclusive** by construction; every claim above about
   *footprint* is made on `anon` (+ `swapc` as the lower bound), never on
   `memory.current` alone.
5. **The cgroup `oom_kill` counter can be missed** at the moment of death (§2.3). The
   primary OOM evidence in this report is the daemon `oom` event + `die exit=137` +
   `RestartCount` delta, as the task requires; `events.oom_kill = 1` was additionally
   caught in B and C.
6. **`pg_stat_activity` is a 0.3 s sample of *non-idle* backends.** A statement
   shorter than 0.3 s may not appear (the `graphs` select and the `dashboards`
   selectin are in that class). This does not weaken §8.2, which rests on the *long*
   statement being the only one and on the app log's missing completion line, but it
   means "no other statement" means "no other statement longer than 0.3 s".
7. **`seq_tup_read` deltas are cumulative counters read once before and once after**,
   not attributed per statement — but on a three-table sum whose other two tables hold
   12 rows they are still a proof, not a hint (see item 13).
8. **The database's own state is not the explanation and was not instrumented
   further.** `pg_stat_statements.track = none` was kept deliberately (it is the
   declared arm state), so there are no per-statement timings; the bounded activity
   sample plus the app log plus the cgroup series carry the argument.
9. **Page-cache and shared-buffer state carried over** between arms: the same database
   container served all three arms, so arms B and C read a warmer table than a cold
   start would. This biases the *time-to-cap* favourably (they were, if anything,
   faster than a cold run) and does not affect the allocation volume, which is
   determined by the row count.
10. **The 300 MiB / 128 MiB controls validate the sampler on a single allocation each.**
    They prove magnitude accuracy and non-hallucination; they do not calibrate
    per-tick overhead under contention, which is negligible here (the sampler's own
    cgroup is separate).
11. **The `?graph_id=` branch of the same endpoint was never exercised.** None of
    arms A, B and C named a `graph_id`, so the second unbounded entry point
    (`routes/data.py:211` → `graph_repo.get` → `Graph.dashboard → Dashboard.aggregated_data`,
    §8.3) is a **code-and-mapper conclusion**, not a measurement. It is the same
    cascade on the same table and is included in the boundary on that basis; an
    implementation task must measure it (AC4b/AC6) rather than inherit this report's
    confidence.
12. **Arm A's cgroup window ends 20:58:35.520, the last request ends 20:58:35.912** —
    the final 0.4 s, and the tail of the sixth option page, are unsampled. Arm A's
    conclusion does not depend on them (its anon peak is 84 % below the cap and its
    `events.max` is 0 throughout), but a follow-up arm must assert
    `samples_absent = 0` and cover the drain (§9.3, AC5 bullet 4).
13. **The `seq_tup_read` figures are stronger than "corroboration".** The counter set
    sums three tables of which the other two hold 12 rows in total (`n_tup_ins =
    571,695 = 571,683 + 11 + 1`), so `+1 seq_scan` with `+434,001` tuples on
    `aggregated_data` cannot be anything but a partial sequential pass of that table.
    It is part of the proof, not a hint beside it.

---

## 11. Teardown

See `.ai/tmp/189-evidence/TEARDOWN.md`. Owned project `mkobi-189` torn down with
`down -v --remove-orphans`; sidecar and both control containers removed.
Labelled residue query after teardown: containers `[]`, volumes `[]`, networks `[]`,
no container name matching `189`, port 18890 free. The reference stack
(`mkobi-082-review182-*`) and the user's dev stack were never started, stopped or
read. Two daemon `oom` events occurred in the whole session, both on
`mkobi-189-app-1`; no other service ever recorded an `oom`, a non-zero exit or a
restart.

---

## 12. Deviations from the task instructions

1. **Arm B's legacy request was issued concurrently, not 120 s ahead.** The task says
   "inserted immediately before the capture"; the audit's arm spec says "issue … do
   not wait, then run the same capture". I followed the audit. This is a *stronger*
   test (the managed reads had to share the loop with the legacy request from t = 0),
   and arm C closes the attribution gap it leaves by removing the managed reads
   entirely. It is not 187's exact 120 s alignment; that alignment is covered
   indirectly (§8.4 point 2) and would have needed a fourth sequence.
2. **No retry anywhere**, including the single health-wait retry 187's
   `capture_charts.py` performs. Deliberate: a retry is recovery evidence.
3. **A custom read-sequence client and a custom import driver** were written under
   `.ai/tmp/189-evidence/harness/` instead of reusing
   `run_full.py --client-script`, because the stock driver always performs the legacy
   read and asserts the eleven-chart managed read in the same process, so neither the
   managed-only control nor an import-only fixture step is expressible with it. The
   request bodies, order, actor, audience and scope are copied from
   `client.py` / `capture_charts.py`, and the import reproduced 187's counts exactly
   (Table §1.4).
4. **A sidecar sampler replaced 187's `docker exec` point samples** and a bounded
   `pg_stat_activity` sampler replaced statement logging, so the declared arm state
   (`log_min_duration_statement = -1`, `pg_stat_statements.track = none`) could be
   kept exactly.
5. **`PostSeconds` sampling after each sequence** was added so the OOM arrives inside
   the series rather than just after it (220 s for B, 120 s for C).
6. **The first pg-counter read of arm A failed** (the query referenced
   `pg_stat_user_tables.idx_tup_read`, which does not exist; the wrapper wrote an
   empty `lines` array for both phases). Arm A's independence does not rest on it —
   it rests on the cgroup series and the 39 `pg_stat_activity` samples — and the
   defect was fixed before arms B and C. Arm A's exact counter deltas are therefore
   **not** available and are not claimed anywhere in this report.
7. **`epoch_ms` in the raw CSV is not a correct wall clock** (§2.1); it is repaired at
   analysis time to ±1 s and the raw column was left as recorded rather than silently
   rewritten.
