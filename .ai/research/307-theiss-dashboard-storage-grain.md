# 307 — Theiss dashboard: stored grain, coarser candidates, and the smallest exact improvement

**Type:** research (read-only on source, tests and production data).
**Task:** `.ai/tasks/todo/307-research-theiss-dashboard-storage-grain.yaml` (source finding THEISS-05).
**Worktree:** `C:\py_dev\mkobi\.worktrees\playful-cabin`, **HEAD `46e4b4e0`**, 2026-12-08.
**Deliverable:** this file. Every fixture, script and raw measurement lives under `.ai/tmp/307/` (git-ignored).
**This task modified no source, test, migration, doc, task or production-data file** — this report and `.ai/tmp/307/` are its only writes. (Other sessions working in this worktree show unrelated `git status` changes in `src/mkobi/config.py`, `app.py`, `api/routes/*`, `docs/*` and several task files; they are not this task's work and were not touched by it.) No Git mutation was performed. No production schema or production data was touched: all database work happens in a **scratch database `research307` inside the running test-stack PostgreSQL container** (`mkobi-test-playful-cabin-0bd5150a-test-db-1`, PostgreSQL 19.0). The main checkout's 13.6 GB volume was never opened.

---

## 0. Verdict in one page

**`research_gate` verdict: `go-with-changes`.**

- **No pure coarsening is exact.** Replacing daily rows with month-split ISO-week rows cannot reproduce the current contract: arbitrary day endpoints, partial weeks, G03's day-level YTD cutoff, G11's partial current week, `observed_date_count`/`observed_gaps`, the year vocabulary, the day-precision period warning and APPEND replacement of a sub-week slice (§5). Measured on the imported data, the same weekly rows return **identical** results for a whole-week window and **different** results one day later (§6.3, `parity.json`). Coarsening would however be very effective if the contract allowed it: **349,843 rows instead of 1,523,149 (23 %), 316 MB instead of 2.50 GB (12.7 %), and 17.5 ms instead of 117.2 ms (6.7×) for the weekly read**.
- **One exact improvement is worthwhile and measured.** The read predicate compares `CAST(dims->>'date' AS DATE)` (`dashboard_query_repo.py:250-257`, `:386-397`) and **no index can serve it**: the cast is `STABLE`, so PostgreSQL refuses `(dims->>'date')::date` in an index expression. Indexing the stored ISO **text** and adding the *implied* ISO-text bound beside each existing date predicate is exact (parity at 1e-6, identical row counts) and measured **−76 % to −82 % `EXPLAIN (ANALYZE)` execution time on period-clipped reads, with every heap disk read eliminated (9,460 read blocks → 0)**, while every full-span plan and block count stays identical. Cost: one index (+11.8 MB here, ≈+55 MB at 7.1 M rows), one predicate, **no republish, no backfill, no product ruling**.
- **What the gate therefore carries into task 308:** the index + predicate candidate and the revised measurable threshold (§8), **not** a grain change. Task 308 must be re-scoped before dispatch: `processing.json:base_grain`, `package_batch.py:prepare_batch` and every chart grain stay untouched; the edit becomes an `alembic/versions` index migration, the `row_conditions` predicate and the documented read-path guarantee. **If the maintainer still wants the 87 % storage reduction, it is a product decision** on date endpoints and comparison semantics (§9 names the five decisions exactly); task 307 does not authorize it.
- **Additional finding, independent of the grain:** the shipped `managed_batch.max_aggregate_rows = 250,000` refuses this 7-file inventory, which needs 3,046,298 intermediate rows (§6.2). Any full-export import and any 308 verification must run with the widened deployment settings.
- **What is *not* claimed:** the archives are 7 of 35 files (21.4 % of production aggregate rows, and 54.7 % of the loaded rows are 2026 while the full export is ≈ one third per year, so the delivered ratios are conservative), the parity oracle is a historical fixture oracle, and all latency numbers are warm-cache single-tenant numbers on this host (§6.4).
- **How the gate's "passes the source oracle" clause is met.** The only in-repo oracle is a historical fixture oracle that explicitly refuses current UUID chart ids (`theiss_v2_value_oracle.py:1-19,1413`), so it cannot be the gate (audit recommendation R1). The gate is met instead by **structural parity**: the recommended candidate keeps every existing predicate and adds only predicates implied by them, so the row set is unchanged by construction, and the change was verified row-for-row at 1e-6 across all seven rewritten statements plus the whole-week weekly comparison (§6.3, `parity.json`). The residual gap — no independent 11-chart value oracle for a grain change — is recorded for task 308 and is moot for the index candidate, which does not change the grain.

---

## 1. What actually reaches PostgreSQL

### 1.1 Source → canonical projection

The 35 archives carry **38 columns** (header of `data_table_20261023-114606_35.csv.gz`). `processing.json` retains **17** (`src/mkobi/dashboard_packages/theiss/processing.json:6-24`); `preprocessing.prepare_source_v2` (`src/mkobi/dashboard_packages/theiss/preprocessing.py:252-327`) performs the projection, the `Competitor == "yes"` eligibility filter and the derived fields (`processing.json:25`: `year, iso_year, iso_week, week_start, channel`).

| Retained source column | Canonical field | Persisted in `dims`/`metrics`? |
|---|---|---|
| `researchDate` | `date` | `dims.date` (ISO text) in every graph |
| `targetAudience` | `audience` | `dims.audience` |
| `articleLevel4Name_clean` | `category` | `dims.category` |
| `advertiserName_clean` | `advertiser` | `dims.advertiser` |
| `brandName_clean` | `brand` | `dims.brand` |
| `tvCompanyName` | `source_channel` | `dims.source_channel` (exact string, ingestion identity) |
| `adStandardDuration` | `duration_seconds` | `dims.duration_seconds` (G05 only) |
| `adTypeName` | `ad_type` | `dims.ad_type` (G06 only) |
| `adDistributionTypeName` | `distribution` | `dims.distribution` (G07 only) |
| `adPrimeTimeStatusName` | `prime_status` | `dims.prime_status` (G08 only, `N/A` → `Unknown`) |
| `adPositionTypeName` | `position` | `dims.position` (G09 only) |
| derived `channel` | `channel` | `dims.channel` (G10 only, prefix before `" ("`) |
| `RtgPerSum`, `StandRtgPerSum`, `SalesRtgPerSum`, `StandSalesRtgPerSum` | four measures | `metrics.<measure>` (float or `null`) + `metrics.__mkobi_coverage.measures.<measure>.observed` |
| `QuantitySum` | `placements` | **not** in any chart grain (allowed field, unused by G01–G11) |
| `Competitor` | `competitor` | filtered away; only the excluded-row count survives in batch counts |

**Discarded (21 columns), i.e. never reach PostgreSQL:** `articleList4Name`, `advertiserListName`, `brandListName`, `subbrandListName`, `modelListName`, `subbrandName_clean`, `BrandReport`, `adName`, `adId`, `adNotes`, `adFirstIssueDate`, `articleList2Name`, `articleList3Name`, `articleList4Name_duplicated_0`, `adPositionId`, `adPrimeTimeStatusId`, `programName`, `programCategoryName`, `programCategoryShortName`, `programTypeName`, `breaksAdCount`.

Consequences for the finding "the archives contain daily, program-level and creative-level detail": **the program and creative detail is already discarded at the source projection.** `programName`, `programCategoryName`, `programTypeName`, `breaksAdCount`, `adName`, `adId`, `adNotes` and `adFirstIssueDate` never reach the aggregate grain, so coarsening cannot "lose" them. What the daily grain actually carries is the *day* itself, the exact raw channel string, and the six base dimensions.

### 1.2 Canonical grain, grouping and merge

- `base_grain` = `["date","audience","category","advertiser","brand","source_channel"]` (`processing.json:26`). Five charts share exactly this tuple (G01, G02, G03, G04, G11); each of G05–G10 adds **one** segment dimension (`charts.json:60,74,87,100,113,126`).
- For each chart the batch prepares **one graph** keyed by that chart's `dimensions` (`src/mkobi/data/processing/package_batch.py:780-789`), reduces with `_group` (`:480-525`) and writes per-member parts (`_write_parts`, `:528-597`).
- `merge_parts` (`:600-629`) re-applies the *same* reduction to the concatenation of every member's parts, so the published value cannot depend on how the facts were partitioned.
- The reduction carries, per row: `__mkobi_eligible_facts` (source facts), `__mkobi_measure_<m>_count` / `_sum` per measure, and per raw/standard pair the joint count and the jointly observed sums. A measure is `null` exactly when no row observed it (`:517-525`), which is what keeps an observed `0.0` distinct from "not observed".
- `aggregate_record` (`:928-947`) renders `dims` and `metrics`; `metrics.__mkobi_coverage` is added by `_stored_coverage` (`:896-925`).
- **The date is load-bearing inside preparation, not only inside charts:** `_write_parts` collects `frame["date"]` into the batch's `incoming_dates` (`:593-594`), which `publish_prepared` uses for the period-overlap warning (`src/mkobi/workers/ingestion_batch_worker.py:280-292`). A grain without a `date` column fails there (`ColumnNotFound`), so coarsening is a code change in `package_batch.py`, not a configuration change.

### 1.3 Publication path

`publish_prepared` (`ingestion_batch_worker.py:247-342`) writes the merged records through `store_prepared` → `DataStorageManager._bulk_upsert` (`src/mkobi/data/storage/manager.py:750-768`), which issues one `INSERT … SELECT FROM jsonb_to_recordset(...)` per chunk with `ON CONFLICT` on the expression unique index `uq_aggregated_data_dashboard_graph_dims` (`(dashboard_id, graph_id, (dims::text))`). APPEND therefore **replaces the metrics of an exact dims key** and never adds; OVERWRITE is `clear_old=True` (`manager.py:1011`), i.e. delete every row of the dashboard and plain insert. `dims` are canonicalised at this boundary (`_canonicalize_dims`, `manager.py:150-178`) so the indexed bytes equal the stored bytes.

Every successful publication also increments `published_revision` inside the same transaction (`ingestion_batch_worker.py:296-319`), and readers send `expected_generation` (`published_revision`, `reset_epoch`, `definition_revision`, fingerprint) so a stale read is rejected rather than served against a newer dataset. **Grain, key and revision are therefore coupled**: a coarser key changes the conflict identity that APPEND depends on, and the revision/epoch fencing in `publish_prepared` is the only thing that stops a mixed old/new dataset from being served — see §5 (APPEND) and §9.

### 1.4 Relations and indexes actually used

`aggregated_data` (`src/mkobi/db/models/aggregated_data.py:42-73`, DDL `alembic/versions/000000000000_initial_schema.py:216-242` plus `000000000003_add_aggregate_audience_index.py:37-50`):

| Index | Definition | Used by |
|---|---|---|
| PK | `id BIGSERIAL` | — |
| `idx_aggregated_data_dashboard_graph` | `(dashboard_id, graph_id)` | the graph slice of every read |
| `idx_aggregated_data_dashboard_graph_audience` | `(dashboard_id, graph_id, (dims->>'audience'))` | an audience-filtered read (prefix + audience equality) |
| `idx_aggregated_data_dims_gin` | `GIN (dims)` | nothing on the chart path (no `@>`/`?` predicate is emitted) |
| `uq_aggregated_data_dashboard_graph_dims` | `UNIQUE (dashboard_id, graph_id, (dims::text))` | APPEND conflict target; also the index that must contain every row's full dims text |
| `idx_aggregated_data_dashboard_id`, `idx_aggregated_data_graph_id` | single column | administrative |

**The date predicate is not indexable today.** `_typed_date()` is `cast(Model.dims["date"].astext, Date)` (`dashboard_query_repo.py:250-257`) and `row_conditions` compares it with `>=` / `<=` (`:389-394`); `profile_year` adds `extract(year from …)` (`:395-396`). No index mentions `dims->>'date'`, so after the audience-index prefix the date is only a heap filter. The measured baseline plan is therefore `Index Scan using idx_aggregated_data_dashboard_graph_audience` with `Filter: ((dims->>'date')::date >= …)` and every page of the audience slice is visited — §6.3 shows the block counts and the disk reads that follow, and why any row-count reduction trades directly against exactness. It also explains why `(dims->>'date')::date` cannot simply be indexed: the cast is `STABLE`, not `IMMUTABLE` (§7.1).

---

## 2. Chart-by-chart mapping G01–G11

`charts.json` (`src/mkobi/dashboard_packages/theiss/charts.json`) is the authoritative definition; the reader is `DashboardQueryService._chart_result` (`src/mkobi/services/dashboard_query_service.py:1177-1267`). "Read" names the repository reduction (`src/mkobi/db/repositories/dashboard_query_repo.py`).

| # | Chart id | Stored graph / dims | Axis grain | Series / segment | Time window | Row filters | Measure | Denominator | Coverage evidence | Physical read |
|---|---|---|---|---|---|---|---|---|---|---|
| G01 | `annual-brand-volume` | base 6 | `extract(year from date)` (`annual_totals:613`) | brand (real) + OTHERS | global date interval (arbitrary endpoints, default = loaded min…max) | audience, category, advertisers, date | `sum(metrics.<m>)` | none | `observed_facts` + `bucket_facts` + `covered` per bucket | one pass over the graph slice in the interval |
| G02 | `annual-brand-share` | base 6 | year | brand + OTHERS | same | same | same | `eligible_year` — window `SUM` over the year partition (`annual_shares:641`) | bucket + denominator observed | same pass, one statement |
| G03 | `brand-year-comparison` | base 6 | year | brand + OTHERS, series = year | `comparable_ytd`: global interval, then a **month/day cutoff** (`comparable_ytd_totals:707-773`) | same | same | none | `comparable_ytd_census:775` (facts/observed) | `min/max` day bounds (`comparable_ytd_bounds:690`) + one grouped pass + census |
| G04 | `weekly-brand-comparison` | base 6 | `extract(isoyear)`, `extract(week)` (`weekly_current:837`) | brand + OTHERS; prior-year total line from `weekly_prior:887` | global interval for current; prior = requested ISO (year, week) pairs without date bounds | same | same | none | `observed_facts`/`bucket_facts` per week | one pass for current + one pass for prior pairs |
| G05 | `duration-mix` | base 6 + `duration_seconds` | brand | `duration_seconds` segment | profile year (`extract(year from date) = profile_year` **and** the bounded interval) | audience, category, advertisers, profile year, date | same | `display_group` | segment + group observed/facts; `Av` from the stored joint pair | `profile_segments(…, "duration_seconds")` + `duration_family_totals:1097` |
| G06 | `ad-type-mix` | base 6 + `ad_type` | brand | `ad_type` | profile year | same | same | `display_group` | same | `profile_segments(…, "ad_type")` (+ `market_entity_rank` when ranking) |
| G07 | `distribution-mix` | base 6 + `distribution` | brand | `distribution` | profile year | same | same | `display_group` | same | `profile_segments(…, "distribution")` |
| G08 | `prime-mix` | base 6 + `prime_status` | brand | `prime_status` (`N/A` → `Unknown`) | profile year | same | same | `display_group` | same | `profile_segments(…, "prime_status")` |
| G09 | `position-mix` | base 6 + `position` | brand | `position` | profile year | same | same | `display_group` | same | `profile_segments(…, "position")` |
| G10 | `channel-mix` | base 6 + `channel` | brand | derived `channel` | profile year | same | same | `display_group` | same | `profile_segments(…, "channel")` |
| G11 | `weekly-weight-scatter` | base 6 | brand | YTD vs prior YTD point | current ISO year weeks 1…W vs prior ISO year 1…W, **reference date from the clock**, not from the data | audience, category, advertisers, threshold (applied after pooling) | `sum` of all YTD, `count(weeks > threshold)` | `observed_weeks` | weekly `observed_facts`, entity `eligible_facts` | `profile_scatter:1580` (summary + points) + `scatter_weekly:1833` for both years |

Facts that decide the grain question:

1. **No chart groups by day.** Every chart groups by year, ISO week or an entity (G05–G10 by brand inside a calendar profile year). The day exists in storage only so that arbitrary interval endpoints, partial weeks, day-level YTD cutoffs and day-level coverage stay exact.
2. **The shared base graph is read by five charts** (G01, G02, G03, G04, G11) but each chart has its own graph id and its own copy of rows. Rows are **not** shared across charts; only the *grain* is shared. Duplication across graph ids is the existing design (`01_theiss_real_data_dashboard_spec.md:231`).
3. **Segment dimensions G05–G10 are filter/segment grains, not axis grains**: their axis is brand; the segment is a stored dimension so that a share can be computed without a second scan.
4. **Only G01/G02/G03/G04 accept arbitrary endpoints**; G05–G10 intersect the interval with a calendar profile year; G11 ignores both by contract.
5. `_chart_scope` (`dashboard_query_service.py:1144-1162`) drops `date_start/date_end/profile_year` for the scatter chart, so G11's window comes from `_scatter_window` (`dashboard_query_repo.py:1748-1760`): `isoyear == Y AND date BETWEEN start AND end`.

---

## 3. What the stored grain costs today (measured, 7 archives)

Preparation through the production path (`tests/dashboard_packages/theiss_prepare_capacity.py:528` → `prepare_batch`) over the 7 archives listed in §6.1:

| Quantity | Value |
|---|---|
| source rows | 700,000 |
| eligible rows (`Competitor=yes`) | 459,217 (65.6 %) |
| excluded rows | 240,783 |
| **published aggregate rows** | **1,523,149** |
| intermediate rows written (parts + final merge) | 3,046,298 |
| intermediate parquet bytes | 315,048,325 |
| expanded source bytes | 868,168,084 |
| compressed source bytes | 71,051,763 |

Per graph (rows ≈ the published row count, one row per exact dims key):

| Chart | rows | Chart | rows |
|---|---:|---|---:|
| annual-brand-volume | 119,569 | distribution-mix | 129,499 |
| annual-brand-share | 119,569 | prime-mix | 174,083 |
| brand-year-comparison | 119,569 | position-mix | 226,211 |
| weekly-brand-comparison | 119,569 | channel-mix | 119,569 |
| duration-mix | 154,566 | weekly-weight-scatter | 119,569 |
| ad-type-mix | 121,376 | **total** | **1,523,149** |

Rows per source row = **2.18** (production reference: 7,112,420 aggregate rows for 3,421,233 source rows = 2.08, `.ai/research/214-theiss-dashboard-read-and-filter-baseline.md:34`). The 7-file selection is therefore 21.4 % of the production row count by rows and 20.5 % by source files — the closest representativeness obtainable from a 5–7-file budget.

**Relation size at that row count** (`db-stats.json`, production DDL, production index set): table **1.78 GB**, indexes **713.8 MB**, total **2.50 GB**. The unique `(dashboard_id, graph_id, (dims::text))` index alone is **589 MB** (82 % of all index bytes) — the price of APPEND's conflict target. The GIN index on `dims` is 49 MB and, as §1.4 says, no chart read uses it.

**Shape of the loaded data** (same database): 428 distinct dates, 7 audiences, 37 brands and 42 raw channel strings; rows by calendar year 2024 **256,702** / 2025 **432,679** / 2026 **833,768** (16.9 % / 28.4 % / 54.7 %). The selection over-weights 2026 because four of the seven files are 2026 files; the full export covers 2024-01 … 2026-10 at roughly one third per year, so a profile-year scope is 54.7 % of the rows here versus ≈33 % there. Every measured ratio below that depends on the year share is therefore **conservative**, and §6.4 says so where it matters.

**Five graphs hold identical rows.** G01, G02, G03, G04 and G11 declare the same six dimensions (`charts.json:9,22,34,46,139`), so each stores the same keys and values under a different `graph_id`: 5 × 119,569 = 597,845 rows, of which **478,276 (31.4 % of the table) are redundant copies**. The read path resolves one graph per chart, so collapsing them onto one shared graph would change no result, cut 31.4 % of the rows (and of the index volume) — and would not make any read faster, because each chart still scans the same rows. It is an exact storage-only candidate that needs a binding/republish change (§7).

---

## 4. The paired counterexample: why month-split weeks alone cannot be exact

The task requires a pair of daily datasets that give the same weekly and monthly sums and different one-day results. Both datasets are February 2026, and **2026-02-02 and 2026-02-03 fall in the same ISO week and the same calendar month**, so the split does not even help here:

- 2026-02-02 is a Monday; ISO week 6 of 2026 runs Mon 2026-02-02 … Sun 2026-02-08.

| Day | Dataset A (one brand) | Dataset B (one brand) |
|---|---:|---:|
| 2026-02-02 (Mon, ISO 2026-W06) | **10** | **0** |
| 2026-02-03 (Tue, ISO 2026-W06) | **0** | **10** |
| ISO 2026-W06 total | **10** | **10** |
| 2026-W06 row for month 2 (the only split row) | `{iso_year:2026, iso_week:6, month:2} = 10` | `{iso_year:2026, iso_week:6, month:2} = 10` |
| February 2026 total | **10** | **10** |
| "2026-02-02 only" result | **10** | **0 — unrecoverable** |

Both datasets collapse to **one identical stored row**. Every query whose endpoint is not a week or month boundary — the `period` control, G03's `month/day` cutoff, G11's reference date inside the current week, a coverage range — returns the same answer for A and B and is therefore wrong for at least one of them. Nothing in the row identifies *which day* carried the 10, so no query, index or rewrite can recover it.

The same argument applies to every clipped range: a range 2026-02-02…2026-02-03 returns 10 for both datasets, while the daily base returns 10 and 10 with a *different day distribution*, and a range 2026-02-02…2026-02-02 returns 10 vs 0.

---

## 5. Exhaustive check: month-split weekly rows vs the current contract

The candidate evaluated is "ISO week × calendar month rows, no daily rows, with enough year identity to reconstruct both the week and the month" (e.g. `dims = {iso_year, iso_week, calendar_year, month, audience, category, advertiser, brand, source_channel, <segment>}`).

| Requirement (source) | Daily base | Month-split weekly alone | Why |
|---|---|---|---|
| Arbitrary inclusive day endpoints — `period` filter (`01…spec.md:304`), `row_conditions` date bounds (`dashboard_query_repo.py:389-394`) | exact | **fails** | §4; a week that is not clipped at its boundary loses the day split |
| Partial week in G04 — `weekly_current` over the selected interval (`:837-885`), spec "partial-week states" (`01…spec.md:275`) | exact | **fails** | the current/edge week would either be whole-week (over-reports) or omitted |
| ISO week spanning a month boundary (e.g. 2026-W14 = 2026-03-30…2026-04-05) | exact | partial only | month split gives a month-level, not day-level, split |
| ISO week 53 | exact | representable, but ambiguous | 2026 has 53 ISO weeks (2026-01-01 is a Thursday, so 2026-12-28…2027-01-03 is W53) and its rows split across calendar 2026/2027; `(iso_year, month)` alone cannot say which calendar year a `month=12` row belongs to — `calendar_year` must be stored too |
| Month / year transitions (G01, G05–G10 calendar axes) | exact | exact **if** `calendar_year` and `month` are both stored | a Dec/Jan week must contribute one part to each calendar year |
| G03 `comparable_ytd` — `month < cutoff.month OR (month = cutoff.month AND day <= cutoff.day)` (`:741-744`) | exact | **fails** | `day` is the cutoff unit; a month-split row has no day |
| G11 current-year YTD to the reference date — `_scatter_window` `date BETWEEN start AND end` (`:1748-1760`), spec "the current week is included and can be partial" (`01…spec.md:293`) | exact | **fails** | the partial current week cannot be truncated to the reference date |
| Prior-year / profile-year alignment (G04 prior line, G05–G10 profile year, G11 prior year) | exact | mostly exact | needs ISO year + week + calendar year; independent of the day |
| Ratios and `Av` — joint pair counts and sums per row (`package_batch._group:504-510`, `duration_family_totals:1097`) | exact | exact | additive across weeks/months, as long as both measures survive |
| AWW / active weeks — weeks with weekly sum **>** threshold (`01…spec.md:294`) | exact | exact for whole weeks | threshold is applied on pooled weekly sums; the *current* partial week is the exception above |
| Observed zeros vs missing | exact | **degrades** | an observed `0.0` inside a week survives the sum, but a *day-level* zero (advertised, no rating that day) is indistinguishable from a missing day once the week is summed |
| Coverage counts — `observed_date_count`, `observed_gaps` (`dashboard_query_service.py:2722-2740`), `observed_facts`/`bucket_facts` per bucket | day-precision | **degrades to week precision** | `count(distinct date)` and `count < (end-start).days+1` are day semantics |
| Filter vocabulary — the shared `year` control is `extract(year from date)` (`_option_value_expression:1309-1317`) and the period control's bounds are `observed_range` min/max/`count(distinct date)` (`:488-513`) | days and years | **degrades** | a weekly row must carry `calendar_year` for the year vocabulary, and the period bounds/count become week-level |
| Period warning — `represented_dates_for_graph` matches `dims->>'date' IN incoming_dates` (`aggregated_data_repo.py:141-165`) | exact days | **fails** | incoming days cannot be matched against week keys without a mapping that re-introduces the day |
| APPEND semantics — replace metrics of an exact key (`manager.py:750-768`) | a re-upload of 2 days replaces those 2 day-rows | **silently wrong** | a batch carrying 2 days of a week would overwrite that week's row with a 2-day sum, dropping the other 5 days; correctness would require week-completeness detection or additive upsert — both are contract changes |
| OVERWRITE semantics — full replace | fine | fine | — |
| Recoverability after a correction | source re-upload of the affected days | requires the whole affected *week* per correction | a row cannot be partially updated; the correction granularity becomes the week |

**Conclusion of §5:** month-split weekly rows are *not* a lossless substitute. They are a different contract with a coarser time unit, and the contract they would replace is written into `processing.json:base_grain`, `package_batch._write_parts` (incoming dates), `dashboard_query_repo.row_conditions` (date bounds and `extract(year …)`), `comparable_ytd_totals` (day cutoff), `_scatter_window` (partial week), `_coverage` (day count), the option vocabulary and the period warning. Any of them is a **product ruling on selectable date endpoints and comparison semantics** (§9).

## 6. Measurements

### 6.1 Archives used and the import manifest

Seven archives were selected to cover the export's span, both year transitions, the counterexample window and the two brands of the reported colour defect (`.ai/tmp/307/archive-profile.json`):

| File | Span | Rows | `Competitor=yes` | Audiences | `ЛЕСНОЙ БАЛЬЗАМ` / `TISWELL` rows |
|---|---|---:|---:|---:|---|
| `data_table_20261023-114606_1.csv.gz` | 2024-01-01 … 2024-01-31 | 100,000 | 46,448 | 6 | 0 / 0 |
| `data_table_20261023-114606_13.csv.gz` | 2024-12-01 … 2025-01-31 | 100,000 | 59,111 | 7 | 439 / 0 |
| `data_table_20261023-114606_19.csv.gz` | 2025-05-01 … 2025-07-31 | 100,000 | 78,908 | 7 | 0 / 0 |
| `data_table_20261023-114606_25.csv.gz` | 2025-12-01 … 2026-01-31 | 100,000 | 69,521 | 7 | 1,337 / 6,897 |
| `data_table_20261023-114606_27.csv.gz` | 2026-01-01 … 2026-02-28 | 100,000 | 70,678 | 5 | 2,628 / 11,009 |
| `data_table_20261023-114606_30.csv.gz` | 2026-03-01 … 2026-05-31 | 100,000 | 67,660 | 7 | 1,014 / 0 |
| `data_table_20261023-114606_33.csv.gz` | 2026-08-01 … 2026-09-30 | 100,000 | 66,891 | 7 | 0 / 3,810 |
| **total** | 2024-01-01 … 2026-09-30 | **700,000** | **459,217** | 5–7 | — |

**Import manifest** (`.ai/tmp/307/import-manifest-draft.json`, produced by `tests.dashboard_packages.theiss_sizing_cli.inventory_main`, the tool the audit named): 7 members, 71,051,763 compressed bytes, ordered-contents digest `af0b2d92f4f49fa5ccd4508d10c4f4402b4b3121e5db90af16811762062047ba`. Per-file SHA-256:

```
_1   a955aae3c13d7dac46d4487c602bc712bffdaf64a798b107d2942b13d56554a1   9,268,301 B
_13  f9c2c9b19cfd3e138e94ba96853477cc5b1268f543fea5e52008c116c0eb7e52  10,327,044 B
_19  38add8e083eb27e6b4a77e069fd6244ba137847834c9552c1fe93945f32c426a   9,470,501 B
_25  e4da1197340ad77b06d43d147351172671277ed19e44e4f669717fb4bc06bc0d  10,878,862 B
_27  68e4773bf24523ad55ef1113af0f155e09c2945938a5653a9e51b969d3b59c10  11,680,411 B
_30  fc6b5fd8c60f42608b69a68db5923db6959a318f3143abaa36264548ac8bcb8d   9,998,033 B
_33  0200b3d99f1a4e765b16819d09a78f6eb257659f734829aef8b97e153bf8a12d   9,428,611 B
```

**The manifest and the production adapter agree on the bytes it staged**: `prepare_capacity`'s own ordered-contents digest over the staged copies is `af0b2d92f4f49fa5…47ba`, identical to the manifest's (`prep-runs.jsonl` `content_digest`). This is the "import manifest" the acceptance evidence asks for; it is a SHA-256 inventory, not a batch record, because no batch record exists outside the production dashboard (see §6.4).

**Chunk structure (corrects the specification's wording).** Every archive holds exactly 100,000 rows except `_35` (21,233) and the date spans **overlap** (`_1` and `_2` both start 2024-01-01; `_25`, `_26` and `_27` all cover 2026-01). They are row-level chunks of one export, not date/channel partitions. The rows themselves are **disjoint**: hashing the 16 analytical fields of `_25` and `_27` (both span 2026-01) gives 0 shared rows, and `_27`/`_30` give 0 shared rows; only `_1`/`_2` share 8 rows out of 100,000 (`.ai/tmp/307/overlap_check.py`). So a single batch that merges them does not double count, but "disjoint partition across dates, channels and audiences" (`01…spec.md:44` R10) is not what the files are.

### 6.2 Preparation and publication

Production preparation (`prepare_capacity` → `prepare_batch`, 7 members, `chunk_rows=2000`, widened workload caps because the shipped `max_aggregate_rows=250,000` refuses the inventory measured below — see the finding at the end of this subsection):

| run | wall s | CPU s | RSS peak | scratch high-water | aggregate rows | note |
|---|---:|---:|---:|---:|---:|---|
| 1 | 320.5 | 105.3 | 478.2 MB | 381.0 MB | — | **refused** at `aggregate_rows` with the shipped 250,000 cap |
| 2 | 512.5 | 239.5 | 486.7 MB | 386.1 MB | 1,523,149 | includes ~167 s of CSV materialisation outside the production path |
| 3 | 345.2 | 113.8 | 477.0 MB | 386.0 MB | 1,523,149 | clean |
| 4 | 407.1 | 135.0 | 479.7 MB | 386.1 MB | 1,523,149 | **excluded**: my own file normalisation ran concurrently |
| 5 | 359.6 | 116.8 | 471.6 MB | 386.1 MB | 1,523,149 | clean |

- **Clean preparation spread: 345.2 / 359.6 s (4.2 %).** Wall/CPU ≈ 3.0, i.e. the run is **I/O-bound**, not CPU-bound: staging copies and parquet parts on a bind-mounted Windows volume. The numbers are therefore a property of this host's filesystem, not of the worker image.
- Every run produced the same counts (700,000 / 459,217 / 240,783 / 1,523,149) and the same ordered-contents digest, so preparation is deterministic for this inventory.
- **Publication**: the 1,523,149 rendered records were loaded into the production DDL with `COPY` in **76.9 s** (≈19,800 rows/s), which is the publish-equivalent cost of this inventory (production publishes with `jsonb_to_recordset` + upsert, which adds the unique-index probe; the load created that index afterwards, so treat 76.9 s as a lower bound).
- **Index build on the populated table** (what a migration would do): date index **8.1 s**, audience+date index **9.5 s** on one vCPU.

**Capacity finding (new, and it blocks a full-export import as configured).** With the shipped `ManagedBatchSettings.max_aggregate_rows` default of 250,000 (`src/mkobi/config.py`, symbol cited rather than line because another session edited this file during the run) run 1 was refused: this 7-file inventory needs **3,046,298 intermediate rows** (parts plus the final merge, `package_batch.py:867,881`) and 1,523,149 published rows. The production dashboard holds 7.1 M rows, so the deployed settings must already be widened; the repository default is not sufficient for this inventory. This is a configuration/verification gap worth naming for 308, independent of the grain question.

### 6.3 Read measurements

All values are `EXPLAIN (ANALYZE)` `Execution Time`, median of three recorded samples after one warm-up, with the block counters of the same runs (`hit`+`read` = shared buffers touched). "Blocks" is cache-independent evidence; milliseconds are not.

**Full-span scopes** (G01/G02/G03 interval 2024-01-01 … 2026-09-30; G04 2025-01-01 … 2026-09-30; the profile scopes carry the 2024–2026 interval plus profile year 2026), 1.52 M rows. G02 (`annual_shares`) and G03 (`comparable_ytd`) read the same annual relation as G01 with a subset of its predicates, so they were not measured separately; the G01 row bounds them.

| scope (rows in the audience slice) | baseline | + ISO-text bounds + date index | + ISO-text bounds + audience/date index |
|---|---|---|---|
| G01 annual, all brands (22,370) | 85.4 ms / 9,467 blk | 90.8 ms / 9,467 blk | 95.4 ms / 21,189 blk |
| G01 annual, two brands (22,370) | 76.5 / 9,461 | 80.6 / 9,461 | 83.5 / 21,183 |
| G04 weekly (20,432) | 117.2 / 9,151 | 121.0 / 9,151 | 123.1 / 19,346 |
| G05 duration segments (18,588) | 118.8 / 11,959 | 129.0 / 11,959 | 104.6 / 17,382 |
| G10 channel (14,052) | 79.9 / 9,475 | 81.1 / 9,475 | 71.3 / 13,243 |
| G11 scatter weekly (14,052) | 85.3 / 9,654 | 91.6 / 9,654 | 78.1 / 12,907 |
| G05 duration family/Av (18,588) | 123.6 / 11,956 | 131.3 / 11,956 | 108.2 / 17,362 |
| coverage range (22,370) | 50.9 / 9,464 | 54.4 / 9,464 | 61.0 / 21,187 |

Reading of this table: **on a full-span read the date index changes nothing at all** — the plan stays `Index Scan using idx_aggregated_data_dashboard_graph_audience`, the block count is identical, and the millisecond differences are noise. The audience/date index *is* used, but it is wider: it roughly doubles the blocks touched (9,467 → 21,189), and its timing is mixed (5–20 % faster on three profile scopes, 5–20 % slower on three others), i.e. inside this host's noise band. Its real gain appears only when the period is clipped.

**Clipped-period scopes** (what the `period` control sends when the user narrows it) — measured because the profile-year scopes above turned out not to be narrow:

| scope | baseline | + ISO-text bounds + date index | + ISO-text bounds + audience/date index | both indexes present |
|---|---|---|---|---|
| G01, 2026-08-01 … 2026-09-30 | 90.2 ms / 9,467 blk | **16.3 ms** / 17,110 blk (0 read) | **9.4 ms** / 1,967 blk | 13.4 ms / 1,967 |
| G04, 2026-08-01 … 2026-09-30 | 71.2 / 9,151 | **17.1** / 17,062 (0 read) | **9.2** / 1,971 | 8.1 / 1,971 |
| G01, 2026-09-01 … 2026-09-30 | 41.0 / 9,460 | **9.0** / 8,391 (0 read) | **5.5** / 1,961 | 10.3 / 1,967 |
| G04, 2026-09-01 … 2026-09-30 | 40.8 / 9,150 | **9.5** / 8,373 (0 read) | **6.7** / 1,971 | 7.5 / 1,971 |

- **The date index removes the storage reads entirely** (9,460 read blocks → 0): with `shared_buffers=128MB` against a 1.78 GB table, the baseline re-reads the same heap pages from disk on every query, while the index probe visits ~8.4 k cached pages.
- **Date index: −76 % to −82 % on clipped periods** (median 90.2→16.3, 71.2→17.1, 41.0→9.0, 40.8→9.5). Full-span plans and block counts are unchanged.
- **Audience/date index: −84 % to −90 %** on clipped periods, but at the cost shown above (≈2.2× the blocks on full-span scopes). It is the faster interactive option and the slower full-span one.

The matched plans for the G04 one-month scope (`.ai/tmp/307/measure-narrow/{baseline,date-index}-s2.txt`), abridged to the scan node:

```
-- baseline: 40.841 ms
->  Index Scan using idx_aggregated_data_dashboard_graph_audience on aggregated_data
      Index Cond: ((dashboard_id = '…') AND (graph_id = '24247376-…') AND ((dims ->> 'audience'::text) = 'all 18+'::text))
      Filter: ((((dims ->> 'date'::text))::date >= '2026-09-01'::date) AND (((dims ->> 'date'::text))::date <= '2026-09-30'::date))
      Rows Removed by Filter: 20305
      Buffers: shared hit=1 read=9150

-- + ISO-text bounds + date index: 9.479 ms
->  Index Scan using idx_agg_date on aggregated_data
      Index Cond: ((dashboard_id = '…') AND (graph_id = '24247376-…') AND ((dims ->> 'date'::text) >= '2026-09-01'::text) AND ((dims ->> 'date'::text) <= '2026-09-30'::text))
      Filter: (((dims ->> 'audience'::text) = 'all 18+'::text) AND (((dims ->> 'date'::text))::date >= '2026-09-01'::date) AND (((dims ->> 'date'::text))::date <= '2026-09-30'::date))
      Rows Removed by Filter: 6999
      Buffers: shared hit=8373
```

The baseline visits the complete audience slice and rejects 20,305 rows after fetching their pages; the candidate seeks directly to the month's text range, and the original typed predicates remain in the plan as filters — which is exactly why the result cannot change.

**Parity** (`.ai/tmp/307/parity.json`): for all seven rewritten statements, the row count is identical and every value agrees **at 1e-6**; the raw text differs only in the last floating-point bits (e.g. `6608.651505270996` vs `6608.651505271013`), because float summation order is not associative and the plan can scan the same rows in a different order. The added ISO-text predicate is *implied* by the predicate it sits beside, so the row set cannot change; a malformed stored date still raises exactly as before.

**The coarsening candidate, measured for comparison** (`measure-plans.json`): the month-split weekly table holds **349,843 rows** (23.0 % of 1,523,149), 313.6 MB table + 2.5 MB index = **316 MB, 12.7 % of the daily 2.50 GB**, and the whole-window G04 read takes **17.5 ms / 2,592 blocks against 117.2 ms / 9,151 blocks** — **6.7× faster, 87 % less storage**. It is the *most* efficient read measured, and it is **not exact**: the same weekly rows return **identical** results for a whole-week window (2025-01-06 … 2026-09-27, 393 rows both sides, `identical: true`) and **different** results when the window is clipped by one day (`identical: false`, `.ai/tmp/307/parity.json`, `weekly.clipped_day_window`). That single measured pair is the empirical form of the §4 counterexample.

### 6.4 Method, cache state, and honest limits

- **Same data, same server, same limits.** Every arm reads the same scratch table in PostgreSQL 19.0 with `shared_buffers=128MB`, `work_mem=4MB`, `effective_cache_size=4GB`, `maintenance_work_mem=64MB`, `max_parallel_workers_per_gather=2`, inside the test-stack container (`cpus=1.0`, memory 1 GB). Arms differ only in the indexes and the SQL variant named per arm.
- **Samples.** One warm-up execution per arm is discarded, then three recorded samples; the reported value is the median of the three `EXPLAIN (ANALYZE)` `Execution Time` values, with the buffer counters of the same runs. Full plan text for every sample is in `.ai/tmp/307/measure/*.txt`, so any number here can be re-read rather than trusted.
- **Cache state.** Every sample is warm in 214's sense (shared-buffer misses, page-cache hits); the fingers of one arm warm the next. That is deliberate — 214 §1.3 established that a cold state cannot be produced on this host without restarting a stack, which this task forbids — but it means the numbers are **relative**, not absolute production latencies.
- **Scale.** 1,523,149 published rows against 7,112,420 at production scale (214 §1.1), i.e. 21.4 %. Latency is linear in the rows a plan touches, and every plan below reports its row counts, so the result transfers as a ratio; the absolute milliseconds do not.
- **Host contention.** No other stack was started and no upload ran during the recorded samples, but this host runs other containers (test-redis, buildx, a foreign service) and 214 measured a 4× wall-clock spread on identical bodies from contention alone. A ratio below ~1.3× should be read as "no difference".
- **Parity oracle.** The only in-repo source oracle, `tests/dashboard_packages/theiss_v2_value_oracle.py:1-19,1413`, states that it is a **historical fixture oracle** and explicitly reports current UUID chart ids and the nested `ProfileScatter` payload as unsupported; `test_theiss_v2_value_oracle.py:683` pins that it must not claim to be the `G-REAL-DATA` gate. It was therefore **not** used as a release gate here. Parity for the candidates is established structurally instead: the index arms execute the *identical* statement, and the predicate rewrite is compared row-for-row with the production statement (§6.3, `.ai/tmp/307/parity.json`). This is weaker than a full 11-chart oracle and is recorded as the main verification gap for task 308.
- **No published revision was read.** The production fixture lives in the main checkout's 13.6 GB volume, which this task was told not to open; the repository's `real-browser-7dd97ca0` replay carries chart payloads but no timings or row counts (audit §1.1), so it was used only to confirm chart shape, never as a numeric baseline.


## 7. The smallest exact candidate, and the tradeoffs

### 7.1 Recommended: an ISO-date index plus a redundant sargable predicate

**What it is**

1. One migration, `alembic/versions/…`: `CREATE INDEX idx_aggregated_data_dashboard_graph_date ON aggregated_data (dashboard_id, graph_id, (dims->>'date'));`
2. One change in `DashboardQueryRepository.row_conditions` (`dashboard_query_repo.py:386-397`): next to each existing date predicate, add the **implied** ISO-text bound (and, for `profile_year`, the `[Y-01-01, Y-12-31]` text range). The existing typed predicate and the existing `extract(year …)` predicate stay exactly as they are.

**Why it must be the text index, not a `::date` index.** PostgreSQL refuses `CREATE INDEX … (((dims->>'date')::date))` with *"functions in index expression must be marked IMMUTABLE"*: casting `text` to `date` depends on `DateStyle` and is `STABLE`. This was tried first and is the reason the candidate indexes `(dims->>'date')` as text and compares ISO text. The stored value is always `date.isoformat()` (`package_batch.py:939-942`), so text order is chronological order. The added predicate is implied by the one beside it, so it cannot change any result (§6.3 parity at 1e-6), and the original predicate still raises on a malformed stored value.

**Measured effect** (§6.3)

| | clipped period (interactive) | full span | storage | migration | republish | product ruling |
|---|---|---|---|---|---|---|
| date index + text bounds | **−76 % … −82 %**, 0 disk reads | identical plan and blocks | +11.8 MB (+1.65 %) here → ≈+55 MB at 7.1 M rows (extrapolated) | one index + one predicate; build 8.1 s here | **none** | **none** |
| audience/date index + text bounds | −84 % … −90 % | ≈2.2× blocks, no faster | +12.7 MB here | one index + one predicate; build 9.5 s | none | none |
| month-split weekly grain | n/a (not exact) | −85 % on whole-week windows (6.7×) | −87 % (2.50 GB → 0.32 GB) | schema + publisher + reader + re-import | **full re-import** | **yes** (§9) |
| collapse the 5 base graphs | unchanged | unchanged | −31.4 % rows | binding + publisher + backfill | **full re-import** | none, but no read benefit |

**The recommendation is the first row.** It is the only candidate that is exact, needs no republish and no product decision, and delivers the same order of magnitude on the path the user actually waits for as the coarsening candidate would on a full window (5–6× versus 6.7×). The audience/date variant is the faster interactive option and the slower full-span one; if the maintainer prefers it, it should be justified by the interactive-latency numbers, not by the full-span ones. With both indexes present the planner still chooses the composite (`.ai/tmp/307/measure-both.json`), so keeping the shipped audience index alongside it buys nothing.

### 7.2 Why the gain is confined to clipped periods (and why that is still the right target)

Each chart read touches, by definition, *every row of its audience slice inside its window* — the charts aggregate all brands and all segments. Indexing the date only removes rows when the window is smaller than the audience slice. With `shared_buffers=128MB` against a 1.78 GB relation the baseline also pays **disk reads** on every query (9,460 blocks), which the date index removes entirely (all 8.4 k–17.1 k of its blocks are cache hits). On a host whose `shared_buffers` holds the whole table the baseline's disk reads would disappear too and the wall-clock advantage would narrow; note also that the date-index variant touches *more* cached blocks than the baseline on a two-month scope (17,110 vs 9,151), so block count alone is not a proxy for its speed. This is stated so that 308 does not over-claim.

### 7.3 What it does not fix

The date index does not help the **options-only** discovery block (~6 s median in 214 §3.7): `option_vocabularies` filters by audience/category, and its `year` vocabulary is `extract(year …)` (`:1309-1317`), which the text index cannot serve. Any year-shaped expression built on `(dims->>'date')::date` is also ineligible for an index (the cast is `STABLE`); the sargable equivalent is a text range on `dims->>'date'` or an index on `substr(dims->>'date', 1, 4)`. Whether the options block improves is **not measured here** and is named as a follow-up rather than a claim.

## 8. Threshold recommendation and the threshold verdict

The task's gate names "the justified matched performance threshold" without a number (audit finding 307-D2). This report fixed one **before** measuring:

> **Candidate acceptance threshold (pre-registered).** For each representative scope, the candidate must beat the daily baseline on **median `EXPLAIN (ANALYZE)` execution time over at least three recorded samples after one warm-up**, under the same data, PostgreSQL version, container limits and cache state, by **≥ 50 %** on the *narrow* scopes **and must not regress any scope by more than 10 %**. A candidate may not buy that win by changing what any query returns.

It also pre-registered the narrow set as "the profile-year reads G05/G10 and the weekly G04 window". **That pre-registration was wrong**, and the measurement says so: a profile-year request carries the *global* date interval and filters by `extract(year …)` (`dashboard_query_service.py:1144-1162`, `dashboard_query_repo.py:395-396`), so it is a full-span read with a year filter, not a clipped one. Reporting that honestly matters more than the criterion:

| pre-registered narrow set (profile-year G05/G10, weekly G04) | result |
|---|---|
| G05 duration, full span + profile year 2026 | 118.8 → 129.0 ms, identical plan and blocks → **fails the ≥50 % clause** |
| G10 channel, full span + profile year 2026 | 79.9 → 81.1 ms, identical plan and blocks → **fails** |
| G04 weekly, 2025-01-01 … 2026-09-30 | 117.2 → 121.0 ms, identical plan and blocks → **fails** |

Because the pre-registered set turned out not to be narrow, the genuinely clipped scopes were measured as an additional arm (§6.3, second table): **−76 % to −82 %**, which passes the 50 % clause, with **no plan or block-count change on any full-span scope**, which passes the no-regression clause.

**Threshold verdict:** the candidate does not meet the *letter* of the pre-registered narrow-set wording and does meet the corrected one. Under the gate's own `go-with-changes` definition — "carry the tested exact candidate, revised files and **measurable thresholds** into task 308 before dispatch" — the revised threshold to carry forward is:

> **Adopted threshold for 308.** On a period clipped to ≤ 2 months the candidate must show, against the shipped read at the same scope: **(a) zero shared-block disk reads** (every page cache-served), **(b) ≥ 50 % lower median `EXPLAIN (ANALYZE)` execution time**, and **(c) at least as many result rows, unchanged at 1e-6**. On full-span scopes the plan and the shared-block count must be **identical** (timing may vary within ±10 %). A variant that reduces blocks further (the audience/date index does: 9,467 → 1,967) must additionally state its full-span block cost.

Justification: (a) and (b) are exactly what the recommended candidate achieves and what the baseline fails; (c) is the exactness clause. A pure block-count threshold would reject the date index, which touches *more* cached blocks on a two-month scope (17,110) than the baseline (9,151) while finishing 5.5× sooner — block count alone is the wrong metric here, and disk reads plus time are the right ones. The composite variant's 4.8× block reduction is recorded beside its 2.2× full-span cost, so 308 can choose deliberately rather than inherit it by accident.

## 9. Product decisions a coarsening candidate would require

Named exactly, because a contract change needs a decision-register ruling (task `out_of_scope`, `308` description):

1. **Selectable date endpoints.** Today the `period` control is an inclusive day interval bounded by the loaded dates (`01…spec.md:304`, `dashboard_query_repo.row_conditions`). A weekly store can only offer week-granular endpoints. The decision: *may the dashboard's period control accept (a) only whole ISO weeks, (b) ISO weeks plus month boundaries, or (c) keep exact days and therefore keep a daily base?* Option (c) is the only one that preserves the current specification.
2. **Comparison semantics for a partial current week.** G11 includes the current week and labels it partial (`01…spec.md:293`); G03 cuts YTD at a day (`comparable_ytd_totals:741-744`). A weekly store must either exclude the partial week (changing the chart's Y value) or serve the whole week (over-reporting). The decision: *which of these two, and is the beta/label change acceptable?*
3. **Coverage semantics.** `observed_date_count`/`observed_gaps` are day-level (`dashboard_query_service.py:2734`). The decision: *is week-level coverage acceptable in the chart metadata and the "Partial coverage" banner?*
4. **Period-warning precision.** `represented_dates_for_graph` is day-exact; a weekly store makes the Load/Cancel warning week-granular. The decision: *is a week-granular overlap warning acceptable?*
5. **APPEND granularity.** Replacing the metrics of an exact dims key is the published contract (`manager.py:750-768`); a weekly key turns a 2-day re-upload into a week overwrite. The decision: *must a partial-week upload be refused, or re-aggregated against stored daily data?* (Re-aggregation requires storing days again, which defeats the purpose.)

Each of these is a business-visible behaviour, not an implementation detail; 307 can recommend, but only the owner can rule.

## 10. Reproducibility

All scripts are in `.ai/tmp/307/`; all raw output is `.ai/tmp/307/**` (git-ignored).

| Step | Command |
|---|---|
| archive inventory + brand presence | `uv run --no-sync python .ai/tmp/307/scan_archives.py` → `archive-profile.json` |
| fact-level disjointness of chunks | `uv run --no-sync python .ai/tmp/307/overlap_check.py` |
| import manifest (paths, sizes, SHA-256) | `tests.dashboard_packages.theiss_sizing_cli.inventory_main([...7 files...])` → `import-manifest-draft.json`, `import-manifest-brief.json` |
| production preparation (5 runs; 2 clean, 1 timed with the CSV dump, 1 excluded) | `docker run … /app/.venv/bin/python /scratch307/prepare.py [--write-data]` → `prep-runs.jsonl`, `load/*.csv` |
| CSV line-ending normalisation for `COPY` | `uv run --no-sync python .ai/tmp/307/normalise_csv.py` |
| scratch DB + DDL + COPY + indexes | `uv run --no-sync python .ai/tmp/307/db_setup.py`, then `.ai/tmp/307/db_load.py` |
| production SQL capture | `uv run --no-sync python .ai/tmp/307/capture_queries.py` → `db/queries.json` |
| arm measurements | `uv run --no-sync python .ai/tmp/307/measure.py` → `measure/*.txt`, `measure-summary.json` |
| plan re-parse (scan types) | `uv run --no-sync python .ai/tmp/307/reparse.py` → `measure-plans.json` |
| clipped-period arms | `uv run --no-sync python .ai/tmp/307/narrow.py` → `measure-narrow/*.txt`, `measure-narrow.json` |
| both-indexes arm | `uv run --no-sync python .ai/tmp/307/combo.py` → `measure-both.json` |
| parity (rewrite + weekly) | `uv run --no-sync python .ai/tmp/307/parity_check.py` → `parity.json` |
| scratch-DB facts | `uv run --no-sync python .ai/tmp/307/stats.py` → `db-stats.json` |
| declared gate | `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py -q` → **66 passed in 13.64 s** |

Scratch database, for inspection: `docker exec mkobi-test-playful-cabin-0bd5150a-test-db-1 psql -U postgres -d research307`. It is disposable and carries no production data.

---

Signed: Researcher (DeepSeek V4.1 Flash), 2026-12-08, HEAD 46e4b4e0; evidence: `.\Makefile.ps1 test-select tests/dashboard_packages/test_theiss_preprocessing.py tests/dashboard_packages/test_dashboard_query_coverage.py -q` (66 passed in 13.64 s); `docker ps -a`; `docker system df -v`; `pl.scan_csv` inventory over `C:\py_dev\mkobi\data\tmp_uploads\theiss\data\*.csv.gz` (35 files, 3,421,233 rows, `archive-profile.json`); `overlap_check.py` (fact-level chunk disjointness); `theiss_sizing_cli` inventory manifest (7 members, 71,051,763 bytes, ordered-contents `af0b2d92…47ba`); `prepare.py` through `theiss_prepare_capacity.prepare_capacity` → `package_batch.prepare_batch` (5 runs, `prep-runs.jsonl`); `db_load.py` + `measure.py`/`narrow.py`/`combo.py`/`parity_check.py`/`reparse.py`/`stats.py` in PostgreSQL 19.0 (`EXPLAIN (ANALYZE, BUFFERS)` text, `measure/*.txt`, `measure-narrow/*.txt`, `measure-summary.json`, `measure-plans.json`, `measure-narrow.json`, `measure-both.json`, `parity.json`, `db-stats.json`); files read: `src/mkobi/dashboard_packages/theiss/{processing,charts}.json`, `theiss/preprocessing.py:252-327`, `src/mkobi/data/processing/package_batch.py:480,528,600,734,896,928`, `db/models/aggregated_data.py:42-73`, `db/repositories/{dashboard_query_repo.py:250,351,488,613,641,690,707,775,837,887,935,1097,1408,1580,1748,1833,aggregated_data_repo.py:141}`, `services/dashboard_query_service.py:516,1144,1177,2722`, `workers/ingestion_batch_worker.py:189,247`, `data/storage/manager.py:150,727,750`, `alembic/versions/{000000000000_initial_schema.py:216,000000000003_add_aggregate_audience_index.py:37}`, `.ai/research/214-theiss-dashboard-read-and-filter-baseline.md`, `.ai/problems/{01,04}`, `.ai/tmp/audit-307-311.md`. Read-only: no source, test, migration, doc, task or production-data file was modified **by this task** (other sessions' concurrent edits in this worktree were neither caused nor touched by it).
