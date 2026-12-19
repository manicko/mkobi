# Plan 95 — Complete chart results and matched old/new input benchmark

Task 365 now follows the [PO read-only audit instructions](../research/po-append-and-managed-read-audits.md#365-managed-read-architecture). The 10×/30 s claim remains open under 362.

| Field | Value |
| --- | --- |
| Plan | 95 (this branch holds 85–93; `94` is taken twice on `feat/react`, so our plan takes the next integer) |
| Milestone | `TRR-02` — *Theiss dashboard follow-ups* · `track: trr` · owner `tech-lead` · `review_by: 2026-12-24` · registered in `.ai/roadmap.yaml`; this plan serves it and performs no milestone transition |
| Track document | [r-04 Theiss row reduction › TRR-02](../../docs/roadmap/r-04-theiss-row-reduction.md#trr-02) |
| Repository / revision | `C:\py_dev\mkobi\.worktrees\playful-tiger` · branch `worktree/mkobi-playful-tiger-6afbe07a` · HEAD `6116c757` · tree clean at plan time |
| Batch | `342` research → `G1` → `343` implementation → `362` verification; `357` research in parallel Phase A, slot Phase B |
| Inputs (read, not restated) | [signed audit](../tmp/audit-342-343-357.md) · `.ai/tasks/todo/{342,343,357,362}-*.yaml` · [plan 93](93-theiss-dashboard-rework-and-ingestion-observability.md) THF-02/THF-12, §Reproduction, §Dispatch, §Split rationale, §Task graph |
| Authoring contract | [development-process.md › Plan authoring](../../docs/00-overview/development-process.md#plan-authoring) |

This plan carries no task status, no per-task progress, no roadmap table and no milestone state. Task state lives
only in the task files; milestone state only in `.ai/roadmap.yaml`. Where this plan and a task file disagree, the task
file wins on what must be proven and the registry wins on what the milestone accepts. The audit's finding ids
(`F-*`, `U-*`) are used as anchors; its line references are evidence, never targets.

## 1. Goal

Prove, under owner rulings, that every available matching fact reaches managed chart results and every matching row
reaches ordinary results, with the managed `Partial coverage` label gone, `DP-11-B`'s truncation statement carrying
exact counters on the ordinary path, and every volume refusal truthful; and separately quantify where time goes
between the 35-archive old Theiss input and the 11-archive new input. Both claims must be pinned to reproducible
fixtures and measured envelopes before anything is accepted.

Out of this plan's scope: editing source, tests, docs or the roadmap; accepting `TRR-02`; `216`, `309`, `339`,
`340`/`341` and `347`→`356`; the hypothesis that source nulls explain a gap (that settles reproduction only, never
the product requirement — plan 93 §Dispatch #2).

## 2. Order and dependency graph

```
342 (Phase A, exclusive shared-stack slot) ──G1──> 343 ──> 362
357 Phase A (read-only, no slot) ──(slot handover after 342 releases)──> 357 Phase B ──> 360 (outside this batch)
```

1. **Phase A — `342` first, and it owns the single exclusive shared-stack slot.** `342` holds the slot from dispatch
   to release for every upload, publication and upload-dependent measurement. `357` runs in parallel in Phase A with
   read-only work only: full archive manifests with SHA-256, streaming row/eligible/byte counts, ratio re-derivation,
   header and column-difference registration, and matched-date/category/audience slice construction written to disk.
   No uploads, no publication, no publication-dependent measurement, and no starting or occupying the stack.
2. **`G1` — Tech Lead reviews `342`'s verdict** (`go` / `go-with-changes` / `no-go`) before `343` is dispatched.
3. **Slot handover —** after `342` releases the slot, the Tech Lead hands it to `357` Phase B. `342` and `357` never
   hold it simultaneously (plan 93 §Reproduction: one exclusive slot per publication window).
4. **`357` Phase B —** paired interleaved trials on one pinned revision, one upload/publication at a time.
5. **`343` —** implementation and its gates. Authoring code and running `fe-test-fast` may happen while `357` Phase B
   holds the slot; `test-select`, `config-check --contracts` and the frontend build wait for a window `357` is not
   measuring (see §6, measurement-quiet window).
6. **`G2` — the managed above-limit ruling (`OI-1`) exists** before `343` acceptance and before `362` verification.
   The ordinary branch is already ruled: the maintainer answered `OI-2` on 2026-12-10 (§3) and that ruling needs no
   gate of its own beyond checking it was implemented.
7. **`362` —** independent verification of `342` and `343`, after `343` and after `G2`.
8. **Batch exit —** §10.

`357`'s evidence is handed to `360`, not to `362`. A `no-go` at `G1` withdraws `343` and reduces `362`'s edge to
`342` alone (plan 93 §Dispatch #2); this plan does not edit task files, so the edge change is an explicit `G1`
outcome for the task-authoring path to apply.

## 3. Owner inputs

### `OI-2` — resolved owner ruling, 2026-12-10

The maintainer answered the ordinary-dashboards question on 2026-12-10. The ruling below is the batch's binding
contract: `343` implements it and `362` verifies it against the implemented surfaces. It is not a pending option, it
has no alternative branch, and the plan does not present two readings of it.

| Field | Record |
| --- | --- |
| Scope | The global completeness contract applies to **both** managed and ordinary dashboards |
| Managed V1/V2 | The `Partial coverage` label leaves the screen and every export, including PDF; every available data point inside the selected filters is reflected in the result |
| Ordinary | Completeness is verified on the result rows of `GET /data/aggregated`. Inside the confirmed capacity the chart receives all matching rows; when the volume genuinely exceeds the limit the result states `Showing N to M` per `DP-11-B` as the explicit truncation statement |
| Capacity proof | `342` → `343` pin verification of **both** branches on real data and at ≥10× the representative baseline |
| Ordinary acceptance criterion | Completeness of result rows, and accuracy of both counters `N` and `M` |
| Consequence for `DP-11-B` | Retained, and now the ordinary branch's visible truncation contract rather than an obstacle. The managed label removal and `DP-11-B` are one coherent contract, not a conflict |
| Consequence for the evidence | The ≥10× capacity proof covers two different completeness semantics: fact-level on managed, row-level on ordinary |
| Consequence for `343`'s targets | The ordinary branch is in scope through `get_aggregated_data_endpoint`, `useAggregatedData` and `UnmanagedDashboardView`; no further production target is implied unless a numeric cap moves (`D-15`) |

Counters: `N` is the number of rows returned, `M` the true number of matching rows. Connector and casing of the
statement follow the `DP-11-B` register text; `343` does not invent new wording for it.

### `OI-1` — open owner input (managed above-limit outcome)

| Field | Value |
| --- | --- |
| Input | The managed above-limit ruling, as one row in [`decision-register.md`](../../docs/00-overview/decision-register.md). `342` drafts the exact row text so the maintainer only approves or rejects it. |
| Owner | Maintainer |
| Required before | `343` acceptance and `362` verification — not `342` dispatch |
| Rule when absent | `343` is never reported accepted; `362` reports `BLOCKED` naming the ruling; the batch never claims completeness delivered (`F-1`, audit §9.1) |

## 4. Gates

### `G1` — research verdict review (review gate)

Entry: `342`'s report in `.ai/research/342-*.md` containing the `G3` pins, the path matrix, the seam statement, the
disjoint source-absence / `OUTPUT_LIMIT` rule, the capacity matrix for both branches, the draft `OI-1` text and one
verdict word. Reviewer: Tech Lead. Dispositions:

| Verdict | Effect |
| --- | --- |
| `go` | `343` is dispatched as written; `362` follows |
| `go-with-changes` | `343`'s specification is amended first (task-authoring path, recorded in the task file and mirrored in `362`'s steps), then dispatched |
| `no-go` | `343` is withdrawn with the reason recorded; `362`'s edge to `343` is removed; the capacity evidence and the unsatisfied product requirement go back to the maintainer as `OI-1`'s outcome |

`G1` is not ready while `342` has no literal expected `metric_coverage` for both witnesses, no ordinary-branch row
oracle, or no separate capacity figures for the two branches. "Source nulls explain the gap" is not a `go`.

`G1` carries two pre-identified `go-with-changes` candidates. They are amendments applied through the task-authoring
path before dispatch, never assumptions an implementor makes silently:

1. `frontend/src/features/dashboards/model/managedDashboardPdfPlan.ts` is absent from `343`'s file set although
   `343` AC2 requires the visible PDF note to change and the gate runs its test. The target is added if the note needs
   a PDF-side edit.
2. A configuration and documentation target is added only if `342`'s measured ordinary capacity moves
   `data.max_rows_per_graph` or `data.max_rows_total`. Moving a published numeric policy also requires a superseding
   `DP-11-B` row (`D-15`).

### `G2` — owner rulings (owner input gate)

Two parts, one already answered:

- **`OI-2` (ruled 2026-12-10).** Checked by reading the ruling in §3 against the implemented surfaces: managed V1/V2
  show and export no `Partial coverage` label; the ordinary result returns every matching row inside the confirmed
  capacity and states `Showing N to M` with exact counters when it is genuinely truncated; `DP-11-B` is intact rather
  than edited away. A change that removes the ordinary truncation statement fails here.
- **`OI-1` (open).** Checked by reading the register row for the managed above-limit outcome and matching it against
  the implemented rule and the updated dashboard guides.

### `G3` — witness content gate, inside `342`

Both witnesses are pinned before any candidate is evaluated:

- `G01` = `annual-brand-volume` (`stacked_bar`, `calendar_year` → `_annual_chart`); `G07` = `distribution-mix`
  (`share_bar`, `profile_year` → `_profile_chart`), so the pins cover two reduction families.
- Each pin carries: the request scope (dashboard, applied filter payload, package and publication revisions,
  permission context), a deterministic fixture with its regeneration command, and the literal expected
  `metric_coverage` (`observed_facts`, `applicable_facts`, `measured_facts`, `missing_dimension_facts`,
  `unavailable_reason`).
- Both gaps are recorded as exactly 146 with different denominators (3.04x apart). The report must state that equal
  gaps do not imply identical missing rows and must test that distinction rather than assume either way (`F-2`,
  `U-2`).

### `G4` — benchmark pre-registration gate, inside `357`

Before any paired trial: the measured ratios are re-derived by the task and recorded with the command —
`3.2754x` source rows, `2.4294x` eligible facts, `10.2889x` bytes — and the task's "old 4M to new 1M" example is
retired with the correction stated in the report. The archive manifest (path, bytes, lines, data rows, eligible
rows, SHA-256, date range) is authored for both sets, since none exists (`F-7`, `F-9`).

### Test gates

`343` and `362` run their declared commands plus `managedDashboardExportSnapshot.test.ts` and
`managedDashboardExport.boundedPopulation.test.ts` (`F-6`). That is:

```
.\Makefile.ps1 test-select tests/dashboard_packages/test_batch_null_aggregates.py tests/dashboard_packages/test_dashboard_query_coverage.py tests/test_aggregate_row_caps.py
.\Makefile.ps1 fe-test-fast managedMetricCoverage.test.ts ManagedChartCard.test.tsx UnmanagedDashboardView.test.tsx managedExportCoverage.test.ts managedDashboardPdfPlan.test.ts managedDashboardExportSnapshot.test.ts managedDashboardExport.boundedPopulation.test.ts
.\Makefile.ps1 config-check --contracts
npm --prefix frontend run build
```

`342` and `357` keep their own declared selections, plus the measurement commands each task documents.

## 5. Decisions

| # | Decision | Rationale | Rejected alternative |
| --- | --- | --- | --- |
| `D-1` | `342` holds the one exclusive shared-stack slot; `357` Phase A is read-only with no stack use; `357` Phase B starts only on Tech Lead handover after `342` releases; the two never hold the slot together | The slot is exclusive by plan 93 §Reproduction; a concurrent benchmark corrupts the very measurement it produces, and `342`'s envelope is the batch's least supported claim (`U-3`) | Interleaving `342` and `357` Phase B on one stack to save wall time — it would void both timing campaigns |
| `D-2` | `357`'s rehearsal smoke run and its empirical `.csv.gz` admission check belong to Phase B, not Phase A | `create_batch` declares `extension: "csv"` while the archives are `.csv.gz` (`U-5`); answering that needs a batch, which is publication work and would occupy the slot | "Start the stack but measure nothing" — no provable exclusivity |
| `D-3` | `G1` reviews `342`'s verdict before `343` is dispatched, with the three dispositions in §4 | `343`'s contract is "implement the architecture selected by task 342"; dispatching earlier makes `343` arbitrate its own premise (plan 93 §Dispatch #2) | Dispatching `343` in parallel with `342` to save a cycle |
| `D-4` | `G2`/`OI-1`: the managed above-limit ruling is a named owner input, drafted verbatim by `342`, present in the register before `343` acceptance and `362` verification | `343`'s acceptance evidence requires citing it and no row exists; no code, test or research substitutes for it (`F-1`, audit §9.1) | Filing the ruling as a task — a task cannot accept itself, and the register is the durable home |
| `D-5` | `G3`: both witnesses pinned with request scope, deterministic fixture and literal expected `metric_coverage`; the 146 equality recorded as an observation and tested, never as "same rows" | Only plan 93 records the numbers; nothing reproduces them, and equal gaps over 3.04x-different denominators invite a false inference that `342` AC1 forbids (`F-2`) | Accepting `342`'s reconstruction of "genuine source nulls" as the pin — plan 93 §Dispatch #2 forbids closing the symptom on a source-null explanation |
| `D-6` | `G4`: `357` re-derives and pre-registers `3.2754x` rows / `2.4294x` eligible / `10.2889x` bytes, retires the task's 4M→1M example, and authors the SHA-256 manifest | The eligible ratio governs ingestion work, the row ratio parsing, the byte ratio transport; the archive file counts were mistaken for sizes (`F-7`, `F-9`) | Keeping 4M→1M as a planning assumption and correcting later — `357` AC1 requires the ratio before the pair is chosen |
| `D-7` | The managed label removal edits the pinning assertions under the new contract and never deletes them; the legacy-artifact readability case survives; `DP-11-B` is retained and is the ordinary branch's visible truncation contract, so the managed label removal and the ordinary statement form one coherent contract | The assertions encode the old contract and must move with it; the export snapshot is versioned, so old artifacts must remain readable; the owner ruled on 2026-12-10 that `DP-11-B` governs the ordinary branch, which makes the two behaviours complementary instead of competing (`F-4`, `U-7`, audit §2.5) | Deleting the failing frontend assertions; or treating `DP-11-B` as an obstacle to negotiate — it is now the ordinary branch's acceptance contract |
| `D-8` | `343` and `362` add `managedDashboardExportSnapshot.test.ts` and `managedDashboardExport.boundedPopulation.test.ts` to their gates | They are the tests that fail first on a snapshot capture or refusal change, and neither task lists them (`F-6`) | Trusting the declared `tests_to_run` — it can pass while whole-document export breaks |
| `D-9` | Capacity measurement separates `scope_census` cost from row-transfer cost and names task `339` (dims GIN index) as an open environmental confounder; client figure/Plotly time is measured by browser evidence or by timing `convertManagedV2Figure` directly; optional instrumentation stays out of `managedChartV2Figure.ts` | One extra census per chart per request is the first 10x regression and `339` can move it; the figure module has no timing signal and `347`→`356` own the file (`F-11`, `F-8`, `F-13`) | Adding a permanent profiler span to the figure converter — it turns a measurement into a production contract and collides with the serialization rule |
| `D-10` | `F-5`'s durable home is a TRR-02 roadmap `accepts_when` line, authorised and applied later by the milestone owner; this plan does not edit `.ai/roadmap.yaml` and requires the consolidated TRR-02 report to carry the disposition in the interim | Plans and validation reports are deleted at milestone acceptance, so a report-only disposition dies with the milestone; the `OI-1` register row preserves the ruling but not TRR-02's exit check | Report-only disposition (not durable); planner editing the roadmap (a plan is not the milestone's owner) |
| `D-11` | Evidence homes: research in `.ai/research/`, verdicts in `.ai/tasks/validation/`, scratch, manifests and slices in `.ai/tmp/342/` and `.ai/tmp/357/`; generated scratch is not committed as a production fixture unless `342` names the fixture, its regeneration command and why a committed fixture is required | `.ai/tmp` is deleted at acceptance and is never linked from `docs/`; an ownerless fixture rots | Committing the stress generator to `tests/` up front — `342` must first prove the shape is stable |
| `D-12` | One measurement-quiet window at a time: `342`'s evidence window and `357`'s trial windows admit only read-only file work; `test-select`, `config-check --contracts`, `npm run build` and vitest run outside them | CPU and container contention is the dominant variance source in a 3-pair campaign, and the test stack is shared | Assuming host-native vitest and `pytest` are cheap enough not to matter |
| `D-13` | `357`'s interleaved pairs all run on one pinned revision and SPA build; if `343` lands mid-campaign, the affected pair is re-run rather than stitched | A landed frontend change moves the client figure path that the campaign measures | Mixing revisions across a pair and reporting the mean |
| `D-14` | `OI-2` is executed as written: completeness is fact-level on the managed path and row-level on the ordinary path, each with its own oracle, both proven at baseline and at ≥10× on real data | The owner ruled both branches in one contract on 2026-12-10; one shared oracle would either hide a genuine row truncation behind fact coverage or re-label a cap as a source gap | One completeness definition for both paths, or verifying the ordinary branch by managed fact coverage |
| `D-15` | `343`'s declared file set already delivers the ordinary branch: `get_aggregated_data_endpoint`, `useAggregatedData` and `UnmanagedDashboardView` own the row semantics and the statement. No additional production target is required unless `342`'s measured ordinary capacity moves `data.max_rows_per_graph` / `data.max_rows_total`, in which case `src/mkobi/config.py`, its configuration documentation and a superseding `DP-11-B` row join the set as a `G1` amendment, together with the missing `managedDashboardPdfPlan.ts` target | Verifying counters and the statement stays inside the shipped caps, so the declared targets own the behaviour; moving a cap changes a published numeric policy and cannot happen inside a silent implementation | Assuming the file set covers a cap change; or assuming the PDF note needs no target |

## 6. Constraints

- **Write surfaces.** `342` and `357` write only their research report and `.ai/tmp/{342,357}`; `343` writes only the
  targets in its task file; `362` writes only `.ai/tasks/validation/`. This plan's author edits no source, test, doc,
  task or roadmap file.
- **`managedChartV2Figure.ts` is closed to `357`.** Its entry in `357`'s file list is a read-only measurement target;
  `347`→`356` hold the file. Any production timing addition requires an explicit "optional" label, Tech Lead approval
  and a module outside that file (`F-13`).
- **`DP-11-B` is retained and is the ordinary branch's visible truncation contract** (`OI-2`, 2026-12-10). The
  ordinary path is in scope for `343` at row level: every matching row inside the confirmed capacity, and an exact
  `Showing N to M` statement when the result is genuinely truncated. Its truncation assertion is retained and
  extended at and beyond the limit, never deleted, and the statement is never removed as part of the label work.
- **One contract, two semantics.** Fact-level coverage governs managed V1/V2; row-level coverage governs the ordinary
  path. Neither branch's evidence substitutes for the other, and no branch may borrow the other's oracle.
- **Diagnostics are preserved.** `metric_coverage`, `missing_dimension_facts`, `no_data`, observed-zero,
  `unavailable_reason`, `true_row_count` and the refusal contract remain; no imputation, no denominator adjustment,
  no sampling, no silent truncation (`342`/`343` `out_of_scope`).
- **Archives are immutable inputs.** `data_old` and `data` are never modified; slices are written under
  `.ai/tmp/357/`; no whole-archive upload is required.
- **Stress data lives in the disposable test project** and its volumes are reclaimed in the same session; 56.6 GB
  free is the budget (`342` AC3, audit §4).
- **Stress generation and its costs stay in `342`** and are not folded into `357` (`342` AC3).
- **Dangling evidence is not cited.** `342` must not present the deleted `.ai/tmp/303_fixture.py` or
  `.ai/tmp/theiss-row-reduction/direction.md` as reproducible; if the 248-fact case is needed it is rebuilt (`F-10`).
- **Declared commands only:** `.\Makefile.ps1 test-select …`, `.\Makefile.ps1 fe-test-fast …`,
  `.\Makefile.ps1 config-check --contracts`, `npm --prefix frontend run build`, plus the measurement commands the
  research tasks document. `config-check --contracts` needs the pinned `test-app` image and host Node.
- **Environment budget:** the first `test-select` in this worktree builds a `test-app` image and is scheduled as its
  own step, with nothing queued behind it (`F-12`).
- **Semantic anchors only.** Targets are symbols, modules, contracts, config keys and tables.

## 7. Verification matrix

`OI-2` splits the proof into two branches with different completeness semantics and different oracles.

**Managed branch — fact-level, source-derived oracle.** A read-only script streams the pinned archives, applies the
package's `base_grain` and the chart's own dimension with the applied filter scope, and emits expected eligible facts,
expected observed facts (non-null measures, explicit zeros counted as observations) and expected grouped values
without touching `scope_census`. Fixture-scale comparisons check grouped values and `metric_coverage` fully;
archive-scale comparisons check the eligible-fact denominator, with every observed-fact delta attributed per chart.
The 303-era fixture is gone, so `342` rebuilds its own oracle.

**Ordinary branch — row-level, source-derived oracle.** For a pinned scope, the rows returned by
`GET /data/aggregated` are compared with the true number of matching rows computed from the same source. `N` is the
returned row count, `M` the true matching-row count. Inside the confirmed capacity the result must carry every
matching row (`N == M`, `rows_truncated` false, no omitted group); beyond it the truncation statement must appear
with exact `N` and `M` and no silent loss. The statement is the `DP-11-B` contract, so it is proven present on
ordinary charts and absent from managed charts.

| Requirement | Proving evidence | Produced by |
| --- | --- | --- |
| `342` AC1 — per-chart reconciliation, `G01`/`G07` pinned | per-chart table covering source eligibility, valid observations including zero, blanks, invalid cells, user filters and system-imposed omissions through aggregation, API, display and export; both pins per `G3`; the managed oracle recomputation | `342` (`G3`) |
| `342` AC2 — path inventory and the narrow seam | managed V2, managed V1 and ordinary path matrix with chart families, interactive views and exports; stated seam (presentation plus typed-limit vocabulary) with the ordinary branch in scope at row level under `DP-11-B` and the managed label treatment disjoint from it; disjoint source-absence vs `OUTPUT_LIMIT` rule with the co-rendered-chip case answered | `342` (`G1`) |
| `342` AC3 — managed branch at scale | baseline card (parsed and eligible facts, output cardinality, series/period distribution, bytes, runtime); baseline / intermediate / ≥10× / beyond-limit runs; `scope_census` cost separated from row transfer; `339` named as confounder; render timing from browser evidence or direct `convertManagedV2Figure` timing | `342` |
| `342` AC3 — ordinary branch at scale | for the same pinned scope: true matching-row count from source, `M` and `N` at baseline and at ≥10×, the row count at which the cap actually truncates, the statement present exactly there and absent below it, and the cost of the count-then-fetch read recorded separately from transfer | `342` |
| `342` AC4 — pre-registered definition, verdict, exception | completeness definition per branch and performance bounds recorded before candidate evaluation; one verdict word; supported envelope; truthful volume exception; draft `OI-1` row text; `342`'s declared gates green | `342` (`G1`) |
| `343` AC1 — managed oracle match | new completeness tests per chart family (`G01` annual, `G07` profile, one scatter, one comparable-YTD) asserting the `G3` literals; preserved zeros, absent measurements, filters and grouping; existing coverage and null-aggregate suites green | `343` |
| `343` AC1/AC2 — ordinary branch row completeness | for the same pinned scope: inside the confirmed capacity every matching row is present and `N == M` with `rows_truncated` false; at and beyond the limit the statement carries exact `N` and `M`, appears wherever the ordinary result is displayed, and no view state implies completeness while rows were dropped; `UnmanagedDashboardView` retains its existing truncation case and gains the beyond-limit case | `343` |
| `343` AC2 — managed label absent, bounded outcome, diagnostics | chart card, figure, frozen export note and PDF context contain no generic `Partial coverage`; the legacy-artifact note still reads; an `OUTPUT_LIMIT` chart at and beyond the boundary stays truthful and never appears complete; `no_data`, observed-zero and `missing_dimension_facts` preserved; OpenAPI diff clean | `343` |
| `343` AC3 — 10× on both branches and documentation | measured baseline / 10× / over-limit matrix for the managed and the ordinary branch on `342`'s fixtures within the pre-registered envelope; `dashboards-managed-query-api.md` and `pages.md` describe the rule, both semantics, the limit and the outcome as one contract; full frontend build | `343` |
| `357` AC1 — ratio, manifest, slices | SHA-256 manifest for both sets; re-derived ratios at `G4`; matched-date/category/audience slices at the measured eligible ratio with selection, cardinalities, file effects and parity limits; `tvCompanyName` raw in both archives, `source_channel` derived and not stored or grouped | `357` (`G4`) |
| `357` AC2 — pinned environment and paired trials | revision, manifests, CPU and container limits, settings, cache state and test order recorded; ≥3 interleaved pairs or a recorded shortfall with its effect on confidence; transfer / queue / prepare / aggregate / publish / query / client-figure stages separated; variance and payload and published-row differences; any optional instrumentation labelled | `357` |
| `357` AC3 — control and bottlenecks | parity-oracle and capacity-probe control separating format from source mix, confounders quantified, ranked evidence-labelled bottlenecks, exact replay commands; rehearsal smoke run green | `357` |
| `362` pass criteria — managed branch | manifests, eligible coverage and grouped values recomputed; `G01`/`G07` compared on the revised build; label absent from interactive and exported output; the ≥10× run repeated or a blocked-scale verdict with its reason; over-limit branch repeated or a bounded equivalent labelled; `no-go` causal proof assessed separately if that path was taken | `362` |
| `362` pass criteria — ordinary branch | matching-row counts recomputed independently from source; `N` and `M` compared with the payload inside the confirmed capacity and beyond it; statement presence proven per branch; a ≥10× repeat or a blocked-scale verdict with the reason | `362` |
| `G2` — owner rulings | `OI-2` implemented exactly as ruled with `DP-11-B` intact on the ordinary path; `OI-1`'s register row exists, matches the managed above-limit rule and is cited by `362` | Maintainer, checked by `343` and `362` |

## 8. Risks and mitigations

| Risk | Anchor | Mitigation |
| --- | --- | --- |
| The ruling never arrives and the batch drifts into an unaccepted "done" | `F-1`, `U-8`, §9.1 | `OI-1` with a named owner and gate; `342` drafts the text; `362` reports `BLOCKED`, never a pass |
| Witnesses stay unfalsifiable | `F-2`, `U-1`, `U-2` | `G3`; a documented substitute only with the delta explained; otherwise `G1` returns `no-go` |
| 10x cannot fit the 30 s managed deadline | `U-3` | `342` must report the measured envelope, not a projection; `go-with-changes` narrows the default or the exception before `343` |
| Removing the label hides a real volume refusal | `F-3` | Disjoint rule plus a status guard, proven at and beyond the boundary |
| The change silently breaks `DP-11-B` or the ordinary path | `F-4`, `U-7`, `OI-2` | Ruled 2026-12-10: `DP-11-B` is retained as the ordinary branch's contract; the ordinary oracle row in §7 and the retained-and-extended truncation assertion prove it |
| The two branch semantics get conflated in the evidence | `OI-2`, `D-14` | Separate oracles per branch in §7, separate capacity rows, and a `362` verdict per branch |
| The ordinary cap changes without its policy row or docs | `D-15` | A cap move is a `G1` amendment that adds `config.py`, the configuration doc and a superseding `DP-11-B` row |
| Snapshot capture or whole-document refusal regresses | `F-6` | The two added gates in `D-8` |
| The benchmark is sized on the wrong ratio | `F-7` | `G4` pre-registration before any pair |
| Phase attribution is impossible from production signals | `F-8`, `F-13` | Test-only wrappers, `BatchCounts`, batch timestamps, `duration_ms`; browser evidence for the client side; no instrumentation in the figure module |
| Stack contention corrupts the trials | plan 93 §Reproduction | `D-1`, `D-2`, `D-12` |
| A rehearsal upload is rejected because the declared extension disagrees | `U-5` | Confirm the extension derivation before trusting a rehearsal; fall back to `.csv` members and record the change |
| A landing `343` changes the render path mid-campaign | `D-13` | One revision per pair; re-run the affected pair |
| First gate pays an image build; timing steps look anomalous | `F-12` | Budgeted as its own step |
| Disk exhaustion at 10x | audit §4 | Disposable project, reclaim volumes, no whole-archive upload |
| Completeness drops out of TRR-02 at acceptance | `F-5` | `D-10` |
| Stale 303 references treated as evidence | `F-10` | Rebuild or do not cite |

## 9. Evidence locations

| Artifact | Home |
| --- | --- |
| `342` report (reconciliation, both branch oracles, path matrix, envelope, draft `OI-1` text, verdict) | `.ai/research/342-*.md` |
| `357` report (manifest, ratios, slices, trials, bottlenecks, replay commands) | `.ai/research/357-*.md` |
| `362` verdict | `.ai/tasks/validation/` |
| `342` manifests, stress generator, scale results, captured responses | `.ai/tmp/342/` |
| `357` manifests, slice files, trial logs, inherited Phase A probe | `.ai/tmp/357/` |
| Owner rulings | `docs/00-overview/decision-register.md` — `OI-2` is the working copy in §3 until its register row is written; `OI-1` is written on approval |
| Product contract | `docs/02-dashboards/dashboards-managed-query-api.md`, `docs/07-frontend/pages.md` |

Scratch and manifests are evidence for the batch only; they are deleted at milestone acceptance and are never linked
from `docs/`.

## 10. Exit criteria for the batch

1. `342`'s report exists with both `G3` pins, the path matrix, the cost split and the row-count figures for both
   branches, the draft `OI-1` text and one verdict; the Tech Lead's `G1` disposition is recorded.
2. Per `G1`: `343` delivered and accepted, or withdrawn with the capacity evidence and the unsatisfied product
   requirement returned to the maintainer, and `362`'s edge to `343` removed.
3. `OI-2` is implemented exactly as ruled: managed V1/V2 render and export no `Partial coverage` label, and the
   ordinary branch returns every matching row inside the confirmed capacity with an exact `Showing N to M`
   truncation statement beyond it. The `OI-2` ruling is written as a register row, `OI-1`'s register row exists,
   matches the managed above-limit rule and is cited by `362`.
4. `343`'s full gate set is green at a pinned revision — the four declared commands plus the two added frontend
   files — and both dashboard guides describe the managed and ordinary semantics, the measured limit and the outcome
   as one contract.
5. `362`'s verdict exists in `.ai/tasks/validation/` with a disposition per pass criterion and per branch, including
   a repeated ≥10× run or a blocked-scale verdict with its reason, the over-limit branch on both paths, and exact
   `N`/`M` counters on the ordinary results.
6. `357`'s report carries the SHA-256 manifest, the pre-registered ratios, ≥3 interleaved pairs or a recorded
   shortfall, the stage split, variance and a ranked bottleneck list, and is ready for `360`.
7. No production instrumentation was added outside an explicitly labelled, Tech-Lead-approved optional span, and
   `managedChartV2Figure.ts` was not touched by `357`.
8. `DP-11-B` and the ordinary truncation statement are intact and proven, not merely untouched: the ordinary
   truncation case is exercised at and beyond the limit with exact counters, the statement appears on no managed
   surface, and the two behaviours are documented as one contract.
9. `F-5` has its durable home: the TRR-02 `accepts_when` line authorised and applied by the milestone owner, with the
   consolidated TRR-02 report carrying the disposition in the interim.
10. Every gate that stayed blocked is reported with its owner and missing input. Nothing is reported passed by
    omission, and no acceptance is recorded by this plan.

## 11. `G1` disposition — applied 2026-12-10 (`go-with-changes`)

`G1` closed as `go-with-changes`. Task authoring applied every adjustment to the task files before dispatch; this
section records what changed, so a later reader does not have to diff task files against the research report.

| Adjustment | Where it landed | Why |
| --- | --- | --- |
| New capacity task `365` with `depends_on: [342, 343]` | `.ai/tasks/todo/365-remediate-managed-read-path-capacity.yaml` | `OI-3`'s capacity work had no task; without it `343` AC3 and `362`'s ≥10× step were unsatisfiable by construction (validation §11.1) |
| `343`'s capacity scope narrowed, not withdrawn: its ≥10× clause is met by the measured refusal plus the envelope, the performance half by `365` | `343` `g1_addendum.capacity_scope_narrowed_not_withdrawn` | Keeps the original AC3 text intact while removing the contradiction |
| Two-axis 10× workload and two-part acceptance in `365` (scale axis inside the budget; cardinality axis refutes truthfully) | `365` `acceptance_criteria` and `out_of_scope` | The 10× fixture held output cardinality constant by construction, so a green tick from it cannot evidence the requirement (`V-9`) |
| Baseline corrected: capacity numbers cited as provisional; "~800 k rows per chart" not repeated as fact; six missing-dimension passes; census ≈14.1 s ≈ 47 % of budget | `365` `extra_context`; `343` `measured_state_to_record` | `V-3`, `V-4` |
| Uniform refusal payload: five omitting branches enumerated, three priced for a new refusal-path census | `343` `uniform_refusal_payload` | `V-10`; the report's count of six was wrong |
| Per-surface label contract with one named state; `tone: complete` and empty-label readings both forbidden | `343` `label_removal_per_surface_contract` | `V-2`; the naive change leaves the sentence on screen or writes a false `Complete:` note into a versioned artifact |
| `managedDashboardPdfPlan.ts` **not** a target, stated explicitly | `343` `files` and `label_removal_per_surface_contract` | The PDF line derives from the frozen note, so a null note removes it without a PDF edit; plan 95's `G1` candidate 1 is withdrawn for this reading |
| `managedDashboardPdfPlan.test.ts:596` not inverted; no-line assertion moved to a capture → snapshot → context test | `343` `test_plan_corrections`; `362` `oracle_corrections` | `V-7`; inverting it deletes the legacy-artifact print gate |
| Omitted assertions added (`ManagedChartCard.test.tsx:541`, `managedExportCoverage.test.ts:196`, `229-234`), plus the card sentence and `missing_dimension_facts` preservation | `343` `test_plan_corrections`, `preserved_dimension_diagnostic` | `V-7` |
| G03 `16856/16778`, gap 78, cutoffs to `2024-12-05` seeded as the comparable-YTD oracle and as the real counter-case | `343` `witness_oracles`; `362` `oracle_corrections` | `V-5`; the counter-case is in the capture the batch already owns |
| Completeness definition corrected to `observed_facts == applicable_facts` and `measured_facts == applicable_facts` | `343` `completeness_definition_correction`; `362` `oracle_corrections` | `V-1`; the draft definition fails the witness it certifies complete |
| `362` gated on `365` (`depends_on` + `verifies`) and given the cardinality challenge and per-family limit check | `362` `g1_addendum` | The gate must not pass on a batch whose 10× requirement is unmet |
| Ordinary branch: no pre-registered envelope, so AC3 reduces to correctness plus recorded latency | `343` `test_plan_corrections` | `V-13` |

### Register note for the future `TRR-R7` row

The wording approved in `G1` is recorded in the task files, but the register row is still unwritten and it must not be
copied from the draft in 342 §5.3. As drafted it conflicts in scope with `DP-11-B` and `DP-13-C`, neither of which is
narrowed to the ordinary path in its own text, while this register's convention is explicit supersession
(`TRR-R1`: "Supersedes the specification's requirement that…"). The row must therefore:

- narrow `DP-11-B` (and `DP-13-C`) **by name** to the ordinary read path, and add a pointer on `DP-11-B`;
- derive the cap from `data.max_rows_per_graph` and not embed a numeric limit in prose;
- state what happens to the `missing_dimension_facts` clause, which is a system-imposed omission the owner was not
  asked about, and whether it stays visible;
- keep the approved English sentence, matching the managed UI's existing vocabulary, rather than the draft's
  Russian sentence.

## Split rationale

`365` is not part of `343` because the two changes have different acceptance surfaces, different risk and different
reviewers. `343` changes what a chart says: one derivation, its four display surfaces, the refusal payload and the
typed limit. `365` changes what the read costs: index or scan changes, census arithmetic, memory tuning and the
fixture design, with a per-change performance record. Combining them would let a label change ride on an unmeasured
capacity claim, and would put index and write-path risk behind a frontend acceptance.

`365` is ordered after `343` rather than beside it because both edit `dashboard_query_service.py` and
`dashboard_query_repo.py`: `343` touches every `output_limit` branch and attaches coverage there, which changes the
statements `365` is meant to profile, and `343` also publishes the effective limit `365`'s refusals must report. Two
writers in those modules would produce a conflict neither task's acceptance can describe.

`365` is ordered after `342` because it consumes the baseline and re-derives the scale program; it is ordered before
`362` because the full-dashboard 10× verdict is the one thing `362` cannot produce without it. `357` stays in
parallel: it owns the write path and the client render measurement, and `360` owns its independent repeat.

## Task graph

```mermaid
flowchart LR
    T342["342 · Research · pending"] --> T343["343 · Implementor · blocked"]
    T342 --> T365["365 · Implementor · pending"]
    T343 --> T365
    T342 --> T362["362 · Verifier · pending"]
    T343 --> T362
    T365 --> T362
    T357["357 · Research · pending"] --> T360["360 · Verifier · pending"]
    G1["G1 · Tech Lead · discharged"] -.-> T343
    G2["G2 · owner ruling row · open"] -.-> T343
    G2 -.-> T362
    classDef task fill:#cfe8ff,stroke:#2f6f9f,stroke-width:1px,color:#000000
    classDef gate fill:#ffffff,stroke:#2f6f9f,stroke-width:1px,stroke-dasharray:4 3,color:#000000
    class T342,T343,T365,T362,T357,T360 task
    class G1,G2 gate
```

Solid = `depends_on` (a task). Dashed = a prerequisite that is not a task: `G1`'s verdict review (discharged) and
`G2`'s decision-register row, which is still unwritten. Task `339`'s `dims` GIN index is not drawn because it is an
environmental confounder recorded in `365`'s manifest, not a dependency.

## 2026-12-19 PO continuation

Task 365 is delivered as a read architecture audit, not a throughput proof. Task 362 remains blocked.
The approved [PERF-03 batch](111-architecture-production-readiness.md) first audits and corrects
the current architecture; Codex's 519 decision-preparation task then asks the PO about the qualification
scope, target, GitHub Actions or alternative benchmark environment and authorization to run. The
505 parent is the external prerequisite of 362, not any sibling's completion. The 10x/30 s and cardinality
requirements of OBJ-011 and the original 362 completeness criteria remain unchanged pending an explicit
owner disposition. The 365 report's structural verdict is not a full-dashboard timing result.
