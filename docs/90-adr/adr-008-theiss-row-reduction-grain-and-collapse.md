---
id: adr-008-theiss-row-reduction-grain-and-collapse
domain: adr
tags:
  - theiss
  - row-reduction
  - stored-grain
  - dashboards
  - measurement
  - append
related:
  - decision-register
  - adr-006-graph-identity-and-shared-host-graphs
  - adr-007-mergeable-generic-aggregate-states
  - processing-api
  - schema-processing
  - enums
---

# ADR-008: Theiss Row Reduction — Drop the Raw-Channel Dimension and Collapse the Base Graphs

## Status

Accepted. The rulings are decision-register `TRR-R1`, `TRR-R2` and `TRR-R3`; this
record owns the measurements and the rejected alternatives, and the register rows
own the rulings.

## Date

2026-12-10 (decision record; the owner rulings date from 2026-12-09)

## Context

The packaged Theiss dashboard retains 7,112,420 aggregate rows across its eleven
charts, and the volume was repeatedly treated as a storage problem that needed a
coarser grain. Measurement showed the premise was wrong: the row count is driven
by one unused identity dimension and by four identical copies of the base graph,
not by the daily detail.

What the source archives carry is not what is stored. `processing.json` retains
**17 of 38** source columns; program and creative fields (`programName` and its
categories and brands) are projected away during preparation and never reach a
parquet part, PostgreSQL or an index. Program/creative detail therefore adds
**zero rows** and cannot be a reduction lever.

The two real drivers, measured over the complete 35-archive export
(`data_old`, 35 files, 352,112,434 bytes, key counts computed read-only with
`polars 2.2.0`):

- **`source_channel` inflates the base grain 8.63×.** One base copy holds
  557,557 rows with the raw-channel identity dimension and 64,638 rows without
  it. The dimension is a preprocessing input (`tvCompanyName`) that no predicate,
  grouping, option vocabulary or coverage path reads; the G10 segment uses its
  deterministic derivation `channel` instead.
- **Four identical base graphs multiply that grain.** G01–G04 shared one data
  shape but each materialised its own stored graph.

Day detail is not a driver: 557,557 base keys over 1,023 loaded days is roughly
545 keys per day.

## Decision

Reduce stored rows with two exact levers, and keep the daily grain.

### Drop the raw-channel identity dimension

`source_channel` leaves the stored grain and every chart's dimensions. The stored
base grain becomes `date, audience, category, advertiser, brand`. G10 keeps the
derived `channel` segment, so its read results are unchanged and it shrinks least
of all graphs.

### Collapse the four base graphs onto one stored graph

G01–G04 declare one stored graph, `annual-brand-volume`, and share its row. The
mechanism — the `stored_graph` key, identity-checked sharing and the fingerprint
boundary — is [ADR-006](./adr-006-graph-identity-and-shared-host-graphs.md); this
record only rules that the collapse is wanted. G11 (`weekly-weight-scatter`) keeps
a separate copy of the same grain: it is the only `SCATTER` graph, and a 5→1
collapse would require decoupling the host graph's type and name from the data
graph for 64,638 rows (0.9% of the pre-change total). 5→1 is out of scope.

### Keep the daily grain

Day detail is required by arbitrary period endpoints, partial weeks, G03's day
cutoff, day-level coverage, the day-exact period warning and APPEND slice
identity. It stays.

### Measured impact

Pre-change totals are the published row count of the eleven-graph dashboard,
reproduced exactly by an independent key count over the archives; post-change
totals are the same keys under the adopted grain. Both are arithmetic over exact
key counts, not a read of a live table.

| Measurement | Value |
| --- | --- |
| Full 35-archive export, all eleven charts | 7,112,420 rows |
| After the dimension drop alone | 1,399,013 rows (−80.3%) |
| After drop and collapse (8 stored graphs) | **1,205,099 rows (−83.1%)** |
| The collapse measured on the pre-change grain | 3 × 557,557 = 1,672,671 rows (−23.5% of 7,112,420) |
| The same collapse applied after the drop | 3 × 64,638 = 193,914 rows |
| Live DEV stack, 8 of the 35 archives | 800,000 source rows, 483,886 eligible facts, **244,443** aggregate rows |

Chart parity is measured on the live stack across **all eleven charts** at
relative `1e-6` / absolute `1e-9`, with exact counts, filter options and per-chart
coverage; counts are never allowed to differ. Sequential APPEND and one full load
agree within the same tolerance, because float sums are order-sensitive while
counts are exact.

## Consequences

- **Positive:** stored rows fall 83.1% while every chart reads the same values at
  the same granularity; no chart, control or warning loses exactness.
- **Positive:** G11's duplicate copy is now the only duplication, and it is
  bounded and explained rather than accidental.
- **Neutral:** the stored grain no longer carries a raw-channel identity, so a
  future feature that wanted to filter on `tvCompanyName` would need a new
  dimension and a new data contract — it was never a served key.
- **Negative:** the reduced grain is a new `data_contract_fingerprint`, so
  retained data is invalidated and recovered by **RESET + LOAD** — Reset data,
  then a fresh import — never by a data migration (`TRR-R3`).
- **Unchanged:** chart count stays eleven; only the stored rows change (11 charts
  → 8 graph rows).

### Contract consequences (owned elsewhere)

- **APPEND adds.** The managed write contract merges additive components and
  RESET + LOAD replaces. Additive APPEND is the universal target but is shipped
  for the managed contract only; see `TRR-R4`/`TRR-R5` and
  [Processing API → Processing Modes](../03-processing/processing-api.md#processing-modes).
- **Overlap has three levels.** `none` and `date_overlap` publish with at most a
  notice; `key_overlap` — a segment-graph key match — stops for **Append anyway**
  and is never a permanent block. See
  [Upload UI → Overlap warning and Load](../07-frontend/upload-ui.md#overlap-warning-and-load-three-levels).
- **Generic metrics stay replace-only** until
  [ADR-007](./adr-007-mergeable-generic-aggregate-states.md) is ruled and
  implemented, because generic rows store finished non-additive values.

> **Amended 2026-12-10 (maintainer ruling).** The contract bullets above remain the
> record as written. The shipped rule has three overlap levels: Level 1 (dates do not
> overlap) runs the normal APPEND; Level 2 (dates overlap, no matching key) runs it
> with an informational notice and no confirmation; Level 3 (at least one aggregated
> key matches) warns of possible double counting with exactly **Append anyway** or
> **Cancel**. The level is decided by keys checked at the most detailed appropriate
> aggregate grain the dashboard declares — for this package the segment graphs
> (G05–G10), whose key includes the segment dimension; the base graph and G11 are
> coarser and serve the date step — never by metric values, which are diagnostics
> only. No correction or rewrite is classified and no `RESET` transition is routed
> from the upload contract; `Reset data` remains a separate operation. The rule is a
> product-wide standard under `TRR-R8`, which supersedes `TRR-R4`; this package's
> segment grain is its current instance, not a product constant. The grain drop and
> collapse above are unchanged.

## Rejected alternatives

1. **Time-grain coarsening (day → ISO week, week × month, month).** Non-exact and
   dominated. It breaks the period control, G03's day cutoff, G04/G11 partial
   weeks, coverage, the day-exact warning and APPEND slice identity; and the
   week × month base (111,650) is already larger than the exact base without
   `source_channel` (64,638), so it would cost exactness and buy fewer rows than
   the adopted change.
2. **A coarse serving cube (pre-aggregated serving layer).** A latency play, not a
   row-reduction one: it keeps the detailed rows and adds a second copy.
3. **5→1 (sharing the base grain with G11).** It would fold the only `SCATTER`
   graph into a `BAR` host row and save 64,638 rows (0.9% of the pre-change
   total) at the price of decoupling graph type and name from the data graph;
   out of scope by owner ruling.
4. **Reducing source detail (dropping program/creative columns).** Already done at
   projection; it yields 0 rows.
5. **A data migration or backfill of retained rows.** Development data is
   disposable and a new contract is outstanding, so the reset-and-re-import path
   in `TRR-R3` is cheaper and cannot invent history.

## When to revisit

Only if the remaining 1,205,099 rows are still judged too large. Any further
reduction is then a **rewrite of the period, cutoff, coverage and APPEND-identity
contract**, not a storage tweak, and must re-run the same parity harness before it
can be accepted.

## Acceptance check

`tests/dashboard_packages/test_theiss_grain_parity.py` compares the shipped
definition with the pre-change model at the stated tolerance, with exact counts,
filter options and per-chart coverage. The collapse is evidenced by the graph-row
count (11 charts → 8 rows), G01–G04 resolving to one `BAR` row and G11 remaining
the only `SCATTER`; the write contract is pinned by
`tests/test_storage_manager.py::test_managed_publication_adds_while_legacy_upload_replaces`.

## Related

- [Decision Register](../00-overview/decision-register.md) — `TRR-R1` (dimension
  drop), `TRR-R2` (collapse), `TRR-R3` (reset instead of migration), `TRR-R8` (the
  product-wide APPEND overlap standard, successor to `TRR-R4`)
- [ADR-006: Graph Identity and Shared Host Graphs](./adr-006-graph-identity-and-shared-host-graphs.md)
- [ADR-007: Mergeable Aggregate States for Generic Dashboard Metrics](./adr-007-mergeable-generic-aggregate-states.md)
- [Processing API](../03-processing/processing-api.md) — processing modes, the
  three-level overlap rule and the reset-and-re-import path for an incompatible
  data definition
- [Schema Processing](../09-database/schema-processing.md) — the stored grain and
  the coverage object
- [Enums](../09-database/enums.md) — `OverlapLevel`, `AggregateMergePolicy`
