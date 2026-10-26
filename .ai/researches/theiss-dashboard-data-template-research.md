# Theiss dashboard: PDF and input mapping research

## Purpose and evidence boundary

Research date: 2026-10-26. This is a specification research artifact, not an implementation or a full-data audit.

- **HIGH, observed:** all ten pages of `data/tmp_uploads/theiss/template.pdf` were rendered at 120 DPI with `pdfplumber`/PDFium and visually inspected. The PDF is largely raster artwork; extracting its text alone misses nearly all labels and chart structure.
- Render evidence: `.ai/tmp/theiss-spec/template-page-1.png` through `template-page-10.png`. `.ai/tmp/theiss-spec/template-text.json` preserves the extractable text, including historical source footnotes. These are temporary evidence artifacts and are not required at dashboard runtime.
- **HIGH, observed within a bounded sample:** only the header and first 20,000 records of `data/tmp_uploads/theiss/data/data_table_20261023-114606_1.csv.gz` were read. The same bounded sample was re-read for numeric diagnostics. No other data file was opened and the representative file was not fully scanned.
- `.ai/tmp/theiss-spec/input-sample.json` and `input-sample-additional.json` preserve aggregate diagnostics. Input files were unchanged. No database, application runtime or production pipeline was exercised.
- **Not established by independent data inspection:** total row count, full date range, completeness of prior years, all audiences/categories/channels, overlap between files, and full-data error rates. The Product Owner separately confirmed that the 35 files are disjoint shards partitioned by dates/channels/audiences; this is a business/source-contract decision, not a result of a full-data scan.

The template uses banks and several inconsistent historical periods. The real sample contains pharmaceutical and dental brands. The Product Owner confirmed that the PDF is a chart/filter template only: actual brands, years and values must come from loaded data, without copying the reference's bank names, historical years or example totals.

## Confirmed user constraints

1. Keep only rows where the supplied `Competitor` flag is `yes`.
2. Brand is `brandName_clean`; category is `articleLevel4Name_clean`.
3. Do not substitute `BrandReport` for clean brand. They differ even in the sample: two retained rows have clean brand `ЭВАЛАР`, subbrand and `BrandReport` `ЭВАЛАР ФИБРАЛАКС`.
4. Investigate enough data to map structure; a full scan of all files is unnecessary for specification.
5. The final dashboard has **11 charts**. The latest Product Owner correction keeps only the page 4 duration design (absolute stack length, percentage labels and `Av`) and places it side-by-side with page 5's ad-type chart, using page 5's paired layout. Page 5's alternate duration design is excluded. All other chart types remain required. This supersedes the earlier instruction to keep both duration panels.
6. The global rating selector offers `TVR` -> `RtgPerSum`, `TVR20″` -> `StandRtgPerSum`, `SalesTVR` -> `SalesRtgPerSum`, and `SalesTVR20″` -> `StandSalesRtgPerSum`. Initial selection is `RtgPerSum` (`TVR`). Use these owner-approved friendly labels and keep the raw field IDs as stable bindings.
7. The 35 files are disjoint shards of one source set, partitioned by dates/channels/audiences. Later incremental uploads add new periods. Sum matching additive groups within the initial set and publish once; do not implement each shard as a separate overwrite.
8. Brand multiselect controls **display grouping**, not row eligibility. Selected clean brands appear individually; every unselected brand is folded into `OTHERS`. All eligible data after other filters remains in the denominator. There is no dynamic top-N or brand-selection row exclusion.
9. `AWW = sum(all selected ratings in the period) / count(weeks whose summed selected rating is strictly greater than the user-configurable threshold)`. Below/equal-threshold weeks remain in the numerator. Add a numeric threshold control scoped to the scatter/profile query state; it is not a generic range predicate and must not filter raw rows.
10. Duration `Av = 20 * sum(standardized rating) / sum(raw rating)` within the selected rating family: Rtg/StandRtg or SalesRtg/StandSalesRtg. Preserve duration-zero rows in the ratio, including their supplied positive raw and zero standardized values.
11. Normalize channel by stripping the suffix beginning at the first literal ` (` (space followed by opening parenthesis; owner mask ` (*`), then merge matching base channel names. Prime `N/A` is explicit unknown.
12. One shared year selector controls all profile charts C05 and C07-C11. There are no independent per-group year states. Annual comparisons, weekly comparison and scatter remain outside this profile-year scope unless a further requirement explicitly changes that.
13. Incremental upload overlap handling is deliberately limited: when the incoming period already exists, show one warning with `Load` / `Cancel`. `Load` authorizes the import; do not add other business admission checks, reconciliation gates or deduplication requirements. Existing platform authentication, upload security and structural parsing remain separate established responsibilities, not a new overlap workflow.
14. Scatter C12 compares the **current ISO year**, weeks 1 through the current ISO week number W, with the **previous ISO year**, weeks 1 through the same W. Resolve current year/week at runtime using the user's time context; never substitute the latest loaded year when the current year is missing. Preserve unavailable states for missing periods and label the current week as partial.
15. Scatter summary boxes for `AWW` and average active-week count are required for both periods. There is **no focal-brand highlight**. The Owner confirmed arithmetic means over displayed groups, including pooled OTHERS once. Groups with zero qualifying weeks have undefined AWW and are excluded from mean AWW; known zero counts remain in mean active weeks.

## Input contract established from the sample

UTF-8 text, semicolon-delimited CSV inside gzip; numeric fields use comma decimals. The header has 38 columns. The first 20,000 records span 2024-01-01 through 2024-01-31; this is **sample coverage only**, not file or dataset coverage. Of these rows, 9,285 have `yes` and 10,715 have `no`.

The retained sample contains two audiences: `all 18+` (9,111 rows) and `W 30-50 BC` (174 rows). Audience is a dimension; summing across audience universes is analytically invalid. Recommend a required single audience selector, with a default chosen from available data and confirmed by the Product Owner.

| Source field | Canonical role | Required use and cautions |
|---|---|---|
| `Competitor` | Ingestion eligibility | Apply before aggregation and option discovery; do not expose excluded rows via filter options. Trim/case normalization is a proposed ingestion tolerance, not an observed need. |
| `researchDate` | `date` | ISO calendar date, source for period/year/week; do not use `adFirstIssueDate` as exposure date. |
| `articleLevel4Name_clean` | `category` | Global category filter; no fallback to raw category fields. |
| `brandName_clean` | `brand` | Every brand chart and global brand filter. |
| `advertiserName_clean` | `advertiser` | Recommended clean advertiser filter. User explicitly required clean brand/category; clean advertiser is a supported recommendation. |
| `targetAudience` | `audience` | Required single selection; retain audience through every aggregate. |
| `RtgPerSum` | Confirmed global measure `TVR` | Sum supplied values. Confirmed initial selection; raw denominator for ordinary-family Av. |
| `StandRtgPerSum` | Confirmed global measure `TVR20″` | Sum supplied values. Ordinary-family Av numerator; do not apply standardization again. |
| `SalesRtgPerSum` | Confirmed global measure `SalesTVR` | Sum supplied values. Sales-family Av denominator; preserve the owner-approved label without inventing additional exporter semantics. |
| `StandSalesRtgPerSum` | Confirmed global measure `SalesTVR20″` | Sum supplied values. Sales-family Av numerator; do not apply another standardization. |
| `QuantitySum` | `placements` additive diagnostic | Sample has `1,0` (9,075 retained rows), `2,0` (191), `3,0` (19); one row is not necessarily one placement. Not required by the now-approved Av/AWW formulas; retain for source diagnostics if useful. |
| `adStandardDuration` | `duration_seconds` | Exact numeric category for duration charts; sample 0, 5, 10, 15, 20. Do not hardcode only these values. |
| `adTypeName` | `ad_type` | Ad-type share chart; sample `Ролик`, `Спонсорская заставка`, `Спонсор`, `Погода: спонсор`. |
| `adDistributionTypeName` | `distribution` | Distribution share chart; sample `Сетевой`, `Орбитальный`. |
| `adPrimeTimeStatusName` | `prime_status` | Prime share chart; sample `Прайм-тайм`, `Вне прайм-тайм`, `N/A`. |
| `adPositionTypeName` | `position` | Position share chart; sample `Первый`, `Второй`, `Средний`, `Предпоследний`, `Последний`, `Вне блока`. |
| `tvCompanyName` | `channel_raw` -> `channel` | Channel share chart. Apply confirmed first-` (` suffix stripping and merge additive values before computing channel shares. |

The other fields (raw category hierarchy, raw advertiser/brand/subbrand, model, creative text and notes, creative identifier, first creative issue date, program metadata, numeric position/prime identifiers and break size) are unnecessary for the pictured charts unless a later business rule needs them. `subbrandName_clean` is predominantly empty (8,529 retained sample rows) and is not a required filter in the template.

### Numeric and zero-duration diagnostics

- **HIGH, sample observation:** for nonzero `RtgPerSum`, `StandRtgPerSum / RtgPerSum` is approximately 0.25 for 5 sec, 0.5 for 10 sec, 0.75 for 15 sec, 1 for 20 sec, and 0 for 0 sec. Rounding is present at about 1e-6 in the ratio for small values. This supports a 20-second normalization inference but does not prove the exporter's full metric contract.
- There are 56 retained duration-zero sponsor/weather-sponsor rows. They have positive raw ratings, zero standardized ratings, prime `N/A`, and position `Вне блока`. A duration of zero is therefore not evidence of a nonexistent placement.
- Never multiply any `*RtgPerSum` by `QuantitySum`: the rating fields are already supplied sums. `QuantitySum` remains a useful separate placement diagnostic; approved duration Av and active-week calculations do not depend on it.
- Parse every selected rating field and placement count explicitly; do not let decimal-comma values remain strings. Report missing/invalid dates, required clean dimensions, eligibility flags and numeric values with a defined reject/quarantine rule; do not silently coerce bad values to zero.

## Full chart inventory

The reference contains **12 visible chart panels** across pages 1-9. The final approved implementation inventory below contains **11 charts**: keep page 4's duration design and omit page 5's alternate duration design. Place the retained duration chart C05 beside ad-type chart C07 in the paired layout shown on page 5. All other chart types remain required. Page 10 contains controls only.

Source-panel identifiers remain stable for traceability: C06 denotes the excluded page 5-left duration reference and is intentionally absent from the implementation table. Its visible heading was `Хронометраж`, its horizontal absolute stacks had numeric duration legend values including 0,5,6,8,10,15,16,17,20,25,30,35 and a scroll indicator, and its segment labels used absolute `K` values. These absolute segment labels are not a second chart requirement. The retained duration design still uses actual observed durations, including valid source values outside the historical legend.

Notation below: `M` is exactly one of the four confirmed supplied rating measures, selected globally and summed after mandatory eligibility, one audience, and applicable non-brand filters. Clean brand supplies source identity; the brand display selector folds unselected brands into `OTHERS` rather than excluding them. Examples are **illustrative arithmetic**, not totals from the full dataset. Template metric labels are historical examples; owner-approved labels and raw field bindings determine the implemented rating measure.

| ID / PDF page | Observed form and labels | Source mapping and calculation | Example and unresolved behavior |
|---|---|---|---|
| C01 / p1 left | Vertical annual stacked bars; years 2022, 2023, 2024; colored bank segments and `OTHERS`; total labels above bars, absolute labels within segments | Group eligible rows by calendar year of `researchDate` and display brand; selected clean brands remain separate, all unselected fold to OTHERS; segment = `sum(M)`, total = sum of segments | Year 2024: A=100, B=200, others=50 -> total 350. Selecting only A yields A=100, OTHERS=250 and unchanged total350. |
| C02 / p1 right | Annual 100% stacked bars, same brands/colors; percent labels | Use same annual display-group totals as C01; share = `100 * display_group_total / eligible_year_total`; denominator retains all brands after non-brand filters; zero denominator -> no percentage | Selecting A: A=100/350=28.57%, OTHERS=250/350=71.43%. Never precompute percentages and sum them. |
| C03 / p2 | Grouped vertical bars: x brands including `OTHERS`, series 2022/2023/2024, absolute labels abbreviated `K` | Same annual clean-brand totals, pivot year into traces | A: 2023=100, 2024=150. Shared brand ordering/colors must be stable across years; ordering criterion needs a declared rule. |
| C04 / p3 | Weekly stacked brand bars plus gray line labelled `ПРЕДЫДУЩИЙ ГОД`; total labels above bars; dates shown 27/10/2025 through 6/7/2026 | Derive `week_start` from exposure date; display-group/week `sum(M)`; line=previous-year total under the same non-brand filters. Brand display selection cannot change total/line. Document the implementation's week matching and missing/partial-week handling | Week10 current A30,B20 ->total50; prior comparable total40. Proposed matching is prior ISO year and same ISO week, with missing/partial coverage explicit. The line is one eligible-universe total, not one line per brand. A static reference alone does not establish a unique matching algorithm. |
| C05 / p4 design, p5-left layout slot | Horizontal absolute stacked duration bars; labels show within-brand percentages, right-side `Av ... s`; x title `TRPs, все 30-60 BC`; large `ХРОНОМЕТРАЖИ`; legend 5/10/15/20/25/30; source 01-06.2021; footnote includes sponsor bumpers | Group display brand + exact `adStandardDuration`; length=`sum(M)`, label=within-group share. Av=`20*sum(standard)/sum(raw)` for selected family, including duration0 values as supplied | Ordinary raw sums400 and standardized sums350 -> Av17.5sec under either TVR or TVR20″ selection. A0sec raw100/standard0 plus20sec raw100/standard100 -> Av10sec. This is the only duration chart, beside C07. |
| C07 / p5 right | Horizontal 100% stacked bars by ad type, heading `Тип ролика`; legend truncates multiple source names; large `Ролик` and sponsor segments | Group brand + `adTypeName`; segment share = type M / total brand M | A roll=80,sponsor=20 -> 80%/20%. Use full raw labels in tooltip; do not infer/trust truncated legend strings as an authoritative closed list. |
| C08 / p6 left | Horizontal 100% stacks, heading `Распространение`; legend `Орбитальный`, `Сетевой` | Group brand + `adDistributionTypeName`; within-brand share of M | A orbital=20, network=80 -> 20%/80%. Preserve additional real categories instead of dropping them. |
| C09 / p6 right | Horizontal 100% stacks, heading `Прайм`; legend `Вне блока`, `Вне прайм-тайма`, `Прайм-тайм` | Group display brand + `adPrimeTimeStatusName`; within-group share of M | Owner confirmed `N/A` is explicit unknown, not template `Вне блока`. Don't derive prime from time because no airing time field is supplied. |
| C10 / p7 | Horizontal 100% stacks, heading `Позиция`; legend `Первый`, `Второй`, `Средний`, `Предпоследний`, `Последний`, `Вне блока` | Group brand + `adPositionTypeName`; within-brand share of M | A first=20,last=30,middle=50 -> 20/30/50%. Preserve source position classes; do not calculate from `adPositionId` without documented semantics. |
| C11 / p8 | Vertical 100% stacks by brand (including `OTHERS`), heading `Канал`; channel color legend, percent labels; legend extends to bottom edge | Group display brand + channel normalized by first-` (` suffix stripping; sum values before within-group channel shares | `ПЕРВЫЙ КАНАЛ (СЕТЕВОЕ ВЕЩАНИЕ)` and `ПЕРВЫЙ КАНАЛ (ИНТЕРНЕТ)` merge. Channel1=30,channel2=70 ->30%/70%. Never merge already-computed percentages. |
| C12 / p9 | Paired-period scatter with dashed arrows; heading `НЕДЕЛЬНЫЕ ВЕСА YTD VS YA`; x `# недель в эфире`; y `AWW, TRPs`; gray prior and blue current points; reference boxes `AWW` and `Av # of weeks`; historical source2020-06.2021, all30-60BC. Reference focal highlight is explicitly omitted by owner | Current ISO year weeks1..W vs previous ISO year weeks1..W, where W is runtime current ISO week. Sum weekly M per display group; X=count(weeks with M strictly>threshold); Y=sum(ALL period M)/X. Summary boxes use arithmetic means over displayed groups including OTHERS once, separately per year. No highlight; threshold affects denominator only | Weekly M5,20,8 at threshold10 ->X1,Y33, not20. At threshold20 ->X0, unavailable AWW excluded from mean AWW. No fallback to latest loaded year. |

### Scope and grouping implications

- PDF pages 4, 5, 6, 7 and 8 each repeat a three-tab year selector (2022/2023/2024, 2024 selected) with the source caption `Фильтр относящийся к последующей группе графиков` (filter for the following chart group). It establishes **group-local** scope, not a global year restriction.
- Owner confirmed one shared local year across the retained profile charts C05 and C07-C11. C05 and C07 form the duration/ad-type pair. Implement one state/control for this profile section, not repeated independently controlled years.
- Annual comparisons C01-C03 need multiple years and must not be accidentally narrowed to one year by a local profile selector. Weekly and YTD/YA views need their own comparison period behavior.
- The PDF has no visible navigation tabs, drilldowns, export control, graph editor or upload control. Do not infer these from chart-tool glyphs visible on p5.
- Chart legends are visible; interactive legend filtering behavior is not established by a static PDF.
- `OTHERS` is visible in C01-C03 and C11. Owner subsequently confirmed explicit selected-brand display grouping plus the pooled remainder; do not introduce top-N or convert the display selector into data filtering.

## Every pictured filter and its data binding

| Control | PDF evidence | Proposed binding and behavior | Decision boundary |
|---|---|---|---|
| Category | p10 `Категория`, selected `All` | Values from retained `articleLevel4Name_clean`; global to all charts | Single category + All vs multiselect not determinable from screenshot. All must include only eligible data. |
| Period | p10 `Период`, two date inputs 1/1/2021 and 11/30/2024 plus dual-ended slider | Inclusive range on `researchDate`; synchronize inputs/slider and expose loaded min/max. C12's effective comparison dates follow its confirmed runtime current/prior ISO-year rule | Example dates are not Theiss coverage. Label actual partial periods; do not let a historical data-range default replace C12's required current year. |
| Rating type | p10 `Тип рейтингов`, selected `TVR` in reference | Confirmed global measure selector: TVR/RtgPerSum; TVR20″/StandRtgPerSum; SalesTVR/SalesRtgPerSum; SalesTVR20″/StandSalesRtgPerSum | Initial default TVR/RtgPerSum is confirmed. All rating-based panels switch together; Av uses the corresponding raw/standard family ratio. |
| Audience | p10 `Аудитория`, selected `all 20-45` | Required one `targetAudience`; global | `all 20-45` is not observed in bounded Theiss sample and must not be fabricated as an available option. |
| Advertiser | p10 `Рекламодатель`, `Multiple selections` | Multiselect clean advertiser; OR within selected values, AND with other global dimensions | Decide cascaded option behavior and missing selection when category changes. |
| Brand | p10 `Бренд`, `Multiple selections` | Confirmed display multiselect: selected clean brands separate, every unselected brand OTHERS; never a row predicate | Annual denominator includes the whole eligible universe after other filters. Literal empty selection pools every brand into OTHERS; initial selected-brand list still needs a default. |
| Profile year | p4-p8 2022/2023/2024 segmented tabs | One shared year control across C05 and C07-C11; derive values from eligible loaded dates | Shared scope confirmed; default latest available year is a recommendation, not hardcoded2024. |
| Active-week threshold | Owner extension to reference | Numeric scalar threshold scoped to C12 query state; weekly summed selected M must be strictly>threshold to count as active; numerator keeps every period rating | Not a retired generic range filter, not a raw-row predicate. Example10 is illustrative; initial threshold and bounds remain to specify. |

No `Competitor` control is pictured or needed: it is a mandatory ingestion predicate supplied by the user. No subbrand or channel filter appears on the global-filter page.

## Business questions that block an accurate specification

Already resolved: disjoint initial file shards, later period-exists warning with Load/Cancel and no extra business admission checks, all11 chart forms, rating labels/default, brand display grouping/denominators, duration Av/zero rows, channel normalization, unknown prime, one shared profile year, current/prior ISO-year scatter periods through current week, required summary boxes, and no focal highlight. Do not ask these again. Ordinary UI defaults and edge handling may be documented as implementation proposals rather than reopening resolved business rules.

**All blocking Product Owner questions are resolved.** Required scatter summary boxes use arithmetic means over displayed groups, including pooled OTHERS once. Exclude undefined AWW from mean AWW; retain known zero qualifying-week counts in mean active weeks. If no group has defined AWW, its summary is unavailable. Pooled OTHERS follows confirmed global display grouping; aggregate its weekly ratings before thresholding.

## Approved calculation details and pooled-group checks

Let S be eligible records after non-brand global filters and any applicable shared profile year. Let g(b) equal a selected clean brand b, otherwise OTHERS. Brand grouping never removes records from S.

- **Annual share:** `sum(M where g(b)=group, year=y) / sum(M where year=y)`. Selecting fewer display brands cannot change the year denominator or total.
- **Within-group mix:** first sum M by display group and segment, then divide by the display-group total. Channel normalization also happens before these sums.
- **Duration Av family:** TVR or TVR20″ -> `20*sum(StandRtgPerSum)/sum(RtgPerSum)`; SalesTVR or SalesTVR20″ -> `20*sum(StandSalesRtgPerSum)/sum(SalesRtgPerSum)`. Selecting raw versus standardized within one family must not change Av. Sum supplied fields; do not restandardize or substitute `sum(duration*M)/sum(M)`. If the raw denominator is zero, recommend unavailable.
- **AWW:** compute W(g,w)=sum(M) for group g and week w. N(g)=sum of all period M, including ratings from weeks with W<=T. K(g)=count of distinct weeks with W>T. AWW(g)=N(g)/K(g). If K=0, recommend unavailable. The threshold is strict: equality is inactive.
- **Pooled OTHERS consequence for scatter:** if unselected A and B each rate6 in the same week and T10, their pooled weekly rating12 counts as one active week. Testing each brand first would incorrectly return zero active weeks for the pooled group. This follows the approved grouping and AWW formulas; aggregate before the nonlinear threshold and explain the behavior in acceptance examples.
- **Never fold final ratios:** unselected A with total100/channel1=100 and B with total900/channel1=0 yield OTHERS channel1=100/1000=10%, not the sum/mean of100% and0%. The same principle applies to Av and AWW: pool additive inputs, then divide/apply threshold.
- **Threshold acceptance:** weekly M5,20,8 at T10 ->N33,K1,AWW33; at T20 ->N33,K0,unavailable. This deliberately differs from an average restricted to above-threshold weeks.
- **Scatter clock and ISO boundary:** compute runtime ISO year Y and week W; compare (Y,weeks1..W) against (Y-1,weeks1..W). ISO week-year can differ from the Gregorian calendar year around January1; use ISO-year/week membership consistently, not calendar-year predicates combined with ISO week numbers. This is an implementation correctness constraint, not another Product Owner question. Keep current-week partial labels, unavailable prior week53 when that ISO year has none, and actual coverage metadata. Do not fabricate observations or replace Y with a year inferred from the data.
- **Scatter summaries:** require both AWW and mean active-week boxes in both periods. No focal brand configuration, annotation or highlight is required. Average displayed groups, including OTHERS once; never combine already-pooled and underlying groups. Example A:(AWW100,weeks2), B:(undefined,0), OTHERS:(50,1) ->mean AWW75, mean weeks1. At threshold10, weekly2,5,8 ->sum15,weeks0,undefined AWW excluded from mean AWW.
- **Incremental overlap:** one period-exists warning with Load/Cancel is the complete added business interaction. After Load, proceed with the confirmed import using existing platform protections; do not introduce additional overlap/deduplication/source-identity gates.

## Feasible data-shaping approaches

### A. One very detailed common aggregate

Retain date, audience, category, advertiser, brand, duration, ad type, distribution, prime status, position and channel in every persisted dimension tuple, with four additive ratings and optional placement diagnostics. The four rating sums already provide all approved duration-Av numerator/denominator bases.

**Benefit:** arbitrary combinations of pictured global filters remain answerable without raw event retention. **Cost:** near-event cardinality, larger JSONB/query overhead, and unnecessary cross-products for each chart. First-20k sampling cannot establish a safe row cap or storage size.

### B. Several explicit aggregate datasets sharing global dimensions (preferred for specification)

Use a versioned family of datasets sharing date/audience/category/advertiser/brand, with exactly one extra profile dimension where needed: duration, type, distribution, prime, position or channel. A day/brand base supports period and annual totals; a compatible daily or weekly series supports weekly comparisons and active weeks. Keep all four additive rating sums; these also suffice for the approved duration ratio. Placement counts may remain diagnostics. Preserve individual clean brand in saved bases: display grouping must be recomputed from the current selection, not frozen into an ingestion-time OTHERS. Identify dataset/grain explicitly; never sum repeated totals across different cube families.

**Benefit:** bounds each chart's dimensionality and prevents detailed profile tuples from being mistaken for display rows. **Cost:** intentional repetition of common totals, multiple datasets to publish consistently, and a need for service-level query aggregation rather than frontend summation. A separate weekly cube cannot support arbitrary partial-week date filtering by itself; retain a daily basis or explicitly restrict week selection. Persisting multiple cube families must match the actual aggregate key/query contract, to be resolved by architecture research.

### C. Store final chart-ready numbers at ingestion

Precompute annual shares, AWW and fixed current/prior comparisons for one predefined context.

**Benefit:** simple display. **Cost:** ratios and distinct week counts are not additive under arbitrary brand/category/date filters or APPEND; changing filters can make results wrong. **Not recommended** as the primary data contract. Query-time chart views may cache approved derived results over additive bases.

Preferred direction B is an architectural inference, not current implementation evidence. The parent architecture report must decide the smallest integration compatible with actual storage/query code.

## Calculation and acceptance consequences

- Every displayed number, available filter option and comparison line must derive only from `Competitor=yes`.
- Global dimensions must survive all relevant aggregates; pre-aggregating away advertiser or category breaks later filtering.
- Round for display only, after summation and division. A stacked 100% bar may visually round labels to 99%/101%; avoid changing underlying values to force text totals without a declared rounding policy.
- A zero denominator is unavailable/empty, not zero percent. Present zero rating is distinct from absent data. A missing prior year is unavailable, not proof that last year's value was zero.
- Preserve additive bases: percentages follow non-brand eligibility and display folding; duration Av follows selected-family standard/raw sums; active weeks follow pooled weekly rating threshold. APPEND cannot add saved percentages, averages or week counts.
- One audience must apply consistently to every numerator and denominator. Rating selection applies to the same saved audience dimension; do not sum repeated audience universes.
- Profile-year controls need scope tests proving they do not narrow annual comparison panels.
- A minimal worked acceptance fixture can contain selected and unselected brands, two years, two audiences, both competitor values, two durations, sponsor duration zero, channel suffix variants and repeated placement counts. Prove invariant whole-universe share denominator under brand display selection, raw/standard Av invariance within one family, retained zero-duration ratio inputs, normalized-channel merging, strict threshold with below-threshold numerator retention, pooled OTHERS threshold order, current/prior ISO-year scatter membership and partial-week labels, no latest-loaded-year fallback, required summary boxes without highlight, the approved averaging population, and exactly the requested period-exists Load/Cancel interaction.
- Before the first real import, perform a controlled batch validation to establish required years/audience coverage and actual cardinality. This is a later implementation/import check, not a claim that this research profiled every file.

## External source check and remaining evidence gap

An official Mediascope page was located: [Advertising monitoring](https://mediascope.net/services/monitoring/advertising/). It describes monitoring products and delivery schedules but does **not** define this export's `RtgPerSum`, `StandRtgPerSum`, `SalesRtgPerSum`, or `StandSalesRtgPerSum` dictionary. Search did not establish an authoritative public exporter field contract. Generic advertising glossaries are insufficient to assign additional terminology to these columns. The Product Owner supplied the exact TVR/TVR20″/SalesTVR/SalesTVR20″ labels and field bindings; preserve that contract without inferring further exporter semantics. No public dictionary blocker remains.

The PDF source footnotes on pages 4 and 9 cite historical Mediascope periods and audience `all30-60BC`, including sponsorship bumpers. They establish what those historical examples say, not the source/coverage/methodology of the new data export.
