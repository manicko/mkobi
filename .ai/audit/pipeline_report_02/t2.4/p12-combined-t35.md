# P1+P2 combined — T35 confirmation

**Status:** **CLEAN, one observation.** Candidate image
`mkobi/codex-t24-p12:am2b` = `sha256:b6d41440628b...`; worktree `p12-combined`
at `1e8ec62f` with P1 (`@cache` on `_pairing`) and P2 (single-decode preparation),
no P3. Never merged, never deployed; reference stack untouched.

## 1. Component check (combined tree vs control)

Host replay of `prepare_batch` on a 20,000-row member:

| quantity | control | combined |
|---|---|---|
| CSV-plan executions | 18 measured (19 documented) | **1** |
| `metrics_definition` resolutions | 42,506 | **1** |
| `_pairing` calls | 42,506 | 42,506 (cached) |
| `_blank_flag` / `_count` / `_write_parts` | 6 / 2 / 22 | 0 / 1 / 22 |
| `prepare_wall` | 2.686 s | **1.218 s** |
| prepared records | 42,484 | 42,484; 0 missing/extra |

Record content: counts, dims, coverage counts and diagnostics exact; numeric
max_abs **7.1e-15**, max_rel **4.4e-16** (float accumulation; within O5).

Single-member container run `P12c` (arm I): oracle identical to control D1c
(O1 132,104; O3; O4 `9347b14b…`; O6a; counters 23/132,104/8,000/11/1,945).
`prepare_batch` 2.125 s, `r_mdef` 1 call, `T_e2e` 19.16 s (host not matched).

## 2. T35 run (arm U, fresh DB, 35 members, chunk_rows=2000)

| quantity | value |
|---|---|
| `T_e2e` | **862.640 s** (driver wall 903.021 s; worker finalize→terminal 863.64 s) |
| rows / charts / revision | **7,112,420** / 11 / 1 |
| per-graph vector | **557,557 ×6, 565,418, 604,940, 714,924, 815,549, 1,066,247** |
| coverage | 7,112,420 / 7,112,420 |
| counters | **893** flushes / 7,112,420 / 8,000 max / **11** short / **5,557** last |
| digest | `f6a81b0e6f0de7751e90991721c8ee0436dbdd484de1236c43b94eae30e4f1c0` |
| host-load mean | **11.305 %** (895 samples) |
| `RestartCount` delta | 0 on db, redis, app, rq-worker |
| `pg_stat_io` | read 56.34 GB / write 77.64 GB; 7,215 fsyncs, 4,804.6 ms |
| CPU-seconds | **802.97 s** (112.9 s per 1 M rows) |
| envelope | 862.640 s < 2,400 s |

Oracle matches every fixed T35 expectation; no deviation, no timeout.

## 3. Against the T35 distribution (n = 6)

| run | t_e2e | host % |
|---|---|---|
| U8 | 1,562.400 | — |
| U9 | 1,889.753 | — |
| U10 | 2,096.808 | — |
| U11 | 2,009.308 | 15.943 |
| U12 | 1,803.415 | 14.190 |
| U13 | 1,847.555 | 14.715 |
| **P12** | **862.640** | **11.305** |

The candidate is below the minimum by **699.76 s (−44.8 %)**, below the median
(1,868.654) by **1,006.01 s (−53.8 %)**, and at the **0th percentile** of the six.
CPU per 1 M rows falls from 311–363 s (U8-U13) to **112.9 s**.

**Confounder, stated plainly:** host load 11.305 % is **2.9–4.6 points below**
U11–U13 (14.19–15.94 %) and cannot be directly compared to U8–U10 (no series) or
B1 (instrumented, series missing). It is not a quiet-host run: the window-E
1.75–4.92 % runs are far quieter. A 3–4.6 point host credit at the T15 descriptive
slope (~43 s/point) is 130–200 s; even that credit leaves the run ≥500 s below the
minimum. The magnitude is not explained by the host, but without a same-host
control the number is an observation, not a paired effect.

## 5. Same-session control pair

| | candidate P1+P2 | control |
|---|---|---|
| `T_e2e` | **862.640 s** | **1,974.459 s** |
| host-load mean | 11.305 % | 14.222 % |
| CPU-s | 802.97 | 2,350.34 |
| CPU-s / 1 M rows | **112.90** | **330.45** |
| rows / vector / counters / digest / charts | exact | exact |
| `RestartCount` delta | 0 | 0 |
| `pg_stat_io` read / write | 52.47 / 72.30 GiB | 59.05 / 67.22 GiB |
| fsyncs / fsync_time | 7,215 / 4,804.6 ms | 8,790 / 5,750.2 ms |

Absolute delta **−1,111.819 s (−56.31 % of the control)**. The control sits inside
the T35 distribution (above the 1,868.654 s median, below the 2,096.808 s max).

Host model `t = 152.4 + 43.0·host`: predicted candidate 638.5 s (actual +224.1 s);
predicted control 763.9 s (actual +1,210.5 s). The model attributes only
`43.0 × 2.917 = 125.4 s` of the 1,111.8 s difference to host; the remaining 986.4 s
(88.7 %) is outside the model, and the model under-predicts T35 in both arms.

**Weakness:** the control's host mean **14.222 % is 0.22 points outside the
pre-declared 9–14 % band**; the candidate ran 2.917 points lighter. The pair is
therefore labelled **weak**, and no adjustment is applied.

**What the pair does and does not establish.** It is one pair, an observation, not
a significance test. The T35 2.5δ rule with δ ≈ 28 % would need ≈ 70 %; the observed
56.3 % does not meet it, so this is not a PASS. The CPU-per-row advantage survives
beside the control: **330.45 → 112.90 s/M (2.93×)**, measured inside the cgroup, and
the candidate wrote *more* I/O bytes than the control, so the wall difference is not
an I/O artefact. The host confounder is real but accounts for at most ~125 s by the
earlier model; it cannot explain the remaining gap. A same-host paired block would
be required to make a causal claim.

