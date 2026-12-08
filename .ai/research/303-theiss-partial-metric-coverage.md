# Task 303 — Reconcile the 248-fact gap behind Theiss G01 "Partial coverage"

**Finding:** `THEISS-03` (`.ai/problems/04_theiss_dashboard_followup_problems.md` §3)
**Type:** research (read-only). No source, test or Git change was made.
**Baseline:** assigned `e6251ed0`; **HEAD at execution `7e2f17fd`** (the single commit between them is
a task-file rename: `git diff --stat e6251ed0 7e2f17fd` → 1 file, 0 insertions, 0 deletions).
**Gate:** `.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_coverage.py -q`
→ `collected 40 items … 40 passed in 12.68s`.

**Verdict: `no-go`** for tasks 304/305 as defect remediation — the 248 is genuine missing input, not a
lost value, and no accounting defect exists. See §8 for the exact reopen conditions.

---

## 1. Provenance: what was obtained, what was not

### 1.1 Obtained

| Item | Evidence |
|---|---|
| The reported dashboard id `7eae8db8-97e0-4c1a-8b2d-923b734ea8a0` and its URL | `.ai/problems/04_…md:7` |
| The reported payload string `Partial: 26515 of 26763 facts observed` | `04_…md:28`; the only two occurrences of `26763`/`26515` in the repo are `04_…md:28` and `303-….yaml:14` (`git grep -n "26763\|26515"`) |
| The packaged processing/metrics/chart contracts | `src/mkobi/dashboard_packages/theiss/{processing,metrics,charts}.json` |
| The 35 real source archives (outside the repo) | `C:\py_dev\mkobi\data\tmp_uploads\theiss\data\data_table_20261023-114606_{1..35}.csv.gz`, 352,112,434 bytes total |
| Every named code seam at HEAD | §3 below, all verified in place |
| The test harness that reproduces the shape through the real API | `tests/dashboard_packages/test_dashboard_query_coverage.py:259` `test_source_fact_denominator_includes_unobserved_facts` |

### 1.2 Not obtained (the exact missing provenance)

1. **The applied request** for the reported read: audience, category, advertisers, date range,
   `profile_year`, entity selection (`display_brands` or `entity_scope`), and the chart set that
   produced the payload. Without it the *scope* of the 26 763 facts is unknown.
2. **The `published_revision` and generation id** of the data the payload was read from
   (`DashboardPackageDataState.published_revision`, `models/dashboard_package.py:52`; the generation
   the response is bound to, `DashboardPackageQueryResponse.generation`,
   `models/dashboard_query.py:713-716`).
3. **The ingest manifest**: which (if any) of the 35 archives fed that dashboard, in which batch(es),
   with which date coverage and which `UploadMode`. `04_…md:8` only offers a *procedure* to create a
   substitute dashboard; it is prose, not a manifest. There is no machine-readable manifest anywhere
   in `.ai/` (`Get-ChildItem .ai\problems` → 7 prose files).
4. **The captured `DashboardPackageQueryResponse`** for G01 — the object that carried
   `metric_coverage`.
5. **The reported PDF export** and its outcome code.

### 1.3 Why the payload cannot be re-read from here

- The reported dashboard lives in the **main checkout's** stack, not this worktree's.
  `docker ps -a` → `mkobi-app-1`, `mkobi-db-1`, `mkobi-redis-1`, `mkobi-rq-worker-1`,
  `mkobi-frontend-1` all `Exited` (29 min–5 h); the data is in volume `mkobi_postgres19_data`.
- This worktree's own project is a different compose project
  (`mkobi-test-playful-cabin-0bd5150a-*`, test DB/Redis only). It holds no dashboard data.
- Reading the stopped stack means starting another workspace's services (and an authenticated
  session on its API), which is outside this task's read-only remit. No payload, revision or manifest
  was fabricated; AC 1's limitation branch is therefore the governing branch.

**The cheapest way for the Tech Lead to close the residual gap** (not executed here): with the main
stack up, capture the accepted G01 `{request, response, generation}` tuple and the dashboard's
`published_revision`, then diff `metric_coverage` against the archive oracle in §4.2.

### 1.4 Which measure G01 reported

The problem file does not name the measure. `metrics.json` declares `"default": "RtgPerSum"` (TVR) and
G01 (`charts.json`, `annual-brand-volume`) lists all four measures in `measure_ids`. The annual chart
reports **only the selected measure** in `metric_coverage` (`dashboard_query_service.py:314`,
`measures={measure: MeasureCoverageValue(...)}`), so the single observed count in the payload is that
one measure. `RtgPerSum` is the default and is used throughout this report as the working assumption
(MEDIUM confidence; any of the other three changes only the numbers, never the mechanism — see §4.1).

---

## 2. The reported string, decoded

`frontend/src/features/dashboards/model/managedMetricCoverage.ts`:

- `classifyMeasureCoverage:104-116` → `partial` (some measure observed fewer facts than the denominator).
- `describeMeasureCoverage:159-183` → `observed = Math.min(...measures.map(m => m.observed))` (`:171`),
  `facts = Math.max(applicable_facts, observed)` (`:143-145`), text
  `` `${state}: ${observed} of ${facts} facts observed` `` (`:173`), and the
  `; N facts lack the chart dimension` clause **only** when `missing_dimension_facts > 0` (`:174-176`).

Therefore, in `Partial: 26515 of 26763 facts observed`:

| Field | Value | Why it is forced |
|---|---|---|
| `observed` (`measures.RtgPerSum.observed`) | **26 515** | printed numerator |
| denominator | **26 763** | `max(applicable_facts, 26515)` |
| `missing_dimension_facts` | **0** | the reported string has no "lack the chart dimension" clause |
| `applicable_facts` | **26 763** | denominator = `applicable_facts` when it ≥ observed |
| `state` | `partial` | 26 515 < 26 763 |

`missing_dimension_facts = 0` is not a data property of G01 — it is **structural**. The G01 call site
passes no `relevant_facts`/`missing_dimension_facts`
(`dashboard_query_service.py:1491-1503`), and the parameter defaults to `0`
(`dashboard_query_service.py:286`). `_annual_chart` never computes a dimension-excluded population
(unlike `_profile_coverage` at `:1754`, which does). So the clause can never appear on G01 for any
data — the audit's inference is correct, and it is even stronger than "the data had none".

---

## 3. Stage-by-stage reconciliation

Counts are **source facts**. "Reported" is what the payload proves; "fixture" is the targeted
fixture from §4.1 that exercises the same branches; "—" means not derivable from the available
evidence.

| # | Layer | Seam (HEAD) | Reported dashboard | Targeted fixture |
|---|---|---|---|---|
| 0 | Data records read | `CSVLoader.checked_scan` / `_count` (`package_batch.py:662`, `:687`) | — | 27 000 |
| 1 | Records excluded (`Competitor != yes`) | `preprocessing.py:290-295` (`_validate_eligibility` `:95-104`, then `.filter(competitor == "yes")`) | — | 237 |
| 2 | **Eligible records = facts** | same filter; counted per member as `eligible_rows` (`package_batch.py:700`, `:713-718`) | **26 763** (from `applicable_facts`) | **26 763** |
| 3 | Parsed rows kept after the value barriers | `preprocessing.py:298-327`; blank decimal cast `strict=False` (`:309-317`); `_validate_retained_observed` (`:152-173`) keeps a null numeric, refuses blank text (`:164-167`) | by contract 26 763 (no row is dropped here) | 26 763 |
| 4 | **Rows whose selected measure cell was non-null** | `preprocessing.py:309-317` | **26 515** | **26 515** |
| 5 | Member reduction counters | `_group` `package_batch.py:480-525`: `__mkobi_eligible_facts` = `sum(contribution)` (`:494-496`), per-measure observed = `sum(count)` (`:497-500`), value lifted to null when count = 0 (`:517-525`); contributions built in `_as_contributions` `:386-477` | — | eligible 26 763 / observed 26 515 |
| 6 | Merge of all member parts | `merge_parts` `:600-629` (`_group` over the union schema) | — | eligible 26 763 / observed 26 515 (**identical** to the single-member run) |
| 7 | Persisted coverage object | `_stored_coverage` `:896-925` (+ `AggregateCoverage` `models/ingestion_batch.py`), written by `aggregate_record` `:928-947`, stored via `store_prepared` → `StorageManager.save_aggregates(..., clear_old=False)` (`ingestion_batch_worker.py:682-728`) | — | 6 384 stored rows summing to eligible 26 763 / observed 26 515 |
| 8 | PostgreSQL census of the chart scope | `scope_census` `dashboard_query_repo.py:1212-1281` (`sum(__mkobi_coverage.eligible_facts)`), `_row_fact_count` `:306-316` | **26 763** (= `applicable_facts`) | 26 763 |
| 9 | PostgreSQL selected-measure observation | `_annual_relation` `:517-552` (`sum(measure_observed)`), `_measure_observation` `:287-304` | **26 515** | 26 515 |
| 10 | API coverage object | `_measure_coverage` `dashboard_query_service.py:281-316`, validated by `MeasureCoverage` `models/dashboard_query.py:410-487` | `observed_facts` 26 763, `applicable_facts` 26 763, `measured_facts` 26 763, `missing_dimension_facts` 0, `measures.RtgPerSum.observed` 26 515 | identical (built with the real model; invariants pass) |
| 11 | Web chrome | `ManagedChartCard.tsx:196-199` renders `describeMeasureCoverage` when the tone is not `complete` | `Partial: 26515 of 26763 facts observed` | **byte-identical** (real TS module, §4.1) |
| 12 | PDF context | `managedPdfSnapshotContext` / `reducedCoverageLines` `managedDashboardPdfPlan.ts:782-813` | — | one context line per partial chart; adds no page |

**Where the 248 arises: layer 4 only.** Between layer 3 (eligible rows kept) and layer 4 (rows with a
non-null selected measure). No layer between 5 and 11 alters either count: the reduction sums the same
per-row contributions (`package_batch.py:494-503`), the merge re-runs that one reduction
(`:600-629`), `_stored_coverage` only renders the summed counters (`:896-925`), and the SQL layer sums
the stored counters without any predicate on the measure
(`dashboard_query_repo.py:536-552`, `:1212-1281`).

Corroboration inside the repo: the fixture helper documents the equivalence in its own docstring —
"any other measure is stored as a real JSON `null` and counted as unobserved, **exactly as a blank
source cell is aggregated**" (`tests/dashboard_packages/query_fixtures.py:195-200`) — and
`test_source_fact_denominator_includes_unobserved_facts`
(`tests/dashboard_packages/test_dashboard_query_coverage.py:259-280`) asserts through the real service
that G01 reports `observed_facts=3` with `measures.RtgPerSum.observed=2`.

---

## 4. Evidence

### 4.1 Targeted fixture (throwaway, `.ai/tmp/`)

`.ai/tmp/303_fixture.py` builds a deterministic 27 000-record source frame in the packaged raw header
vocabulary and runs **the real functions**: `prepare_source_v2`, `_group`, `merge_parts`,
`aggregate_record`, `MeasureCoverage`. Recorded output:

```
layer 0/1  source_rows 27000 · competitor_yes 26763 · competitor_no 237 · blank_RtgPerSum 248
layer 2    rows 26763 · null_RtgPerSum 248 · null_StandRtgPerSum 300 · null_SalesRtgPerSum 100
           null_StandSalesRtgPerSum 0 · null_duration_seconds 40 · zero_RtgPerSum 1
layer 3a   eligible_facts 26763 · observed_RtgPerSum 26515 · observed_StandRtgPerSum 26463
           observed_SalesRtgPerSum 26663 · observed_StandSalesRtgPerSum 26763
layer 3b   merge_parts(two halves) → identical to 3a
layer 4    6384 stored rows summing to eligible 26763 / observed 26515
layer 5    MeasureCoverage{observed_facts 26763, applicable_facts 26763,
           measured_facts 26763, missing_dimension_facts 0,
           measures{RtgPerSum{observed 26515, available true}}, unavailable_reason null}
brand     14 named → facts 26763 / observed 26515 (15 groups)
          4 named + pooled OTHERS → facts 26763 / observed 26515 (5 groups)
          all pooled → facts 26763 / observed 26515 (1 group)
probe     malformed nonblank token "1,2,3" → ValueError (token barrier, preprocessing.py:139-148)
probe     blank text cell → ValueError "category: 1 missing or invalid values"
```

Two things this pins:

1. **A supplied zero survives** (1 zero row is counted as observed: `observed = 26763 − 248`, not
   `− 249`), matching `_group`'s documented lift (`package_batch.py:512-525`) and
   `test_explicit_zero_is_an_observation_not_missing` (`test_dashboard_query_coverage.py:128`).
2. **No silent loss path exists for a non-blank cell.** A malformed token, a foreign decimal
   separator and a `nan`/`inf` token are all refused by `_validate_decimal_tokens`
   (`preprocessing.py:127-149`), and a refused member fails the batch — it cannot become an
   unobserved fact. The only way a valid-looking value disappears is if the whole member is refused,
   which is loud, not silent.

`.ai/tmp/303_formatter.mjs` bundles the **real** `managedMetricCoverage.ts` with esbuild and feeds it
the fixture's `metric_coverage` object:

```
classify  {"kind":"partial"}
describe  {"label":"Partial coverage","tone":"partial",
           "text":"Partial: 26515 of 26763 facts observed"}
sibling   no_data → "No observations: the measure was not observed, which is not zero"
          legacy  → null (no affordance at all)
```

The production formatter reproduces the reported sentence exactly from an input whose only defect is
248 blank G01 cells. **This is the audit's static hypothesis, verified end-to-end.**

### 4.2 Independent source oracle over the 35 real archives

`.ai/tmp/303_archives.py` (blank = null or empty after strip, per
`numeric_input.py:51-69`; eligible = `Competitor == "yes"`, lowercased/stripped, per
`preprocessing.py:288-294`):

```
archives 35 · records 3 421 233 · eligible 2 152 877
blank RtgPerSum 3 177 (0.14757 %)   blank StandRtgPerSum 3 177
blank SalesRtgPerSum 11 682 (0.54262 %)   blank StandSalesRtgPerSum 11 682
```

`.ai/tmp/303_archives_groups.py` groups the same eligible records by (audience, category), keeping
scopes with ≥ 5 000 eligible records (28 scopes, 2 132 339 eligible):

| scope (audience / category) | eligible | blank RtgPerSum | blank % |
|---|---|---|---|
| W 50+ / ЗУБНАЯ ПАСТА | 25 831 | 570 | 2.207 |
| all 18+ / ЗУБНАЯ ПАСТА | 25 735 | 474 | 1.842 |
| W 50+ BC / ЗУБНАЯ ПАСТА | 25 660 | 399 | 1.555 |
| W 35+ BC / ЗУБНАЯ ПАСТА | 25 583 | 322 | 1.259 |
| **W 30-50 BC / ЗУБНАЯ ПАСТА** | **25 509** | **248** | **0.972** |
| W 30-50 / ЗУБНАЯ ПАСТА | 25 509 | 248 | 0.972 |
| W 55+ / ЗУБНАЯ ПАСТА | 25 261 | 0 | 0.000 |
| every other scope (cough, laxatives, pain) | 67 113–134 962 | 0–265 | 0.000–0.196 |

`.ai/tmp/303_token_shapes.py` then answers the two questions that decide whether the gap can come
from the source at all:

```
scope "W 30-50 BC" / "ЗУБНАЯ ПАСТА": eligible 25 509 · blank 248 · blank token shapes {<null>: 248}
whole corpus: nonblank RtgPerSum tokens 3 417 918 · tokens violating ^[+-]?[0-9]+([,][0-9]+)?$ → 0
```

Conclusions (each with its confidence):

- **HIGH** — blank TVR cells are an ordinary property of this source: 0.15 % of 2.15 M eligible
  records globally, up to 2.2 % inside a single real scope. A 0.93 % gap (248 / 26 763) sits inside
  the observed range; it is not an outlier that needs a pipeline explanation.
- **HIGH** — no non-blank real token violates the package decimal pattern, so the v2 barriers accept
  every real supplied value; the parse stage cannot have dropped a valid token for this source.
- **MEDIUM** — one real scope has **exactly 248** blank TVR cells (W 30-50[ BC] / toothpaste). The
  denominator differs (25 509 vs the reported 26 763), so this is a **coincidence of the same
  quantity, not a confirmed reconstruction** of the reported revision: with a disjoint subset of these
  archives no scope can reach 26 763 eligible records, so the reported scope must include duplicated
  overlapping records or a different export. It is corroboration, not proof.
- **HIGH** — the reported pair is internally consistent with the contract: `applicable_facts`
  (census over the chart's own `row_conditions`) and `measures[m].observed` (same rows, non-null
  measure) are two sums over the *same* row set (`dashboard_query_repo.py:1212-1281` vs `:517-552`),
  so any difference between them is exactly the number of rows whose measure cell is null.

---

## 5. Are any numeric totals wrong, or only metadata/coverage counts?

**No numeric total is wrong, and no value is lost.** Two separate statements:

1. **The chart's values** are sums of observed cells only. A null cell contributes nothing to
   `sum(measure_value)` (SQL `SUM` ignores `NULL`) and `_group` lifts an all-null bucket to `NULL` →
   `NO_DATA` (`package_batch.py:517-525`, `dashboard_query_repo.py:1915-1950`,
   `_observed_value` `dashboard_query_service.py:319-328`). So no zero is invented for a blank, and no
   observed value is dropped: the displayed total equals the sum over the 26 515 facts that carried
   the measure. That total is *complete with respect to observed data* and *incomplete with respect to
   the market*, which is exactly what the coverage line says.
2. **Only coverage metadata carries the gap**: `eligible_facts` 26 763 vs
   `measures.RtgPerSum.observed` 26 515. Both are truthful; the difference is reported, not hidden.

Consequences that follow (and that 304 must not "fix"):

- Treating the 248 blanks as zeros would fabricate ratings — a data-fabrication defect, not a fix.
- Dropping the 248 facts from `eligible_facts` would make the chart claim 100 % coverage of a
  population it does not cover.
- Any "recovery" of the 248 values needs a source that holds them; the archives show the cells are
  genuinely empty (`.ai/tmp/303_token_shapes.py`), so there is nothing to recover.

### 5.1 Brand display count does not affect the result (AC 2)

Statically: `display_brands` and `entity_scope.entity_ids` appear only in the *labelling* projections
`_group_kind_column` / `_group_value_column` (`dashboard_query_repo.py:399-450`); the WHERE clause
`row_conditions:351-397` contains dashboard/graph id, audience, category (and entity-scope category
ids), advertisers, dates and profile year — never the displayed entity selection. Unselected entities
therefore become `OTHERS` rows of the *same* relation, so the sums are unchanged. Empirically: the
fixture returns 26 763 / 26 515 for 14 named series, for 4 named + pooled `OTHERS`, and for one fully
pooled `OTHERS` group (§4.1). Pinned by
`test_selection_does_not_move_the_market_centres`
(`tests/dashboard_packages/test_dashboard_query_coverage.py:462-496`) and
`test_source_fact_denominator_includes_unobserved_facts` (`:259-280`). This is why the reporter saw an
identical 26 515 / 26 763 with both legends — and it is correct behaviour, not a bug.

---

## 6. Web message vs PDF outcome: which rule produces which

### 6.1 Web metric-coverage message

- Rule: `classifyMeasureCoverage` (`managedMetricCoverage.ts:104-116`) → `partial` when a present
  measure has `observed < applicable_facts`; `describeMeasureCoverage` (`:159-183`) renders the text;
  `ManagedChartCard.tsx:196-199` shows it only when the tone is not `complete`.
- Input: `ChartResult.metric_coverage` only — **no** PDF geometry, **no** legend size, **no** viewport.
- Therefore: the message is a pure source-fact accounting statement. It cannot be caused by PDF
  capacity, and it cannot be cleared by changing the legend.

### 6.2 PDF outcome

`planManagedPdfPages` (`managedDashboardPdfPlan.ts:829-886`) can return one of five refusals
(`:118-133`) with fixed, non-data messages (`:314-322`):

| Code | Raised at | What triggers it | Series-count sensitive? |
|---|---|---|---|
| `missing_geometry` / `invalid_geometry` | `:566-577` | a drawable position has no usable measured size | no |
| `chart_label_floor` | `fitUnitBlocks` via `rowUnits:648-686` | a figure's text would fall below 9 pt after uniform scaling | no (geometry is a constant, `ui/managed/managedDashboardPdfPlan.ts:75-90`) |
| **`content_overflow`** | **`:844-852`** | **title + context taller than one A3 landscape page** | no |
| `page_limit` | `:872` | more than `MANAGED_PDF_LIMITS.maxPages` (24) pages | no |

Arithmetic bound for `content_overflow` on this dashboard: content box 1190.55 − 48 = **1142.55 pt**
wide, 841.89 − 48 = **793.89 pt** tall (`MANAGED_PDF_PAGE` `:62-67`); context is wrapped at 10 pt with
line height 1.3 → 13 pt per line (`:102`, `MANAGED_PDF_TYPE` `:79-86`, `textHeightPt` `:425-427`),
≈ 207 characters per line. After the 20 pt title (~26 pt + 12 pt gap) the context has ≈ 743 pt
≈ **57 lines ≈ 11 800 characters** before it refuses. The assembled context is nine labelled fields
plus at most one line per partial chart (`managedPdfSnapshotContext:782-797`,
`reducedCoverageLines:806-813`), i.e. hundreds of characters for any Theiss snapshot. **`content_overflow`
is not reachable for this dashboard** (HIGH on the bound, given the fixed page geometry).

Page count is bounded the same way: the plan emits one unit per declared layout row, at most two
charts per page (`declaredRows:493-504`, `rowUnits:648-686`), so Theiss' 11 positions yield ≈ 6–11
pages, far below the cap of 24.

**There is no PDF rule that refuses or warns because of the number of brand series.** The
brand-sensitive limit that does exist is a *chart figure* limit — `legendOverflowLimit`
(`ui/charts/managedChartV2Figure.ts:626-668`) surfaced as `presentationLimit: 'legend_overflow_limit'`
(`ui/charts/managedChartConversion.ts:86-112`) — and it is explicitly **"never serialized into an
export snapshot"** (`managedChartConversion.ts:90-96`; the snapshot only freezes
`{chart_id, state, note}` per chart, `managedDashboardExportSnapshot.ts:169-183`, `:721-729`). The PDF
therefore *cannot* report a legend/series limit today, which is exactly the reporter's unmet
expectation — a missing **product rule**, not a defect in page capacity.

How a planner refusal reaches the user: `useManagedDashboardPdfAction.tsx:184-199` pre-flights with
`planManagedDashboardPdf` (`ui/managed/managedDashboardPdfPlan.ts:100-111`) and surfaces
`plan.message` as a typed block (`chart_label_floor` → `readability`, everything else → `layout`)
before any figure is rendered. The encoder's own fallback would collapse every planner refusal into
the generic `plan_refused` message (`ui/managed/managedDashboardPdf.ts:155-163`, `:708-719`, `:773`),
but the UI path does not take it.

---

## 7. What could still have produced the 248 without a blank cell

Exhaustive check of the alternatives the task names:

| Alternative | Verdict | Evidence |
|---|---|---|
| Parser drops a row | refuted | `prepare_source_v2` never filters after the eligibility filter; the barriers raise instead of dropping (`preprocessing.py:290-327`, `_validate_retained_observed:152-173`) |
| Parser silently nulls a non-blank token | refuted | `_validate_decimal_tokens` (`:127-149`) refuses malformed/foreign/non-finite tokens; only blanks reach the `strict=False` cast (`:309-317`); the real corpus has 0 violating tokens (§4.2) |
| Member reduction loses a fact | refuted | `_as_contributions` states one contribution per row (`package_batch.py:386-477`), `_group` sums facts and per-measure counts in the same aggregation (`:494-525`) |
| Merge loses a fact | refuted | `merge_parts` re-runs `_group` over the union schema (`:600-638`); fixture halves agree exactly |
| Persist/store loses a fact | refuted for the gap | `_stored_coverage` renders the summed counters (`:896-925`); `aggregate_record:928-947` writes them with the row |
| A legacy (pre-coverage) row inflates the denominator | refuted | a legacy row contributes `NULL` to `eligible_facts` and `0` to every `observed`, so it enters neither sum (`dashboard_query_repo.py:287-316`) |
| API mis-maps the counters | refuted | `_measure_coverage:281-316` maps census→`applicable_facts`, summed measure counts→`observed`; invariants enforced in `models/dashboard_query.py:463-487`; gate green |
| Web mis-classifies | refuted | the real module reproduces the exact sentence (§4.1) |
| Row cap / OUTPUT_LIMIT truncates | refuted | G01 renders year × display-group rows (tens), and a bounded chart returns no `metric_coverage` at all (`_finalize:2314-2328`), not a partial one |
| **Append/upsert replacing rows across uploads** | **possible, but cannot create this gap** | managed writes use `clear_old=False` (`ingestion_batch_worker.py:726-728`), so a later batch **replaces** a colliding `(dashboard, graph, dims::text)` row (`data/storage/manager.py:100-137`); the replaced row's facts vanish from *both* counters. An overlapping upload also requires explicit confirmation (`ingestion_batch_worker.py:280-295`). The survivor's gap still equals *its own* blank cells |

Only one theoretical hole remains, and it is not reachable by the code: a stored row whose
`eligible_facts` and `observed` came from different reduction rules. Nothing writes such a row —
`_stored_coverage` builds both from the same aggregated `row` (`package_batch.py:917-925`).

**Root cause:** the 248 are eligible G01 facts whose source `RtgPerSum` cell was blank, retained as
null by the v2 contract and truthfully reported as unobserved.

---

## 8. `research_gate` verdict

**`no-go`.**

The gate's own definition: *"Withdraw tasks 304 and 305 if genuine source gaps account for the count
and no actionable defect or approved correction remains."* Both halves hold:

1. **Genuine source gaps account for the count.** The gap is produced at exactly one layer (blank
   selected-measure cells in eligible rows); every other layer conserves the counters, verified
   statically and with a fixture that reproduces the reported sentence byte-for-byte through the real
   parse, reduction, merge, model and formatter. The real source contains genuinely empty TVR cells at
   a rate (0–2.2 % by scope, 0.15 % overall) that brackets the reported 0.93 %, including one real
   scope with exactly 248 of them.
2. **No actionable defect remains.** No code change can add a value the source does not contain, and
   the two "fixes" that suggest themselves — counting blanks as zeros, or shrinking the denominator —
   would fabricate data. The reporter's PDF expectation is a **new product rule** (the PDF flow has no
   series-count rule at all, §6.2), and `304-….yaml:65` explicitly places "approval of a new policy for
   genuine source gaps" with the product owner, while `303-….yaml:112-113` puts new product rules in
   the decision register. Neither is an approved correction.

`go-with-changes` was considered and rejected: it would keep 304 alive with nothing to fix, and its
current acceptance criteria ("Restore complete Theiss chart data", "The G01 chart and query totals
reconcile to the independent source oracle") are unsatisfiable as written — no oracle can make 248
empty cells non-empty.

### 8.1 Reopen conditions (make `no-go` cheap to overturn)

Reopen 303 → 304 if any of these is produced:

- **R1** the reported `published_revision` + applied request, and an oracle over the manifest showing
  those 248 rows have a **non-blank** `RtgPerSum` in the source (that would prove a parse/ingest loss);
- **R2** an ingest manifest with overlapping uploads whose colliding keys explain a *denominator*
  loss the reporter cares about (an upsert-replacement defect — real, but a different finding from
  THEISS-03, and it needs its own oracle: sum facts **per surviving key**, not across files);
- **R3** a product-owner decision that genuine source gaps must be presented differently on the web
  or that the legend/series limit must reach the PDF; either becomes a new task, not a defect fix.

### 8.2 Hand-off to task 304, split as required

**Web data accounting — no correction, one regression fixture.**

The smallest evidence-backed artefact is the fixture of §4.1, reduced to its minimum: a source frame
whose eligible rows include blank, zero and supplied measure cells; asserted through
`prepare_source_v2` + `_group` (facts = rows, observed = non-null) and through
`MeasureCoverage`/`describeMeasureCoverage` for the exact string. The repository already carries the
API half at `test_dashboard_query_coverage.py:259-280` and the web half in
`managedMetricCoverage.test.ts` / `ManagedChartCard.test.tsx`; if 304 proceeds at all it should add
only the *parse-to-store* leg (currently untested for the blank branch end-to-end:
`test_theiss_preprocessing.py` / `test_batch_preparation.py` cover the pieces separately). Nothing in
`managedMetricCoverage.ts` needs to change; `docs/07-frontend/pages.md:329-353` already documents the
four states correctly.

**PDF page capacity — no correction; a product decision, not a code fix.**

`content_overflow` needs ≈ 11 800 characters of title+context (§6.2) and `page_limit` needs > 24 pages
against a fixed 8-row / 11-position layout, so neither can express "too many brands". If the product
owner wants that limitation in the PDF, the change is in the *figure → snapshot → planner* chain (the
legend limit is currently excluded by design, `managedChartConversion.ts:90-96`) and it must be
designed, not patched. Verification for 304's two PDF cases stays as written: one small PDF and one
forced-overflow case prove layout does not change source counts — that property already holds because
the planner reads only `snapshot.positions` and measured geometry, never a count.

### 8.3 Note for 305 and for the next coverage report

The cheapest durable fix for this class of report is not code: a capture step that serialises the
accepted G01 `{request, response, generation}` beside `published_revision` turns every future coverage
question into an offline diff against `.ai/tmp/303_archives.py`-style oracles
(already the pattern used by `inspect:png` / `inspect:pdf` and
`tests/dashboard_packages/theiss_v2_value_oracle.py`). Without it, 305 can only re-derive what this
report had to derive.

---

## 9. Reproduction commands

```powershell
# provenance / baseline
git rev-parse HEAD                      # 7e2f17fdc3ba06c891be9172799702281b795a32
git diff --stat e6251ed0 7e2f17fd       # 1 file, 0 insertions, 0 deletions
git grep -n "26763\|26515" -- .        # only 04_….md:28 and 303-….yaml:14
docker ps -a                           # main stack Exited; only test db/redis up
docker volume ls                       # mkobi_postgres19_data exists, not mounted here

# the required gate
.\Makefile.ps1 test-select tests/dashboard_packages/test_dashboard_query_coverage.py -q

# fixture and oracles (all throwaway, .ai/tmp/)
$env:PYTHONPATH='src'; $env:PYTHONIOENCODING='utf-8'
.\.venv\Scripts\python.exe .ai\tmp\303_fixture.py
cd frontend; node ..\.ai\tmp\303_formatter.mjs; cd ..
.\.venv\Scripts\python.exe .ai\tmp\303_archives.py          # 35 archives, per-measure blanks
.\.venv\Scripts\python.exe .ai\tmp\303_archives_groups.py   # blanks by (audience, category)
.\.venv\Scripts\python.exe .ai\tmp\303_token_shapes.py      # blank token shapes + pattern check
```

Files written by this task, all under `.ai/tmp/` except this report:
`303_fixture.py`, `303_formatter.mjs`, `303_archives.py`, `303_archives_groups.py`,
`303_token_shapes.py`, `303_show_groups.py`, `303_result.json`, `303_left.parquet`,
`303_right.parquet`, `303_archives.json`, `303_archives_groups.json`, `303_*.log`.

---

Signed: Researcher (DeepSeek V4.1 Flash), 2026-12-08, HEAD e6251ed0 (observed HEAD `7e2f17fd`, one
task-file commit ahead, zero source diff).
Evidence: `git rev-parse HEAD`; `git diff --stat e6251ed0 7e2f17fd`; `git grep -n "26763\|26515"`;
`docker ps -a`; `docker volume ls`; `.\Makefile.ps1 test-select
tests/dashboard_packages/test_dashboard_query_coverage.py -q` (40 passed in 12.68 s); reads of
`src/mkobi/dashboard_packages/theiss/{processing,metrics,charts}.json`,
`.../theiss/numeric_input.py:51-94`, `.../theiss/preprocessing.py:95-327`,
`src/mkobi/data/processing/package_batch.py:58-69,213-305,386-638,641-731,896-947`,
`src/mkobi/data/storage/manager.py:100-137,360-449`,
`src/mkobi/db/repositories/dashboard_query_repo.py:96-158,250-450,480-580,1212-1294,1900-1950`,
`src/mkobi/services/dashboard_query_service.py:150-316,1144-1162,1390-1504,2271-2328`,
`src/mkobi/models/dashboard_query.py:386-487`, `src/mkobi/models/ingestion_batch.py:361-441`,
`src/mkobi/workers/ingestion_batch_worker.py:247-342,682-760`,
`src/mkobi/services/ingestion_batch_service.py:860-895`,
`frontend/src/features/dashboards/model/managedMetricCoverage.ts:104-220`,
`.../model/managedDashboardPdfPlan.ts:56-133,240-330,425-460,485-505,566-743,782-886`,
`.../ui/managed/managedDashboardPdfPlan.ts:75-111`, `.../ui/managed/ManagedChartCard.tsx:160-279`,
`.../ui/managed/useManagedDashboardPdfAction.tsx:184-247`,
`.../ui/managed/managedDashboardPdf.ts:134-196,708-780`,
`.../ui/charts/managedChartConversion.ts:86-112`, `.../ui/charts/managedChartV2Figure.ts:626-668`,
`.../model/managedDashboardExportSnapshot.ts:169-183,721-729`,
`tests/dashboard_packages/test_dashboard_query_coverage.py:128,259-280,462-496`,
`tests/dashboard_packages/query_fixtures.py:188-242`,
`docs/02-dashboards/dashboards-managed-query-api.md:199-245`, `docs/07-frontend/pages.md:329-353`,
`.ai/tasks/todo/303-….yaml`, `.ai/tasks/todo/304-….yaml`, `.ai/tasks/todo/305-….yaml`,
`.ai/tmp/audit-301-303.md`; commands executed: `.ai/tmp/303_fixture.py`,
`.ai/tmp/303_formatter.mjs` (esbuild 0.27.7 bundle of the real TS module),
`.ai/tmp/303_archives.py`, `.ai/tmp/303_archives_groups.py`, `.ai/tmp/303_token_shapes.py`.
