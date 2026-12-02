# P1 — hoist `metrics_definition` (Amendment 2b)

**Status:** Stage 1 **PASS**; Stage 2 **INCONCLUSIVE** at plain `T15` (§4).
Candidate branch `p1-hoist-metrics-definition` at `1e8ec62f`; candidate image
`mkobi/codex-t24-p1:am2b` = `sha256:f3059ce4b4358bdcebd3095e7b3bdc9e3802efa72274dc8d95da1aef34e61ee5`.
Not merged, not deployed; reference stack untouched and stopped.

## 1. Patch (one file, +7 lines)

`src/mkobi/data/processing/package_batch.py`:

```diff
+from functools import cache
...
+@cache
 def _pairing(measures: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
```

**Why this form.** `_pairing` is a pure function of the chart's `measure_ids` and
the packaged `metrics.json`. Caching its immutable result resolves the definition
once per distinct measure tuple instead of once per aggregate row, removes the
per-row dict/filter work as well, changes no public signature, and exposes the
standard `_pairing.cache_clear()` for test isolation. Every caller only iterates
the returned tuple, so no caller can observe the cache. `metrics_definition()`
itself is unchanged, so a direct caller still gets a fresh validated model.

Focused check (host, worktree source): cached value byte-equal to an independent
uncached resolution; 3 calls → 1 resolution; a second measure tuple → 2;
`cache_clear()` → the next call resolves again. `ruff` (project config) and
`py_compile` clean. The repo-wide pytest import fails on the host venv's missing
`libmagic`, unrelated to this file.

## 2. Stage 1 — component evidence (candidate image, arm I, 1 member)

Control `D1c` (unmodified image, 41.402 s) vs candidate `P1c` (27.217 s), both fresh DB.

| Quantity | D1c control | P1c candidate |
|---|---|---|
| `metrics_definition` calls (`r_mdef`) | **132,104** | **1** |
| `r_mdef` wall | **9.702 s = 23.4 %** of `T_e2e` | **0.000381 s = 0.0014 %** |
| `r_pair` calls / self | 132,104 / 0.688 s | 132,104 / 0.039 s |
| `r_pair_other` (preparation) | 22 calls | 22 calls, 0.0002 s |

`r_mdef` is one call because all 11 charts bind the same measure tuple; the
preparation reduction's 22 `_pairing` calls hit the same cache entry.

Reader subtree, candidate (`rec` → `r_mdef`; parent wall, Σ children, residual):

| level | parent | Σ children | residual | % parent |
|---|---|---|---|---|
| `rec` → `r_hop` + `r_body` | 5.512292 | 5.511363 | 0.000929 | 0.017 % |
| `r_body` → `r_decode.items` | 5.485305 | 5.483823 | 0.001482 | 0.027 % |
| `r_decode.items` → `r_rows` | 5.483823 | 4.637907 | 0.845915 | 15.43 % |
| `r_rows` → `r_cov` (+`r_build`) | 4.637907 | 3.976563 | 0.661344 | 14.26 % |
| `r_cov` → `r_pair` (+covctor) | 3.976563 | 0.039429 | 3.937135 | 99.01 % |
| `r_pair` → `r_mdef` | 0.039429 | 0.000381 | 0.039048 | 99.03 % |

Timebase 0.999966 clean; restart delta 0; path classes as in D1c; six evidence files written.

## 3. Oracle (candidate vs D1c control)

Identical: O1 132,104; O3 11 graphs with the same sorted count vector
`[9945×6, 10090, 10530, 14502, 15876, 21436]`; O4 chart-keyed digest
`9347b14b…c98f` and all per-chart components; O6a 132,104/132,104; O5
`(rows, eligible_facts)` multiset equal; metadata counts, 11 charts,
`published_revision` 1; counters 23 flushes / 132,104 / 8,000 / 11 short / 1,945;
`package_query.options` and `option_controls` equal after excluding the per-run
`elapsed_s` and `dashboard_id`. Only per-run graph UUID keys differ, as designed.

## 4. Stage 2 — paired T15 block

**Tech-lead decision (recorded):** the block runs at plain **T15**, without ballast.
The cost P1 removes (`_pairing` / `metrics_definition`) is linear in **rows written**
and independent of **retained rows**; the ballast exists for retention-sensitive
mechanisms (HYP-01, HYP-P1). The saved cost is row-proportional and is therefore
also present at T35.

### 4.1 Selection and sanity

`S15-A` indices `{1,3,6,8,11,13,16,18,20,23,25,28,30,33,35}` by expanded bytes
(manifest with sha256: `.ai/tmp/t24-evidence/P1-T15/t15-manifest.json`; 15 files,
1,757,646,117 expanded bytes, 153,443,358 compressed).

Actual total **3,121,974** rows (+2.421 % vs the derived 3,048,180) and per-graph
`[246118×6, 249413, 267965, 307851, 358143, 461894]` (deviations +3.00 ×6, +2.93,
+3.36, +0.47, +2.47, +1.08 %). Both are inside the plan's P7/P8 ±5 % bounds; the
derived values are planning bounds, not a fixture (S16c was never produced).

### 4.2 Valid block (`A,B,B,A`)

| run | image | `T_e2e` s | host-load mean | rows | oracle |
|---|---|---|---|---|---|
| A1r | control | 816.497 | 15.748 % | 3,121,974 | EQUAL |
| B1 | candidate | 675.772 | 16.811 % | 3,121,974 | EQUAL |
| B2 | candidate | 671.655 | 16.815 % | 3,121,974 | EQUAL |
| A2r | control | 733.319 | 15.288 % | 3,121,974 | EQUAL |

| pair | Δ (B−A) s | share of control |
|---|---|---|
| A1r → B1 | **−140.725** | **17.235 %** |
| A2r → B2 | **−61.664** | **8.409 %** |

Median Δ **−101.194 s**, median share **12.822 %**. Both signs negative.
A/A spread from the two valid controls: A1r 816.497 vs A2r 733.319 → 83.178 s,
**δ = 10.734 %**, `2.5δ = 207.945 s`. The adjacent A3 anchor is void (below).

Oracle equality across all four: O1 3,121,974; O3 vector above; O4 key-set digest
`30b27f6cd3e03ab59d76169a474a3cb7ab273ac63ed22b1c0ec510fff040d79d` and all
per-chart components; O6a 3,121,974/3,121,974; O5 multiset; counters 394 flushes /
3,121,974 / 8,000 / 11 short / 6,118; 11 charts; `published_revision` 1.

### 4.3 Verdict

**INCONCLUSIVE.** Median share 12.822 % clears the 12.5 % floor but not
`0.6 × 24.3 % = 14.58 %`; both deltas share a sign; `|median Δ| = 101.194 s` is
below `2.5δ = 207.945 s` (δ-limited). The FAIL clause "δ-limited **with flat
component evidence**" does not apply: Stage 1 shows the mechanism collapsed
(132,104 → 1 call; `r_mdef` 23.4 % → 0.0014 %). The result is a positive direction
that the T15 tier's own 10.7 % same-arm spread cannot resolve at n = 2.

### 4.4 Void runs (reported, not substituted)

| step | why void | `T_e2e` | host |
|---|---|---|---|
| P1-A1 | chart read 503: autoanalyze ran after the read, so the managed query planned on empty-table stats | 678.145 s | 11.887 % |
| P1-A2 | chart group 3 returned 401 (token expired during the post-run read) | 873.516 s | 15.898 % |
| P1-A3 | upload 429 rate limit after 9/15 uploads; no `client.json` | — | 8 samples |

A1's 503 was fixed by a pre-query `ANALYZE` hook; A2's 401 by a one-shot re-login
retry; A3 is the upload rate limit (HANDOFF pitfall 10), reached because two void
reruns added 30 uploads. A3's loss cannot change the PASS decision: even a perfect
adjacent anchor leaves the median share (12.8–13.1 %) below 14.58 %.

### 4.5 Harness changes (audit code only, never merged)

`run_measured.ps1`: `-KeepVolumes` (stop containers, `TRUNCATE aggregated_data`,
keep volumes), `-DatasetDir`, `-ClientScript`, `-PreQueryAnalyze`; outcome now
requires `result.ok`, not only a terminal state. `client_analyze.py` (a copy of
Task 1's client): post-terminal `ANALYZE` before the chart read and a 401 re-login
retry. The U13 7.1 M ballast destroyed by the earlier `down -v` remains
unrecoverable and is recorded.

