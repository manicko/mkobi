# DAI-01 option-read benchmark (task 378)

**Verdict: the 200 ms p95 target is NOT met.** The committed harness measures the
options-only read of the shipped store on the documented dataset shape at
**median 2 576.6 ms and p95 3 303.2 ms** over 15 measured runs — 16.5× the
target at p95. The residual is one statement: the grouped option-vocabulary scan,
which accounts for **2 245.0 ms of the instrumented run's 2 576.6 ms (87.1 %)**.
Nothing was tuned, cached out, dropped or narrowed to reach a different number.

## 1. What was measured

The shipped client's options-only body (`chart_ids: []`) with all seven controls
of the `theiss` store — `category`, `audience`, `entity_ids`, `profile-year`,
`period`, `dimension_mode`, `rating` — under one audience (`W 30-50`), one
selected category (`Cat 1`), one selected brand (`B01`) and a profile year
(2026). That selection matters for the statement count: with a category selected,
the four data vocabularies divide into the three predicate groups tasks 371 and
372 pin, plus the period bounds statement.

The read is executed in-process through `DashboardQueryService.query` — the same
entry point the HTTP route uses — inside the adapted test stack, so session
setup, snapshot ownership, guard authorization and statement execution are all
inside the timed window.

## 2. Environment manifest

| Item | Value |
| --- | --- |
| Compose project | `mkobi-test-nimble-circuit-2caa5836` (this worktree's isolated test stack) |
| Application | `mkobi-test-nimble-circuit-2caa5836-test-app:latest`, image id `5ed7801de75f` (built 2026-12-12 10:46 MSK) |
| Python | 3.12.15 (image `test` stage) |
| Database | `postgres:19-bookworm@sha256:f8b826440669ad283328d2ac8326682539eddd91867904ad5abf4ec19269d241`, PostgreSQL 19.0 |
| Database settings | `shared_buffers = 128MB`, `work_mem = 4MB`, `max_parallel_workers_per_gather = 2` |
| Container capacity | 8 CPUs visible to the test-app container |
| Source revision | `53b21f15` plus this task's test-only working tree (no production change) |
| Harness | `tests/dashboard_packages/test_managed_options_latency_benchmark.py` |
| Run log | `.ai/tmp/dai-01/378-benchmark-run.log` |

## 3. Dataset

The documented Theiss store holds **269,892 rows** for one graph (dashboard
`b6c559c8-b912-436e-9735-1ee7e5bfb937`, graph `9ca87ec3-c92d-589f-ac7d-fbb6a60ea594`)
over **1,070 days** (2024-01-01 … 2026-12-05), **3 audiences**, **9 categories**
and **59 brands**. Those numbers were read directly from the running dev stack
(database `bidb`, container `mkobi-db-1`, read-only `psql`).

The harness seeds that **shape** at the **declared row count**: a uniform
synthetic series over the same day range, the same three audience labels, 59
brands and 9 categories, plus a `segment` split that makes every stored `dims`
document unique (1,070 × 3 × 59 × 2 = 378,780 slots for 269,892 rows). The
metrics carry the four resource measures.

Declared difference: the real store is unevenly distributed (89,964 rows per
audience; category shares from 46,650 down to 1,956 rows) while the synthetic
series is uniform. Every latency number below is therefore *the documented shape
at the documented count*, not the production distribution; §6 cross-checks the
shape against the real store.

## 4. Cache protocol and percentile definition

- **Cache protocol.** Three discarded warm-up runs, then 15 measured runs on the
  same session factory: PostgreSQL shared buffers, the asyncpg prepared-statement
  path and the package binding are warm for every measured run. Nothing is
  dropped between runs (no `DISCARD ALL`, no restart, no `pg_prewarm` gimmick),
  and no other client runs in this container.
- **Percentile definition.** Nearest rank on the ascending sample:
  `p95 = values[ceil(0.95 × n) − 1]`; the median is the middle value for an odd
  count and the mean of the two middle values for an even one.
- **What is timed.** Wall clock around one `DashboardQueryService.query` call;
  the per-statement split is captured on the last measured run with
  `before_cursor_execute`/`after_cursor_execute` timestamps.
- **Which invocation the numbers come from.** The run set below is the isolated
  `-s` invocation of the harness (`.ai/tmp/dai-01/378-benchmark-run.log`), with no
  other module running in the container. The mandated `test-select` invocation
  also runs the three contract modules beside it under `xdist`; the harness is
  load-sensitive by design because it measures the shipped path on a shared
  database rather than a fixed machine, so its printed numbers move under that
  co-scheduling. The verdict does not depend on the difference (see §5).

## 5. Run set

| Runs | Median | p95 | Min | Max | Spread | Target | Verdict |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 15 | 2 576.6 ms | 3 303.2 ms | 2 071.6 ms | 3 303.2 ms | 1 231.6 ms | 200 ms p95 | **miss** |

Statement attribution on the instrumented run (2 576.6 ms):

| Term | Time | Share |
| --- | --- | --- |
| Grouped option vocabulary (3 groups, one statement) | 2 245.0 ms | 87.1 % |
| Period bounds (`_observed_bounds`) | 5.0 ms | 0.2 % |
| Non-statement work (snapshot setup, guard authorization, catalog/session reads, assembly) | 326.6 ms | 12.7 % |

The residual term is the option vocabulary scan. It is **the only term that
matters**: even if the bounds statement and every non-statement millisecond were
free, the vocabulary alone (2 245 ms) would still be 11× the target.

## 6. Access path (criterion 2)

The harness EXPLAINs the **exact statement `_observed_bounds` issued**, captured
from the connection (scalar casts included) and re-addressed with its own bound
values — never a select rebuilt in the test. On the 269,892-row dataset:

```
->  Index Scan using idx_aggregated_data_dashboard_graph_date on aggregated_data  (actual time=1.396..1.397 rows=1.00)
->  Index Scan Backward using idx_aggregated_data_dashboard_graph_date on aggregated_data aggregated_data_1  (actual time=0.692..0.692 rows=1.00)
```

No `Seq Scan on aggregated_data`, and the returned bounds equal a typed
`min`/`max` comparison over the same rows (`2024-01-01` … `2026-12-05`). This is
the assertion the small fixture cannot steer, held there as a named skip (owner
DAI-01 implementor, scheduled removal 2027-01-31) and enabled here.

Real-store cross-check, read-only against the dev stack (database `bidb`,
`.ai/tmp/dai-01/378-dev-crosscheck-warm.txt`; second, warm run):

| Statement shape | Plan | Execution |
| --- | --- | --- |
| Period bounds (production shape, literal ids) | two Index Scans of `idx_aggregated_data_dashboard_graph_date`, no seq scan | 6.5 ms |
| Vocabulary over 89,964 audience rows (single scan, four expressions unpivoted) | Bitmap Index Scan of `idx_aggregated_data_dashboard_graph_audience` + unnest + distinct | 2 564.5 ms |
| Vocabulary, audience cleared (269,892 rows) | Parallel Seq Scan | 5 171.6 ms |

The real-store audience-scoped vocabulary scan (2.56 s) and the harness's
synthetic equivalent (2.25 s) agree closely, which is why the shape-based
dataset is used for the run set.

## 7. Contract pinned by the same harness

The same module asserts, on the documented count, that the read issues exactly
**three vocabulary statements and one bounds statement** — no coverage aggregate
(tasks 371, 372). The contract modules additionally pin the option-context
identity (entity/dimension changes do not move it; every predicate slot does),
the options-only `uncomputed` discriminator with its period bounds, the chart
read's exact `observed_only` counters, and the construction rule that no
payload can default to an observed zero.

## 8. What was not done

- No timeout was raised, no statement removed, no guarantee dropped and no scope
  narrowed to approach the target.
- No statement-level caching, materialised vocabulary or per-request memoisation
  was added to make the loop look fast; the harness measures the shipped path.
- No dataset was trimmed: the harness seeds the full declared row count, and the
  real store is left untouched (read-only queries only).

## 9. Residual, ownership and what would move it

The residual is the grouped option-vocabulary statement — a single
`DISTINCT unnest` scan over the option graph's audience/category-filtered rows.
Index and GIN disposition for that scan belong to **339**; chart-read capacity
and the census decision belong to **365**; this task reports the target as
missed with numbers and leaves both guarantees intact.

## 10. Reproduction

```
.\Makefile.ps1 test-select tests/dashboard_packages/test_managed_options_latency_benchmark.py -q -s
```

The harness prints one `378-BENCHMARK {…}` JSON line with the run set, the
per-statement split and the verdict, and one `378-PLAN` block with the captured
statement's plan. The module takes about four and a half minutes in this
container: the 269,892-row insert with its seven indexes dominates, and the 18
reads cost roughly 45 s.
