# P3 — drop the unused `aggregated_data.dims` GIN index

**Status:** Stage 0 **PROVEN** (`idx_scan = 0`); Stage 1 **PASS** (index removed, output
and read plans unchanged); Stage 2 **INCONCLUSIVE** at T15 (host-load dominated).
Candidate worktree `p3-drop-dims-gin` at `1e8ec62f`; image
`mkobi/codex-t24-p3:am2b` = `sha256:84e201ed86b0ffea7966dc5f6eff4b9d2f2d3639da884084310df9f4989bb696`.
Never merged, never deployed; reference stack untouched.

## 1. Stage 0 — the index is unused

`pg_stat_user_indexes` after each of the six P2 T15 control runs (3,121,974 rows
and a full chart/options read-back per run): `idx_scan = 0`, `idx_tup_read = 0`,
`idx_tup_fetch = 0`, `last_idx_scan = null` for `idx_aggregated_data_dims_gin`.

Retained T15 relation: table 3,473 MB, indexes 1,755 MB, total 5,229 MB; the GIN
is **84 MB = 4.8 % of index bytes / 1.6 % of the total relation**. At 1 member
(132,104 rows) it is **8.37 MB of 84.88 MB** of index bytes.

`EXPLAIN (ANALYZE, BUFFERS)` on the three read shapes:
* graph+audience count → `Index Scan using idx_aggregated_data_dashboard_graph_audience`;
* `SELECT DISTINCT dims->>'audience'` → Parallel Seq Scan;
* grouped chart query → `idx_aggregated_data_dashboard_graph_audience`.
No plan references the GIN.

## 2. Stage 1 — migration and single-member run

Migration `alembic/versions/000000000004_drop_aggregated_dims_gin.py`
(`DROP INDEX IF EXISTS`; downgrade `CREATE INDEX … USING GIN (dims)`) and the
matching model line removed from `src/mkobi/db/models/aggregated_data.py` (2 files).
Downgrade tested on the P3c database: the recreated definition is byte-for-byte
`CREATE INDEX idx_aggregated_data_dims_gin ON public.aggregated_data USING gin (dims)`;
`upgrade head` drops it again (`alembic_version` 000000000003 → 000000000004 → 000000000003 → 000000000004).

Candidate P3c (arm I, 1 member): GIN absent. Control D1c vs P3c:

| quantity | D1c | P3c |
|---|---|---|
| `write_set_based` wall | 12.319 s | **9.656 s** (−21.6 %) |
| `prepare_batch` wall | 11.509 s | 11.353 s |
| index bytes | 84.88 MB | **76.10 MB** (−8.37 MB) |
| host-load mean | 12.582 % | 10.813 % |
| O1 / O3 / O4 / O6a / counters | — | identical |

`pg_stat_user_indexes.idx_tup_write` **does not exist in PostgreSQL 18**; the
per-index write evidence is therefore the index-byte delta and `pg_stat_io`.
At 1 member the write-path leaf moves, but the host load also moved; this is not
a clean effect estimate.

## 3. Stage 2 — `A,A,B,B,A,A` at T15

Actual valid sequence: A4, A1, B1r, B2r, A5, A6.

| run | arm | `T_e2e` s | host % | restart | io read GiB | io write GiB | CPU s | GIN | oracle |
|---|---|---|---|---|---|---|---|---|---|
| P3-A4 | A | 757.587 | 13.52 | 0 | 17.481 | 21.960 | 948.9 | yes | EQUAL |
| P3-A1 | A | 743.837 | 14.07 | 0 | 17.500 | 22.302 | 974.6 | yes | EQUAL |
| P3-B1r | B | 631.823 | 11.53 | 0 | 16.195 | 18.957 | 827.7 | **no** | EQUAL |
| P3-B2r | B | 723.728 | 13.92 | 0 | 12.863 | 24.490 | 960.9 | **no** | EQUAL |
| P3-A5 | A | 749.935 | 13.08 | 0 | 17.462 | 21.897 | 969.6 | yes | EQUAL |
| P3-A6 | A | 649.969 | 11.58 | 0 | 17.507 | 27.741 | 830.7 | yes | EQUAL |

Pairs: A1→B1r **−112.014 s (−15.059 %)**; A5→B2r **−26.207 s (−3.495 %)**.
Median Δ **−69.111 s**, median share **9.277 %**; both negative.
A/A: A4→A1 −13.750 s (**1.832 %**); A5→A6 −99.966 s (**14.282 %**);
opening→closing A4→A6 −107.618 s (15.292 %). **δ = 14.282 %**, `2.5δ = 266.673 s`.

**Verdict: INCONCLUSIVE.** Median share 9.277 % is below both 12.5 % and
`0.6 × 30.9 % = 18.54 %`; |median Δ| 69.1 s < 266.7 s. Not FAIL: the median
clears `0.25 × 30.9 % = 7.73 %`, the signs agree, and the component evidence is
positive (GIN writes removed, 8.37 MB/index at 1 member).

## 4. Host-load confounder

Across the six runs, duration vs host-load mean: **Pearson +0.894, Spearman
+0.543**; a descriptive linear fit gives `t = 152.4 + 43.0·host`, **R² = 0.799**.
Residuals: A mean **+11.0 s**, B mean **−22.0 s** (B about 33 s faster after the
fit, ≈4.5 %), but the A/A residuals range from −0.7 to +34.8 s and the A/A deltas
from 1.83 % to 14.28 %. The raw 9.3 % median is mostly host; the residual arm
advantage is small and inside the control spread. No adjusted p-value is claimed.

## 5. Failures

The first Stage 2 block (P3-A2, P3-B1, P3-B2, P3-A3, P3-A4) is **void for P3**:
the orchestrator still invoked `P2\run_one.ps1`, so the B runs used the P2 image
(`70ff8693…`) and the GIN was present. Those five runs are excluded. The valid
block re-used the two control runs A4 and A1 as the opening `A,A` and added the
four runs above. `P3-A2`/`P3-A3` remain unused controls.
