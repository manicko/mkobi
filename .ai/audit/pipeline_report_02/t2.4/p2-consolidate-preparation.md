# P2 — consolidate preparation's repeated source passes

**Status:** Stage 1 **PASS** (one physical read per member); Stage 2 **INCONCLUSIVE** at plain `T15` (δ-limited).
Candidate worktree `p2-consolidate-preparation` at `1e8ec62f`; image
`mkobi/codex-t24-p2:am2b` = `sha256:70ff86937539dd4dbd05c9b5aa0374c71c05493f00de38d063fbc3fda4131127`.
Never merged, never deployed; reference stack untouched.

## 1. Patch (one file, +37 / −33)

`src/mkobi/data/processing/package_batch.py`:

1. `prepare_batch` reads the member **once**: `CSVLoader.checked_batches(source,
   chunk_rows)` is consumed into a list, concatenated with `rechunk=False`, and
   every downstream pass runs on `source_frame.lazy()`. `source_rows` is the sum
   of the batch heights; the second count still uses `_count(canonical)`.
2. `_blank_evidence` projects all declared numeric columns in **one** `select`
   with the same `map_elements` predicate, instead of one collect per field.

**Why materialise the source, not the canonical frame.** Materialising the
canonical frame as well was tried and removed: it saved the processor's 11 Python
barrier passes but changed no output beyond the float-accumulation ULP already
introduced by the single read. Retaining the per-graph `_group` → `_write_parts`
streaming path keeps the execution path closest to the control.

## 2. Stage 1 — component evidence

Host replay of the real `prepare_batch` on a 20,000-row gzip member
(`component_passes.py`), same member for both trees:

| quantity | control | candidate |
|---|---|---|
| CSV-plan executions (one decode) | **18 measured** (19 documented; one `select(len)` plan is metadata-optimised) | **1** |
| `_blank_flag` collects | 6 | 0 (one `_blank_evidence` select) |
| `_count` passes | 2 | 1 |
| `_write_parts` calls (11 member + 11 merge) | 22 | 22 |
| `prepare_wall` | 2.43 s | **0.64 s** |
| prepared records / counts | 42,484 / identical | 42,484 / identical |

Container single-member run (arm I): control D1c `prepare_batch` **11.509 s**;
candidate P2c **2.541 s** (image `70ff8693…`). `T_e2e` 41.402 → 33.331 s, but the
host load differed (12.58 % vs 16.27 %); this is not an effect estimate.

Oracle: O1 132,104; O3 11 graphs / same vector; O4 `9347b14b…c98f` and all
components; O6a 132,104/132,104; counters 23/132,104/8,000/11/1,945 — identical.

**Numeric values.** Counts, dimensions, coverage counts, diagnostics and part
rows are exact. 10,120 of 169,936 numeric cells differ at the last float bit:
**max_abs 7.1e-15, max_rel 4.4e-16**, 0 records missing/extra, coverage differs
only on those nested sums. This is 6 orders inside the campaign's O5 bound
(1e-10 rel / 1e-6 abs); it is float accumulation order, not a business-output
change. Bit-exactness is not claimed.

## 3. Memory

Measured worker `VmHWM`: **113.5–113.8 MiB** on all six T15 runs; 125.1 MiB on
the instrumented 1-member P2c. One member is held at a time (the raw source
frame); the canonical frame is streamed per graph. The largest member is
136.5 MiB expanded (T15) / 130.2 MiB (T35); the 4.2 GB expanded total is never
held at once. Peak < 0.5 GiB against the 5 GiB worker and the B07 envelope. The
same 35-file population bounds T30, so the per-member peak does not grow.

## 4. Stage 2 — `A,A,B,B,A,A` at T15

| run | arm | `T_e2e` s | host-load mean | rows | oracle |
|---|---|---|---|---|---|
| P2-A1 | control | 853.888 | 16.785 % | 3,121,974 | EQUAL |
| P2-A2 | control | 759.966 | 14.868 % | 3,121,974 | EQUAL |
| P2-B1 | candidate | 537.269 | 11.201 % | 3,121,974 | EQUAL |
| P2-B2 | candidate | 730.101 | 16.349 % | 3,121,974 | EQUAL |
| P2-A3 | control | 806.566 | 14.628 % | 3,121,974 | EQUAL |
| P2-A4 | control | 719.093 | 13.472 % | 3,121,974 | EQUAL |

| pair | Δ (B−A) s | share |
|---|---|---|
| A2 → B1 | **−222.697** | **29.304 %** |
| A3 → B2 | **−76.465** | **9.480 %** |

Median Δ **−149.581 s**, median share **19.392 %**; both signs negative.
A/A anchors: A1→A2 −93.922 s (**11.640 %**), A3→A4 −87.473 s (**11.467 %**);
**δ = 11.640 %** (max of the two), `2.5δ = 227.920 s`.

Sanity: 3,121,974 rows (+2.421 % vs 3,048,180); per-graph deviations +0.47…+3.36 %,
inside P7/P8 ±5 %. Oracles equal across all six (O1/O3/O4/O6/O5 multiset,
metadata, counters, options). Values carry the ULP note of §2.

**Verdict: INCONCLUSIVE.** Median share 19.392 % clears `0.6 × 23.7 % = 14.22 %`
and 12.5 %, both deltas share a sign, and the oracles pass — but
`|median Δ| = 149.581 s < 2.5δ = 227.920 s`. The FAIL clause "δ-limited with flat
component evidence" does not apply: Stage 1 shows 19 → 1 decode and a 4.5×
preparation wall drop. The host-load series explains why: B1 ran at 11.2 % while
A2 ran at 14.9 % (the 29 % pair), and B2 at 16.3 % vs A3 14.6 % (the 9.5 % pair).

## 5. Failures

One **wrong-arm** attempt (`P2c-wrongarm`, 41.4 s) ran the control image because
`bench.override.yml` was omitted; it is excluded and not substituted. All six
Stage 2 runs completed on the correct image ids (A = `66bed9e1…`, B =
`70ff8693…`); fresh volumes per run avoided the upload 429 that voided P1's A3.
