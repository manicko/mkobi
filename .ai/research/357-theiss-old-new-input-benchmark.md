# 357 — Benchmark matched Theiss old and reduced inputs (Phase A)

- Repository: `C:\py_dev\mkobi\.worktrees\playful-tiger`
- Branch / revision: `worktree/mkobi-playful-tiger-6afbe07a`, HEAD **6116c757** (`6116c7574aeaaaf4352ffc7acdca4ec912cffb74`, committed 2026-12-10T17:35:27+01:00), tree clean except one untracked plan file that is not mine (`C1`)
- Task: `.ai/tasks/todo/357-benchmark-theiss-old-and-new-inputs.yaml`
- Governing plan: `.ai/plans/93-theiss-dashboard-rework-and-ingestion-observability.md` THF-12, §Reproduction lines 29–32, §Split rationale line 47
- Binding audit: `.ai/tmp/audit-342-343-357.md` §3, F-7, F-8, F-9, F-13, U-4, U-5
- Mode: **read-only for source and tests**; no Git mutation; scratch under `.ai/tmp/357/` (git-ignored, `.gitignore:273`)
- Round executed: **PHASE A and PHASE B** (Phase B on the exclusive shared-stack slot, 2026-12-10 18:00–18:09 UTC). See §14–§21 for Phase B; §0–§13 are the unchanged Phase A record.
- Evidence labels used in Phase B: **[M]** measured this round, **[D]** derived by arithmetic from a measurement, **[C]** read from source, **[I]** inferred, **[U]** unavailable.

---

## 0. Verdict in one paragraph

The measured input reduction is real but is **three different numbers**, and the one that governs user-visible work is the smallest: source rows **3.275371x**, eligible facts **2.429341x**, compressed bytes **10.289456x** — while the **published stored grain that the dashboard reads and Plotly renders shrinks only 1.782534x** (`1,399,013 → 784,845` rows over the 11 packaged charts). The reported "no visible improvement" is therefore quantitatively unsurprising for the read/render path, and the split-ratio story is further complicated by a **coverage** difference rather than pure pre-aggregation: on matched cells the old export carries only 1.14x the eligible facts of the new one, the new export has **47 dates the old set does not contain at all**, and the two arms disagree on the audience and category vocabularies (old has 7 audiences / 7 categories, new has 3 / 10). A PAIRED interleaved measurement (3 pairs) is still required to separate format from source mix and to price transfer, queue, prepare, publish, query and render separately; that measurement needs the exclusive shared-stack slot that task 342 currently owns, so Phase A pre-registers it and stops at file-level evidence.

---

## 1. Method, command index, artifacts

Every number in this report is produced by one of the commands below; each section names the command that produced its numbers. All commands run with the repository's own virtual environment (`.venv\Scripts\python.exe`, CPython 3.13.14) and `$env:PYTHONIOENCODING='utf-8'`.

| ID | Command | Output |
| --- | --- | --- |
| **C1** | `git rev-parse --short HEAD; git status --porcelain \| Measure-Object -Line; git branch --show-current; .venv\Scripts\python.exe --version` | revision / branch / clean-tree / interpreter |
| **C2** | `.venv\Scripts\python.exe .ai\tmp\357\build_manifest.py` | `manifest.json`, `date_index.json`, `cell_index.json` — per-file bytes/lines/rows/eligible/SHA-256/date range and totals |
| **C3** | `.venv\Scripts\python.exe .ai\tmp\357\probe_headers.py` + the header-uniformity one-liner in §3 | column count, column names, per-set header drift |
| **C4** | `.venv\Scripts\python.exe .ai\tmp\357\derive_facts.py` | `derived_facts.json` — every ratio in this report, computed only from measured artifacts |
| **C5** | `.venv\Scripts\python.exe .ai\tmp\357\build_slices.py` | `slice_manifest.json` + `slices/{date,cell}_{old,new}.csv.gz` |
| **C6** | `.venv\Scripts\python.exe .ai\tmp\357\build_ladder.py` | `ladder_manifest.json` + `slices/ladder_date_{old,new}.csv.gz` |
| **C7** | `.venv\Scripts\python.exe .ai\tmp\357\run_probe.py [date\|cell\|ladder_date]` | `probe_results.json` — production-path capacity probe over the slices |
| **C8** | `.venv\Scripts\python.exe .ai\tmp\357\run_probe_full.py old new` | `probe_full_results.json` — the same probe over the **full** corpora |
| **C9** | `.venv\Scripts\python.exe .ai\tmp\357\grain_cardinality.py` | `grain_cardinality.json` — published-grain distinct-key counts, both arms |
| **C10** | `.venv\Scripts\python.exe .ai\tmp\357\dimension_overlap.py` | `dimension_overlap.json` — dimension vocabularies and cell overlap |
| **C11** | `.venv\Scripts\python.exe .ai\tmp\357\channel_derivation.py` | raw `tvCompanyName` vs derived `channel` |
| **C12** | `docker images --format '…'; docker image inspect <ref> --format '{{.Id}} {{.Created}}'; docker ps --format '{{.Names}} {{.Status}}'` | image identity, build time, running containers |

Parsing rule used everywhere: the production reader shape (Polars, `separator=";"`, header row, all columns `Utf8`, `infer_schema=False`, UTF-8 with BOM tolerated) for counts and aggregates; raw bytes were preserved only when emitting slice members. **A naive `split(";")` is wrong on this data** — quoted fields contain `;` (266 of the first 2,000 lines of `_1`; `diagnose_parse.py`), which misaligns the trailing columns; on the 8-date slice that cut the eligible count roughly in half (7,337 naive vs 14,197 Polars). Every count in this report is either Polars-based or CSV-module-based.

Environment facts (C1, C12): Python 3.13.14, Polars 2.2.0, Docker server reachable. **A foreign test stack was already running** (`mkobi-test-quick-star-65844d62-test-db-1`, `…-test-redis-1`, up 12 minutes) plus `buildx_buildkit_default` and an an unrelated foreign service. Per the slot rule I did not touch it and did not measure against it.

---

## 2. Manifests and the three ratios (F-7, F-9)

`C2` authored the first machine-readable manifest of both sets (F-9: none existed; only `_18`/`_19` of the old set had recorded hashes). Per-file rows are in `.ai/tmp/357/manifest.json` (35 + 11 entries with `sha256`, `bytes_compressed`, `bytes_expanded`, `lines_including_header`, `rows`, `eligible_rows`, `columns`, `date_min`, `date_max`). Totals:

| Descriptor | `data_old` | `data` | Ratio | Meaning |
| --- | --- | --- | --- | --- |
| Files | 35 | 11 | **3.181818x** | member/transport shape |
| Compressed bytes | 352,112,434 | 34,220,706 | **10.289456x** | transport + disk |
| Expanded bytes | 4,212,736,734 | 451,412,832 | **9.332337x** | decompression work |
| Lines incl. header | 3,421,268 | 1,044,544 | 3.275371x | — |
| Parsed logical rows | **3,421,233** | **1,044,533** | **3.275371x** | parsing work |
| Eligible rows (`Competitor == yes`) | **2,152,877** | **886,198** | **2.429341x** | ingestion/aggregation work |
| Excluded rows | 1,268,356 | 158,335 | 8.010585x | — |
| Eligible share of rows | 62.9269 % | 84.8416 % | — | the new export is pre-filtered toward eligible |
| Distinct `researchDate` | 1,023 | 1,070 | — | — |
| Date range | 2024-01-01 … 2026-10-19 | 2024-01-01 … 2026-12-05 | — | — |

(`C2`, `C4`; ratios rounded to 6 dp.)

**Independent corroboration of the method.** The old-set numbers are not new claims and they reproduce exactly: `3,421,233 / 2,152,877 / 1,268,356` matches `.ai/plans/codex/76-theiss-development-import-limits.md:135` to the row, and `2,152,877` eligible is recorded independently in `.ai/research/311-theiss-series-color-collisions.md:32,140`. The **new-set counts are recorded nowhere in the repository** — this measurement is the only source, which is why the manifest is authored rather than cited.

### 2.1 Retiring the "4M to 1M" example

The task's illustrative "old 4M to new 1M" is wrong in every descriptor and must not size the workload. Pre-registered replacement — three descriptors, three different questions:

1. **Parsing descriptor — 3.275371 rows.** Selects how long the CSV decode takes. Governs `scan_members`/`prepare`.
2. **Ingestion-work descriptor — 2.429341 eligible facts.** Selects how much aggregation work exists. **This is the descriptor that selects the matched slices**, because it is the only one that equals the number of facts the packaged reduction consumes (`processing.json:27-28`, `eligibility_value = "yes"`).
3. **Transport/disk descriptor — 10.289456 compressed bytes (9.332337 expanded).** Selects transfer and disk cost. It is *not* a proxy for processing work; the compression ratio itself differs between the arms (4.212 GB/352 MB = 11.96x old vs 451 MB/34 MB = 13.19x new), so compressed and expanded byte ratios differ (10.29 vs 9.33).

**A fourth descriptor is required and is missing from the task text: the published-grain descriptor, 1.782534x** — §5. It is the one that governs query and render, i.e. exactly the half of the user report ("no visible … rendering speedup") that the input ratios cannot address.

### 2.2 The date trap: 2.429341 is not reachable by date matching

`C2`'s `date_index.json` gives the per-date eligible counts:

- The new set contains **every one of the 1,023 old dates** (intersection 1,023; `old_dates_missing_from_new = 0`). The audit's claim is confirmed independently.
- The new set has **47 extra dates**, `2026-10-20 … 2026-12-05`, carrying **47,811 eligible rows** that no old input can mirror.
- Therefore the **shared-universe eligible ratio is 2,152,877 / 838,387 = 2.567880**, not 2.429341. The global 2.429341 is a whole-file descriptor that includes the 47 unmatched new dates; a date-matched slice can only reproduce **2.567880**.

Which is why the slice target in §6 is 2.56788, and why any report that quotes 2.43 as the expected matched-slice ratio is wrong by 5.7 %.

Per-date ratios are not stationary (`analyze_dates.py`, derived from `date_index.json`): per-date eligible ratio min 1.080, p10 1.929, median 2.810, p90 3.739, max 9.273; monthly medians swing between 1.72 (2025-09) and 3.73 (2024-06). **A 3–5 date slice can therefore be made to produce almost any ratio between ~1.7 and ~3.7 by date choice alone.** That is the single largest slice-selection hazard and is why the selection rule in §6 is pre-registered, stride-based and published in full rather than hand-picked.

---

## 3. Columns, `tvCompanyName` and `source_channel` (AC1, second half)

`C3` and the header-uniformity scan (`gzip` header read over all 46 archives):

- **Exactly one distinct header per set.** `data_old`: 38 columns; `data`: 22 columns. No intra-set header drift.
- **Old-only columns (16):** `adPositionId`, `adPrimeTimeStatusId`, `adId`, `adNotes`, `adFirstIssueDate`, `programName`, `programCategoryName`, `programCategoryShortName`, `programTypeName`, `breaksAdCount`, `adName`, `articleList2Name`, `articleList3Name`, `articleList4Name_duplicated_0`, `modelListName`, `subbrandName_clean`.
- **New-only columns: none** — the new header is a strict 22-column subset of the old 38. Every field the packaged definition consumes is still present.
- `tvCompanyName` is a **raw input column in both** archives (old index 21, new index 11).
- `source_channel` appears in **neither** raw header. It is derived: `processing.json:22` `{"source":"tvCompanyName","field":"source_channel","parser":"text"}`, and `channel` is further derived as the text before the first `" ("`. `source_channel` is **not** in the stored grain: `processing.json:26` `base_grain = ["date","audience","category","advertiser","brand"]`; only G10 (`channel-mix`) groups on the derived `channel`.
- `C11`: over eligible rows, **42 distinct raw `tvCompanyName` values collapse to 33 derived `channel` values in both arms**, and the derivation rewrites **every** eligible row (2,152,877 / 886,198) because every value carries a `" (…)"` suffix (`'ТВ-3 (СЕТЕВОЕ ВЕЩАНИЕ)' → 'ТВ-3'`).

Consequence for wording: an "old vs new grouping" comparison here is a **`tvCompanyName`-vs-derived-`channel`** comparison, never a raw-column comparison. The old archive does not contain a `source_channel` column at all.

---

## 4. What the reader actually renders: the published-grain descriptor

This section is where the user-visible half of THF-12 lives, and it is the most consequential Phase A finding.

`C9` counts distinct stored-grain keys over **eligible rows only** (what the reduction groups), mapping raw columns to canonical fields exactly as `processing.json` declares and deriving `channel` as `preprocessing.py` does.

| Chart grain | old | new | Ratio |
| --- | --- | --- | --- |
| base `date,audience,category,advertiser,brand` (G01–G04, G11) | 64,638 | 35,832 | 1.803918x |
| G05 duration-mix | 99,463 | 55,272 | 1.799529x |
| G06 ad-type-mix | 77,217 | 41,823 | 1.846268x |
| G07 distribution-mix | 78,561 | 43,986 | 1.786047x |
| G08 prime-mix | 120,211 | 65,496 | 1.835473x |
| G09 position-mix | 234,549 | 129,216 | 1.815169x |
| G10 channel-mix | 465,822 | 269,892 | 1.725957x |
| **Total over the 11 packaged charts** | **1,399,013** | **784,845** | **1.782534x** |

**Cross-check that resolves an apparent contradiction (measured, twice).** The docstring of `tests/dashboard_packages/test_theiss_grain_parity.py:26-29` records `base grain 557,557 → 64,638 … total 7,112,420 → 1,399,013`. `C9` reproduces the **right-hand column exactly** (64,638 / 1,399,013). The left-hand column is not a whole-corpus figure for this archive either: `557,557` is exactly the distinct count of `base_grain + raw tvCompanyName` over eligible rows (measured directly: `557557`), i.e. the **pre-drop stored grain that still carried `source_channel`**. Summing the eleven pre-drop grains the same way gives 7,112,420 (5 × 557,557 + 714,924 + 565,418 + 604,940 + 815,549 + 1,066,247 + 557,557 = 7,112,420, arithmetic on the docstring's own figures). So the docstring is internally correct; it compares **grain definitions on one archive**, not old archive vs new archive. Anyone reading it as "the old/new input reduction" would overstate the reduction by 5x.

**End-to-end production-path confirmation.** `C8` ran the read-only capacity probe (`tests/dashboard_packages/theiss_measure_sources.measure_sources` — the same `CSVLoader.checked_scan`, packaged preprocessor, `checked_batches` and the `package_batch` grouped reduction the worker uses; no DB, no queue, no network) over **all 46 archives**:

| | old | new | Ratio |
| --- | --- | --- | --- |
| Members | 35 | 11 | 3.18 |
| Source rows | 3,421,233 | 1,044,533 | 3.275371 |
| Eligible rows | 2,152,877 | 886,198 | 2.429341 |
| Expanded bytes | 4,212,736,734 | 451,412,832 | 9.332337 |
| Aggregate rows (per-member sum) | 1,420,218 | 792,832 | 1.791347 |
| Aggregate frame bytes | 205,960,803 | 111,288,062 | 1.850700 |
| Stage `measure_members` (s) | 11.78 | 1.97 | 5.988059 |
| Stage `scan_members` (s) | 11.80 | 2.53 | 4.662995 |
| Stage `prepare` (s) | 18.77 | 5.93 | 3.166424 |
| Stage `reduce` (s) | 24.53 | 10.86 | 2.257691 |
| Stage `copy_members` (s) | 0.32 | 0.15 | 2.114445 |
| Elapsed (s) | 67.20 | 21.44 | 3.133933 |
| CPU (s) | 141.14 | 39.45 | 3.577 |

The probe's per-member aggregate sum exceeds `C9`'s global distinct count by 1.5 % (old) and 1.0 % (new) because a key can repeat across member boundaries — the same overcount a real per-member publication suffers. `C9` is the authoritative published cardinality; `C8` is the authoritative *cost* of producing it.

**Reading of these numbers (derived, not yet a verdict):**

- Parsing/preparation CPU scales with **rows** (prepare 3.17x ≈ row ratio 3.28x; elapsed 3.13x). On a pure-CPU pipeline the new inputs are genuinely ~3.1x cheaper. *What the database, the queue, the HTTP transport and the browser add — or fail to remove — is unknown until Phase B.*
- Everything downstream of publication scales with **published rows**, i.e. 1.78x, not 3.28x and not 10.29x. A user who reads "several times fewer rows" and expects "several times faster charts" is comparing the input ratio with the output ratio.
- `measure_members` (5.99x, driven by decompressing 9.33x fewer expanded bytes) is the stage that benefits most from the smaller export; `reduce` (2.26x) benefits least.

**A production-budget interaction worth recording.** `package_batch._Budget.charge_rows` (`src/mkobi/data/processing/package_batch.py:101-108`) refuses a batch whose cumulative aggregate rows exceed the **admitted** `max_aggregate_rows`. The development default is `250_000` (`src/mkobi/config.py:1471-1483`; `.env` leaves it unset). Both full corpora exceed it (1,420,218 and 792,832 aggregate rows, `C8`). The approved large-import overlay raises it to `20_000_000` (`docker/docker-compose.b07.override.yml:45,81`) — derived from real run 141. **Therefore: a full-archive upload cannot complete on the base development envelope; it refuses with `FILE_TOO_LARGE: Managed aggregate row budget exceeded`.** This is *derived* (config values + measured aggregate rows; not executed against a stack) and belongs in Phase B as a cheap confirmation, not in the slice campaign. The slices in §6 are far below every budget and need no override.

---

## 5. Slice design (AC1: cardinalities, selection, file effects, parity limits)

### 5.1 Pre-registered selection rule R1

> **R1.** Universe = the 1,023 `researchDate` values present in **both** sets (asserted in code: an old date missing from new aborts the build). Candidate = `sorted(shared)[::k]` for `k ∈ [20, 400]`. Budget = old parsed rows ≤ 30,000 **and** new parsed rows ≤ 15,000. Objective = `|eligible_ratio − 2.56788|`, where 2.56788 is the measured shared-universe eligible ratio (§2.2). Tie-break = when two candidates are within 0.001 of the best objective, keep the **larger** sample, because coverage dominates a 0.1 % ratio difference. The **entire candidate table is published** in `slice_manifest.json` (`candidate_table_in_budget`, 300+ rows) so the choice is auditable rather than tuned in private.

R1 selects **k = 144 → 8 dates** — three in 2024, three in 2025, two in 2026:

`2024-01-01, 2024-05-24, 2024-10-15, 2025-03-08, 2025-07-30, 2025-12-21, 2026-05-14, 2026-10-05`

Stratification is temporal by construction (stride over the sorted 1,023-date universe), which is what makes the sample defensible against the strong seasonality in §2.2: no month is deliberately included or excluded, and the achieved ratio lands on target by aggregate volume, not by picking low-ratio months.

### 5.2 Two variants: the benchmark arm and the same-source control

`C5` emits two matched variants from those dates:

| Variant | Definition | old rows | old eligible | new rows | new eligible | eligible ratio | row ratio | byte ratio |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`date`** (primary) | every row whose `researchDate` is selected | 22,750 | 14,197 | 6,575 | 5,529 | **2.567734** (−0.0065 % vs target) | 3.460076 | 8.943818 |
| **`cell`** (control) | additionally the `(date, category, audience)` cell must carry eligible rows in **both** arms | 8,387 | 6,083 | 5,826 | 5,328 | **1.141704** | 1.439581 | 3.110258 |

The `cell` variant is the **same-source regrouping control** AC3 asks for: it holds `date × category × audience` fixed, so any residual elapsed difference cannot be attributed to content. Its result is the headline confounder: **inside identical cells the old arm has only 14 % more eligible facts than the new arm** (6,083 vs 5,328), while the same cells produce **more** published base keys in the new arm (222 vs 189, `C7`). The 2.57x date-matched ratio is therefore mostly carried by cells the new export does not contain at all.

### 5.3 Cardinalities, hashes, file effects

Artifacts (deterministic: `gzip` with `mtime=0`, empty stored filename, level 6; rows keep their original raw bytes and column order; header verbatim):

| Member | Bytes | Rows | Eligible | Columns | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `slices/date_old.csv.gz` | 1,999,471 | 22,750 | 14,197 | 38 | `7e63aedf6d3ed1bc18d34036342d6da18538abbafae4fdbfc5d2c5cf7e91274f` |
| `slices/date_new.csv.gz` | 223,559 | 6,575 | 5,529 | 22 | `35ff7582fd9a4f487fd972dd5c69feef9455d3e6b2de21a0209b0b4ee934d4f8` |
| `slices/cell_old.csv.gz` | 553,797 | 8,387 | 6,083 | 38 | `663c83d9614408fe4fce7cdb29dddf2bb88bbe02e8d2446344b2d114a10ea430` |
| `slices/cell_new.csv.gz` | 178,055 | 5,826 | 5,328 | 22 | `806480d13d773ed4318c062288a3b161564abe3754695ff7120e7689c4d9200b` |
| `slices/ladder_date_old.csv.gz` (secondary, k=64) | 4,305,167 | 48,203 | 31,135 | 38 | `48c175edf3820518e612a2153835dd0128a554fab34fb47079e2f63e1508adee` |
| `slices/ladder_date_new.csv.gz` (secondary, k=64) | 481,098 | 14,287 | 12,064 | 22 | `f47f3bb3b18965c8c0a6ebb8ba149b87d316bf70d6b80d132aa14233ceeac707` |

**File effects** (`C5` `file_effects`): the 8 selected dates draw rows from **16 of the 35** old archives and **9 of the 11** new archives; both arms are published as **one member file each**, so the transport comparison holds member count constant at 1. The archives themselves have 35 vs 11 members — the slice deliberately does not reproduce that difference, because member count changes per-member admission overhead independently of content.

**Budget fit (measured, not assumed):** the old `date` member expands to **27,727,351 bytes** and the new one to **2,850,701 bytes** (`C7`), both far under the development `max_total_expanded_bytes = 100 MiB`; aggregate rows are 9,464 / 5,109, far under `max_aggregate_rows = 250,000`. **No production setting has to be changed to run the benchmark** — a deliberate property, because an override would make the environment non-standard.

**Ladder point (secondary, k = 64, 16 dates):** eligible ratio 2.580819, row ratio 3.373906; probe aggregate rows 19,936 / 10,443 = 1.909x; elapsed 0.76 s / 0.17 s (`C6`, `C7`). Elapsed per row is 18.5 µs (old, S1) → 15.8 µs (old, S2) and 16.7 µs (new, S1) → 11.9 µs (new, S2): roughly stable, no superlinearity, and the published-grain ratio converges toward the whole-corpus 1.78x (1.852 → 1.909 → 1.783). The ladder exists so that a single-point elapsed difference cannot be mistaken for a scaling law.

### 5.4 Functional parity limits of the slice — what it can and cannot represent

The slice **can** represent:

- matched-date ingestion cost per eligible fact across the whole 2024-01-01 … 2026-10-05 span;
- per-member parse/prepare/aggregate cost at a realistic fact density (32 old / 23 new eligible facts per published base key, `C7`);
- publication cardinality and query/render payload at a size that fits 3+ interleaved trials;
- the same-source control (the `cell` variant) for format-vs-mix attribution.

The slice **cannot** represent:

- **member-count overhead** (1 member vs 35/11) — admission, per-member scan and per-member temp I/O;
- **queue/lease behaviour at scale** (the heartbeats, leases and 2,400 s deadline in the approved envelope only matter for a long batch);
- **the 47 new-only dates** (2026-10-20 … 2026-12-05) and therefore the whole-file ratio 2.429341;
- **cells only one arm possesses** (140 old-only vs 9 new-only cells across the 8 dates, `C5`), i.e. exactly the coverage difference that carries most of the 2.57x;
- **the dropped-audience / added-category vocabulary** (§5.5);
- **disk growth and vacuum effects** of a 1.4M-row publication.

### 5.5 The vocabulary difference (quantified, `C10`)

| Dimension | old (all rows) | new (all rows) | intersection | old-only | new-only |
| --- | --- | --- | --- | --- | --- |
| `targetAudience` | 7 | 3 | 3 | **4** (`W 30-50 BC`, `W 35+ BC`, `W 50+ BC`, `W 55+`) | 0 |
| `articleLevel4Name_clean` | 7 | 10 | 7 | 0 | **3** (`ЗУБНЫЕ ЩЕТКИ`, `ЗУБНЫЕ ЩЕТКИ ДЛЯ ДЕТЕЙ`, `ЭЛИКСИРЫ И ОПОЛАСКИВАТЕЛИ ДЛЯ ПОЛОСТИ РТА`) |
| `advertiserName_clean` | 57 | 58 | 57 | 0 | 1 |
| `brandName_clean` | 78 | 82 | 75 | 3 | 7 |
| `tvCompanyName` | 43 | 43 | 43 | 0 | 0 |

On the 8 selected dates: old 245 cells, new 114 cells, intersection **105**, old-only **140**, new-only **9**. The new export is not a strict coarsening of the old one: it drops four audience values, adds three categories, and reshapes brand spellings. Any old-vs-new timing difference that survives the `cell` control cannot be explained by this, and any difference that disappears under it must be attributed to it.

---

## 6. Environment pin and paired-trial pre-registration (AC2)

### 6.1 Pin

| Item | Value | Source |
| --- | --- | --- |
| Revision | HEAD `6116c757`, branch `worktree/mkobi-playful-tiger-6afbe07a`, tree clean | `C1` |
| Images (worktree-scoped tags) | `mkobi/app:local-mkobi-playful-tiger-6afbe07a` `sha256:95c3b218e4b7db13fadfbad27a2b259d886b8729e850765f952fdacc6d71fc5b`; `mkobi/rq-worker:local-mkobi-playful-tiger-6afbe07a` `sha256:650b02bb453ae0df6ed4728098928289ed24d909452cf2db01b16b6652360792`; `mkobi/migrate:local-mkobi-playful-tiger-6afbe07a` `sha256:b37c68bff3d938208f1d053fce01e22c17129a83f7af46c2b0d902fab53a0c51`; `mkobi-playful-tiger-6afbe07a-frontend:latest` `sha256:a79de73290799255a9e4c2de356024f687c68f75fea8699ce355f3ec45d8fe60` | `C12` |
| Image build evidence | created `2026-12-10T17:06:29Z` (app/migrate/worker), `17:06:01Z` (frontend), i.e. **after** the HEAD commit `16:35:27Z`; images carry **no revision label** (`Config.Labels` holds only `com.docker.compose.*`) | `C12` |
| Image identity rule | no `org.opencontainers.image.revision` label exists, so identity = tag + image ID + HEAD + clean tree; **rebuild and re-pin if any of the four changes** | `C12` |
| Container CPU/memory | app 1.0 CPU / 1 GiB; **rq-worker 0.5 CPU / 512 MiB**; db 1.0 CPU / 1 GiB; redis 0.5 CPU / 256 MiB (`.env` leaves `WORKER_CPUS`/`WORKER_MEMORY_BYTES` commented, so defaults apply) | `docker/docker-compose.yml:73-81,364-370,569-577`, `docker/docker-compose.test.yml:60-66,96-102` |
| Managed-batch settings | defaults: `max_members 64`, member compressed 100 MiB, total compressed 512 MiB, member expanded 100 MiB, total expanded 100 MiB, intermediate 128 MiB, `max_aggregate_rows 250_000`, `chunk_rows 2_000`, `job_timeout_seconds 900` | `src/mkobi/config.py:1382-1501` |
| Approved large-import frame (not used for the primary campaign) | app/worker limits 4.0 CPU / 5 GiB, db 2.0 CPU / 2 GiB, `max_aggregate_rows 20_000_000`, member expanded 256 MiB, total expanded 5 GiB, `job_timeout_seconds 2400`; historical anchor: run 141 finalize→completion **2,078.91 s** (541.38 s preparation) | `docker/docker-compose.b07.override.yml:39-55,61-86,106-113` |
| Cache state | fresh disposable project: empty Redis, migrated empty DB, publication generation 1, no prior batches, no prior dashboard for the fixture | design |
| Test order | one upload/publication **at a time**; no second batch created until the previous is terminal; the smoke gate runs after the campaign, not during it | design |
| Concurrency | exclusive shared-stack slot (plan 93 line 32); no other upload, publication or measurement in flight | plan |

Why the **default** envelope rather than the approved B07 overlay: the slices need no override (§5.3), the user reports the symptom on a development-like stack, and `.\Makefile.ps1 up` composes only `docker-compose.yml` + `docker-compose.override.yml` (`Makefile.ps1:200-203`) — using B07 would require a bespoke compose invocation outside the standard target and would change the comparison basis. The 0.5-CPU worker is recorded as an explicit confounder: **ingest wall time in this campaign is a half-core number and must never be quoted as the operator's throughput.**

### 6.2 Three paired, interleaved trials

| Pair | Order | Arm A | Arm B | Notes |
| --- | --- | --- | --- | --- |
| 1 | fixed | `date_old` | `date_new` | cold stack: image pull cached, containers just healthy; pair 1 discarded from ratios if container start-up is observed inside the window (recorded either way) |
| 2 | fixed | `date_old` | `date_new` | — |
| 3 | fixed | `date_old` | `date_new` | — |
| 4–6 (if time remains) | **reversed** | `date_new` | `date_old` | order reversal guards against monotonic drift (cache warming, vacuum, JIT, page cache) |

Per pair, per arm: create owned dashboard (package `theiss`, disposable name) → `create_batch` with **one** `.csv.gz` member → `upload_member` → `finalize` → poll to terminal → `query_generation(chart_ids=None)` → browser render → `clear` and delete the dashboard. Creating the dashboard outside the measured window keeps package-apply cost out of the ingest numbers; it is recorded once.

Trials 4–6 are pre-registered as **conditional**: they run only if pairs 1–3 complete inside the slot. The campaign itself is expected to be short (the old member is 2.0 MB / 22,750 rows and the offline production-path probe completed it in 0.42 s wall, `C7`), so the realistic risk is *slot availability and stack start-up*, not transfer volume — which is also why more than three pairs are affordable if the slot allows.

### 6.3 What is measured, and from which signal

| # | Stage | Signal (existing) | Exact capture |
| --- | --- | --- | --- |
| 1 | client transfer | harness wall clock + server `duration_ms` | `perf_counter()` around `BatchApi.upload_member`; server record for route `/api/v1/dashboards/{dashboard_id}/ingestion-batches/{batch_id}/members/{member_id}` (`request_duration.py:70-90`, 3-dp `duration_ms`) |
| 2 | queue | batch timestamps + observed status | `finalize` response time → first observed `preparing` in `GET …/{batch_id}` polled at 0.25 s (`PollBudget`); cross-check `created_at`/`updated_at` from the same payload |
| 3 | prepare | observed status | first `preparing` → first `publishing` (same poll); if `publishing` is skipped, `preparing` → terminal |
| 4 | aggregate + publish | observed status + terminal timestamps | first `publishing` → terminal `completed`; `finished_at` from the terminal status payload |
| 5 | query response | harness wall clock + server `duration_ms` + payload size | `perf_counter()` around `query_generation(chart_ids=None)`; `len(response.content)`; server record for `/api/v1/dashboards/{dashboard_id}/package-query` |
| 6 | client figure / Plotly | **no production signal** | browser evidence per `docs/99-reference/browser-evidence-guide.md`: `performance.getEntriesByType('resource')` for the package-query POST, then response-arrival → `plotly_afterplot` per chart card |
| 7 | total batch | `created_at` → `finished_at` | terminal `GET …/{batch_id}` payload |

Recorded alongside every trial: `BatchCounts` (`source_rows`, `eligible_rows`, `excluded_rows`, `aggregate_rows`, validator `eligible + excluded == source`), per-member `compressed_bytes`/`expanded_bytes`/`intermediate_bytes`, the admission's `accepted_execution_policy`, the published revision/generation, the overlap report level (must be `none` on a fresh dashboard — a `key_overlap` would insert an `awaiting_confirmation` user wait and must be recorded, never glossed over), and the response payload byte count.

**Analysis rule (pre-registered):** compute the old/new ratio **per pair** and report the median of the three pair-ratios with min/max; do **not** divide one arm's median by the other's (that discards pairing). Report absolute values per stage as well, so a reader can see whether a stage is dominated by fixed cost.

**Shortfall rule (pre-registered, AC2 allows it).** If fewer than three pairs complete, report: how many completed, why the rest did not (slot, stack, refusal, timeout), and degrade the claim explicitly — **2 pairs → direction only, no magnitude claim**; **1 pair → descriptive only, no comparison claim**; **0 pairs → no Phase B statement at all, and the report says the campaign did not run**. With n = 3 pairs there is no meaningful confidence interval; conclusions will be phrased as "consistent direction in k/3 pairs" with the observed range, never as a point estimate.

---

## 7. Instrumentation plan (F-8, F-13)

**Existing signals, used as-is (preferred):**

- `duration_ms` per HTTP request (`src/mkobi/core/request_duration.py:41-53,70-90`; one structured record per request, route template only, 3-decimal ms). Covers stages 1 and 5 server-side.
- Batch row timestamps and lifecycle: `created_at`, `updated_at` (rewritten with `clock_timestamp()` on every transition, `db/repositories/ingestion_batch_repo.py:143-159`), `finished_at`, `admission_deadline`; status vocabulary `admitting → queued → preparing → awaiting_confirmation → publishing → completed` (`src/mkobi/models/enums.py:635-647`). Covers stages 2–4 and 7 **to the poll interval**, because only the *current* `updated_at` survives (no transition history is retained).
- `BatchCounts` + per-member byte counters (`src/mkobi/db/models/ingestion_batch.py:143-149`) for cardinality and payload justification.
- Test-only stage wrappers `tests/dashboard_packages/pipeline_evidence.py` (`install`/`uninstall`, one `perf_counter` + `thread_time` per span) with the stage names already in use — `measure_members`, `copy_members`, `scan_members`, `prepare`, `reduce`, `publish` — as exercised by `tests/dashboard_packages/theiss_measure_sources.py:648-654`. **In-process only**: they cannot instrument the worker container, so in Phase B they are used only if a trial is replayed in-process as a cross-check.

**Signals that do not exist (F-8 confirmed):**

- `prepare_batch` (`src/mkobi/data/processing/package_batch.py:769`) and `publish_prepared` (`src/mkobi/workers/ingestion_batch_worker.py:378`) contain **no logging at all** (the worker's only `logger` calls in that file are warnings, lines 573/722/759/809/829). There is no stage timing and no stage boundary in the log.
- `Rehearsal`, `Publication`, `LoadedOverlap`, `ClearedData` (`theiss_v2_managed_batch_rehearsal.py:548-679`) carry statuses, counts and revisions — **no durations**.
- `convertManagedV2Figure` (`frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts:2207-2218`) has no timing, and there is no `performance.now`/`console.time` anywhere under `frontend/src/features/dashboards`.

**Therefore the plan is:**

1. **Server phases** from observed status transitions (§6.3) — no code change, poll-interval precision, adequate because the expected stages are seconds, not milliseconds.
2. **CPU attribution** from the offline production-path probe (`C7`/`C8`) on the *same slice files* and the *same revision*: it produces the `prepare`/`reduce` split the stack cannot, and it is deterministic. Its timings are a **different host and no container limit**, so it is reported as the shape of the split, never as the stack's magnitude.
3. **Client render** via browser evidence only. Because the app image serves the built SPA (`docker/Dockerfile:253-263`) the disposable project's single published port can serve the browser; if that check fails at slot time, fall back to the dev stack's Vite origin (`.\Makefile.ps1 up`, :5173) and record which one was used.
4. **Optional instrumentation (explicitly optional, and not implemented by this task):** a `duration_ms`-style record at the `prepare_batch` / `publish_prepared` boundaries and a per-request timing in `managedDashboardApi.ts` would remove the poll-interval uncertainty. **Any such change is out of scope for 357** and must be labelled optional in whatever task owns it.
5. **F-13 respected:** nothing is instrumented in `managedChartV2Figure.ts`. Plan 93 line 38 serializes that file across `347 → 356`; 357 measures it from the outside (browser) or not at all. A pure-function timing of `convertManagedV2Figure` (a Vitest-side harness under `.ai/tmp/357/`, if used) reads the module without editing it.

---

## 8. Harness gaps (U-5) — confirmed, and where the fix belongs

**U-5 is CONFIRMED, and it is a hard refusal, not a silent mismatch.** Three independent gates:

1. **Declaration.** `BatchApi.create_batch` hardcodes `{"filename": name, "extension": "csv"}` (`tests/dashboard_packages/theiss_v2_managed_batch_rehearsal.py:234-243`).
2. **Contract.** `BatchInput.supported_input` requires `filename.lower().endswith("." + extension)` (`src/mkobi/models/ingestion_batch.py:823-834`). For `name = "date_old.csv.gz"` and `extension = "csv"`, `"date_old.csv.gz".endswith(".csv")` is **False** → a request-validation refusal at batch creation, before any byte is uploaded (the refusal is certain from the validator; the exact status code, 422-style validation error, was not executed against a stack). The only way to pass this gate with a `.csv.gz` file is to declare `extension: "csv.gz"` (`FileExtensionEnum.CSV_GZ`; both kinds are admissible, `MANAGED_BATCH_EXTENSIONS`, `models/ingestion_batch.py:40-43`).
3. **Content.** At member upload the service derives `expected` from the stored reference and compares it with the content-derived MIME verdict: `expected = CSV_GZ if reference.endswith(".csv.gz") else CSV`, then `if detected.extension != expected: 415` (`src/mkobi/services/ingestion_batch_service.py:698-721`). The declared kind, the stored name and the actual bytes must therefore all agree. (`detected` comes from file content — `validate_file` ignores the client `content_type` header and detects from bytes, `src/mkobi/services/file_processing.py:202-207` — so the harness's `"text/csv"` part header at `theiss_v2_managed_batch_rehearsal.py:261` is harmless, but the *declaration* is not.)

The upload route's own extension handling is not the blocker: `_staging_extension` maps the caller's suffix to one of two literals for the in-flight staging file (`src/mkobi/api/routes/upload.py:102-122`), and `detect_file_type` is filename-only (`src/mkobi/data/loaders/loader.py:48-80`). Those are consistent with `.csv.gz`; the refusal happens one layer earlier, in the batch contract.

**What must change, and where:**

- **Belongs in the harness** (`tests/dashboard_packages/theiss_v2_managed_batch_rehearsal.py`), as a small defect fix: derive the declared extension from the filename, e.g. `"csv.gz" if name.lower().endswith(".csv.gz") else "csv"`. That is a test-file change, so **not made by 357** (research task, read-only). Until it lands, **no `.csv.gz` member can be uploaded through the unmodified `BatchApi`**, and the task's own `tests_to_run` gate cannot cover the compressed path.
- **For Phase B measurement**, the measurement script (`.ai/tmp/357/`) posts the identical route with the correct declaration by wrapping `BatchApi.create_batch`; no repository file is touched and the deviation is disclosed in the evidence.
- **Before a `.csv.gz` result is trustworthy**, all three must hold and be asserted: declared `extension == "csv.gz"`; `filename` ends in `.csv.gz`; the uploaded bytes are gzip whose content verdict is `CSV_GZ` (the server already enforces the last one, so the measurement script asserts the first two and records the server's status payload verbatim). A `.csv.gz` member is additionally only comparable to another `.csv.gz` member — a `.csv` arm and a `.csv.gz` arm would measure different code paths (`_is_gzip_file`, `loader.py:419-428`).

**Wall-time capture around each `BatchApi` call** (stated because the harness returns no durations): a thin measurement wrapper calls `time.perf_counter()` immediately before and after every awaited `BatchApi` method and records `(arm, pair, call, seconds, http_status, response_bytes)`. Client wall time is the primary for transfer and query latency; the server's `duration_ms` for the same request is recorded next to it so a network/loopback artefact can be separated from server time; `created_at`/`finished_at` from the status payload provide an independent total that does not depend on the client clock.

---

## 9. Confounder control and quantified confounders (AC3)

**When the parity oracle is the control, and when it is not.** `tests/dashboard_packages/test_theiss_grain_parity.py` is the oracle for *"does dropping `source_channel` from the stored grain change what the dashboard reports?"* — it materialises the pre-change grain constant and the shipped grain from **one fixed synthetic fixture**, runs both through the production managed reduction and compares responses at `rel_tol=1e-6, abs_tol=1e-9` (docstring lines 11-13, 23-34). It **does not read the real archives** and it cannot separate old vendor export from new vendor export. Pre-registered usage:

- **Use the parity oracle** to prove that any *format* difference introduced by this worktree (grain, `channel` derivation, coverage objects) is not what the campaign measures. It is the gate that makes "format vs source mix" separable at all.
- **Use the `cell` slice (§5.2) as the same-source regrouping control** in Phase B: it answers "does the elapsed difference survive when the content is identical?".
- **Use prior-version comparison only where the cell control cannot help** — i.e. for member-count overhead (35 vs 11 members) and for the 47 new-only dates, where no matched content exists. The available prior anchor is run 141's finalize→completion of **2,078.91 s** for a full 35-member import (`docker-compose.b07.override.yml:48-50`); it is a different revision, different limits (4 CPU / 5 GiB) and a different input, so it is a sanity band, never a ratio.

**Quantified confounders already known:**

| # | Confounder | Quantification | How it is controlled |
| --- | --- | --- | --- |
| K1 | Column set | 38 old vs 22 new; new is a strict subset; 16 old-only columns, 0 new-only | parser must ignore 16 unused columns; measure `scan_members` separately from `reduce` (§4) |
| K2 | `tvCompanyName` is raw in **both** | 42 distinct raw values, 33 derived `channel`s, derivation rewrites 100 % of eligible rows; identical vocabularies in both arms | not a source-mix difference at all — it is a per-row transformation both arms pay; `C11` |
| K3 | `source_channel` is derived and **not** in the stored grain | `processing.json:22` vs `:26`; the pre-drop grain would be 557,557 base keys, the shipped grain 64,638 (`C9` + direct raw-channel count) | the parity oracle owns this; the campaign never compares against the pre-drop grain |
| K4 | Byte ratio 10.29x vs row ratio 3.28x | compression differs too: 11.96x old vs 13.19x new; expanded ratio 9.33x | transport is reported as its own descriptor and its own stage; it is never used to predict prepare time |
| K5 | Coverage, not aggregation | 47 new-only dates = 47,811 eligible rows; shared-universe ratio 2.56788 vs global 2.429341; 4 audiences dropped, 3 categories added; 140 old-only vs 9 new-only cells on the slice | matched-date slice + `cell` control; vocabulary table (§5.5) |
| K6 | Published cardinality ≠ input cardinality | 1,399,013 vs 784,845 published rows = 1.782534x, versus 3.28x rows and 2.43x facts | report the published descriptor separately; it is the render predictor |
| K7 | Member count | 35 vs 11 archives; slice forced to 1 vs 1 | recorded as an uncontrolled cost that the slice cannot represent |
| K8 | Container CPU | worker 0.5 CPU / 512 MiB by default | pinned and quoted with every timing; B07 frame recorded as an alternative, not mixed in |
| K9 | Aggregate-row budget | base default 250,000 refuses both full corpora (1.42M / 0.79M rows); B07 overlay 20M admits them | slices stay inside defaults; full-archive claim flagged as derived and left to Phase B |
| K10 | Non-stationary ratio | per-date eligible ratio 1.08 … 9.27; monthly medians 1.72 … 3.73 | stride sampling over all 1,023 dates + published candidate table |
| K11 | DB-side cost is a black box until Phase B | the query service issues one `scope_census` aggregate per chart per request (`dashboard_query_repo.py:1247`), so read cost scales with published rows × charts | measured in Phase B via `duration_ms` for `/package-query`; not assumed here |

**Ranking is deliberately withheld.** The candidate bottlenecks below are **unranked** because Phase A cannot separate them; the measurement that would settle each is named so Phase B (and 360 as the independent repeat) can rank them.

| Candidate | Phase A status | Measurement that settles it |
| --- | --- | --- |
| Queue/admission fixed latency | unmeasured | stage 2 (finalize → first `preparing`) |
| Worker CPU starvation at 0.5 CPU | unmeasured; offline probe needed 141 s CPU for the old corpus | stages 3–4 vs the offline split |
| Publication commit / append-overlap detection | unmeasured; `publish_prepared` runs an overlap query per publication | stage 4, and the overlap report level |
| Query/census cost per chart | unmeasured; published rows only shrink 1.78x | stage 5 `duration_ms`, 11 charts |
| Client figure conversion + Plotly | unmeasured; no signal exists | stage 6 browser evidence |
| Transfer | unmeasured on this host; 10.29x fewer bytes, but 2.0 MB / 0.22 MB is below any fixed HTTP overhead | stage 1 with the ladder point as the scaling check |

---

## 10. Premises not verified in this round

- **U-4 (client-provided premise, NOT verified):** that `C:\py_dev\mkobi\data\tmp_uploads\theiss\data` is the *reduced producer output for the same source universe* as `data_old`. Nothing machine-verifiable links the two: no provenance file, no shared manifest, no producer version stamp inside the archive. What Phase A can say is only what is measured — 22 of 38 columns are shared, all 1,023 old dates exist in the new set, `tvCompanyName` vocabulary is identical (42 values), and the audience/category vocabularies differ (K5). Those facts are *consistent* with a reduced re-export and *equally consistent* with a differently-scoped export. Phase B must not treat the new arm as "the same data, cheaper" without saying this.
- The 47 new-only dates extend 47 days past the old archive's end; whether they are new source data or a producer timezone/cutoff artefact is unknown.
- All stack-side numbers (transfer, queue, prepare, publish, query, render) are **not measured** — no container was started.
- The `250_000` aggregate-row refusal for full archives is **derived** (config + measured aggregate rows), not executed.
- Run 141's 2,078.91 s is quoted from the overlay comment, not re-run.

---

## 11. What Phase A can conclude without the slot

1. The three input descriptors are **3.275371x rows / 2.429341x eligible / 10.289456x bytes**, with 9.332337x expanded; the task's "4M to 1M" is retired and replaced by the measured values (§2).
2. A date-matched slice can only reproduce **2.56788**, because 47 new-only dates carry 47,811 eligible rows that have no old counterpart (§2.2).
3. The reduction that the dashboard actually experiences is **1.782534x** in published rows and **1.850700x** in aggregate frame bytes — five to six times smaller than the byte reduction and roughly half the row reduction (§4). Any product statement about "faster charts" must be anchored to this number, not to 3.28x or 10.29x.
4. Ingestion CPU does scale with rows (prepare 3.17x, elapsed 3.13x on the full corpora) on an uncontended host; therefore a *lack* of user-visible improvement must reside in stages that do not scale with rows or in the 0.5-CPU worker envelope — a testable, falsifiable Phase B hypothesis.
5. A deterministic 8-date slice set exists, reproduces the matched ratio to −0.0065 %, needs no production override, and is pre-registered with hashes; a same-source control arm and a scaling ladder point exist too (§5).
6. `create_batch` genuinely cannot declare a `.csv.gz` member; the fix belongs in the harness, and a measurement-script workaround is available and disclosed (§8).
7. The parity oracle's `7,112,420 → 1,399,013` figures are **correct but about grain definitions on one archive**, not about the old/new input reduction — a trap worth flagging in the report chain (§4).

## 12. Blockers that would prevent a meaningful paired campaign

1. **Slot ownership (hard, external).** Task 342 owns the single exclusive shared-stack slot for uploads, publication and all upload-dependent measurement (plan 93 line 32). Phase B cannot start until it is granted; see `.ai/tmp/357/slot-request.md`.
2. **A foreign stack is already running** (`mkobi-test-quick-star-65844d62-test-db-1` / `-test-redis-1`, `C12`). It is not mine and must not be measured against; if it belongs to another agent's task, its teardown or coexistence has to be decided before the campaign so CPU contention does not silently inflate every timing.
3. **Harness `create_batch` defect** (§8) — worked around in the measurement script; blocks any *other* agent from replaying the campaign with the shipped harness, and blocks coverage of `.csv.gz` in the task's own `tests_to_run`.
4. **Image identity without a revision label** (§6.1) — if the images are rebuilt between Phase A and Phase B by another task, the pin breaks and the campaign must re-record HEAD + image IDs.
5. **Browser evidence availability** — must be probed at slot time (`agent-browser --version`, the SPA served on the disposable project's port). If unavailable, stage 6 is reported as unavailable, never as "no render difference".
6. **Source-mix inference (U-4)** — without provenance, the campaign can measure *these two archives*, not "old vs new producer output as such". Any generalisation beyond the two directories must be stated as a premise.

---

## 13. Replay index

| Purpose | Command |
| --- | --- |
| Re-derive every manifest number | `.venv\Scripts\python.exe .ai\tmp\357\build_manifest.py` |
| Re-derive every ratio | `.venv\Scripts\python.exe .ai\tmp\357\derive_facts.py` |
| Rebuild both slice variants (asserts the 1,023-date containment and the 3,421,233 / 1,044,533 scan totals) | `.venv\Scripts\python.exe .ai\tmp\357\build_slices.py` |
| Rebuild the scaling ladder | `.venv\Scripts\python.exe .ai\tmp\357\build_ladder.py` |
| Production-path probe over the slices | `.venv\Scripts\python.exe .ai\tmp\357\run_probe.py date` / `cell` / `ladder_date` |
| Production-path probe over the full corpora (~90 s wall on this host) | `.venv\Scripts\python.exe .ai\tmp\357\run_probe_full.py old new` |
| Published-grain distinct counts | `.venv\Scripts\python.exe .ai\tmp\357\grain_cardinality.py` |
| Dimension vocabularies and cell overlap | `.venv\Scripts\python.exe .ai\tmp\357\dimension_overlap.py` |
| Raw vs derived channel | `.venv\Scripts\python.exe .ai\tmp\357\channel_derivation.py` |
| Header shape (38 / 22) | `.venv\Scripts\python.exe .ai\tmp\357\probe_headers.py` |
| Parse-hazard evidence (why `split(';')` is wrong) | `.venv\Scripts\python.exe .ai\tmp\357\diagnose_parse.py` |
| Slice-ratio candidates table | `.venv\Scripts\python.exe .ai\tmp\357\candidate_strides.py` |
| Date structure and monthly ratio drift | `.venv\Scripts\python.exe .ai\tmp\357\analyze_dates.py` |

Artifact inventory (all under `.ai/tmp/357/`, git-ignored): `manifest.json`, `date_index.json`, `cell_index.json`, `dimension_overlap.json`, `slice_manifest.json`, `ladder_manifest.json`, `probe_results.json`, `probe_full_results.json`, `grain_cardinality.json`, `derived_facts.json`, `slices/*.csv.gz` (6 files), `probe/*/capacity-report.json` (8 reports), `slot-request.md`, and the fourteen scripts referenced by C1–C12 and §13.

**Phase B is executed; §14–§21 replace this paragraph.** Its commands, order, measurement split, variance rule, shortfall rule and environment pin are the pre-registration of §6 and `.ai/tmp/357/slot-request.md`; §19 records every deviation from it.

---

# Phase B — paired measurement on the exclusive slot

## 14. Verdict

**Where the time goes on this stack, at this input size.** Ingest wall is two stages and almost nothing else: **publication (the DB write) and preparation (parse + aggregate) together account for 97–99 % of `created_at`→`finished_at`** **[M]**. Publication is the larger of the two in 9 of 12 warm arms (and within 10 % of preparation in 1 more); preparation is larger whenever its bimodal slow mode fires. Transfer is **2–3 %** of batch wall (0.13 s old / 0.06 s new client-side) and the queue is **~0.000 s** — the worker dequeues immediately, there is no one-second poll **[M]**. The dashboard read is **0.18 s and does not move between arms** (median pair ratio 1.02, range 0.99–1.81) **[M]**.

**The "no visible speedup" report is explained, and not by a harness artefact.** Three measured facts, in order of force:

1. **The read the user looks at got slightly heavier, not lighter.** For the same audience (`W 50+`) on the same 8 dates, the new arm's all-chart response carries **559 rows / 143.6 KB** against the old arm's **456 rows / 120.6 KB** — **22.6 % more rows and 19.1 % more bytes** **[M]**. A dashboard that renders 23 % more rows cannot render faster; the 1.78x *global* published-grain shrink (Phase A §4) does not hold inside a single audience scope, because the new export has 3 audiences to the old 7 and is denser per audience.
2. **The facts a single query must count barely change.** Across the 11 packaged charts the new arm serves **11,478** observed facts against the old arm's **12,828** — a **1.118x** reduction, not 2.43x and not 2.57x **[M]**. The 2.568x date-matched eligible ratio is spread over audiences the user does not select simultaneously.
3. **Ingest does improve, but only ~1.4x end to end.** Warm batch wall (DB `created_at`→`finished_at`) median pair ratio **1.36** (upload 2.27x, prepare 1.71x, publish 1.30x) **[M]** — inside a stage mix where publication is half the wall and is not row-proportional at this size. A user who expected 3x from a 3.46x smaller input sees ~1.4x on ingest and ~1.0x on the dashboard.

**Environment limits change the pipeline ratio materially.** Offline on an unconstrained host the old corpus took 3.17x more prepare time than the new one (Phase A §4). On the 0.5-CPU worker with these slices, preparation is only **1.71x** (median; range 0.77–3.79 across six warm pairs) **[M]**. A two-point fit over the same slice pair (in-container prepare 2.286 / 1.353 s vs offline 0.4205 / 0.1104 s) decomposes it as **≈1.0 s fixed per job + ≈3.0x the offline work** **[D]**, which is what a half-core worker does to a 4-thread Polars reduction — the small arm pays the fixed second in full.

## 15. Environment actually measured (verified, not inherited)

| Item | Measured value | Evidence |
| --- | --- | --- |
| Revision / tree | `6116c7574aeaaaf4352ffc7acdca4ec912cffb74`, no tracked modification (3 untracked docs) | [M] `git rev-parse`, `git status --porcelain` |
| App image | `mkobi/app:local-mkobi-playful-tiger-6afbe07a` `sha256:95c3b218e4b7db13fadfbad27a2b259d886b8729e850765f952fdacc6d71fc5b`, created `17:06:29Z` | [M] `docker image inspect`; identical to Phase A §6.1 |
| Worker image | **the same app image**, not `mkobi/rq-worker:…` — the rehearsal module runs `python -m mkobi.rq_worker_wrapper` from the app image | [C] `theiss_v2_managed_batch_rehearsal_stage.render_compose`, [M] `docker inspect` |
| Frontend image | not used, not started | [M] compose document |
| Container limits | db 1.0 CPU / 1 GiB / 2 GiB swap; app 1.0 / 1 GiB / 2 GiB; **worker 0.5 / 512 MiB / 1 GiB**; redis 0.5 / 256 MiB | [M] `HostConfig.NanoCpus`/`Memory`/`MemorySwap` |
| PostgreSQL | **19.0 (Debian 19.0-2.pgdg12+1)**, `shared_buffers` 128 MB, `work_mem` 4 MB | [M] `SHOW` inside the project DB |
| Accepted admission policy | `{"version":2,"max_aggregate_rows":250000,"max_member/total_expanded_bytes":104857600,"max_member_compressed_bytes":104857600,"max_total_compressed_bytes":536870912,"execution_duration_seconds":900}` — **the shipped defaults** | [M] `ingestion_batches.accepted_execution_policy`, all 19 batches |
| Admission outcome | 19 batches created, **19 completed**, 0 refused, 0 failed | [M] `ingestion_batches.status` |
| Foreign stack | `mkobi-test-quick-star-65844d62-test-db-1` / `-test-redis-1` idle at 0.00–0.93 % CPU on every pair boundary except three (6.24 %, 6.29 %, 6.73–7.10 %) | [M] `docker stats` before/after each pair |

**The ingest trap did not fire.** The 27,727,351-byte expanded old member and 2,850,701-byte new member were admitted under `max_total_expanded_bytes = 100 MiB` and `max_aggregate_rows = 250,000`; `.env:178-186` was **not** enabled and `.env` was **not** modified **[M]**. 342's `FILE_TOO_LARGE` is a property of the 1.4 GB full fixture, not of these slices — the Phase A §5.3 prediction holds.

## 16. Harness defect, confirmed live, and the disclosed wrapper

The three gates of Phase A §8 are all real; this run satisfied gates 1–2 through the wrapper and gate 3 was enforced by the server **[M]**:

- the wrapper declares `extension: "csv.gz"` derived from the filename; the unmodified `BatchApi.create_batch` would have declared `csv` and been refused at creation **[C]**;
- the upload was then accepted (`200`) with a 2.0 MB / 0.22 MB gzip body whose content verdict the server derived from bytes **[M]**;
- every record asserts `filename.endswith(".csv.gz")` and `declared_extension == "csv.gz"` **[M]**.

The wrapper (`MeasuredBatchApi.create_batch`) lives in `.ai/tmp/357/phase_b_campaign.py`, changes one method, and **no file under `src/` or `tests/` was modified** **[M]** `git status`.

## 17. Method correction forced by the code: `publishing` is never written

The pre-registered stage 4 (`publishing` → terminal) **cannot be measured**: `IngestionBatchStatus.PUBLISHING` is defined (`models/enums.py:642`) and read by reconciliation, but **no transition ever writes it** **[C]** `grep` over `src/`, and no run observed it in 18 poll timelines **[M]**. Progress jumps `preparing 49 → 99 → completed 100`.

Stage boundaries were therefore taken from signals that exist, without touching code:

| Stage | Signal used | Resolution |
| --- | --- | --- |
| transfer | client `perf_counter` around the PUT + server `duration_ms` for `/members/` | ms |
| queue | `finalize` (client) → worker log `default: …process_ingestion_batch('<id>')` line timestamp | ~10 ms |
| prepare | that line → `Acquiring dashboard rebuild lock` (worker log) | ~10 ms |
| publish | lock line → `Successfully completed …('`<id>`)` line | ~10 ms |
| batch total | `ingestion_batches.created_at` → `finished_at` (DB clock) | µs |
| query | client `perf_counter`, response octets, server `duration_ms` for `/package-query` | ms |

Worker boundaries use `docker logs --timestamps` (RFC3339 nano per line); the JSON log formatter itself truncates to whole seconds, so the Docker prefix is the finer clock **[M]**.

## 18. Results

### 18.1 Per-pair, per-stage (seconds unless noted)

Pairs are labelled **by chronology** (`created_at`), not by the campaign's `pair` field — see §19.6. P1 is the cold-stack pair and is excluded from every ratio per the pre-registration. P5–P7 are the reversed-order drift guard.

| Pair | Order | prepare old / new (ratio) | publish old / new (ratio) | job total old / new | upload client old / new | query client old / new | served rows old / new | bytes old / new |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| P1 cold | old→new | 5.902 / 1.349 (**4.37**) | 2.643 / 1.534 | 8.546 / 2.883 | 0.178 / 0.057 | 0.307 / 0.367 | 456 / 559 | 120,615 / 143,575 |
| P2 | old→new | 2.267 / 1.382 (**1.64**) | 2.481 / 3.681 (0.67) | 4.747 / 5.062 | 0.134 / 0.059 | 0.187 / 0.183 | 456 / 559 | 120,569 / 143,618 |
| P3 | old→new | 5.014 / 1.325 (**3.78**) | 2.788 / 3.080 (0.91) | 7.802 / 2.950 | 0.136 / 0.057 | 0.195 / 0.187 | 456 / 559 | 120,611 / 143,637 |
| P4 | old→new | 2.254 / 1.267 (**1.78**) | 2.703 / 1.625 (1.66) | 4.957 / 4.347 | 0.124 / 0.055 | 0.184 / 0.186 | 456 / 559 | 120,582 / 143,651 |
| P5 | new→old | 4.414 / 1.295 (**3.41**) | 2.980 / 1.510 (1.97) | 7.395 / 2.806 | 0.127 / 0.071 | 0.371 / 0.205 | 456 / 559 | 120,596 / 143,620 |
| P6 | new→old | 2.304 / 3.001 (**0.77**) | 2.696 / 3.422 (0.79) | 4.999 / 6.423 | 0.129 / 0.058 | 0.179 / 0.178 | 456 / 559 | 120,580 / 143,630 |
| P7 | new→old | 2.086 / 1.540 (**1.35**) | 2.596 / 1.415 (1.83) | 4.682 / 2.955 | 0.131 / 0.057 | 0.176 / 0.173 | 456 / 559 | 120,527 / 143,632 |

All 18 recorded arms: `completed`, `published_revision = 1`, `reset_epoch = 0`, no overlap report, no `output_limit` **[M]**. P1 is the pair the pre-registration allowed to be discarded: it is the first job on a freshly started worker, and it is an outlier in **both** arms' first stage (old prepare 5.90 s against a 2.29 s warm median; queue 0.95 / 0.49 s against ~0 s warm). P1's queue value comes from the 0.2 s status poll because its `finalize` instant was not persisted before the backfill; every warm queue value comes from the worker's `dequeue` log line **[M]**.

### 18.2 Medians, ranges and pair ratios (warm, n = 6 non-cold date pairs)

| Stage | old median [min, max] | new median [min, max] | **median pair ratio** [min, max] |
| --- | --- | --- | --- |
| queue | −0.003 [−0.005, +0.024] | −0.003 [−0.005, +0.028] | n/a (both ≈0; cold P1 0.950/0.485) |
| **prepare** | **2.285** [2.086, 5.014] | **1.353** [1.267, 3.001] | **1.71** [0.77, 3.79] |
| **publish** | **2.699** [2.481, 2.980] | **2.353** [1.415, 3.681] | **1.30** [0.67, 1.97] |
| job total | 4.978 [4.682, 7.802] | 3.651 [2.806, 6.423] | 1.36 [0.78, 2.65] |
| upload (client) | 0.130 [0.124, 0.136] | 0.057 [0.055, 0.071] | 2.27 [1.78, 2.40] |
| upload (server `duration_ms`) | 117–172 ms | 49–65 ms | ≈2.5 |
| query (client) | 0.186 [0.176, 0.371] | 0.184 [0.173, 0.205] | **1.02** [0.99, 1.81] |
| query (server `duration_ms`) | 170–364 ms (typical 170–189) | 167–197 ms (typical 167–180) | ≈1.01 |
| response bytes | 120,581 | 143,631 | **0.84** (new +19.1 %) |
| batch total (`created_at`→`finished_at`) | 5.13 [4.78, 7.97] | 3.73 [2.92, 6.53] | **1.17** [0.79, 2.60] |
| client transfer | — | — | 2.27 |

Counts (`BatchCounts`, identical on every arm of the same variant) **[M]**: source 22,750/6,575 (**3.460x**), eligible 14,197/5,529 (**2.568x**), aggregate rows 8,141/4,398 (**1.851x**).

### 18.3 Same-source control (`cell`, 2 pairs)

| Pair | prepare old / new | publish old / new | rows old / new | observed facts (11 charts) |
| --- | --- | --- | --- | --- |
| C1 | 1.358 / 1.730 | 2.307 / 1.494 | 456 / 553 | 12,828 / 11,213 |
| C2 | 2.329 / 1.246 | 3.182 / 1.531 | 456 / 553 | 12,828 / 11,213 |

Inside identical `(date, category, audience)` cells the two arms are **indistinguishable** (prepare ratio 1.27 in one pair, 0.53 in the other, straddling 1) **[M]**, while the served row count is still higher in the new arm (553 vs 456) **[M]**. The date-slice difference is therefore content/coverage, not format — the Phase A §9 conclusion survives contact with the stack.

## 19. Deviations and defects found at slot time (all disclosed, none hidden)

1. **The rehearsal module declares no container limits.** `render_compose` emits no `cpus`/`mem_limit` **[C]**. The wrapper applied the pre-registered envelope (app/db 1.0 CPU/1 GiB, worker 0.5/512 MiB, redis 0.5/256 MiB) to the rendered document and re-read them from `HostConfig` **[M]**. Consequence: §18 numbers are the standard development envelope, not an unconstrained host.
2. **The handed-over limit facts describe app/db, not the worker.** "cpus=1.0, memory=1 GiB, memory-swap=2 GiB" is exactly the app/db setting; the worker is **0.5 CPU / 512 MiB / 1 GiB swap** in the shipped compose and here **[M]**. Any worker-bound number must be quoted at half a core.
3. **The worker service uses the app image, not `mkobi/rq-worker`.** The `mkobi/rq-worker:local-…` digest handed over was not used by this bed **[C]**.
4. **PostgreSQL is 19.0 in this bed**, because the module pins `postgres:19-bookworm`; the "compose pins 18" deviation belongs to the main stack, which was not used here **[C]**/[M].
5. **`publishing` is dead vocabulary** (§17): the pre-registered stage-4 split was replaced by worker-log boundaries.
6. **The campaign's `pair` field is unreliable.** The counter restarted between invocations, so the forward-run records carry duplicated labels (`2, 2, 3`). Pairing here is rebuilt from `created_at`, which is unambiguous **[M]**. No measurement is affected; only the label.
7. **Login is rate-limited (5 per 300 s per identifier).** One run aborted with `429`, one login counter key was deleted from **this project's own Redis** to continue, and every subsequent run logs in once per campaign **[M]**. That abort coincides with **one** completed old-arm batch (`da9af789`, created 18:02:50, 4.9 s) that has no campaign record — most plausibly the pair's first arm, recorded in memory when the second arm's login was refused **[I]**; it is excluded from every number above and its existence is recorded here **[M]**.
8. **The app image does not serve the SPA**: `GET /` answers the API banner, `GET /login` answers `404`, and `resolve_frontend_bundle()` reports no bundle **[M]**. Stage 6 is therefore **unavailable**, not "no difference" (§20).
9. **A different stack appeared 13 s before teardown**: `mkobi-playful-tiger-6afbe07a-{db,redis,frontend}-1`. I did not start it; it was not running during any measured arm; it is reported, not touched **[M]**.
10. **Two pairs carry a foreign-CPU spike at a boundary** — date P6 (6.24 % before) and `cell` P2 (6.73/7.10 %) — and one of them (P6, new prepare 3.001 s) is the single new-arm prepare outlier. They are labelled contended; neither drives a conclusion, and excluding P6 moves the prepare median ratio from 1.71 to **1.78** **[D]**.
11. **The tree changed under the slot after teardown, by another actor — not by this campaign.** Between my last measured batch (18:06:10Z) and this write-up: `.env` was edited at 19:10 local to uncomment the large-import policy (now lines 199–205: member expanded 256 MiB, total expanded 5 GiB, total compressed 384 MiB, member compressed 16 MiB, aggregate rows 20 M, intermediate 2 GiB, job timeout 2400 s), task files `343` and `362` were modified and `364-remediate-managed-read-path-capacity.yaml` was added, and `mkobi-playful-tiger-6afbe07a-{db,redis,frontend}-1` was started **[M] `git status`, `git diff --stat`, `.env` content, `docker ps`**. **None of it was present during any measured arm**: the disposable bed takes all settings from inline environment variables and never reads `.env`, and my `accepted_execution_policy` snapshot (defaults, §15) was taken at ~18:07Z, before the edit. The only thing my report cannot promise is that no other actor *starts* work on the slot afterwards — the slot is already being reused.

## 20. What could not be measured

- **Client figure conversion and Plotly rendering [U].** No SPA in the running image, no dev stack permitted during the slot, and `managedChartV2Figure.ts` must not be instrumented (F-13). The stage is reported **unavailable**. The nearest measured proxy is the response the browser would receive: **19.1 % larger** in the new arm with **22.6 % more rows**; on a per-row renderer that is a slowdown, not a speedup **[D]**.
- **Publication's internal split** beyond `lock → first upsert → per-chart upserts → filter values → commit`. The per-chart `Upserted` lines give a row rate (≈0.22–0.24 ms/row in the fast mode, ≈0.53 ms/row in the slow mode) but not why the mode flips **[M]/[I]**.
- **Why publish is bimodal.** The new arm alternates 1.42–1.63 s and 3.08–3.68 s across consecutive arms with identical rows, while the old arm is stable at 2.48–2.98 s. Decomposition shows the difference is inside the upsert phase (1.07 s vs 2.32 s for the same 4,398 rows) **[M]**. Candidate: the worker's 10-second stale-processing sweep (`STALE_PROCESSING_CLEANUP_INTERVAL_SECONDS=10`); not attributable from the existing signals **[I]**.
- **Full-corpus behaviour, member-count overhead, the 47 new-only dates** — the slice cannot represent them (Phase A §5.4) and this round did not attempt them.
- **The task's declared `test-select` gate was not run.** The Tech Lead holds `test-select`/`config-test` for the duration of the slot; the 19 successful end-to-end batches exercise the same public routes but do not substitute for that gate **[M]**.

## 21. Reconciliation with task 342

| 342's finding | This round |
| --- | --- |
| "pipeline scales with rows: prepare 3.166x, reduce 2.258x, elapsed 3.134x; published grain only 1.78x" | These three ratios are **Phase A's offline full-corpus probe (C8)**, not a 342 measurement — 342 explicitly excludes ingest cost from its campaign **[C]**. My trials **neither confirm nor contradict the full-corpus magnitude**: on 3.46x fewer rows under a 0.5-CPU worker, prepare improves **1.71x** (median pair ratio, range 0.77–3.79) and end-to-end batch wall **1.17x** **[M]**. Direction agrees (the new arm is cheaper); magnitude is **not** transferable to the container envelope, and the decomposition (§14) explains why: ≈1.0 s fixed per job plus ≈3.0x the offline work. |
| "a full-dashboard managed read at 10x refuses at the 30 s budget because of a missing `(dashboard, graph, audience, category)` index plus a 4 MiB `work_mem` sort spill" | **Cannot be addressed here.** My full-dashboard reads return **456–559 rows across the 11 charts (14–141 per chart)** — roughly four orders of magnitude below 6,773,490 — and the read is 0.18 s with no sort spill possible at that size **[M]**. What the trials *do* contribute is the shape of the read at the opposite end: **the read is flat across a 1.19x payload (1.23x row) change and a 1.12x fact change** (1.02x), i.e. it is fixed per-chart cost, not payload cost, already at 0.5 k rows **[M]** — consistent with 342's "the censuses are 3–14 s, not the dominant term" and with the index being the thing that decides the large end. |
| "published grain 1.78x" | **Cannot confirm; qualified.** At the whole-corpus level Phase A measured 1.78x. Inside one audience on matched dates the new arm serves **more** rows (559 vs 456) and **more** bytes **[M]**. The shrink is a cross-audience aggregate effect, so a user filtering to one audience sees none of it. |

## 22. Teardown and slot release

`docker compose -p mkobi-083-batch down -v --remove-orphans` at `2026-12-10T18:09:22Z`: **no remaining containers, volumes or networks** of the project (verified by `docker ps -a`, `docker volume ls`, `docker network ls` filters) **[M]**. `C:` free space after teardown **59.6 GB** (handover value 64.0 GB; the 4.4 GB delta is not attributable to this campaign — its own volumes are gone and the slices total 8 MB) **[M]**. The foreign `mkobi-test-quick-star-` stack was never touched. **The shared-stack slot is RELEASED.** Note for the next holder: the slot is already being reused by another actor (§19.11), so a new grant has to be re-issued explicitly, not assumed from this release.

## Erratum (2026-12-10)

**1. "publication 34–52 % of wall" is an error, not a different-but-valid definition.** The clause appears only in the body of commit `b18bec34` — this report never carried it — in the sentence:

> "Ingest improves 1.36x end to end (median pair ratio; upload 2.27x, prepare 1.71x, publish 1.30x) with publication 34-52 % of wall, because publication is not row-proportional at this size."

Recomputed from the committed artifacts (`.ai/tmp/357/phase-b/campaign.jsonl`; no trial re-run; warm **date** pairs, 12 arms, cold P1 excluded) under every denominator §17/§18 used:

| Denominator | per-arm range | median of per-pair shares | ratio of medians |
| --- | --- | --- | --- |
| batch wall (`created_at`→`finished_at`) | **35.0–72.1 %** | 52.5 % | 54.0 % |
| two-stage job total (`prepare + publish`) | **35.7–72.7 %** | 53.9 % | 55.6 % |
| full client cycle (`upload + queue + job + query`) | **34.2–69.5 %** | 50.9 % | 52.3 % |

By arm, on batch wall: old **35.0–54.4 %** (median 51.7 %), new **45.8–72.1 %** (median 52.7 %). The `cell` control pairs give 44.9–62.2 % (median 55.4 %) on the same denominator.

The committed endpoints are reproducible in exactly one way: the **old arm on the full client cycle spans 34.2–52.1 %**. That is half the campaign under the widest of the three denominators, it is not "of wall", and it hides the new arm whose batch-wall share reaches 72 %. The clause is therefore **wrong as stated**.

**Corrected clause** (replaces "with publication 34-52 % of wall"): *"with publication **35–72 % of batch wall** across the twelve warm date arms (median of per-pair shares 52 %; old 35–54 %, new 46–72 %), because publication is not row-proportional at this size."*

**2. Adjacent range correction.** §14 states that publication and preparation "together account for 97–99 %" of batch wall. The measured range is **95.8–99.1 %** (median 97.7 %); the honest phrasing is **96–99 %**. No conclusion changes.

**3. The other two headline claims survive as written.** The two stages are still the whole of batch wall (96–99 %) and publication is still larger than preparation in **9 of 12** warm arms (and within 10 % in 1 more).

Evidence: `.ai/tmp/357/phase-b/publication_share.py` → `publication_share.json` (shares, denominators and both median statistics per pair and per arm). Superseded value carried by commit `b18bec34`; this erratum is the durable correction.


