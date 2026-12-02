# D1 reader subtree: deployed and verified

Written 2026-11-30. Implementation: `t2.4/shim/worker_probe.py` (seam table, hop
bridge); verification run `D1c` (arm I, 1 member, `T_e2e` 41.402 s, 132,104 rows,
70 reader hops, `install.error = null`); parser
`.ai/tmp/t24-evidence/t24-timing/verify_d1.py`.

## What changed

| plan node | seam | form |
|---|---|---|
| `rec` | `asyncio.to_thread` at the publication call site (marker-scoped) | frame, loop thread, **awaited** wall |
| `r_hop` | two measured boundaries: dispatch→thread start, thread end→resume | accumulator (leaf) |
| `r_body` | `next(iterator)` inside the executor thread | frame, attached to `rec` explicitly |
| `r_decode` | `iter_prepared_graph_chunks` advance (`r_decode.items`) | frame per advance; **self** = decode |
| `r_rows` | `aggregate_record` | F14a row accumulator |
| `r_build` | `r_rows` self (dims/metrics/record, excluding its child) | derived |
| `r_cov` | `_stored_coverage` | F14a row accumulator |
| `r_pair` | `_pairing`, only when called under `r_cov` | F14a row accumulator |
| `r_mdef` | `metrics_definition` | F14a row accumulator |
| `r_pair_other` | `_pairing` reached from `prepare_batch`'s reduction plan | F14a row accumulator |

Nesting across `asyncio.to_thread`: `asyncio.to_thread` copies the calling
context into the worker thread, so the `rec` frame object crosses the boundary in
a `ContextVar` and `r_body` is pushed with that explicit parent
(`_push_attached`). Rule 2 of the parent resolution (task stack only on the main
thread) is untouched, and every other `to_thread` call in the process is
forwarded to the captured original unchanged (proved by unit test).

`parents` is now single-valued for every reader node: `_pairing` has a second
call site, and it is booked as `r_pair_other` instead of giving `r_pair` two
parents (`test_span_model.py::reader_tree` pins both facts).

## Verification (D1c, one member)

| level | parent wall | Σ children | residual | residual % of parent |
|---|---|---|---|---|
| `publish_prepared` → enter/loop/tail | 30.138 s | 30.050 s | **0.087 s** | 0.29 % (floor 2 s binds) |
| `store_prepared` → `rec` + `save_aggregates` | 29.961 s | 28.725 s | **1.236 s** | 4.13 % (worker-side loop residual) |
| `rec` → `r_hop` + `r_body` | 16.240 s | 16.239 s | **0.001 s** | 0.008 % |
| `r_body` → `r_decode` | 16.206 s | 16.204 s | **0.002 s** | 0.013 % |
| `r_decode` → `r_rows` | 16.204 s | 14.818 s | **1.387 s** | 8.56 % |
| `r_rows` → `r_cov` (`r_build` = 0.916 s) | 14.818 s | 13.902 s | **0.916 s** | 6.18 % |
| `r_cov` → `r_pair` (paircell/covctor/covdump residual) | 13.902 s | 10.390 s | **3.511 s** | 25.26 % |
| `r_pair` → `r_mdef` (by_id/bound/filter residual) | 10.390 s | 9.702 s | **0.688 s** | 6.63 % |

`r_mdef` = **9.702 s = 23.4 % of `T_e2e`** at 1-member scale (132,104 calls,
73.4 µs/call). It is the leaf HYP-04 targets and it is no longer inside an
unattributed container. `r_hop` totals 1 ms over 70 hops (0.018 ms/hop), i.e. the
handoff is measured and negligible, as §C.4.1 estimated.

`db.commit` and `renew_publication` legitimately have more than one call site
(3 for the renewal); they are excluded from the level sums above rather than
double counted, and the level still closes. B1's `store_prepared` −56 % residual
is gone: its cause was reader children attaching to no parent at all.
