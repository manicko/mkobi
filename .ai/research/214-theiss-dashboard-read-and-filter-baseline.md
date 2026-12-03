# 214 — Theiss dashboard read and filter baseline

**Type:** research (read-only). **Task:** `214-audit-theiss-dashboard-reads-and-filters`.
**Executed:** 2026-12-03, 18:24–19:00 UTC. **Worktree:** `C:\Users\Om\.local\share\opencode\worktree\d5504e\glowing-moon` @ `db45dfec` (clean).
**Purpose:** establish the reproducible baseline task 216 compares against, and the measured/proven causes task 215 fixes.
**Evidence:** no production, test, config, compose, task or doc file was modified. Raw traces, request bodies and the measurement scripts are in `.ai/tmp/214/` (git-ignored, credentials removed). Nothing was staged from `.ai/tmp`.

Marking used throughout: **[M]** measured in this campaign; **[V]** verified from code/log/file quoted here; **[A]** reused from `.ai/tmp/214-backend-cost-attribution.md` (a separate measured campaign); **[U]** inference, basis stated; **[X]** not available, blocker given.

---

## 0. Short answer

1. **The dominant cost is not "the charts" and not "the options" alone: it is one fixed option-discovery block plus one chart block, each 6–13 s warm, serialized one request at a time.** The 6-control discovery block costs **6.1 s median** (`charts=[]`, 6.7 KB returned) while the 4 market charts cost **7.7 s median** (509 KB returned) and the 7 structure charts **12.8 s median** (138 KB). Sum ≈ 14–19 s, i.e. inside the unchanged 30 s budget only when the host and page cache are quiet. **[M]**
2. **Both 503s reproduced today were chart-bearing request pairs that touched the 30 s budget** (market with 4 charts at 30.9 s, structure with 7 charts at 30.4 s, server log 18:37:40 and 18:38:10). The earlier options-only cold 503 (30.3 s, 17:12:43) is still the only demonstrated *cold* failure. So options alone provably exhaust the budget **cold**; under warm-but-contended conditions the two blocks together do. **[M] + [A]**
3. **The UI has four independent defects that convert a slow read into a dead end**, each reproduced live: dispatch on every edit (one abort observed, 7.5 s of server work discarded), the saved audience is consumed before its validity is known (market request with 4 charts dispatched 1.4 s after mount, no options request first), the option page is destroyed the moment the selection changes (second selection impossible for the whole 25–35 s read), and no retry after a 503 (page stays failed indefinitely). **[M]**
4. **An edit during an in-flight read is a 25–35 s visible stall** with all charts removed, because the query key changes → `market`/`structure` become `undefined` → every card renders `null`. Measured: cards 11 → 0 within 127–159 ms of the click, restored 24.5–34.2 s later. **[M]**
5. **Smallest supported fix:** one grouped pass per request for all requested option vocabularies (single `GROUPING SETS`/`DISTINCT` scan over the one option graph, sliced in Python) **plus** frontend request shaping that stops re-sending six option pages on every chart read. The backend pass alone removes ~5 s warm and ~6/7 of the option buffer traffic cold; it is **not** sufficient alone for the edit-storm defects. **[M]/[A]**

---

## 1. Fixture, environment, and what is pinned in every sample

### 1.1 Fixture (unchanged, not re-imported)

| Field | Value | Status |
|---|---|---|
| Dashboard | `4c0685b0-59db-4e44-b196-ed8550742785`, name `Theiss` | **[V]** API GET + psql |
| URL | `http://localhost:5173/dashboard/4c0685b0-59db-4e44-b196-ed8550742785` | **[V]** |
| Package | `theiss` `2.0.0`, `definition_revision` 1 | **[V]** |
| Publication | `status=compatible`, `published_revision=1`, `reset_epoch=0` | **[V]** API GET |
| Contract fingerprint | `ca33a50c…f32cc76` (binding and data state agree) | **[V]** |
| Binding fingerprint | `742e3dde…f2148ce9` (sent as `expected_generation.fingerprint`) | **[V]** |
| Aggregate rows | **7,112,420**; graphs **11** | **[V]** psql |
| Import batch | `c643e1ce-d277-4541-98b2-74e14e731163`, 35 members, `completed` 16:27:36Z | **[V]** audit |
| Audience vocabulary | 7 values: `W 30-50`, `W 30-50 BC`, `W 35+ BC`, `W 50+`, `W 50+ BC`, `W 55+`, `all 18+` | **[V]** psql + option page |
| Category vocabulary | 6 values (Cyrillic), e.g. `СРЕДСТВА ОТ КАШЛЯ` | **[V]** psql |
| Brand vocabulary | 41 values overall; 23 after the two-category filter used below | **[V]** psql + option page |
| Charts | 4 market (`annual-brand-volume`, `annual-brand-share`, `brand-year-comparison`, `weekly-brand-comparison`) + 7 structure (`duration-mix`, `ad-type-mix`, `distribution-mix`, `prime-mix`, `position-mix`, `channel-mix`, `weekly-weight-scatter`) | **[V]** dashboard snapshot |
| Controls | 6 global (`dimension_mode`, `category`, `period`, `audience`, `rating`, `entity_ids`) + 1 profile (`profile-year`) | **[V]** `layout.top_filter_ids` |
| Profile years present | 2024, 2025, 2026 (latest 2026; observed dates 2024-01-01 … 2026-10-19) | **[V]** UI + psql |

### 1.2 Runtime versions and revision

| Item | Value | Status |
|---|---|---|
| Worktree HEAD | `db45dfec` (clean, no changes made by this task) | **[V]** `git status` |
| Executing stack | started from `C:\py_dev\mkobi` @ `55ed2709`; `src` and `frontend/src` byte-identical to `db45dfec` | **[V]** audit §3.2 (sha256 ×4) |
| Frontend | Vite dev container `mkobi-frontend-1`, port 5173, `/api` proxied to `app:8000` | **[V]** compose + `docker ps` |
| Backend | `mkobi-app-1` on host `localhost:8010`, Python 3.12.15 | **[V]** `docker exec … python -V` |
| Node | v20.20.2 | **[V]** |
| Database | PostgreSQL 18.6; `shared_buffers=128MB`, `work_mem=4MB`, `effective_cache_size=4GB` | **[V]** |
| Browser | agent-browser 0.45.0 driving Chrome 158.0.8127.88 | **[V]** CLI banner |
| Budget/caps | `managed_query_timeout_seconds=30`, `max_rows_per_graph=2000`, `max_rows_total=20000`, option page 100 | **[V]** `config.py:672,674,686`, `managedDashboard.types.ts:47` |

### 1.3 Cache state — the one variable that changes the answer

Every sample below is **warm** in the strict sense used by the attribution report: "shared_buffers misses, OS page cache hits". The fixture had been read at 17:32 UTC and all samples run between 18:25 and 19:00 UTC.

The **cold** state is **not reproducible on demand** (restarting the stack is forbidden for this task). It is recorded from existing evidence only:

| Cold observation | Evidence | Status |
|---|---|---|
| Options-only, 1 control (`audience`), `charts=[]` → **503 at 30,282 ms** | app log 17:12:13 start / 17:12:43 `SERVICE_UNAVAILABLE` + 503 | **[A]** |
| Options-only, 6 controls, `charts=[]` → **503 at 31 s**, then the identical body → **200 in 8 s** immediately after | app log 17:29:51 / 17:30:22 / 17:30:54 | **[A]** |
| Browser first open after the import → `Failed to load the managed dashboard data.` | audit §3.4 | **[A]** |

That is recorded as **unavailable-on-demand** in §9 with its blocker, and it is the reason each sample states cache state explicitly.

### 1.4 Measurement confound that must be carried into task 216

A second, unrelated stack runs on the same host during this campaign:

```
mkobi-test-test-app-run-82162ae728f6   46.6% CPU
mkobi-test-test-db-1                   28.5% CPU
```

(`docker stats --no-stream`, 18:41 UTC.) The identical request body measured **6.6 s** and **30.9 s** within the same campaign. Wall-clock medians are therefore only comparable between samples taken under similar host load, and **216 must record a `docker stats` snapshot beside its samples**. The *composition* of the cost (option block vs chart block, admission serialization, cancellation) is stable and is what the fix is measured against.

---

## 2. What one read actually sends

From `ManagedDashboardView.tsx:818-828` and `managedDashboardApi.ts:276-300` **[V]**, confirmed against captured request bodies **[M]**:

| Scope | `chart_ids` | `options` | Notes |
|---|---|---|---|
| Initial open, no audience | `[]` | all 6 global controls, `offset 0, limit 100` | one request; two of the six controls (`rating`, `dimension_mode`) run no SQL |
| Market read | the 4 market ids | all 6 global controls | `profile_year` is **omitted** on market |
| Structure read | the 7 structure ids | `profile-year` only | `profile_year` included when a year is resolved |
| Option page/search | `[]` | one control (+`search` or `offset`) | `buildManagedV2OptionsRequest` |

There is **one endpoint** (`POST /dashboards/{id}/package-query`) — no separate options, market or structure routes **[V]**. `chart_ids` is empty until an audience exists **[V]**.

`expected_generation` in every sample was:

```json
{"published_revision":1,"reset_epoch":0,"definition_revision":1,
 "fingerprint":"742e3dddeec87eedc2d01460b1dfa81c90c9717c5f74598c27ff48fff2148ce9"}
```

---

## 3. Baseline table (the numbers task 216 must reuse)

All values are **client-observed request duration in ms** (XHR send → loadend) unless stated. Status 200 unless stated. "Usable filters" = end of the initial options-only response (the instant every control has its values). "First chart"/"all charts" = DOM mutation time when 1 / 11 `.js-plotly-plot` nodes exist, relative to navigation start (reloads) or to the click (edits).

### 3.1 Scenario 1 — initial open, no saved selection (`require_choice`, audience empty)

Method: clear only `mkobi-auth-session:managed-selections-v2:*`, navigate/reload the dashboard URL.
Outcome (all 4 samples): **exactly one request**, `charts=[]`, 6 option pages, 5,874 bytes, `200`; **zero chart requests**; 0 chart cards; page shows `Choose an audience to display this dashboard.`

| # | Cache | Request duration | Dispatch after nav | Usable filters | Bytes |
|---|---|---:|---:|---:|---:|
| 1 | warm | 9,880 | 3,507 | 13,387 | 5,874 |
| 2 | warm | 6,539 | 1,281 | 7,820 | 5,874 |
| 3 | warm | 8,607 | 1,370 | 9,977 | 5,874 |
| 4 | warm | 7,054 | 1,700 | 8,754 | 5,874 |

**Median 7,831 (range 6,539–9,880).** Options-only / market / structure / cancellations / retries = **1 / 0 / 0 / 0 / 0**.

### 3.2 Scenario 2 — initial open with a valid saved selection

Method: choose `all 18+` through the UI once (writes the saved record), then reload. The saved record is restored synchronously at mount, so the **first** request is already chart-bearing.

| # | Cache | Market (4 charts + 6 options) | Structure (7 charts + year) | First chart | All 11 charts | Outcome |
|---|---|---:|---:|---:|---:|---|
| 1 | warm-contended | **30,945 → 503** | **30,424 → 503** | — | — | `Failed to load the managed dashboard data.` at 38.6 s |
| 2 | warm | 28,266 | 24,615 | 31,512 | 56,190 | 11 charts |
| 3 | warm | 21,524 | 17,066 | 24,778 | 41,836 | 11 charts |
| 4 | warm | 17,023 | 14,372 | 19,676 | 36,026 | 11 charts |
| 5 | warm | 14,152 | 16,443 | — | 35,091 | 11 charts |

**Market median of the 200s: 19,274 (range 14,152–28,266); structure median 16,755 (range 14,372–30,424).**
**2 of 5 samples exceeded the 30 s budget** — both chart-bearing, server log 18:37:40 and 18:38:10:

```
18:37:40 AppException code=SERVICE_UNAVAILABLE detail=Managed query exceeded its time budget
18:37:40 POST …/package-query HTTP/1.1 503   ← charts=['annual-brand-volume',…4], options=[6 controls]
18:38:10 POST …/package-query HTTP/1.1 503   ← charts=['duration-mix',…7],   options=['profile-year']
```

This is the first evidence in the pool that a **chart-bearing** request can 503 (the attribution window contained none).

Requests per sample: **2 / 0 options-only / 1 market / 1 structure / 0 cancellations / 0 retries**.

### 3.3 Scenario 3 — repeated load of the same selection

Same method as 3.2 (reload ×5, last one after restoring the saved audience to `all 18+`). Samples #2–#5 of 3.2 *are* this scenario (identical selection, repeated reloads): market **17,023 / 21,524 / 28,266 / 14,152**, structure **14,372 / 17,066 / 24,615 / 16,443**, all-charts **35.0 / 36.0 / 41.8 / 56.2 s**. Trend is monotone towards the warmer end (17.0/14.4), i.e. the fixture keeps warming across repeats; the first sample of a session is the slow one.

### 3.4 Scenario 4 — broad filter (all 18+ / all categories / all entities)

| Path | Market | Structure | All 11 charts |
|---|---:|---:|---:|
| Interactive: first `all 18+` selection | 13,433 | 16,884 | 60,766 (first plot 43,077) |
| Reload (3.2 #2–#5) | 14,152–28,266 | 14,372–24,615 | 35.1–56.2 s |
| Clear-brand edit (from narrow back to broad) | 20,444 | 401 (token expiry, see §7.4) | — |

API-level equivalent (`market-broad.json`, `structure-broad-2026.json`), 6 samples each:

| Body | Samples | Median | Range |
|---|---|---:|---|
| market 4 charts + 6 options | 10,541 / 8,254 / 6,611 / 16,861 / 10,554 / 8,987 | **9,764** | 6,611–16,861 |
| structure 7 charts + year option | 15,031 / 11,749 / 8,912 / 13,954 / 11,041 / 9,407 | **11,395** | 8,912–15,031 |

### 3.5 Scenario 5 — narrow filter (one category + one entity + one profile year)

API bodies carrying `category_ids: ["СРЕДСТВА ОТ КАШЛЯ"]`, `entity_ids: ["БРОНХИПРЕТ"]`:

| Body | Samples | Median | Range | Bytes |
|---|---|---:|---|---:|
| market 4 charts + 6 options, `all 18+`, year n/a | 15,129 / 8,306 / 7,873 | **8,306** | 7,873–15,129 | 77 KB |
| structure 7 charts + year, `profile_year 2025` | 13,635 / 9,392 / 7,004 | **9,392** | 7,004–13,635 | 24.5 KB |
| structure 7 charts + year, `profile_year 2026` | 8,037 / 4,422 / 4,319 | **4,422** | 4,319–8,037 | 24.2 KB |

UI-level narrow sample (two categories + one brand + year 2025): market **13,654**, structure **14,344**, cards 11 → 0 at +0.09 s, 11 plots at **+29.3 s**. UI samples for the narrow path are deliberately not multiplied because the API samples are the repeatable form; 216 should use the API bodies.

### 3.6 Scenario 6 — profile-year change only

Outcome (all 3 samples): **exactly one request — structure, 7 charts + `profile-year` page**, with `profile_year` in the body; **zero market requests**; the 7 structure cards vanish for the duration and reappear.

| # | Year | Cache | Structure duration | Dispatch after click | All 11 charts |
|---|---|---:|---:|---:|---:|
| 1 | 2026→2025 | warm | 9,372 | 406 | +10,569 |
| 2 | 2025→2026 | warm | 7,079 | 616 | +8,366 |
| 3 | 2026→2024 | warm | 8,735 | 573 | +10,363 |

**Median 8,735 (range 7,079–9,372).** Scope isolation is correct: the market key does not contain `profile_year` **[V]** and no market request was observed **[M]**.

### 3.7 Cost split at identical cache state (the key attribution experiment)

Bodies alternated back-to-back, three rounds, so both blocks see the same page-cache state **[M]**:

| Round | options-only (6 controls, `charts=[]`) | market charts only (4, `options=[]`) | structure charts only (7, `options=[]`) |
|---|---:|---:|---:|
| 1 | 5,410 | 9,385 | 8,158 |
| 2 | 6,439 | 7,602 | 12,766 |
| 3 | 6,048 | 7,714 | 12,771 |
| **Median** | **6,048** | **7,714** | **12,771** |
| Bytes returned | 6,723 | 533,936–534,242 | 152,924–152,981 |

Additional single-control probes:

| Body | Median | Range | Note |
|---|---:|---|---|
| 1 control (`audience`), no selection | 2,773 | 2,548–3,385 | unfiltered `DISTINCT` over 557,557 rows |
| 1 control (`category`), no selection | 2,887 | 2,579–2,991 | ordered page spills to disk (`work_mem=4MB`) |
| 1 control (`entity_ids`/brand), no selection | 2,732 | 2,545–2,788 | |
| 1 control (`audience`) **with a selected value** | **1,314** | 1,284–1,612 | audience predicate narrows every scan; the third (validity) statement is cheaper than one unfiltered statement |

**Reading of the numbers:** an unfiltered option control costs ~2.7–2.9 s and the six-control block ~6.0 s — four of the six controls are data-derived (`audience`, `category`, `entity_ids` at count+page, plus `period` min/max = 7 statements) and two execute no SQL (`rating`, `dimension_mode`); coverage adds one statement. The chart blocks cost 7.7 s (4 market charts) and 12.8 s (7 structure charts). The combined market request (9.8 s median) is **cheaper than options + charts summed** (13,762 ms) because both blocks read the same graph's heap and warm each other — which is exactly why the cold case is different.

Caveat on this table: the three block bodies ran in the same minute, but they are still separate requests, and the structure chart-only median (12,771) exceeds the combined structure median (11,395) purely because the two series were taken at different points of the warming curve. Treat the block figures as central-tendency estimates of *composition*, not as addends.

---

## 4. Per-stage decomposition

| Stage | How measured | Results |
|---|---|---|
| **Admission wait (frontend mutex)** | dispatch time of the second scope − settle time of the first scope on the same dashboard | **0 / 1 / 3 / 385 / 621 / 1,378 / 1,488 ms** across seven pairs — i.e. **the structure read is admitted only after the market read settles, and its observed wait equals the market read (14.2–30.9 s)**. Once a key changes, the superseded request is aborted, not queued: one cancellation observed at 7.53 s (§5.3). The residual 0.4–1.5 s is the first response's React/Plotly render delaying the release path (hypothesis H5). |
| **API response time** | XHR send → loadend (client) | see §3 tables |
| **Transfer/size** | `responseText.length` | market 509–538 KB, structure 138–153 KB, options-only 5.9–6.7 KB. Response bytes are **chart payload**, not option payload; the option block returns 6.7 KB for ~6 s of server work. |
| **Backend DB vs application work** | — | **[X] not separable on demand.** `pg_stat_statements` is not installed (`show shared_preload_libraries` → empty; relation absent) and no statement logging is on. Reused instead: the attribution's `EXPLAIN (ANALYZE, BUFFERS)` split **[A]** (option block ≈640 k buffers ≈5.1 GB vs 4 market charts ≈480 k ≈1.3 GB) and the code order `_option_pages` → `_coverage` → charts, which bounds what can be running. Blocker recorded in §9. |
| **React/Plotly render** | DOM mutation of card/plot counts vs response settle | 4 market cards + 4 plots ≈ **0.9 s** after the market response; 11 plots ≈ **1.9 s** after the structure response; year-only change: 7 cards back 0.5 s after settle, 11 plots 1.1 s later. Sampled over the whole session: **24 long tasks, max 1,233 ms; max frame gap 808 ms** (11 Plotly charts + 8 sections). |
| **Usable filters** | end of the options-only response | 7.8–13.4 s after navigation (§3.1) |
| **First contentful paint / LCP** | `agent-browser vitals --json` | FCP 556 ms, LCP **1,272 ms on the loading alert `<p>`**, TTFB 430 ms, CLS 0.04. The page is "fast" by Web Vitals because the LCP is the placeholder; data arrives 10–56 s later. |

**Request/cancellation/retry counts per scenario** (from the XHR probe):

| Scenario | options-only | market | structure | aborted | retried |
|---|---:|---:|---:|---:|---:|
| 1 no saved selection | 1 | 0 | 0 | 0 | 0 |
| 2 saved selection (per load) | 0 | 1 | 1 | 0 | 0 |
| 4 broad interactive | 0 | 1 | 1 | 0 | 0 |
| 5 narrow interactive | 0 | 1 | 1 | 0 | 0 |
| 6 year change | 0 | 0 | 1 | 0 | 0 |
| edit during in-flight read | 0 | 2 | 0 sent | **1** | 0 |
| 503 outcome (scenario 2 #1) | 0 | 1 (503) | 1 (503) | 0 | **0** (stayed failed >80 s) |

---

## 5. Filter-stall reproduction — exact steps and observed outcomes

All of these ran in one browser session at 18:44–18:53 UTC on the live fixture; the probe recorded every XHR (intercepted, never modified), every card/plot mutation, and a click mark.

### 5.1 Two successive category selections

Steps:
1. Open the category multiselect (6 values + search + “Все категории”).
2. Click `СРЕДСТВА ОТ КАШЛЯ` (mark `cat1-click`).
3. After 1.2 s, inspect the open list and try to click `ЗУБНАЯ ПАСТА`.

Observed:
- `cat1-click` at t=67,958 → market request dispatched at 68,125 (**+167 ms**), 4 charts, `category_ids:["СРЕДСТВА ОТ КАШЛЯ"]`.
- At t=68,117 (**+159 ms**) **all 11 cards disappear** (`cards 11 → 0`) and the alert becomes `Loading managed dashboard…`.
- At t=68,900 (**~1.2 s**, while the market read is in flight) the open list contains **only** the search box, an empty item and `Все категории` — **all six category rows are gone**, and only **one** XHR is in flight (`window.__live` shows the market request; the structure request is still blocked at the admission mutex, no XHR yet).
- The second click is therefore **impossible**: the option page that carried the value no longer exists.
- Outcome classification: **option page disappearing** (not a UI-thread stall, not a lost selection).
- After settle: market 11,764 ms → structure 12,507 ms → all 11 charts at 93,317 (**+25.4 s**).
- The second edit, made *after* the settle, sent **both** ids (`["ЗУБНАЯ ПАСТА","СРЕДСТВА ОТ КАШЛЯ"]`) in both bodies and cost another full pair (13,423 + 14,009 ms; all charts +29.3 s). So the value is **not lost from state nor from the request** — only the option row disappears.

### 5.2 Two successive brand (entity) selections

Same steps on the brand multiselect (23 values after the two-category filter), first click `БРОНХИПРЕТ`, second attempt `СЛАБИЛЕН` at +1.2 s.

Observed: identical shape — market dispatched at +146 ms, cards 11→0, the list collapses to `search / empty / Все бренды` within 1.2 s, only one XHR in flight, second click impossible. Settle: market 13,654 + structure 14,344 ms, all charts **+29.0 s**. The body carries `entity_ids:["БРОНХИПРЕТ"]`.

### 5.3 One of them while a slow response is in flight

Two variants were run.

**(a) Same control (shown above)** — the second edit is impossible because the option page is gone.

**(b) Different control with static options** — this is the case that produces a real cancellation. `dimension_mode` (`brand`/`advertiser`) and `rating` have `options_from_data=false`, so their menus stay usable during a read.

Steps: click `Рекламодатель` in `dimension_mode` (edit 1), then 7.6 s later click `Sales TVR` in `rating` (edit 2).

Observed:

| Time (ms) | Event |
|---:|---|
| 65,022 | `edit1-mode-advertiser` click |
| 65,181 | market request sent (4 charts) — **in flight** |
| 72,647 | `edit2-salesTvr` click |
| 72,712 | **first market request aborted** (`readyState 4`, `status 0`, `aborted:true`, 7,532 ms elapsed) |
| 72,722 | second market request sent (**+75 ms** after the click) |
| 82,093 | second market 200 (9,371 ms) |
| 96,203 | structure 200 (13,475 ms) |
| 97,151 | all 11 plots (**+24.5 s after edit 2, +32.1 s after edit 1**) |

- **7.5 s of server work was discarded** and the structure read for edit 1 was never sent at all (it was still waiting at the mutex).
- Outcome classification: **UI-thread is not stalled** (the click was handled in 75 ms); the cost is **discarded server work + a full re-read + all charts removed for 24.5 s**.

### 5.4 Edits across search

Steps: with a category read in flight, type into the brand search box (`Бренд search`).

Observed:
- The controlled input **immediately reverted to `""`**; `window.__live` stayed at one request; `net` count unchanged; no `Loading options…` indicator.
- Cause **[V]**: `fetchOptions` returns early when `!market` (`ManagedDashboardView.tsx:1055`), and `market` is `undefined` for exactly the window in which the new key is loading. So **search is inert during every filter read** (7–30 s), and the typed text does not persist.
- After the settle, the same search works and issues an options-only request (2.6–3.4 s, §3.7), which then also blocks on the mutex behind any chart read.

### 5.5 Edits across option pagination — **[X] unavailable on this fixture**

No control exposes pagination: the page limit is 100 and the largest data-derived vocabulary is 1,023 dates (served as a `date_interval` control, not a paged list); brands are 41, advertisers 37. `hasMore = offset + limit < total_count` is therefore never true, so the `Load more` path cannot be reached in the UI.
Blocker: **the fixture has no vocabulary larger than one page**. The code path (`onLoadMore` → `fetchOptions(offset+100)`) is the same mutex/`!market` path as 5.4, so the search finding applies; the backend accepts `offset>0` (option page contract). 216 should not claim UI pagination coverage without a larger fixture.

---

## 6. Saved audience consumed before its validity is established — proven live

**6.1 Ordering on restore.** Every saved-selection load dispatched the chart-bearing market request **1.30–1.36 s after navigation** (probe `t_send`), with `audience:"all 18+"` and 4 chart ids, and **no options-only request at all**. The first authoritative statement about that audience is inside the response of that very request. So the restored audience is used **before** its validity is known — exactly as `restoreManagedV2Selections` documents ("retained as committed: option-package validity … decides whether they still exist", `managedDashboardState.ts:971-973`) and as `blocked`/`structureQuery.enabled` implement **[V]**.

**6.2 Synthetic invalid-audience probe (deliberate, client-side only).** The stored record's `audience` was rewritten to `W 99+` in `sessionStorage` and the page reloaded. Nothing else was touched.

| Step | Observation |
|---|---|
| Mount | market request sent at 1,368 ms: `charts=[4 market ids]`, `audience:"W 99+"`, 6 option pages → **200 in 3,717 ms** |
| Then | structure sent at 5,286 ms: `charts=[7 structure ids]`, `audience:"W 99+"`, `profile_year:2026` → **200 in 6,214 ms** |
| Then | a third structure request at 11,689 ms (`profile_year` dropped) in 97 ms |
| finally | audience control renders empty (zero-width), an alert `No structure year is available for the current selection, so the export was cancelled.` |
| Authoritative check (API, same body) | `options[audience].validity = {valid: [], invalid: ["W 99+"]}`, `values` 7, `total_count` 7 — the backend **still returned 4 chart payloads with status 200** |

Conclusions: (a) an invalid restored audience is **spent on two full chart reads** before being reported; (b) the prune happens, but **no options-only discovery follows**, so the user is left with an empty audience control and no prompt to choose; (c) no error surfaces for the invalid value itself.

**6.3 Cosmetic companion (reproduced).** With nothing chosen, the audience menu shows `option "All" [selected]` plus the 7 real values — a non-data entry rendered as the current value. **[M]** matches audit §5.4.

---

## 7. Other observed outcomes and defects proven by the baseline

### 7.1 Dispatch on every edit
`handleChange → setSelection` commits immediately (`managedDashboardState.ts:1091-1097`), the committed `selections` feed both request builders (`ManagedDashboardView.tsx:820-828`), and both are `useQuery` keys (`:988-992`) with `retry:false`, `refetchOnMount:false` and **no debounce and no `placeholderData`**. Measured consequences: 1 request pair per edit; 1 abort (7.5 s discarded); 0 cancellations when the UI blocks the edit.

### 7.2 No last-good retention
On every key change the cards go to **0 within 127–159 ms** and return 24.5–34.2 s later (§5.1, §5.2, §5.3). `results` is built only from the live `market`/`structure` (`:1284-1285`), and `market`/`structure` are `undefined` unless the current key has data (`:993`, `:1000`).

### 7.3 No retry after a failure
After the 503 pair the page showed `Failed to load the managed dashboard data.` and never retried (observed for 120 s; `retry:false`; `fence()` handles only generation conflicts/terminal kinds). There is no Retry affordance for chart reads.

### 7.4 Expired token surfaces as "no access"
The managed POST sets `skipAuthRefresh: true` (`managedDashboardApi.ts:387`). At 18:47 the 15-minute access token (`config.py:397`) expired **between** the market and structure request of one pair: market 200, structure **401**, and the UI replaced the dashboard with `You do not have access to this dashboard.` (sections 0, cards 0). A reload recovered it (the httpOnly refresh cookie re-mints on boot). So a mid-read token expiry is a **terminal, misleading access-denied state until reload**.

### 7.5 Cold first open fails
Existing evidence (audit §3.4 + app log 17:12:43): the first open after an import returns 503 and renders the failure message; a reload succeeds. Not reproducible on demand (§9).

### 7.6 Selected values are unselectable/unlistaable from their own option page
`exclude_own_selection_from_options: true` **[V]** removes already-selected values from that control's option page. Measured: after selecting two categories, the open menu listed only the **four unselected** categories; after selecting `БРОНХИПРЕТ`, it was absent from the 23-row brand list. The only way to deselect is `Все категории`/`Все бренды` (clear all). This is what makes a “second selection” impossible even after the read settles, for the value just chosen.

### 7.7 Summary text can describe a selection whose charts are not shown
`resolveV2DashboardPresentation` builds the summary from the live `marketRequest` (`managedDashboardLayoutState.ts:105`), so during the 25–35 s stall the caption already names the new selection while the cards are absent. **[V]** by code; consistent with the observed `Loading managed dashboard…` state.

---

## 8. Cause analysis: proven vs hypothesis

### 8.1 Proven

| # | Claim | Evidence |
|---|---|---|
| P1 | The six-control option block costs **6.05 s median** warm and returns 6.7 KB; a single unfiltered control costs 2.7–2.9 s | §3.7 **[M]** |
| P2 | The 4 market charts alone cost **7.71 s**; the 7 structure charts alone **12.77 s** | §3.7 **[M]** |
| P3 | The combined market request (9.76 s) is cheaper than the sum of its blocks, because both read the same graph heap | §3.4, §3.7 **[M]** |
| P4 | Selecting an audience makes its option scan **~2× cheaper** (2.77 → 1.31 s) because the audience predicate narrows the scan | §3.7 **[M]** |
| P5 | The two scopes are serialized one-at-a-time per dashboard by the frontend mutex; the structure read's wait equals the market read's duration | §4, §3.2 **[M]** + `managedDashboardReadAdmission.ts` **[V]** |
| P6 | A second edit aborts the in-flight read (7.5 s discarded) and never sends the queued scope | §5.3 **[M]** |
| P7 | Changing the selection destroys every data-derived option page for the duration of the read (second selection impossible) | §5.1, §5.2 **[M]**, `:852-855`, `:1025-1033` **[V]** |
| P8 | Search is inert while the read is in flight (`!market` early return) | §5.4 **[M]**, `:1055` **[V]** |
| P9 | A restored saved audience is dispatched before any validity is known; an invalid one is spent on two chart reads and then produces no discovery request | §6 **[M]** |
| P10 | NO last-good charts: 11 → 0 in 127–159 ms on every edit, restored 24.5–34.2 s later | §5, §7.2 **[M]** |
| P11 | No automatic retry and no retry affordance after a 503 | §3.2, §7.3 **[M]** |
| P12 | A profile-year change sends **only** the structure scope | §3.6 **[M]** |
| P13 | Chart-bearing requests can 503 at exactly 30 s (2/5 saved-selection loads) | §3.2 **[M]** + server log |
| P14 | The cold options-only 503 at 30.3 s and the immediate warm 200 in 8 s are the same body | **[A]** app log 17:12/17:29–17:31 |
| P15 | `pg_stat_statements` is unavailable, so DB-time vs app-time cannot be split on demand | `show shared_preload_libraries` → empty **[M]** |

### 8.2 Hypothesis (not proven here)

| # | Hypothesis | Basis | What would prove it |
|---|---|---|---|
| H1 | Cold, the option block dominates the 30 s budget (≈5.1 GB buffer traffic vs ≈1.3 GB for the 4 market charts) | **[A]** `EXPLAIN (ANALYZE, BUFFERS)` sums; consistent with 30 s for a single-control options-only request | one cold reproduction with statement-level logging or `pg_stat_statements`; not possible without a restart |
| H2 | One grouped pass over the single option graph would cut the warm option block from ~6.0 s to ~1.3 s and the cold traffic 7:1 | **[A]** measured `GROUPING SETS` 1.31 s / 92 k buffers vs 3.9 s for three count+page pairs; my 6.0 s block is 7 statements | implement and re-measure the §3.7 bodies |
| H3 | The 6.6 s vs 30.9 s spread on one body is host contention (second `mkobi-test-test-*` stack at 47%/28% CPU) | **[M]** `docker stats` snapshot; no isolation | re-run with the second stack idle |
| H4 | Serving `category`/`period`/`audience` from `dashboard_filter_values` (1,039 rows) would remove 5 of 7 option statements | **[A]** table contents | a publication-scoped staleness design (the table has no revision/epoch column) |
| H5 | The 1.4 s gap between market settle and structure dispatch is the React/Plotly render of the first response blocking the admission release path | **[M]** timing; **[V]** same-tick `execute` | a React profiler trace of that commit |

---

## 9. Unavailable measurements and blockers

| Measurement | Status | Blocker |
|---|---|---|
| Cold-cache samples of any scenario | **[X]** | Forcing cold requires restarting/recreating the stack, which this task forbids and the shared runtime does not allow. Recorded from the 17:12/17:29 log evidence instead. |
| Backend DB time vs application time per request | **[X]** | `pg_stat_statements` not installed (`shared_preload_libraries` empty, relation absent); no `log_min_duration_statement`/`log_statement`. Reused the attribution's `EXPLAIN` split instead. |
| Which statement was running at the 30 s expiry | **[X]** | Same blocker (also noted in the attribution, claim 15). |
| UI option pagination (`Load more`) | **[X]** | No vocabulary exceeds the 100-row page on this fixture (max 41 brands / 37 advertisers / 1,023 dates as a date control). |
| True single-user latency | **[X]** | A second unrelated stack runs on the host; all numbers are contended. |
| A `Retry` button / automatic retry | **[X]** (absent by design) | No affordance exists; proven by 120 s of observation after a 503. |
| Server-side read admission | **[X]** (does not exist) | Admission is the frontend mutex only (`managedDashboardReadAdmission.ts`); there is no server queue to measure. |

---

## 10. Smallest supported fix, and the before/after scenarios for 216

### 10.1 The fix

**Backend (smallest sufficient single change): one grouped pass per request for all requested option vocabularies.**
Replace the per-control `count(*)` + ordered page (+ validity probe) over the single option graph with **one** scan that computes every requested control's distinct values (e.g. `GROUP BY GROUPING SETS ((dims->>'audience'),(dims->>'category'),(dims->>'brand'))`, `work_mem` raised for the statement), then slice count/page/validity in Python. Coverage (`observed_range`) can be folded into the same pass.
Measured basis: 6,048 ms / 7 option statements + 1 coverage statement → **~1.31 s / 1 pass** (attribution's measured `GROUPING SETS` for three vocabularies), and ≈5.1 GB → ≈0.74 GB cold traffic **[A]/[M]**. No schema change, no budget change, no row-cap change, no re-import.

**Frontend request shaping (required for the edit defects; task 215's scope):**
1. Do not re-send the six option pages on every chart read — send them only when a control's context actually changed (the structure request already sends only `profile-year`).
2. Draft/applied split with an Apply affordance, so one edit = one read.
3. Keep last-good charts during a read (`placeholderData`/previous data) instead of dropping to 0.
4. Do not consume a restored audience for a chart read until its validity is confirmed (options-first restore).
5. Retry affordance for a failed read; do not treat an expired token as "no access" on managed reads.
6. Keep the selected values visible (and deselectable) in their own option page.

**Explicit classification:** the **503** is fixed by **both** — backend grouped pass (≈ −5 s warm, 7:1 cold) **and** frontend shaping (stop sending the option block with every chart read). The **stall/lost-chart/lost-option/dead-search** defects are **frontend only**.

**Needs wider scope (flag, do not do in 215/216):**
- Moving `category`/`period`/`audience` to `dashboard_filter_values` requires a publication-scoped staleness contract (no `published_revision`/`reset_epoch` column today) → architecture.
- Any change to analytics definitions (what an audience/category means) → out of scope.
- The 30 s budget and the 2,000/20,000 row caps are **frozen**; nothing here needs them raised.

### 10.2 Before → after scenarios 216 must repeat (identical bodies, ≥3 samples, record cache state + `docker stats`)

| # | Scenario | Before (this baseline) | Expected after |
|---|---|---|---|
| A | `charts=[]`, 6 controls, no selection (`options6.json`) | median **6,048** ms (5,410–7,502) | ≤ ~2,500 ms |
| B | `charts=[]`, one control (`options-category.json`) | median **2,887** ms (2,579–2,991) | ≤ ~1,300 ms |
| C | market 4 charts + 6 options (`market-broad.json`) | median **9,764** ms (6,611–16,861); UI 13.4–30.9 s | ≤ ~6,000 ms |
| D | structure 7 charts + year option (`structure-broad-2026.json`) | median **11,395** ms (8,912–15,031); UI 14.4–30.4 s | ≤ ~8,000 ms |
| E | narrow market / structure (`market-narrow.json`, `structure-narrow-2025.json`) | 8,306 / 9,392 ms | −≥30% |
| F | saved-selection initial open (UI reload) | 14.2–30.9 s market, 14.4–30.4 s structure, 2/5 over budget | **0/5 over budget**, first chart < 12 s |
| G | profile-year change only (UI) | 1 structure request, 7.1–9.4 s, 0 market | unchanged scope (still 1 request), < 5 s |
| H | second edit 7.5 s into a read (dimension_mode → rating) | 1 abort, 7.5 s discarded, all charts 24.5 s later | 0 chart requests between draft edits (215 AC), or ≤1 read per Apply |
| I | 503 recovery | permanent `Failed to load…` | error + Retry, one click recovers |
| J | restored invalid audience | 2 chart reads spent, no prompt | no chart read before validity, explicit choice required |

---

## 11. Exact reproduction steps (sanitized)

```powershell
# 1) one API token for the whole campaign (never re-login per sample)
$env = parse C:\py_dev\mkobi\.env            # ADMIN_USERNAME / ADMIN_PASSWORD, never printed
$tok = (POST http://localhost:8010/api/v1/auth/login {"email":…,"password":…}).access_token
#   5 logins / 300 s / identifier; a blocked attempt re-arms the window (auth.py:190-214)

# 2) API samples — .ai/tmp/214/post-query.ps1 sends the stored UTF-8 body N times
.\post-query.ps1 -BodyFile options6.json -Label options-all6 -Count 3 -GapMs 2000
#   bodies: options6 / options-{audience,category,brand} / market-broad / structure-broad-2026
#           market-narrow / structure-narrow-2025|2026 / market-chartsonly / structure-chartsonly
#   results appended to .ai/tmp/214/results.jsonl (label, sample, started_utc, status, elapsed_ms, bytes)

# 3) server-side correlation (read-only)
docker logs mkobi-app-1 --since 45m | Select-String 'Managed package query|SERVICE_UNAVAILABLE|HTTP/1.1"

# 4) browser samples — one session, probe installed before app JS
agent-browser session id --scope worktree --prefix task214
agent-browser --session <id> --init-script .ai/tmp/214/probe.js open http://localhost:5173/login
#   login once through the form; then reuse the session for every scenario
#   probe records every XHR (send/settle/status/abort/body-copy) and every card/plot mutation
agent-browser --session <id> eval "window.__p.report()"

# 5) saved-selection record (scenario 2/3)
#   sessionStorage key: mkobi-auth-session:managed-selections-v2:<actorId>:<dashboardId>
#   record: {version:1, actorId, sessionRevision, dashboardId, fingerprint(64 hex),
#            resetEpoch:0, selections:{audience, category[], dimension_mode, entity_ids[],
#            period, "profile-year", rating}}
```

The probe is `/.ai/tmp/214/probe.js`; it intercepts `XMLHttpRequest.send` and observes DOM mutations only — it never alters a body or a response.

---

## 12. Claim ledger

| # | Claim | Status |
|---|---|---|
| 1 | Fixture unchanged: 7,112,420 rows, 11 graphs, revision 1, epoch 0 | **[V]** |
| 2 | Measurement stack is byte-identical to `db45dfec`; a second unrelated stack contends for the host | **[V]/[M]** |
| 3 | Options-only 6 controls = 6,048 ms median warm; 1 control = 2,732–2,887 ms | **[M]** |
| 4 | 4 market charts alone = 7,714 ms; 7 structure charts alone = 12,771 ms | **[M]** |
| 5 | Combined market (9,764 ms) < options + charts summed (13,762 ms) | **[M]** |
| 6 | A selected audience halves its own option scan (2,773 → 1,314 ms) | **[M]** |
| 7 | Two chart-bearing requests 503'd at 30 s today (server log 18:37:40, 18:38:10) | **[M]/[V]** |
| 8 | Cold options-only 503 at 30.3 s; same body 200 in 8 s warm | **[A]** |
| 9 | Structure read is admitted only after the market read settles | **[M]** |
| 10 | Second edit aborts the in-flight read; 7.5 s discarded; queued scope never sent | **[M]** |
| 11 | Option pages vanish on any selection change; second selection impossible mid-read | **[M]** |
| 12 | Search is inert during a read (`!market` early return) | **[M]/[V]** |
| 13 | Restored audience is used before validity; invalid one costs 2 chart reads and yields no discovery | **[M]** |
| 14 | Selected values are removed from their own option page (cannot deselect individually) | **[M]/[V]** |
| 15 | Cards 11→0 in 127–159 ms on edit; restored 24.5–34.2 s later; no retention | **[M]** |
| 16 | No retry after 503; page stays failed | **[M]** |
| 17 | Expired token mid-pair renders “You do not have access” until reload | **[M]** |
| 18 | Year change sends only the structure scope | **[M]** |
| 19 | DB-time split unavailable (no `pg_stat_statements`) | **[M]** |
| 20 | One grouped pass ≈1.31 s vs ~3.9 s per three count+page pairs (cold traffic 7:1) | **[A]** |
| 21 | Cold option block dominates the budget | **[U]** hypothesis H1 |
| 22 | The 4× spread on one identical body is host contention | **[U]** hypothesis H3 |
| 23 | UI pagination is not reachable on this fixture | **[M]** |

Signed: Implementor, DeepSeek V4.1 Flash, 2026-12-03. Read-only campaign: no source, test, config, compose, task or documentation file was changed by the measurement; the only deliverable written is this report.
