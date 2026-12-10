# 342 — Complete chart results and product-wide capacity

- Task: `.ai/tasks/todo/342-research-complete-chart-results-and-capacity.yaml` (TRR-02, THF-02)
- Repository: `C:\py_dev\mkobi\.worktrees\playful-tiger`, branch `worktree/mkobi-playful-tiger-6afbe07a`
- Research measurements: code state of `6116c757` (the revision the audit and plan 93 describe). The working tree has since advanced to `b18bec34` **plus uncommitted 343 implementation work**; §3.8 and §5.4 are cross-checked against that tree and say so.
- Governing plan: `.ai/plans/93-theiss-dashboard-rework-and-ingestion-observability.md` THF-02; successor plan `.ai/plans/95-complete-chart-results-and-input-benchmark.md`
- Consumed: `.ai/tmp/audit-342-343-357.md` (signed), `.ai/tmp/validation-342.md` (validator, **V-1…V-14**)
- Maintainer inputs: the ordinary-path ruling of 2026-12-10 (managed **and** ordinary in scope; `DP-11-B` retained for the ordinary branch) and the ruling that 10× full-dashboard capacity acceptance moves to a separate capacity task.
- Mode: **read-only for source and tests**. All scratch, fixtures, scripts and captured artifacts are under `.ai/tmp/342/`. No Git mutation.
- Labels: **[A]** read from a saved artifact in `.ai/tmp/342/`, **[C]** read from source, **[D]** derived arithmetic, **[I]** inference, **UNVERIFIED** = no artifact and no code path.

---

## Revision 3 — what the validator changed and where

| Validator finding | Correction | Section |
| --- | --- | --- |
| **V-1** the completeness definition was false for its own witness | Definition rewritten: completeness is `observed_facts == applicable_facts` and `measured_facts == applicable_facts`; `measures[m].observed ≤ applicable_facts` with the deficit *source-absent by definition* | §1.1, §1.2 |
| 1.1 over-counted independence; "61 rows / 146" had no artifact | The store decomposition is now **[A]** (`sql-1x-witness-store.txt`) but is **one view of the stored evidence, not an independent measurement**; independence rests on the source archive. Equality re-labelled **[D]** | §2.2 |
| **V-5** G03's gap 78 unattributed | Attributed from the archive and the store: 78 inside the comparable windows + 68 in the excluded December tail = 146; G03 is the real counter-case, and 343's comparable-YTD oracle seed | §2.4 |
| **V-3/V-4** bottleneck contradicted by the probe set; census dismissed | "~800 k rows per chart" **withdrawn**. Measured per-chart matrix (1× and 10×) and a measured census-family matrix. Dominant term named: the census family is **63.8 s at 10×** on the failing scope (>2× the budget); `channel-mix`'s two scans are 45.3 s of it. OI-3 order inverted | §4.3, §4.4 |
| **V-11** missing artifacts (EXPLAIN, census, memory, ordinary timings) | All produced as files: `sql-*`, `timings-*`, `artifacts-memory-10x.txt`, `ordinary-*-summary.json` | §4, §6.5 |
| **V-9** fixture holds output cardinality constant; renderer inference circular | Stated as a fixture limitation; renderer inference **withdrawn**; the real 10× risk (series cardinality vs the 2,000 cap) named | §4.6 |
| **V-6** pin not committed, archive unhashed | Commit-ready `theiss_witness.json` + `archive-sha256.json` + exact regeneration command produced for the implementor to commit | §2.5 |
| **V-2/V-7** label mechanism unspecified; PDF/test instructions wrong | Definitive per-surface rule (§3.8) and a corrected test plan (§5.4). The rule is now also what the working tree implements, verified by reading | §3.8, §5.4 |
| **V-8** ruling conflicts with `DP-11-B`, Russian wording, hard-coded cap | `TRR-R7` rewritten: `DP-11-B` narrowed **by name**, English sentence, cap derived from the typed payload | §5.3 |
| V-10 count wrong (five, not six) | Corrected, and the census cost of each attachment priced | §3.5, §5.1 |
| V-12 invalid cells unexercised | Stated: the source-side count covers null/blank cells only; non-numeric cells are refused at ingest and were not observed | §6.1 |
| V-13 no ordinary envelope | Ordinary bound pre-registered as correctness-only plus the measured range (27–53 s at 10×, no enforced deadline) | §1.3, §4.5 |
| V-14 plan 95 quotes "Showing N **to** M" | Recorded as a doc fix; not this report's text | §6.3 |

Verdict: **unchanged in direction, changed in content** — still `go-with-changes`, with the capacity clause moved to a separate task per the owner's ruling (§5.1).

---

## Revision 4 — 2026-12-10: the two joint-coverage levels, provenance, and the recommendation check

**Why.** Revision 3 satisfied criteria 1–4 and 7's direction but not the main-branch acceptance condition of task 342 (`.ai/tmp/main-specs/342.yaml`, the description block and criteria 5–7). This revision adds exactly those three items and touches nothing else.

**Method.** Read-only throughout: the measurements were taken with HEAD at `4c6f2c6a` and the tree clean; while this revision was being written the branch advanced to `20804946`, a `.ai/` + `docs/` task-renumbering commit that touches no `src/` or `tests/` file, so no measured source line below moved. `SELECT` only against the shared reference publication in container `mkobi-db-1` (dashboard `3e570154-fb75-4678-a9f2-c3fd1770899a`, 677,349 stored rows before and after, never reset, nothing uploaded, no dev stack started); the raw archives under `C:\py_dev\mkobi\data\tmp_uploads\theiss\data` read with polars as the independent source side. No production file, test, document or database row was modified. Every number below is produced by `.venv\Scripts\python.exe .ai/tmp/342/r4_joint_coverage.py`, whose statements are saved verbatim beside their results.

| Criterion | Added here | Section |
| --- | --- | --- |
| **5** | The per-stored-row invariant `joint <= least(marginals)` measured per pair on every stored row of the duration graph (110,544 row-pair observations, 0 failures) and of all eight graphs (1,354,698 checks, 0 failures); base-key additivity of `joint_observed` proved **key-wise** on the complete five-part key (695/695 keys in the witness scope and 35,832/35,832 in the full store, zero mismatches, plus a three-way agreement with the archive); and the fabricated mismatches a key that omits one dimension produces, measured for all five omissions | §7 |
| **6** | Provenance labels on every reproduced G01/G07 number where it first appears (§2.1) and where it is summarised (§2.2, §2.4, §5.4, §8); the corrected G05 joint-coverage wording, naming task 343 as the owner of the change in `docs/02-dashboards/dashboards-managed-query-api.md` and in the `MeasureCoverageValue` docstring | §8 |
| **7** | The recommendation check: `ChartResult.metric_coverage`, duration-family joint-pair semantics and `DP-11-B` all survive the proposed removal, each named with its existing test evidence | §9 |

**New artifacts** in `.ai/tmp/342/`: `r4_joint_coverage.py`, `r4-row-invariant.sql.txt`, `r4-base-key-additivity.sql.txt`, `r4-short-key-failure.sql.txt`, `r4-archive-joint.json`, `r4-model-contract.txt`.

**Nothing in §1–§6 is retracted by this revision.** One limitation is newly stated, here and in §6.1: this publication never states one member of a duration family without the other, so the strict-inequality side of `joint <= least(marginals)` is exercised by the model contract (§7.1e), not by a real stored row.

---

## 0. Verdict

**`go-with-changes`.**

The completeness contract is correct once stated properly (§1.1), the witness is pinned and now attributed per chart, the label-removal mechanism is unambiguous (§3.8), and the ordinary branch is covered with row-level semantics under `DP-11-B`. What remains is not research: it is a capacity task with a corrected premise (§4.3–4.4) and the ruling in §5.3.

The 10× requirement is **not** satisfied by the current build: a managed full-dashboard read refuses at 30.1 s in 3/3 runs at 10×, on both the wide and the witness scope **[A] `managed-A-10x.json`, `managed-B-10x.json`**. Per the owner's ruling that outcome is accepted as a separate capacity task, so it no longer blocks 343; it blocks any claim that the product is proven at 10×.

---

## 1. Pre-registration

The bounds below were fixed before the runs by the shipped read-path contract and the maintainer directive. This section is ordered first by intent; the artifact is written after the runs, so no bound is a post-hoc fit.

### 1.1 What "complete" means (corrected)

**Managed — fact completeness.** A chart result is complete when, for the applied filter scope:

1. `observed_facts == applicable_facts` — every fact the chart's scope selects is on the chart's axis (nothing was dropped by a dimension, a cap or a timeout);
2. `measured_facts == applicable_facts` — the reduction read all of them;
3. `measures[m].observed ≤ applicable_facts`, and the deficit is **source absence by definition** — facts whose source cell carried no value for the selected measure.

Point 3 is the correction of the earlier wording, which had required `sum(measures[m].observed) == applicable_facts`. That was false for the witness itself: G01 is `complete` with `observed = 17050` against `applicable_facts = 17196` **[A `witness-g01-g07-r4.json`]**. A fact the source never measured cannot appear in a value, so it is not "loss"; it is residual source absence, reported per measure and never rendered as a zero.

**Ordinary — row completeness.** A graph result is complete when `returned_rows == total_rows` and `rows_truncated == false`: every stored row matching the applied filters is on the response.

**Accepted absences (never counted as loss):**

| Absence | Managed evidence | Ordinary evidence |
| --- | --- | --- |
| source cell blank for the selected measure | `measures[m].observed < applicable_facts` | the row exists; the metric carries what the store holds |
| fact without the chart's segment dimension | `missing_dimension_facts > 0` | not modelled (no segment reduction) |
| explicit user filter | scope predicates echoed in `ChartResult.scope` | `filters` param; `total_rows` is the filtered count |
| explicit zero | `TypedValue.value == 0, reason == null` | stored `0` returned as `0` |

**Forbidden:** dropping a fact silently, adjusting a denominator, emitting a partial payload with a complete status, or making a completeness claim about truncated rows.

### 1.2 Acceptance semantics

1. **Witness equality.** Pinned scope → `observed_facts = applicable_facts = 17196` with `measures.RtgPerSum.observed = 17050`; `5652` with `5506`; `missing_dimension_facts = 0` on both **[A]**.
2. **No silent loss.** The archive's eligible-row count for the scope equals `observed_facts` (17,196), and its blank-measure row count equals the deficit (146) **[A]**.
3. **Label removal** — the exact per-surface rule of §3.8; no warning sentence on card, snapshot note or PDF for a source-null gap, while the counts stay in the API and the frozen state.
4. **Above-limit truthfulness** — managed: `status: output_limit`, `true_row_count` exact, no partial payload, uniform `metric_coverage`; ordinary: `DP-11-B` counters exact.
5. **Preservation** — `no_data`, observed zero, legacy/absent coverage and `missing_dimension_facts` semantics unchanged.
6. **Scale** — both branches verified at ≥10× with the behaviour above the supported limit defined.

### 1.3 Performance bounds

| Bound | Value | Enforced? |
| --- | --- | --- |
| managed whole-request budget | 30 s | yes, `data.managed_query_timeout_seconds` + grace **[C]** |
| managed per-chart / per-response output | 2,000 / 20,000 rows | yes **[C]** |
| managed chart ceiling | 50 | yes **[C]** |
| ordinary per-graph / per-response | 2,000 / 20,000 rows | yes **[C]** |
| **ordinary latency** | **correctness-only** (no deadline exists) | **no** — pre-registered as correctness; measured range reported in §4.5 |
| scale requirement | ≥10× the representative baseline | directive; capacity acceptance moved to a separate task |

An ordinary latency bound would be invented: nothing in the code enforces one, and the measured 10× range is too wide to publish as an envelope (§4.5). `343` AC3's "inside the pre-registered envelope" therefore applies to the managed branch only, and for the ordinary branch means "counters exact, no row dropped" — 343's acceptance wording must say so.

---

## 2. A — Witness reconciliation

### 2.1 The witness, pinned and reproduced

> **Provenance — developer-run evidence, not independent verification.** Every G01/G07 number in this section and in §2.2–§2.4 is developer-run evidence: live `SELECT` queries against the reference publication plus counts taken directly from the raw source archives. It is **not independent verification**. No second party ran it, there is no external harness and no third-party reproduction; the store-side figures and the API figures are two projections of the same stored object, and the archive (§2.2a) is the only side independent of that object. Read the agreement below as a reproduced measurement, not as external confirmation.

**Request** (`POST /api/v1/dashboards/{id}/package-query`) **[A `theiss_witness.json`]**:

```json
{"audience":"W 50+",
 "entity_scope":{"dimension_mode":"brand",
                 "category_ids":["ЗУБНАЯ ПАСТА","ЗУБНАЯ ПАСТА ДЛЯ ДЕТЕЙ"],
                 "entity_ids":[]},
 "profile_year":2024}
```

`chart_ids` omitted (all 11), no `date_interval` (full store), measure = package default `RtgPerSum`, no brand selection, no advertiser filter.

| Chart | status | `observed_facts` | `applicable_facts` | `measured_facts` | `missing` | `RtgPerSum.observed` | gap |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **G01** `annual-brand-volume` | complete | **17196** | 17196 | 17196 | 0 | **17050** | **146** |
| **G07** `distribution-mix` | complete | **5652** | 5652 | 5652 | 0 | **5506** | **146** |
| G02 `annual-brand-share` | complete | 17196 | 17196 | 17196 | 0 | 17050 | 146 |
| **G03** `brand-year-comparison` | complete | **16856** | 16856 | 16856 | 0 | **16778** | **78** |
| G04 `weekly-brand-comparison` | complete | 17196 | 17196 | 17196 | 0 | 17050 | 146 |
| G05/G06/G08/G09/G10 | complete | 5652 | 5652 | 5652 | 0 | 5506 | 146 |
| G11 `weekly-weight-scatter` | complete | 5652 | 5652 | 5652 | 0 | 5506 | 146 (+129 rated weeks) |

**[A `witness-g01-g07-r4.json`]** — G01 and G07 match plan 93 line 12 to the digit.

**Publication identity [A `publication-t342-baseline-r4.json`]**: dashboard `bd1b6efe-45c8-41fe-8201-d289a3e76563`, 11 real archives, 677,349 stored rows, 886,198 facts per graph, publish 548.5 s. The same store shape as the shared reference publication (`mkobi-db-1`, `3e570154-…`, revision 3), which was read with `SELECT`s only and never reset.

### 2.2 Attribution: two independent sides, not three measurements

| Source | Artifact | Independent of the store? |
| --- | --- | --- |
| **(a) source archive** — 11 `.csv.gz`, eligible rows and blank `RtgPerSum` per year | `source-attribution.json`, `attribute_source.py` | **yes** |
| **(b) stored `__mkobi_coverage`**, per year, through SQL | `sql-1x-witness-store.txt` | no — same stored object the API reads |
| **(c) API payload**, per chart | `witness-g01-g07-r4.json` | no — same object, projected |

(a) is the independent side. (b) and (c) are two views of one stored artifact; the earlier report called them "three independent measurements", which was wrong and is withdrawn.

**(a) Source archive [A]** — audience `W 50+`, the two categories:

| year | eligible rows | blank `RtgPerSum` | blank `adDistributionTypeName` |
| --- | --- | --- | --- |
| 2024 | 5652 | **146** | 0 |
| 2025 | 4525 | 0 | 0 |
| 2026 | 7019 | 0 | 0 |
| total | **17196** | **146** | **0** |

**(b) Stored facts [A `sql-1x-witness-store.txt`]**:

```
 yr   | stored_rows | partially_observed_rows | facts | observed | gap
 2024 |         695 |                      61 |  5652 |     5506 | 146
 2025 |         590 |                       0 |  4525 |     4525 |   0
 2026 |         365 |                       0 |  7019 |     7019 |   0
```

**(c) API [A]** — G01 loses 146 over the whole range, G07 loses 146 over 2024.

**Conclusion, labelled correctly.** Given (i) the archive has exactly 146 blank `RtgPerSum` cells and all are in 2024, (ii) G07's population is exactly the 2024 slice (`5652` eligible rows, `missing_dimension_facts = 0`, `observed_facts == applicable_facts == 5652`), and (iii) each chart loses 146, **the two lost sets are the same 146 facts** — a **deduction [D]**, not an observed row-set identity. It holds because every blank sits inside the single profile year G07 reads; it is not a property of equal gaps.

`missing_dimension_facts = 0` on both charts rules out dimension-unplaceable facts; the 2,000-row cap rules out `output_limit` (27 and 15 output rows); no timeout occurred (1.3–1.4 s **[A `managed-B-1x.json`]**).

**Provenance of the 17050 / 5652 / 5506 / 146 figures summarised here.** They are developer-run evidence — live DB queries plus the raw source archives — and **not independent verification** (§2.1, §8). The archive side of the table above is the only measurement independent of the stored object; (b) and (c) reproduce it from inside.

### 2.3 Why the denominators differ 3.04× while the gaps are equal

G01's scope is all years; G07's is one profile year. `17196 / 5652 = 3.04` and, by the same construction, `340` of G01's facts are outside G03's comparable windows (§2.4). The equality of the *gaps* is therefore a property of where the 146 blanks sit, not of the population sizes — which is exactly the trap F-2 named, now resolved in the favourable direction with a proof and a counter-case.

### 2.4 G03's gap 78 — attributed, and the real counter-case (V-5)

The 16,856 / 16,778 / 78 figures of this subsection are, like every other G01/G07 number here, **developer-run evidence — live DB queries plus the raw source archives — and not independent verification** (§2.1, §8).

G03 is `brand-year-comparison` (`comparable_ytd`). Its windows are `2024-01-01…2024-12-05`, `2025-01-01…2025-12-05`, `2026-01-01…2026-12-05` **[A `witness-g01-g07-r4.json`]**. The union excludes 6–31 December of every year, so 340 of G01's 17,196 facts are outside G03's population.

**[A `sql-1x-comparable-window.txt`]** — the same scope split by the window boundary:

```
 segment                                  | facts | observed | gap
 excluded December tail (12-06..12-31)    |   340 |      272 |  68
 inside comparable windows (01-01..12-05) | 16856 |    16778 |  78
```

Therefore:

- G03's `observed_facts = 16856` and `observed = 16778` are exactly the in-window row of that table — the API reconciliation closes with no residual.
- **146 = 78 + 68.** The 68 blanks in the December tail are **outside G03's population, not lost**: they belong to a window G03 does not read, and its denominator never counted them.
- This is the **free, real counter-case** to "the gap is always 146": same archive, same dashboard, narrower window → gap 78. No synthetic fixture needs to invent a break; the data already contains one, and 343's comparable-YTD oracle should assert both numbers (16,856 / 16,778, gap 78) and the split above.

### 2.5 Making the pin a repository artifact (V-6, G3 in form)

Produced in `.ai/tmp/342/` for the implementor to commit as `tests/dashboard_packages/fixtures/`:

- **`theiss_witness.json`** — the request scope, the literal expected coverage objects for G01, G07, G03 and G11, the source-side counts per year, the invariants (including "G03 = 146 − 68") and the exact regeneration command.
- **`archive-sha256.json`** — all 11 archives with SHA-256 and byte size (total 34,220,706 B), so *substitution* is detectable, not only truncation. `attribute_source.py` alone re-counts rows and would accept a same-sized impostor; the hash list closes that.

`G3` is still **unmet in form until the files are committed** — research must not commit, so this is handed to 343 with the two files ready.

---

## 3. B — Product-wide paths and the seam

### 3.1 The path matrix

| Path | Entry point | Host | Response model | Completeness surface today | Exports |
| --- | --- | --- | --- | --- | --- |
| **Managed V2** (package binding + `entity_scope`) | `POST /dashboards/{id}/package-query` | `ManagedV2DashboardView` | `DashboardPackageQueryResponse` | `ChartResult.metric_coverage` → card chip/sentence + snapshot note + PDF line | per-chart PNG, dashboard PDF |
| **Managed V1** (package binding, legacy entity fields) | same | `ManagedV1DashboardView` | same | same card, same chip, same export projection | same |
| **Ordinary / unmanaged** (no `package_binding`) | `GET /data/aggregated` | `UnmanagedDashboardView` | `AggregatedDataResponse` | `returned_rows` / `total_rows` / `rows_truncated` → `Showing N of M` only | none in-app |

Two measured facts decide the design:

1. **The paths are mutually exclusive per dashboard** [C]: `data.py:305` refuses any package-bound dashboard with `409 DASHBOARD_PACKAGE_QUERY_REQUIRED`.
2. **The ordinary response model cannot carry the managed coverage object** [A]: rows that keep `__mkobi_coverage` fail response validation on `/data/aggregated` (pydantic `ValidationError` on `data.<n>.__mkobi_coverage.int/float/str`), and the route's `except ValueError` maps it to `404 NOT_FOUND`. Reproduced twice in this campaign while building the ordinary fixture (the first replication pass forgot `- '__mkobi_coverage'` and the read 404'd). A fact-coverage object on the ordinary path is a response-model change, not an addition.

### 3.2 Chart families

| Family | Charts | Reduction | Coverage source | Census calls per chart |
| --- | --- | --- | --- | --- |
| `_annual_chart` | G01, G02 | `annual_totals` / `annual_shares` | buckets + `census` | 1 |
| `_comparable_ytd_chart` | G03 | `comparable_ytd_totals` | `comparable_ytd_census` | 1 + bounds |
| `_weekly_chart` | G04 | `weekly_current` / `weekly_prior` | buckets + `census` | 1 + prior windows |
| `_profile_chart` | G05–G10 | `profile_segments` (+ `duration_family_totals` for G05) | `_profile_coverage` | 1 + `group_missing_dimension_facts` |
| `_profile_scatter_chart` | G11 | `profile_scatter` | `_scatter_coverage` | 1 |
| `_scatter_chart` | (none in this package) | `scatter_weekly` | `_weekly_scatter_coverage` | 1 |

Per full-dashboard read: **11 censuses + 6 `group_missing_dimension_facts` (G05, G06, G07, G08, G09, G10 — six, not five) + 1 `observed_range`** ([C] `:1541, 1666, 1799, 1846, 1892, 1989, 2162, 2777`), each a second full pass over the scope's stored rows on top of the reduction's own double execution (`_count_and_fetch`, `dashboard_query_repo.py:589-615`).

### 3.3 Three different questions

| Question | Managed surface | Ordinary surface |
| --- | --- | --- |
| Were the source's facts observed? | `metric_coverage` (fact counts per measure) | not modelled |
| What date range / gaps does the store cover? | `CoverageMetadata` + `observed_range` | not modelled |
| Which publication is this? | `generation` (`published_revision`, `reset_epoch`, `definition_revision`, `fingerprint`) | none |
| Did the response fit the volume contract? | `status: output_limit`, `true_row_count`, `unavailable_reason` | `returned_rows` / `total_rows` / `rows_truncated` |
| Did the renderer fit? | `presentationLimit` inside the figure | none |

Only the fourth row is a completeness statement. The first two are diagnostics that must survive label removal; the fifth is presentation.

### 3.4 Candidates

| # | Candidate | Verdict | Why |
| --- | --- | --- | --- |
| C1 | Complete default reads (raise/remove caps, page everything) | rejected | The census family alone costs 63.8 s at 10× (§4.4); transferring every series adds client work with no completeness gain and breaks `DP-11-B`. |
| C2 | Semantically equivalent aggregation (top-N + truthful `OTHERS` when cardinality exceeds the cap) | deferred, needs a ruling | Keeps totals usable but changes what the chart means. A product choice, not a completeness fix. |
| C3 | Truthful refusal / paging (managed `output_limit`, ordinary `rows_truncated`) | **chosen** | Already typed, tested and truthful; requires uniform payload (§3.5) and one visible statement per branch (§5.2). |
| C4 | `metric_coverage` retained as machine-readable diagnostics | **chosen** | Removing a warning must not remove evidence. |

### 3.5 The refusal payload was inconsistent per family (V-10)

At the research revision, `_finalize` forwarded whatever coverage it was given (`:2371`), and **five of the seven limit branches passed none**: annual shares `:1456`, annual totals `:1500`, weekly `:1571`, profile `:1735`, scatter `:2125`; only `comparable_ytd` `:1365` and `profile_scatter` `:1990` attached one. The earlier report said "six"; the correct count is **five**, and the earlier §3.5 table was already right about which two attach.

Measured poles **[A `managed-limit-boundary.json`, `output-limit-corender.json`]**: G01 at 2,001 groups → `output_limit`, `true_row_count 2001`, no coverage; G03 at 2,001 groups with one unobserved fact → `output_limit` with coverage `2000 of 2001`, i.e. the card would render `Output limit` **and** `Partial coverage` together. The uniform rule is: attach coverage on every refusal branch (three of the five need a *new* census on that path — annual totals, weekly, scatter — which is priced in §4.4), and never show a coverage statement beside a refusal.

### 3.6 The narrowest common seam (F-4)

- A shared **backend** completeness object is not realistic: different models, different units (source facts vs stored rows), and the ordinary model cannot carry it at all (§3.1).
- What is common is a **vocabulary and a decision table**, not a payload: `complete / truncated-or-refused / unavailable / absent`, each with its own exact counter pair, plus one rule that a *completeness* statement is never shown for a truncated or refused result.
- The narrowest implementation is one small presentation module consumed by `ManagedChartCard` and `UnmanagedDashboardView`; it owns no data and calls no API. Backend ownership stays with each path's projection.
- **`DP-11-B` is retained unchanged for the ordinary branch** and is what makes the ordinary branch's statement honest.

### 3.7 Ordinary branch: how "all matching rows within capacity" is proven

[C] `get_dashboard_page` computes each graph's filtered `total` and its bounded rows in one statement from one snapshot; the route derives `returned_rows = len(page.data)`, `rows_truncated = total > returned`, and the dashboard-wide `total_rows` is the *unfiltered* stored count. **[A `ordinary-1x-summary.json`, `ordinary-3x-summary.json`, `ordinary-10x-summary.json`]**:

| scale | graph | returned | total | truncated |
| --- | --- | --- | --- | --- |
| 1× | ord-small (Jan 2024, W 50+) | 326 | 326 | false |
| 1× | ord-large | 2000 | 35832 | true |
| 3× | ord-small | 978 | 978 | false |
| 3× | ord-large | 2000 | 107496 | true |
| 10× | ord-small | 2000 | 3260 | **true** |
| 10× | ord-large | 2000 | 358320 | true |

Within capacity the response contains every matching row; above it the pair is exact and `DP-11-B` is the visible statement. **At 10× this fixture has no complete case at all** — `ord-small` itself crosses the cap — so the honest statement for the ordinary branch at 10× is "truthful and exact", not "complete" (§4.5).

### 3.8 The definitive label rule per surface (V-2)

The derivation decides what a **reader** is told; it does not decide machine state. One rule:

| Surface | source-null gap (`source_gap`) | `complete` (`observed ≥ applicable`) | `unavailable` (never observed) | `absent` (legacy) |
| --- | --- | --- | --- | --- |
| card chip + sentence | **nothing** | nothing (tone `complete` is suppressed) | chip `No observations` + sentence `No observations: the measure was not observed, which is not zero` | nothing |
| card `data-metric-coverage` | `source_gap` | `complete` | `unavailable` | `absent` |
| snapshot `state` | `source_gap` | `complete` | `unavailable` | `absent` |
| snapshot `note` | **`null`** | `Complete: N of M facts observed…` | the no-observations sentence | `null` |
| PDF `Покрытие …` line | **none** (note is null) | none (`state === 'complete'` is skipped) | printed | none |
| API payload | unchanged `metric_coverage` | unchanged | unchanged | absent |
| rendered `output_limit` | no coverage statement (status guard) | no coverage statement | no coverage statement | — |

Contract mechanics:

- `classifyMeasureCoverage` keeps the disjoint states and adds `source_gap` for `observed < applicable_facts`; `partial` survives only as a value read from **old artifacts**.
- `describeMeasureCoverage` returns a statement **only** for `unavailable`, and the machine note **only** for `complete` (whose numbers are true by construction: `observed ≥ applicable`), and `null` for `absent`, `source_gap`, `partial`.
- The card must guard the statement on status (`!isOutputLimit`); `tone === 'complete'` suppression alone is not enough, because the status guard is what prevents the co-render of §3.5.
- The PDF needs **no change**: it already skips `note === null` and `state === 'complete'`, so plan 95's "add `managedDashboardPdfPlan.ts`" candidate is **withdrawn** for this reading.
- Old artifacts are read as-is: a stored `state: 'partial'` with a note still prints its `Покрытие` line. Compatibility is deliberate, not accidental.
- **`missing_dimension_facts` disappears from the screen** under this rule, because its clause lives in the suppressed sentence. That is a broader change than "remove the source-null warning", so §5.3 states it explicitly: the count survives in the API payload and in nothing visible. If the maintainer wants a visible dimension notice, that is a separate decision (OI-5), not an accident of this formatter.

**Cross-check against the current tree [C].** The working tree (HEAD `b18bec34` + uncommitted 343 work) implements exactly this: `managedMetricCoverage.ts:123-210` classifies `source_gap` and returns `null` for `absent`/`source_gap`/`partial`; `ManagedChartCard.tsx` computes `visibleStatement` with the `!isOutputLimit` guard; `managedDashboardExportSnapshot.ts:730-731` freezes `state` and `note: statement?.text ?? null`; the tests assert `data-metric-coverage === 'source_gap'`, the absence of the chip **and** of `Partial coverage`, and no coverage chip on `output_limit`. The rule is therefore settled in code; 362 verifies the table above.

---

## 4. C — Capacity

### 4.1 Environment pin

| Item | Value |
| --- | --- |
| code under measurement | `6116c757` (research revision); working tree later at `b18bec34` + 343 work, not re-measured |
| compose project | `mkobi-playful-tiger-6afbe07a` (own network and volumes) |
| app image | `mkobi/app:local-mkobi-playful-tiger-6afbe07a sha256:95c3b218…` built from this tree |
| db image | `postgres:19-bookworm@sha256:f8b82644…` (compose pins 18 — recorded deviation) |
| limits | app and db each 1 CPU, 1 GiB memory, 2 GiB swap |
| read-path settings | `max_rows_per_graph=2000`, `max_rows_total=20000`, `max_graphs_per_dashboard=50`, `managed_query_timeout_seconds=30`, defaults (all `DATA__*` keys commented in `.env`) |
| PostgreSQL | `shared_buffers` 128 MiB, `work_mem` 4 MiB, `maintenance_work_mem` 64 MiB, `effective_cache_size` 4 GiB, `max_parallel_workers_per_gather` 2, `random_page_cost` 4, `jit off` |
| cache | per-series warm runs reported; overall hit ratio 95.03 % at the end of the 10× campaign **[A `sql-10x-sizes.txt`]**; the hot table is 11 GB against 128 MiB `shared_buffers` |
| order | baseline upload → 1× per-chart matrix → build 10× → `ANALYZE` → 10× per-chart matrix → 10× census matrix → 1× census matrix (measured with the 10× store present, so its absolute values are conservative) → ordinary 1×/3×/10× |
| deviation | `managed_batch.*` raised to the reference publication's own policy for the upload, then removed. Three ceilings bind, not one: total expanded 100 MiB → 5 GiB, **and** member expanded 100 MiB → 256 MiB, **and** intermediate 128 MiB → 2 GiB, against 1.4 GB expanded and 677,349 aggregate rows. The values are documented, commented out, at `.env:178-186` |

### 4.2 Fixtures and the scale program

- **Baseline [A]**: the real publication, 11 archives, 886,198 facts, 677,349 stored rows over 8 graphs, table 1.34 GB.
- **Scale program [A]**: `k` replicas of each baseline row, the replica being the same row with `dims.advertiser` suffixed `" #k"` (`k=0` byte-identical). Stored rows ×k, facts ×k, date/brand/null mix preserved, **chart output cardinality unchanged by construction** (3,303 and 644 rows at every scale).
- **10×**: 6,773,490 rows / 70,895,840 facts / 11 GB (heap 7,606 MB + indexes 3,685 MB) **[A `sql-10x-sizes.txt`]**.
- **Ordinary fixture [A]**: `t342-ordinary-r4` — `ord-small` 326 → 978 → 3,260 rows; `ord-large` 35,832 → 107,496 → 358,320 rows, with `metrics - '__mkobi_coverage'` (the reserved key must not reach the flat projection).
- **Beyond the limit [A `managed-limit-boundary.json`]**: 2,000 vs 2,001 synthetic single-fact groups on a separate dashboard.
- Fixture cost (ingest 548.5 s, copies 355.3 s + 61.8 s) is recorded for provenance and **excluded** from the read-path accounting — 357 owns ingest.

### 4.3 Whole-read results

| Workload | 1× | 3× | 10× |
| --- | --- | --- | --- |
| **A** all 11 charts, audience `W 50+` | 3.472 / 3.901 / 4.239 s, 877,086 B, 3,303 rows **[A `managed-A-1x.json`]** | 15.61 / 22.16 / 24.59 s, 880,494 B, 3,303 rows **[A `managed-A-3x.json`]** (campaign 1, r3 fixture) | **503 ×3** at 30.073 / 30.130 / 30.149 s **[A `managed-A-10x.json`]** |
| **B** all 11, witness scope | 1.271 / 1.285 / 1.374 s, 210,721 B, 644 rows **[A `managed-B-1x.json`]** | 5.46 / 5.83 / 7.22 s, 211,938 B **[A `managed-B-3x.json`]** | **503 ×3** at 30.130 / 30.159 / 30.174 s **[A `managed-B-10x.json`]** |

Every refusal is `Managed query exceeded its time budget` (`503 SERVICE_UNAVAILABLE`). The 3× point is measured; **the boundary between 3× and 10× was not measured**, so "≈3× envelope" is an interpolation between a measured 24.6 s and a measured refusal. Within a series the 1× spread is 1.2× (and 1.9× across campaigns), so the 3× headroom (< 20 %) is not a supported envelope — it is the highest point at which completeness was observed to succeed.

### 4.4 The dominant term, measured (V-3, V-4)

The earlier claim that "the planner walks ~800 k rows per chart" is **withdrawn**: it is contradicted by the per-chart matrix below, where four charts on the same 10× tables finish in 2.2–7.6 s.

**Per-chart matrix, workload A's scope (audience only, each chart requested alone) [A `chartA-*-1x.json`, `chartA-*-10x.json`]:**

| chart | 1× s | 10× s | growth |
| --- | --- | --- | --- |
| annual-brand-volume | 0.359 | 3.935 | 11.0× |
| annual-brand-share | 0.248 | 2.164 | 8.7× |
| brand-year-comparison | 0.222 | 2.389 | 10.8× |
| weekly-brand-comparison | 0.929 | 7.577 | 8.2× |
| duration-mix | 0.381 | 5.273 | 13.8× |
| ad-type-mix | 0.212 | 6.162 | 29.1× |
| distribution-mix | 0.207 | 3.657 | 17.7× |
| prime-mix | 0.301 | 10.496 | 34.9× |
| position-mix | 0.451 | **26.799** | 59.4× |
| channel-mix | 2.220 | **30.286 → 503** | 13.6× (capped) |
| weekly-weight-scatter | 0.208 | 6.965 | 33.5× |
| **sum** | **5.738** | **105.703** | 18.4× |

The 11-chart sum at 1× (5.74 s) matches the measured whole read (3.47–4.24 s) in order of magnitude, and the 10× sum (105.7 s) is 3.5× the 30 s budget — the failure is **aggregate**, not one pathological chart. Two charts are individually at or past the wall (`position-mix` 26.8 s, `channel-mix` 30.3 s).

**Census family, measured statement by statement [A `timings-1x-census.txt`, `timings-10x-census.txt`]** (run 2 of each, same session):

| statement | 1× ms | 10× ms |
| --- | --- | --- |
| census annual (3 charts share it) | 51.9 | 228.2 |
| census duration (G05) | 44.7 | 330.2 |
| census ad_type (G06) | 28.5 | 308.2 |
| census distribution (G07) | 33.5 | 557.9 |
| census prime (G08) | 48.4 | 2,798.6 |
| census position (G09) | 186.2 | 3,045.5 |
| **census channel (G10)** | **464.7** | **20,485.9** |
| census scatter graph (G11) | 24.3 | 362.9 |
| comparable_ytd_census (G03) | 34.4 | 451.8 |
| missing_dimension duration | 41.0 | 1,087.2 |
| missing_dimension ad_type | 20.3 | 558.5 |
| missing_dimension distribution | 20.2 | 799.2 |
| missing_dimension prime | 43.8 | 3,174.0 |
| missing_dimension position | 126.4 | 3,902.8 |
| **missing_dimension channel** | **391.0** | **24,820.8** |
| observed_range | 32.3 | 416.1 |
| **sum, one pass per chart** | **1,591.6** | **63,327.8** |

Adding the two extra annual censuses (3 charts share that graph) puts the census family at **≈63.8 s at 10× on the failing scope — 213 % of the 30 s budget, before any reduction runs.** At 1× the same family is 1.59 s, i.e. a first-order share of the 3.47–4.24 s read. The earlier "≈3–14 s, not dominant" was arithmetically adverse and is **withdrawn**.

**Why the channel statements cost 20–25 s — the plan [A `sql-10x-census-channel-plan.txt`]:**

```
Parallel Index Scan using idx_aggregated_data_dashboard_id on aggregated_data
  (actual time=11459.905..22671.161 rows=299880 loops=3)
  Rows Removed by Filter: 1957950
Execution Time: 22989.544 ms
```

For the channel graph the planner **does not use** the composite `(dashboard, graph, audience)` index; it walks the whole dashboard's rows and discards 1,957,950 of them. The same shape appears in the reduction: **[A `sql-10x-explain-channel.txt`]** `Parallel Index Scan using idx_aggregated_data_dashboard_id … rows=299880 … Rows Removed by Filter: 1957950 … Execution Time: 23002.878 ms`. The annual chart, by contrast, uses the audience index: **[A `sql-1x-explain-annual.txt`]** 69.8 ms / 11,944 rows, **[A `sql-10x-explain-annual.txt`]** 788.6 ms / 59,720 rows with a 46,760 kB external merge. So the correct statement is:

> **At 10× the failing scope's dominant term is the census family (≈63.8 s), and inside it the `channel` graph's two scans (~45.3 s together) because the planner degrades to a dashboard-wide index scan for that graph. The reductions add the remainder (`channel-mix` alone 23.0 s). The per-chart totals are 2.2–26.8 s and the 11-chart sum is ~106 s.**

Consequences for OI-3's ordering, which is now **inverted** from the earlier draft:

1. **Census plan and census count first** — one dashboard-wide scan per chart is the largest term, and it repeats 17 times per read. A composite index that the planner actually chooses, or a census the reduction reuses (`_count_and_fetch` already reads the same rows), removes more than any reduction tuning.
2. **Then the reduced-relation scans/sorts** — `work_mem` 4 MiB forces external merges (8,968 kB at 1×, 46,760 kB and 220–230 MB per worker at 10× for the channel chart).
3. **Then payload/response assembly**, which the skip-set shows is not the driver at 2,000-row pages.

The session-1 "≈800 k rows removed by filter per chart" was one chart's plan (the channel graph) generalised to all; it is retracted, and the census-vs-reduction split above replaces it.

### 4.5 Ordinary branch

| scale | HTTP s (3 runs) | payload | dashboard total | ord-small | ord-large |
| --- | --- | --- | --- | --- | --- |
| 1× **[A `ordinary-1x-summary.json`]** | 0.308 / 0.642 / 1.505 | 694,354 B | 36,158 | 326/326 complete | 2000/35,832 truncated |
| 3× **[A `ordinary-3x-summary.json`]** | 1.541 / 1.692 / 7.034 | 890,616 B | 108,474 | 978/978 complete | 2000/107,496 truncated |
| 10× **[A `ordinary-10x-summary.json`]** | **41.868 / 46.324 / 52.911** | 1,198,318 B | 361,580 | 2000/3,260 truncated | 2000/358,320 truncated |

Two honest observations:

- **No deadline exists on this path** [C], and the 10× read took 41.9–52.9 s in this campaign (27.0–28.8 s in the earlier campaign on the same fixture shape). The spread is cache-state dependent, not code-dependent. Publishing "27 s" as an envelope would be false; to publish "≤ 30 s" would be false. The pre-registered ordinary bound is therefore correctness-only (§1.3), and 343's AC3 wording must reflect it.
- **At 10× the ordinary fixture has no complete case**: `ord-small` itself crosses the 2,000 cap. The ordinary branch is truthful at 10×, not complete.

### 4.6 What this fixture can and cannot prove (V-9)

**Can prove [A]/[D]:** aggregation and census cost at k× input (the database really folds k× rows back to the same 403/124/60-row answers); completeness arithmetic at k× facts (146 blanks → 1,460; numerator and denominator scale together).

**Cannot prove:**

1. **Completeness at real 10× growth.** Real growth from the same source arrives as more dates, brands and channels — i.e. more *series* — which the fixture deliberately holds constant. Real growth therefore reaches `max_rows_per_graph = 2,000` and is **refused** (`output_limit`), a state the 10× fixture never enters. The 2,000/2,001 boundary is measured on a separate 4,001-group dashboard at 1× **[A]**, not on 10× data.
2. **Anything about client rendering.** The earlier "figure conversion is scale-invariant" was **circular** — it was true because the fixture holds output cardinality constant — and is withdrawn. No client-side measurement exists in this campaign; `convertManagedV2Figure` cost, Plotly draw time and real 10× payload size are all unmeasured.
3. **That a time-budget fix is the remedy.** Because cardinality was pinned, the observed failure is a *time* failure; real growth would produce a *refusal* failure, which no index or `work_mem` change addresses. Only a cap change (a policy event) or candidate C2 does. This is the single most important caveat in this half of the report.

The fixture is also, in both directions, not neutral: replicating rows multiplies each intermediate sort's input while the final group count stays flat (harsher than reality for sort-heavy charts), and it leaves the binding product risk untouched (more generous than reality for cardinality).

---

## 5. D — Verdict, exception, ruling, tests

### 5.1 Verdict and its three conditions

**`go-with-changes`** — and, per the owner's ruling, the 10× capacity clause is a **separate capacity task** with the corrected premise of §4.4, not a condition on 343. Had the owner kept "10× before acceptance", this research would return the capacity evidence and the unsatisfied criterion (plan 93 line 37's prescribed outcome), because the 10× read refuses.

Remaining conditions on the completeness work:

1. **Uniform refusal payload** — attach `metric_coverage` on all five previously-empty limit branches; price the census each attachment adds (three of the five need a new one, up to ~3 s at 10× on the wide scope; on the already-failing read this is additive, so the capacity task must budget it). *The working tree already does this via `_refusal_coverage` helpers [C].*
2. **Label removal per §3.8** — one contract, five surfaces, no warning sentence anywhere user-facing, diagnostics preserved machine-readably. *Implemented as specified [C].*
3. **Ruling `TRR-R7` approved** (§5.3), including the two explicit decisions it now contains: `DP-11-B` narrowed by name, and `missing_dimension_facts` no longer visible.

### 5.2 The volume exception for approval (OI-1)

| Branch | Condition | User-visible statement | Totals | Machine-readable |
| --- | --- | --- | --- | --- |
| Managed | fits | **nothing** | exact and complete | counts, `true_row_count == returned_row_count` |
| Managed | series count > `max_rows_per_graph`, or the request budget is exhausted | **`This chart requires {N} data points, exceeding the limit of {M}. Narrow the filters and try again.`** — no coverage wording beside it | no values shown, so no total is claimed; the exact series count is shown | `status: output_limit`, `true_row_count: N`, `output_limit: M`, `returned_row_count: 0`, `unavailable_reason: output_limit`, `metric_coverage` present |
| Managed | measure never observed | `No observations` (unchanged) | no value, never zero | `unavailable_reason: no_data` |
| Ordinary | fits | **nothing** | exact | `returned_rows == total_rows`, `rows_truncated: false` |
| Ordinary | truncated | **`Showing {N} of {M}`** (`DP-11-B`, unchanged) | exact | `returned_rows: N`, `total_rows: M`, `rows_truncated: true` |

The managed row deliberately does not say "showing N of M": nothing is shown, so the sentence must not imply a partial page. `{N}` and `{M}` are formatted by the same formatter that renders `9,000` in the card; `{M}` comes from the typed payload (`ChartResult.output_limit`), never from a literal — which is how the current tree implements it (`managedOutputLimitSentence`).

### 5.3 Proposed decision-register ruling (verbatim, for approval)

> **TRR-R7 — Chart completeness is global; coverage is not a visible warning.**
> Status: **proposed 2026-12-10 (revision 2 after validation), awaiting maintainer approval.**
> Every managed chart result contains every fact the applied filters select and the chart's own dimension can place. `observed_facts` equals `applicable_facts` and `measured_facts` equals `applicable_facts`; a measure may be observed by fewer facts than that population, and the difference is source absence (the source cell carried no value), never loss. Source absence and dimension-unplaceable facts are reported only as machine-readable diagnostics (`metric_coverage.measures[m].observed` against `applicable_facts`, and `missing_dimension_facts`) and produce no visible statement on the screen, in the export snapshot note, or in the PDF. The visible `Partial coverage` chip and its snapshot and PDF sentences are removed from managed V1 and V2 dashboards.
> This narrows **`DP-11-B`** to the ordinary (unmanaged) read path by name: `DP-11-B` continues to govern `/data/aggregated`, where a bounded page states `Showing {returned_rows} of {total_rows}` from the exact counters. A managed chart never renders that sentence, because a refused managed chart returns no page at all.
> Above the supported volume a managed chart returns `status: output_limit` with the exact `true_row_count`, the effective limit from `data.max_rows_per_graph` in `output_limit`, no partial payload, uniform `metric_coverage`, and the single refusal sentence `This chart requires {N} data points, exceeding the limit of {M}. Narrow the filters and try again.` No coverage statement is shown in that state.
> **Dimension-unplaceable facts are no longer surfaced in the UI** by this ruling; their count remains in the API payload. A visible dimension notice, if wanted, is a separate decision.
> The completeness contract also covers ordinary (unmanaged) dashboards in row terms: every stored row matching the applied filters is returned within `data.max_rows_per_graph` and `data.max_rows_total`, and a genuinely truncated result states `Showing {N} of {M}`. A completeness claim is never made about truncated rows.
> Acceptance requires both branches to be verified on real data; the ≥10× capacity acceptance is owned by the separate managed read-path capacity task, and this ruling does not assert a 10× envelope.

Rationale for the four changes from revision 1: `DP-11-B` (and `DP-13-C`) claim the same per-graph cap without a path scope, so explicit narrowing is required by the register's own supersession convention; `AGENTS.md` rule 1 requires English for system strings and the managed view has no i18n layer; the cap is configuration, so the sentence must read it; and the dimension clause was disappearing silently, which is a decision the maintenance owner must make knowingly.

### 5.4 Test plan for 343 (corrected)

**Backend (pytest).**

| File | Change |
| --- | --- |
| `tests/dashboard_packages/test_dashboard_query_coverage.py` | **add** the witness oracle from `theiss_witness.json` (literal 17196/17050, 5652/5506, 16856/16778, missing 0, weeks 129); **add** `test_comparable_ytd_window_loses_only_the_in_window_blanks` (78 inside, 68 excluded, 146 total); **add** `test_output_limit_carries_metric_coverage_for_every_family` (all seven branches); **add** `test_output_limit_emits_no_rows_and_keeps_true_row_count`; **edit** (not delete) the existing `output_limit` assertions at 654-685 to require the uniform coverage object |
| `tests/test_aggregate_row_caps.py` | **add** `test_ordinary_complete_within_capacity_reports_equal_counts`, `test_ordinary_truncation_counters_stay_exact_at_scale` (2,000 of 3,260), `test_ordinary_dashboard_total_is_unfiltered_and_exact`; **keep** every existing bounded-and-visible assertion (107, 139, 169, 197, 220, 255, 280, 454, 539, 568, 591, 643, 964, 1007, 1046, 1123) |
| `tests/dashboard_packages/test_batch_null_aggregates.py` | **unchanged** |

The literal expectations those fixtures carry (17196/17050, 5652/5506, 16856/16778) are the **developer-run** figures of §2 — live DB queries plus the raw source archives — and not independent verification (§8); they are pinned so a regression is detectable, not because an outside party confirmed them.


**Fixtures to commit** (all deterministic, prepared in `.ai/tmp/342/`): `theiss_witness.json` and `archive-sha256.json` (hashes close substitution, the regeneration command closes drift); a small synthetic builder at a documented divisor that pins the *quadruple* `(observed_facts, applicable_facts, observed, gap)` rather than a direction — and that must not claim to preserve the real year split (the real 2024 share is 32.9 %, a 50 % toy fixture does not reproduce it); a skip-when-absent real-archive oracle that fails on hash drift; an ordinary counter oracle (326 complete, 3,260 truncated at a 2,000 cap).

**Frontend (Vitest).**

| File | Change |
| --- | --- |
| `model/__tests__/managedMetricCoverage.test.ts` | assert the four-state contract of §3.8: `source_gap` and `partial` → `describeMeasureCoverage` returns `null`; `complete` → the `Complete:` note; `unavailable` → the no-observations sentence; assert `classifyMeasureCoverage` still reports `source_gap` (so the machine state is not relabelled `complete`) |
| `__tests__/ManagedChartCard.test.tsx` | assert **both** the absence of the chip and the absence of the sentence for `source_gap`; assert `data-metric-coverage === 'source_gap'`; assert no coverage statement and no `Narrow the filters` text on `output_limit`; assert the card shows `Output limit` with the derived limit and formatted count; **keep** the observed-zero block and the state matrix |
| `model/__tests__/managedExportCoverage.test.ts` | new artifacts: `state: 'source_gap'`, `note: null`; **keep** the old-artifact reader (`state:'partial'` with a note) unchanged — compatibility, not migration; add the `state` projection assertions at the classifier level |
| `model/managedDashboardExportSnapshot.test.ts` | **add to the gate** (F-6): whole-document refusal when any declared chart is `OUTPUT_LIMIT` |
| `model/managedDashboardExport.boundedPopulation.test.ts` | **add to the gate** (F-6) |
| `model/managedDashboardPdfPlan.test.ts` | **keep** the stored-`partial` print gate (a frozen artifact must still print) and its legacy-artifact cases; **add** a capture → snapshot → context test asserting a *new* source-gap artifact produces **no** `Покрытие` line (the "no line" assertion belongs here, not at line 596) |
| `__tests__/UnmanagedDashboardView.test.tsx` | **retained as the `DP-11-B` gate**: `Showing 250 of 5000` stays; add the 10× shape `Showing 2000 of 3260` |

**Preserved diagnostics** (the gap the validator found): one backend assertion that `missing_dimension_facts > 0` still reaches the payload for a chart with unplaceable facts, plus one frontend assertion that such a chart now renders no statement but keeps `data-metric-coverage === 'source_gap'`.

**Ordinary branch:** the two synthetic counter cases above (1× complete, 10× truncated) and one test that the filtered per-graph `total_rows` and the unfiltered dashboard `total_rows` cannot be confused.

---

## 6. Unverified, deviations, cleanup

### 6.1 Not verified

| Item | Why |
| --- | --- |
| Client-side render time (figure conversion, Plotly draw) for either branch | no harness, no browser evidence; §4.6 states the consequence |
| The 3×–10× boundary | not measured; both endpoints are |
| A stored row whose joint count is strictly **below** its least marginal | this publication never states one family member without the other (archive: 885,696 both / 0 raw-only / 0 standard-only for the rating family, 884,133 / 0 / 0 for the sales family, §7.1e), so every real row satisfies the invariant with equality. The strict-inequality branch is exercised only by the model contract, not by real stored rows |
| Whether a composite `(dashboard, graph, audience, category)` index that the planner actually chooses would meet 30 s | no counterfactual run; the measured plans show the planner avoiding the composite index for the channel graph, which is the precondition to test |
| Non-numeric "invalid cells" in the source | `attribute_source.py` counts null/blank cells only; the ingest parser refuses malformed decimals rather than coercing them, so no such cell was observed. AC1's "invalid cells" dimension is therefore exercised only for blanks |
| The historical `feat/react@91fff3cb` capture | not read; the witness reproduces exactly on the current build, so the delta for the pinned scope is zero |

### 6.2 Deviations

- Client rendering not measured (§4.6).
- The 10× fixture holds cardinality constant by construction (§4.6) — the limitation, not a finding.
- Ingest cost excluded from the read-path accounting (357's subject).

### 6.3 Incidental findings (corrected per validation)

1. **`/data/aggregated` fails response validation on rows carrying `__mkobi_coverage`, mapped to a misleading `404 NOT_FOUND`** [A][C]. Real; reproduced twice here. `data: list[dict[str, int|float|str]]` cannot hold a nested object, and `ValidationError` is a `ValueError` caught by the route's generic handler. MEDIUM, not 343's, but must not be forgotten: it is the reason a shared fact-coverage object across paths is not a small change.
2. **`GET /graphs/` has no `dashboard_id` parameter at all** [C] (`graphs.py:151-198`), so FastAPI ignores the query string; the per-dashboard route is `/dashboards/{id}/graphs`. API hygiene only (LOW), access is enforced elsewhere — my earlier "ignores the filter" wording is corrected.
3. **The shipped `managed_batch` defaults cannot ingest the maintainer's only real fixture** [A]: **three** ceilings bind — total expanded 100 MiB, member expanded 100 MiB, intermediate 128 MiB — against 1.4 GB expanded and 677,349 aggregate rows. The approved profile is documented and commented out at `.env:178-186`. Closer to a deployment-profile defect than an environment trap; 357's.
4. Plan 95 §3/§4 quote `DP-11-B` as "Showing N **to** M"; the register and the code say **of**. Doc fix.

### 6.4 Teardown

`.\Makefile.ps1 down` for project `mkobi-playful-tiger-6afbe07a`, then its four volumes removed (C: 62.7 GB free). The `managed_batch.*` keys were removed from `.env` after the runs and the file was restored to key parity with `.env.example` (no missing and no extra active keys, no active `MANAGED_BATCH__*` line). The shared `mkobi-db-1` and the `mkobi-test-quick-star-65844d62` test pair were **not** started by this task this session and were left untouched; the reference publication was not reset.

### 6.5 Artifact index (`.ai/tmp/342/`) — what proves what

| Artifact | Proves |
| --- | --- |
| `environment-manifest.json` | the pin: revision, images, limits, settings, PG tuning, fixtures, scale program |
| `publication-t342-baseline-r4.json` | the baseline publication (11 members, 677,349 rows, 886,198 facts) |
| `witness-g01-g07-r4.json`, `coverage_table.py` | the witness payload and the per-chart table (§2.1) |
| `source-attribution.json`, `attribute_source.py` | the archive-side counts (§2.2a) |
| `sql-1x-witness-store.txt`, `sql-10x-witness-store.txt` | the stored-fact decomposition (§2.2b) |
| `sql-1x-comparable-window.txt`, `sql-10x-comparable-window.txt` | G03's 78 + 68 = 146 (§2.4) |
| `theiss_witness.json`, `archive-sha256.json`, `make_witness_fixture.py` | the commit-ready pin and the hashed inputs (§2.5) |
| `managed-A-1x.json`, `managed-B-1x.json`, `managed-A-10x.json`, `managed-B-10x.json` | whole-read results and 10× refusals (§4.3) |
| `chartA-*-1x.json`, `chartA-*-10x.json` | the per-chart matrix (§4.4) |
| `timings-1x-census.txt`, `timings-10x-census.txt`, `timing_matrix.py` | the census-family matrix (§4.4) |
| `sql-1x-explain-*.txt`, `sql-10x-explain-*.txt`, `sql-10x-census-channel-plan.txt` | the plans and their execution times (§4.4) |
| `sql-1x-sizes.txt`, `sql-10x-sizes.txt`, `artifacts-memory-10x.txt` | table sizes, cache ratio, container memory (§4.1) |
| `ordinary-1x/3x/10x-summary.json` (+ `-raw.json`), `query_ordinary.py` | ordinary counters **and** timings (§4.5) |
| `managed-limit-boundary.json`, `output-limit-corender.json` | the 2,000/2,001 boundary and the co-render (§3.5) |
| `collect_sql_artifacts.py`, `probe_managed.py`, `query_witness.py`, `token_cache.py` | the scripts that produced the files above |
| `sql-1x-graphs.txt`, `sql-10x-graphs.txt`, `ordinary-fixture.json` | the graph-id maps and the ordinary fixture identity used by the scripts above |
| `r4-row-invariant.sql.txt`, `r4-model-contract.txt` | the per-stored-row invariant on all eight graphs, its slack distribution, and the `AggregateCoverage`/`_merge_pair`/`merge_additive_metrics` rules that hold it (§7.1) |
| `r4-base-key-additivity.sql.txt`, `r4-archive-joint.json` | key-wise `joint_observed` additivity on the complete five-part key, and the archive-side per-key counts that confirm both stored graphs (§7.2) |
| `r4-short-key-failure.sql.txt` | the fabricated mismatches produced by a comparison key that omits one dimension, for all five omissions (§7.3) |
| `r4_joint_coverage.py` | the single script that regenerates every `r4-*` file above |

`token.json` is a live JWT and must not be copied into any shared archive.

---

## 7. Joint coverage — the two aggregation levels, stated separately (criterion 5)

**These are two different objects and they are never interchangeable.** The per-stored-row invariant is a statement about **one stored aggregate row**. The base-key aggregation is a statement about **one base key** spanning that key's rows. They use the same counter (`pairs.<raw>__<standard>.joint_observed`) in the same unit (source facts), and that is exactly why they are easy to mix up. §7.1 measures the first; §7.2 measures the second; §7.3 shows what a comparison key that is neither produces.

**Reproduce everything below with one command:**

```powershell
.venv\Scripts\python.exe .ai\tmp\342\r4_joint_coverage.py
```

It writes `.ai/tmp/342/r4-*.txt|json`, each file holding the exact SQL text followed by the exact `psql` output. The statements were run as `docker exec -i mkobi-db-1 psql -X -q -U postgres -d bidb` — `SELECT` only, no temp table, no write. The graphs are G01 `ab95304a-2d55-556d-8a20-f1848744160b` (`Динамика объемов`, the base graph) and G05 `4f1319b5-a3fb-5417-bfcb-4a38c695de63` (`Хронометражи`, the duration graph), from `src/mkobi/dashboard_packages/theiss/charts.json` [C].

### 7.1 The per-stored-row joint invariant

**The stored shape, read from the code, not assumed [C].** One aggregate row's `metrics` JSONB carries the measure values and, under the reserved key `__mkobi_coverage`:

```
{"eligible_facts": int|null,
 "measures": {"<m>": {"observed": int|null}, ...},
 "pairs": {"<raw>__<standard>": {"joint_observed": int|null,
                                 "raw_sum": float|null,
                                 "standard_sum": float|null}, ...}}
```

It is written by `_stored_coverage` (`package_batch.py:924-953`), built from the reduction columns `__mkobi_joint_<raw>__<standard>`, `__mkobi_observed_<m>` and `__mkobi_eligible_facts`, where the joint contribution is literally `present * (raw.is_not_null() & standard.is_not_null())` (`package_batch.py:457-479`) — **the joint count is the number of facts that stated both members**. It is validated by `AggregateCoverage.counts_within_their_population` (`ingestion_batch.py:602-634`), merged by `merge_additive_metrics` → `_merge_coverage` → `_merge_pair` (`ingestion_batch.py:701-809`), and read back by the service through `_family_bucket`/`_measure_coverage` (`dashboard_query_service.py:335-341`, `:309-320`). The duration families are declared in the package's `metrics.json` [C]: `RtgPerSum→StandRtgPerSum` and `SalesRtgPerSum→StandSalesRtgPerSum`, so every chart in this package carries exactly **two** pair entries per row.

One real stored row of the duration graph, produced by

```sql
select jsonb_pretty(jsonb_build_object('dims', dims, 'metrics', metrics))
from aggregated_data
where dashboard_id = '3e570154-fb75-4678-a9f2-c3fd1770899a'
  and graph_id = '4f1319b5-a3fb-5417-bfcb-4a38c695de63'
limit 2;
```

(first row, trimmed to the coverage object):

```json
{"dims": {"date":"2025-04-06","audience":"W 50+","category":"СРЕДСТВА ОТ КАШЛЯ",
          "advertiser":"KREWEL MEUSELBACH","brand":"ГЕДЕЛИКС","duration_seconds":"10"},
 "metrics": {"RtgPerSum":0.016032932,"StandRtgPerSum":0.008016466,
             "SalesRtgPerSum":0.120047878,"StandSalesRtgPerSum":0.060023939,
             "__mkobi_coverage": {"eligible_facts": 2,
               "measures": {"RtgPerSum":{"observed":2},"StandRtgPerSum":{"observed":2},
                            "SalesRtgPerSum":{"observed":2},"StandSalesRtgPerSum":{"observed":2}},
               "pairs": {
                 "RtgPerSum__StandRtgPerSum":{"joint_observed":2,"raw_sum":0.016032932,"standard_sum":0.008016466},
                 "SalesRtgPerSum__StandSalesRtgPerSum":{"joint_observed":2,"raw_sum":0.120047878,"standard_sum":0.060023939}}}}}
```

`joint 2 <= least(2,2)`. The row is one **segment**: `duration_seconds` is part of its key, so this counter is a segment-grain joint count and nothing else.

**(a) The key shape of the duration graph [A `r4-row-invariant.sql.txt`, SQL 1].** The invariant can only be checked per row if the row is one observation, so the key was verified first:

| Measure | Value |
| --- | --- |
| stored rows | **55,272** |
| distinct `(date, audience, category, advertiser, brand)` | 35,832 |
| distinct `(date, audience, category, advertiser, brand, duration_seconds)` | **55,272** |
| rows whose `dims` has other than six keys | 0 |
| rows with a null `duration_seconds` | 0 |
| distinct `duration_seconds` | 7 (`0,5,10,14,15,20,25`) |
| segments per base key (whole graph) | 1 → 19,062 keys · 2 → 14,250 · 3 → 2,370 · 4 → 150 |

The six-part key is unique over 55,272 rows, so one row is one observation and the check below is per row rather than per bucket.

A stored `duration_seconds` of `0` is a **real segment, not a missing value**: the archive states `adStandardDuration = 0` for **7,863** eligible facts of the whole publication (281 of them in the witness scope), and those facts are placed in a segment rather than excluded. The only thing `missing_dimension_facts` counts is a **blank** duration, and the archive has **none** — `blank_duration = 0` of 886,198 eligible facts [A `r4-archive-joint.json`, `source_coobservation`] — so G05's dimension-exclusion branch is unexercised by this publication, exactly as the `missing = 0` of §2.1 reports. That is a limitation of the fixture, not a property of the contract.

**(b) The check itself [A `r4-row-invariant.sql.txt`, SQL 2].** Per pair, over **every stored row of the graph** (no scope filter — the invariant is a property of the row):

| Pair | row-pair observations | `joint_observed` unstated | marginal unstated | **holds** | **fails** | joint > `eligible_facts` | slack min | slack max |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `RtgPerSum__StandRtgPerSum` | 55,272 | 0 | 0 | **55,272** | **0** | 0 | 0 | 0 |
| `SalesRtgPerSum__StandSalesRtgPerSum` | 55,272 | 0 | 0 | **55,272** | **0** | 0 | 0 | 0 |
| **total** | **110,544** | 0 | 0 | **110,544** | **0** | 0 | — | — |

The SQL uses `LEAST(a, b)` on the two stated marginals; no row is ambiguous here because neither marginal is ever unstated in this store, so PostgreSQL's null-ignoring `LEAST` is not doing any silent work.

**(c) The distribution [A `r4-row-invariant.sql.txt`, SQL 3–4].** Bucketed by the joint count, with the slack `least(marginals) − joint` per bucket:

| `joint_observed` | rows, rating pair | rows, sales pair | slack min/max |
| --- | --- | --- | --- |
| 0 | 0 | 0 | — |
| 1–4 | 17,442 | 17,649 | 0 / 0 |
| 5–9 | 7,746 | 7,551 | 0 / 0 |
| 10–24 | 15,825 | 15,834 | 0 / 0 |
| 25–49 | 12,168 | 12,147 | 0 / 0 |
| 50+ (max 109) | 2,091 | 2,091 | 0 / 0 |
| **total** | **55,272** | **55,272** | — |

The distribution is not degenerate: joint counts run from 1 to 109 per segment, so the invariant is being checked against real variation and not against a constant. **The slack has exactly one distinct value, 0**, i.e. on this publication `joint == least(marginals)` on every row and not merely `<=`. That is a property of the source, not of the check (see (e)), and it makes the check sharp: any row that dropped a joint count or invented one would move the slack off 0 immediately.

**(d) All eight graphs [A `r4-row-invariant.sql.txt`, SQL 5].** Every graph in the package binds the same four measures, so every graph carries both pairs:

| graph | pair checks | unstated | holds | fails | max slack |
| --- | --- | --- | --- | --- | --- |
| `Динамика объемов` (G01) | 71,664 | 0 | 71,664 | 0 | 0 |
| `Недельные веса YTD vs YA` (G11) | 71,664 | 0 | 71,664 | 0 | 0 |
| `Позиция в рекламном блоке` (G09) | 258,432 | 0 | 258,432 | 0 | 0 |
| `Прайм-тайм` (G08) | 130,992 | 0 | 130,992 | 0 | 0 |
| `Распределение по телеканалам` (G10) | 539,784 | 0 | 539,784 | 0 | 0 |
| `Распространение` (G07) | 87,972 | 0 | 87,972 | 0 | 0 |
| `Тип ролика` (G06) | 83,646 | 0 | 83,646 | 0 | 0 |
| `Хронометражи` (G05) | 110,544 | 0 | 110,544 | 0 | 0 |
| **total** | **1,354,698** | **0** | **1,354,698** | **0** | **0** |

The chart code in brackets is the chart whose title names the stored graph, except that G02, G03 and G04 read the `annual-brand-volume` graph (their binding's `stored_graph` is `annual-brand-volume`, read from the dashboard's `package_binding.snapshot` in the store), so one graph's 71,664 checks cover them as well.

**(e) Why the slack is always 0 — measured on the source, independently [A `r4-archive-joint.json`, field `source_coobservation`].** Over **all 886,198 eligible archive rows** (every audience, category and year — not just the witness scope):

| | rating family | sales family |
| --- | --- | --- |
| both members stated | **885,696** | **884,133** |
| raw stated, standard blank | **0** | **0** |
| raw blank, standard stated | **0** | **0** |
| neither stated | 502 | 2,065 |

The source never states one member of a family alone, so "jointly observed" and "observed the raw member" are the same set of facts, and `joint == least(marginals)` follows. 885,696 and 884,133 are also exactly the stored base-graph totals for the two joints (§7.2); the archive is the independent side there, not the store. **Consequence for honesty:** the strict-inequality side of `joint <= least(marginals)` — a fact that observed one member only — cannot occur in this publication, so it is exercised by the model contract below and by no real row (§6.1).

**(f) The rules that hold the invariant, exercised in memory [A `r4-model-contract.txt`].** No database access; `AggregateCoverage`, `PairObservation`, `_merge_pair` and `merge_additive_metrics` imported from `src/mkobi/models/ingestion_batch.py`:

- a row with `joint=4` and marginals `(3, 5)` is **refused** at the model boundary — `ValueError: A joint pair count exceeds its measure observation count`;
- rows with `joint == least(marginals)`, `joint = 0`, and `joint = null` are accepted;
- `merge_additive_metrics` sums the two sides' joints and marginals independently, and the merged row `joint 4 <= least(4, 7)` still satisfies the invariant (if both inputs satisfy `joint_i <= m_i` then `Σjoint <= Σm` — arithmetic, not faith);
- `_merge_pair` with both sides stated returns `{"joint_observed":8,"raw_sum":3.0,"standard_sum":1.5}`, i.e. the sum, and `8 <= 10`;
- `_merge_pair` with **one** side unstated returns `joint_observed: null` and both sums null — the merged count is withheld, never a partial 5;
- a joint count of 0 yields `joint_observed: 0` with both sums null, so an unobserved pair is never asserted as a `0.0` total.

### 7.2 Base-key additivity on the complete five-part key

**The grain.** The base grain is `(date, audience, category, advertiser, brand)`. The base graph G01's stored grain **is** that key: 35,832 stored rows and 35,832 distinct five-part keys over the whole publication [A `r4-base-key-additivity.sql.txt`, SQL 4]. The duration graph G05 is that key **plus** `duration_seconds`: 55,272 rows collapse to the same 35,832 base keys. Additivity therefore has an exact statement: **for every base key, the base graph's `joint_observed` equals the sum of the segment graph's `joint_observed` over that key's rows**, for each of the two pairs.

**Measured scope — the publication's own profile year [A `r4-base-key-additivity.sql.txt`, SQL 1].** Audience `W 50+`, categories `('ЗУБНАЯ ПАСТА','ЗУБНАЯ ПАСТА ДЛЯ ДЕТЕЙ')`, `date` 2024-01-01…2024-12-31. This is the profile-year slice of the witness scope: the request in §2.1 sends no `date_interval`, and the year is G05's own period, so the filter reproduces the population the duration chart actually reads while giving both graphs the identical predicate.

| | value |
| --- | --- |
| base-graph rows = distinct five-part keys | **695** |
| segment-graph rows | 804 |
| segment-graph base keys | **695** |
| keys only in the base graph / only in the segment graph | **0 / 0** |
| **keys compared (`FULL OUTER JOIN` on all five parts)** | **695** |
| **keys where both pairs' `joint_observed` are equal** | **695** |
| **keys with a mismatch** | **0** |
| keys where `eligible_facts` is also equal | 695 (0 mismatches) |
| Σ `joint_observed`, rating pair: base / segment | **5,506 / 5,506** |
| Σ `joint_observed`, sales pair: base / segment | **5,208 / 5,208** |

The same statement over the **whole store** (no scope filter, [A same file, SQL 3]): 35,832 base keys, 55,272 segment rows, 0 keys on one side only, **35,832/35,832 equal for both pairs and for `eligible_facts`**, totals 885,696 / 885,696 and 884,133 / 884,133.

**The third, independent side [A `r4-archive-joint.json`].** The archives were aggregated by the same five-part key directly with polars (`researchDate`, `targetAudience`, `articleLevel4Name_clean`, `advertiserName_clean`, `brandName_clean`, eligible rows only, `RtgPerSum`/`StandRtgPerSum`/`SalesRtgPerSum`/`StandSalesRtgPerSum` non-blank), and each key was compared with both stored graphs:

| side | base keys | facts | rating joint | sales joint |
| --- | --- | --- | --- | --- |
| raw archive (independent) | 695 | 5,652 | 5,506 | 5,208 |
| stored base graph G01 | 695 | 5,652 | 5,506 | 5,208 |
| stored segment graph G05, summed over `duration_seconds` | 695 | 5,652 | 5,506 | 5,208 |
| **keys compared three ways** | **695** | — | **0 mismatches** | **0 mismatches** |
| keys present on only one/two sides | **0** | — | — | — |

The archive is the only side independent of the stored object; it agrees key for key on all 695 keys, so the additivity is not an artefact of comparing two projections of one store. Note also that the two pairs carry **different** joint totals (5,506 vs 5,208, a 298-fact difference): pairing is per family and a per-measure marginal is not a substitute for either.

**The scope is exactly the chart's own population.** The archive's 5,652 facts and 5,506 rating-pair joint observations are the same two numbers §2.1 reports for G05 (`observed_facts = 5,652`, `RtgPerSum.observed = 5,506`), so this is the population the duration chart reads and not a convenient slice. That also means the 146-fact source gap of §2.2 sits inside these 5,652 facts: 5,652 − 5,506 = 146, the same 146 blank `RtgPerSum` cells, now located key by key.

**Per-key evidence, eight real keys [A `r4-base-key-additivity.sql.txt`, SQL 2].** Columns: `base_joint` is a **base-grain** joint count (one value per five-part key); `breakdown` is the **segment-grain** contribution of each `duration_seconds` row of that same key. Both are joint counts of the rating pair; they are the same unit at **different grains** and the second is a decomposition of the first, not a rival measurement of it.

| date | brand | advertiser | `base_joint` (base grain) | segments | `breakdown` (segment grain) | Σ segments |
| --- | --- | --- | --- | --- | --- | --- |
| 2024-03-05 | АСЕПТА | ВЕРТЕКС | 54 | 2 | `10=32 + 20=22` | 54 |
| 2024-03-21 | АСЕПТА | ВЕРТЕКС | 53 | 2 | `10=26 + 20=27` | 53 |
| 2024-03-12 | АСЕПТА | ВЕРТЕКС | 52 | 2 | `10=26 + 20=26` | 52 |
| 2024-03-19 | АСЕПТА | ВЕРТЕКС | 50 | 2 | `10=29 + 20=21` | 50 |
| 2024-03-06 | АСЕПТА | ВЕРТЕКС | 49 | 2 | `10=30 + 20=19` | 49 |
| 2024-03-13 | АСЕПТА | ВЕРТЕКС | 48 | 2 | `10=25 + 20=23` | 48 |
| 2024-03-14 | АСЕПТА | ВЕРТЕКС | 47 | 2 | `10=27 + 20=20` | 47 |
| 2024-03-11 | АСЕПТА | ВЕРТЕКС | 45 | 2 | `10=28 + 20=17` | 45 |

(All eight rows are category `ЗУБНАЯ ПАСТА`, audience `W 50+`, as the scope fixes; the `breakdown` strings and every other key are in the artifact.)

### 7.3 The missing-dimension failure mode, measured

A comparison key that omits one of the five dimensions is **not a key on either side**, so joining the two stored objects on it stops being a comparison and becomes a cross product. Measured on exactly the scope of §7.2 [A `r4-short-key-failure.sql.txt`, SQL 2–6] — one statement per omitted dimension, each a `JOIN` of stored base rows to stored segment rows on the remaining four parts:

| comparison key | joined row pairs | pairs that **differ** | pairs that agree | share of pairs that differ |
| --- | --- | --- | --- | --- |
| **complete five-part key** (§7.2) | **695** | **0** | 695 | **0 %** |
| omit `date` | 148,184 | **111,914** | 36,270 | **75.5 %** |
| omit `audience` | 804 | 218 | 586 | 27.1 % |
| omit `category` | 876 | 218 | 658 | 24.9 % |
| omit `advertiser` | 892 | 305 | 587 | 34.2 % |
| omit `brand` | 832 | 246 | 586 | 29.6 % |

**What the fabricated result looks like.** Concretely, from the same scope [A same file, SQL 8–9]:

- Omitting `date` inflates the pair count by two orders of magnitude (892 → 148,184), and the fabricated numbers even look like a *systematic* discrepancy: over the `date`-less join the base-side sum is 646,433 against the segment-side 510,493, which a naive report would read as "the segment graph loses 135,940 jointly observed facts". Nothing is lost; every base row was simply counted against many unrelated segment rows.
- Of the 892 advertiser-less joined pairs, **88** bring two *different advertisers* into one comparison and **87 of those 88 differ** — a mismatch that exists only because the key allowed one advertiser's base row to meet another advertiser's segment row.
- The remaining same-advertiser pairs differ because the base row's total met one of its own finer rows: `2024-02-04 / PRESIDENT` has base `joint = 6`, and its two segment rows carry `joint = 2` (duration `0`) and `joint = 4` (duration `10`). A short-key report would print "6 vs 2 → difference 4" and "6 vs 4 → difference 2" for a key that is in fact perfectly additive (2 + 4 = 6).

**Why the short key is invalid, stated exactly.** It fails on both sides of the join, and the failure is not a wrong total but a wrong *comparison*:

| | base graph | segment graph |
| --- | --- | --- |
| rows per short key `(date, audience, category, brand)` — max | **2** | **3** |
| distinct short keys | 656 | 656 |

Re-aggregating **both** sides to that short key gives 656 keys and **656 equal, 0 mismatching** [A same file, SQL 7] — because summing both sides of a consistent decomposition still agrees. That is precisely why the short key is dangerous rather than merely wrong: it produces a plausible answer at the aggregate level and a flood of false mismatches at the row level. A key used for a row-level comparison must be unique on both sides; on this data only the complete five-part key is, because `advertiser` and `brand` are not functionally determined by each other and `duration_seconds` is what the segment graph adds. The rule that follows: **the comparison key is `(date, audience, category, advertiser, brand)` with no omissions, and the segment graph is compared only after summing it to that key.**

### 7.4 The two numbers that must never be put side by side

Stated explicitly, because both are called `joint_observed` and both are source facts:

1. **A base-grain count beside a single segment's count is not a discrepancy.** Measured instance: base key `2024-03-05 / АСЕПТА / ВЕРТЕКС` has rating-pair `joint_observed = 54` at the **base** grain and `32 + 22` at the **segment** grain (§7.2). Printing "54" beside "32" would imply a loss of 22 that does not exist — the second number is a part of the first. The same error in mixed units — a base-key **marginal** (for example `RtgPerSum.observed` on that base key) beside a **segment's joint count** — is worse still, because the two then differ both in grain and in what they count, and no arithmetic relates them until both are re-aggregated to one grain.
2. **The marginals in §2.2(b) are base-grain marginals, not segment joints.** That table sums the annual graph's stored rows per year — the base grain of G01, which is the base key of this section. It is the correct denominator for the "N of M facts observed" statement of that chart and must never be placed beside a duration segment's joint count from §7.1.

No table in this report mixes the two levels in one row of comparison. Where both levels appear (§7.2), every column names its grain.

---

## 8. Provenance labels and the corrected G05 wording (criterion 6)

### 8.1 What the G01/G07 numbers are, and what they are not

**Provenance: developer-run evidence — live DB queries plus the raw source archives — and explicitly not independent verification.**

That sentence governs every reproduced G01/G07 figure in this report: §2.1's 17,196 / 17,050 / 146 and 5,652 / 5,506, §2.2's per-year decomposition, §2.4's 16,856 / 16,778 / 78, §5.4's pinned literals, and §7.2's 695-key totals. What was done, precisely:

| Side | How it was produced | Independent of the stored object? |
| --- | --- | --- |
| store | `SELECT` statements against the reference publication in `mkobi-db-1` (`sql-1x-*`, `r4-*`) | no |
| API | `POST /api/v1/dashboards/{id}/package-query` against that same store (`witness-g01-g07-r4.json`) | no |
| source | the 11 archives under `C:\py_dev\mkobi\data\tmp_uploads\theiss\data`, read directly with polars (`attribute_source.py`, `r4_joint_coverage.py`) | **yes** |

So: one operator, one machine, one campaign, no second party and no external harness. The reproduction is strong — the store and the archive agree to the fact on the pinned scope — but it is **not** independent verification, and no claim in this report rests on the assumption that it is.

### 8.2 How to re-derive rather than trust

`attribute_source.py` re-counts the archive side; `collect_sql_artifacts.py` re-runs the store-side statements; `r4_joint_coverage.py` re-runs every §7 statement plus the archive aggregation and the three-way comparison; `archive-sha256.json` makes substitution of the input detectable. A third party re-running those three scripts against the same inputs is the only route to actual independent verification, and it has not been done.

### 8.3 Corrected G05 wording — task 343 owns the documentation change

`MeasureCoverageValue.observed` is documented as "the number of source facts in the chart that carried a numeric value for the measure" (`src/mkobi/models/dashboard_query.py:386-398`), and `charts.json`'s G05 binds `show_duration_average: true`. On that path the service builds each row's observation from the **pair** (`_family_bucket`, `dashboard_query_service.py:335-341`, `observed=ratio.joint_facts`), and `_measure_coverage` sums those bucket observations (`:311`, `:318`). Therefore:

> **For duration-family charts, `measures[m].observed` states the joint pair count — the number of facts that observed *both* members of the selected raw/standard family — and not a per-measure marginal.** On G05 the single `measures[<selected measure>]` entry carries that joint figure, because the chart's population is defined by the pair (the coverage object holds only the selected measure, `dashboard_query_service.py:318`). It is not the count of facts that observed `RtgPerSum` alone, and it must not be compared with a base-grain marginal (§7.4).

The two documents that still state the general definition without this qualification, and whose correction **task 343 owns** (this report does not edit them):

1. `docs/02-dashboards/dashboards-managed-query-api.md` — line 211 ("It states how many **source facts** observed the selected measure") and the field table row at line 246 ("Per measure, the source facts that carried a numeric value").
2. The `MeasureCoverageValue` docstring in `src/mkobi/models/dashboard_query.py:386-398` — the same two sentences, plus `MeasureCoverage`'s `measures` description at `:410-452`.

The measured consequence for G05 is in §7.2: its `measures[m].observed` totals 5,506 on the 2024 scope, which is the rating-pair joint total, while the sales-pair joint total is 5,208 — one number cannot serve both measures, which is exactly why the wording must say "joint pair count".

---

## 9. Recommendation check (criterion 7)

The recommendation of §3 and §5 is: remove the visible indicator per the §3.8 rule, keep every counter in the payload, keep `DP-11-B` for the ordinary branch. Criterion 7 fails the recommendation if it drops any of three things. It drops none, and the evidence that each survives is existing, not planned:

| Must survive | How the recommendation preserves it | Existing test evidence (named, not run here — see the note) |
| --- | --- | --- |
| **`ChartResult.metric_coverage`** — the source-coverage metadata | §3.8's table changes only *presentation*: the API payload row reads "unchanged `metric_coverage`", and the field is still declared at `src/mkobi/models/dashboard_query.py:521` with `MeasureCoverage`/`MeasureCoverageValue` intact. `strict`, `observed_facts`, `applicable_facts`, `measured_facts`, `missing_dimension_facts`, `ratio_observed_weeks`, `measures`, `unavailable_reason` all remain in the contract. | `tests/dashboard_packages/test_dashboard_query_coverage.py` — 79 lines of assertion over `metric_coverage` / `observed_facts` / `applicable_facts`, including `test_weekly_scatter_coverage_reports_source_facts_not_weeks`, `…_does_not_count_week_buckets`, `…_zero_observation_is_unavailable`, `…_legacy_store_is_absent`, `test_query_request_still_validates_without_coverage`; frontend `frontend/src/features/dashboards/model/__tests__/managedMetricCoverage.test.ts` (the four-state classifier) and `…/__tests__/ManagedChartCard.test.tsx` (`data-metric-coverage` still emitted) |
| **Duration-family joint-pair semantics** | §3.8 removes sentences, not arithmetic: `_family_bucket` continues to read `ratio.joint_facts` and `_family_average` continues to read `joint_raw`/`joint_standard` (`dashboard_query_service.py:335-361`); no ingestion or aggregation change is proposed (§1.1 "Forbidden", and out-of-scope list). | `tests/dashboard_packages/test_dashboard_query_coverage.py::test_duration_average_reads_the_joint_pair_sums`, `::test_missing_duration_keeps_the_fact_for_other_charts`; `tests/dashboard_packages/test_batch_null_aggregates.py::test_jointly_observed_pair_split_survives_member_and_global_merge`, `::test_pair_sums_are_stated_exactly_when_jointly_observed`, `::test_null_population_still_refuses_a_joint_over_its_marginal`, `::test_coverage_accepts_its_consistent_shape`; plus §7.1's measured row-level invariant |
| **`DP-11-B`** for ordinary dashboards | §5.3 narrows `DP-11-B` **to the ordinary path by name** and keeps it unchanged there; `returned_rows` / `total_rows` / `rows_truncated` stay mandatory and exact (`src/mkobi/models/data.py:656-703`, `src/mkobi/api/routes/data.py:333, 432`). The ordinary surface still renders `Showing {N} of {M}`. | `tests/test_aggregate_row_caps.py` — every bounded-and-visible assertion (`test_bound_respected_per_graph_and_total`, `test_counts_are_true`, `test_determinism`, `test_filtered_and_unfiltered_totals_stay_independent`, `test_counts_and_rows_agree_at_the_boundary`, `test_all_graphs_aggregate_statements_are_fixed`, `test_metrics_and_dimensions_first_seen_order_with_late_key`, `test_orphan_aggregate_row_is_ignored`, `test_served_numeric_fidelity`); `tests/test_openapi.py:144-169` (the field is mandatory in the schema); frontend `frontend/src/features/dashboards/__tests__/UnmanagedDashboardView.test.tsx` — `Showing 250 of 5000` in "keeps the server truncation status while the local page moves", `Showing 2000 of 3260` in "states the exact server pair at the confirmed limit", and "states nothing when every matching row is on the response" |

**Note on this evidence.** Those tests were **read, not executed**, in this revision: the method constraint for it is `SELECT`-only against the reference publication and no dev stack, so no pytest or vitest run was made here and no test database was touched. The naming above is [C]; the pass/fail state is the one recorded in §5.4 and is task 343's `tests_to_run` list. Nothing in this revision writes to `docs/02-dashboards/dashboards-managed-query-api.md` or to the `MeasureCoverageValue` docstring — both are handed to 343 (§8.3).

**Verdict against criterion 7: passes.** The recommended design preserves all three, and the same counters that produce the numbers in §2 and §7 are the ones the recommendation keeps.

