# 355 — Supported Plotly weekly zoom labels: reproduction, approach comparison and verdict

**Task:** `.ai/tasks/todo/355-prove-plotly-weekly-zoom-label-feasibility.yaml` (`research`; gate for **356**, verification owner **316**)
**Source finding:** `THF-11` — `.ai/plans/93-theiss-dashboard-rework-and-ingestion-observability.md:21` ("Weekly Dynamics keeps the original tick subset during zoom … 355 → 356 only if a supported Plotly solution works → 316"), dispatch rule 2 at `:37` ("For THF-11, return any verified public-API limitation without vendor modification")
**Revision:** `6116c7574aeaaaf4352ffc7acdca4ec912cffb74`, branch `worktree/mkobi-glowing-comet-9d9742e8`, tree clean before and after this task
**Worktree:** `C:\py_dev\mkobi\.worktrees\glowing-comet`
**Read-only:** no production source, test, config, task, plan or doc file was modified; no Git mutation. The only writes are this report and throwaway artifacts under `.ai/tmp/355/`. One throwaway `vite` server and one `agent-browser` session were started for the rendered probe and are stopped at the end.
**Prior evidence reused:** `.ai/research/313-theiss-weekly-label-geometry.md` (§4.2 pitch budget, §6.1 autorange padding, §8 date semantics), `.ai/tasks/done/310-show-week-start-dates-on-theiss-weekly-axis_DONE.yaml`, `.ai/tmp/audit-346-347-355-356.md` (F-09, F-10, F-11, §5.4).

---

## 0. What this report claims, and how each claim was obtained

| Class | Meaning | Where |
|---|---|---|
| **Source-verified** | Read in the locked plotly.js 4.3.1 / react-plotly.js 4.1.0 packages under `frontend/node_modules` | §2, §3, §4 |
| **Compiled (arithmetic)** | Produced by the shipped builder through its real seam in a throwaway vitest probe under `.ai/tmp/355/` | §2.2 |
| **Rendered** | Measured in a throwaway host page: the real `plotly.min.js` 4.3.1, the real compiled figure, real DOM mouse events, real `Plotly.relayout`/`Plotly.react` | §2.3, §3, §4, §5 |
| **Not obtained** | Named explicitly in §9 | — |

Nothing here is mocked: the host page is served from `.ai/tmp/355/host`, loads the repository's own `frontend/node_modules/plotly.js-dist-min/plotly.min.js` (4.3.1) and the figure JSON written by the probe. No product route, PDF or PNG artifact was produced; those remain 316's.

---

## 1. Installed versions (exact, from `frontend/package-lock.json`)

| Package | Declared (`frontend/package.json`) | Locked | Runtime role |
|---|---|---|---|
| `plotly.js` | `^4.3.1` (`:31`) | **4.3.1** | type-only imports on screen; the installed `src/` is the authority cited below |
| `plotly.js-dist-min` | `^4.3.1` (`:32`) | **4.3.1** | the offscreen export renderer (`managedChartExportRenderer.ts:142`) and this probe's host page |
| `react-plotly.js` | `^4.1.0` (`:38`) | **4.1.0** | the on-screen renderer behind `PlotlyComponent.tsx` |

Reported by the running build itself: `Plotly.version === "4.3.1"` (`event-evidence.json` → `boot.version`).

---

## 2. Current behaviour and reproduction

### 2.1 The mechanism (source-verified, code anchors at this revision)

* `categoricalAxis` (`managedChartV2Figure.ts:257-270`) always emits `type:'category'`, `categoryarray` = **every** week id, and `tickmode:'array'` + `tickvals`/`ticktext` = the budgeted subset.
* `marketStack` (`:931-946`) computes that subset once, from `weeklyLabelBudget(categories, type, stackPlotWidth(...), numericTotals)`, and pins the range: `{ tickangle: -90, range: [-0.5, categories.length - 0.5], autorange: false }` (`:960-963`).
* `weeklyLabelBudget` (`:1149-1174`) is a pure function of `(ids, type, plotWidth, totalTexts)`. **Its input has no viewport/range parameter**, so no zoom can change the result. That is the whole defect: the drawn tick set is a constant of the full range.
* Nothing observes Plotly events: `PlotlyComponent.tsx:10-15` declares only `data`, `layout`, `config`, `style`; `:39-53` forwards only those four. No `onRelayout`, no `revision`, no `uirevision` anywhere in `frontend/src` (grep; matches audit F-09).
* `ManagedChartRenderer.tsx:239-243` hands the compiled figure straight to that wrapper.

### 2.2 Compiled evidence (real builder, 130-week G04 fixture, width 1838, screen typography)

Probe `.ai/tmp/355/probe355.test.ts` (passes 1/1) compiles the figure through `convertManagedChartPresentation` and writes `.ai/tmp/355/out/figure-wide.json`, `figure-narrow.json` (1200 px), `figure-phone.json` (390 px), `figure-dateaxis-linear.json`, and `.ai/tmp/355/out/reproduction.json`:

| Quantity | Value |
|---|---|
| categories / plot width | 130 / **1610** px (`stackPlotWidth`) |
| drawn ticks | **65** (ordinals `0,2,4,…,60,62,65,67,…,129`; the `62→65` jump is the documented rounding slack of `round(k(N-1)/(n-1))`) |
| pinned range | `[-0.5, 129.5]`, `autorange: false` |
| totals drawn | 33 |

The **symptom, quantified on the real compiled figure** — ticks that fall inside a window vs weeks that fit:

| Window (fractional ordinals) | weeks visible | visible band pitch | every week fits (≥ 24 px) | static labels drawn | labels an app recompute would draw |
|---|---|---|---|---|---|
| `[20.4, 46.6]` (26 weeks) | 26 | 61.5 px | yes | **13** (every other) | 26 |
| `[20.2, 32.4]` (12 weeks) | 12 | 132.0 px | yes | **6** | 12 |
| `[20.3, 26.4]` (6 weeks) | 6 | 263.9 px | yes | **3** | 6 |

### 2.3 Rendered evidence (real Plotly 4.3.1, real DOM, real events)

Host page `.ai/tmp/355/host/index.html`, served by `frontend/node_modules/.bin/vite .ai/tmp/355/host --port 5199 --strictPort`, driven by `agent-browser 0.45.0` (`window.runAll()`, Chrome 158). Canvas: 1838 px wide, measured plot length **1611** px (the builder models 1610; the 1 px is `automargin`).

| State | Axis range | drawn labels | min gap between label boxes | overlaps |
|---|---|---|---|---|
| full range (control) | `[-0.5, 129.5]` | **65** (`01/01/2024 … 22/06/2026`) | 9.8 px | 0 |
| programmatic fractional relayout `[20.3, 26.4]` | `[20.3, 26.4]` | **3** (`03/06`, `17/06`, `01/07/2024`) | 513.2 px | 0 |
| real box zoom (6.1 bands dragged) | `[19.7545…, 25.8873…]` | **3** (`20/05`, `03/06`, `17/06/2024`) | 510.4 px | 0 |
| pan (dragmode `pan`, 2-band drag) | `[21.2996…, 27.3996…]` | **3** | 513.2 px | 0 |
| double click (reset) | `[-0.5, 129.5]` | **65** | 9.8 px | 0 |
| **after the app recompute of §5** — 6-week window | `[19.7545…, 25.8873…]` | **6** (every visible week) | 247.7 px | 0 |
| …12-week window | `[40.2, 52.4]` | **12** (every week) | 117.0 px | 0 |
| …26-week window | `[60.4, 86.6]` | **26** (every week) | 46.5 px | 0 |
| …24-week window | `[60.2, 84.6]` | **24** (every week) | — | 0 |
| …1.3-week fractional window | `[20.3, 21.6]` | **1** (`27/05/2024`) | — | 0 |
| …range panned past the data start | `[-5, 5]` | **6**, clamped to `2024-W01…W06` | 146.1 px | 0 |
| …full-range reset | `[-0.5, 129.5]` | **65** | 9.8 px | 0 |

So the reported defect reproduces exactly (`3` labels for a 6-week window that fits 6), and it is a *tick-selection* defect, not a rendering defect: there is 500 px of free space between two adjacent drawn labels.

Narrow end (390 px card, measured plot length **191** px, model 162): full range 7 labels / min gap 15.9 px; a 26-week window recomputes to stride 4 → 7 labels / gap 14.2 px; 12-week → stride 2 → 6 labels / 16.3 px; 6-week → stride 1 → 6 labels / 16.3 px. No overlaps at any state.

---

## 3. Event payload evidence (the exact shapes an implementation must consume)

All payloads below were emitted by plotly.js 4.3.1 into a `gd.on('plotly_relayout', …)` handler; the source that composes them is `dragbox.js:758-765` (`updates[ax._name + '.range[0]'] = ax.range[0]`, i.e. **linearized category ordinals**) and `plot_api.js:1764-1802` (`gd.emit('plotly_relayout', specs.eventData)`).

| Gesture | Events observed | Payload (verbatim) |
|---|---|---|
| **programmatic** `Plotly.relayout(gd, {'xaxis.range[0]':20.3,'xaxis.range[1]':26.4})` | 1 `plotly_relayout` (+ 1 `plotly_afterplot`) | `{"xaxis.range[0]": 20.3, "xaxis.range[1]": 26.4}` |
| **box zoom** (real mouse drag) | **8 `plotly_relayouting`** during the drag, then **1 `plotly_relayout`** | `{"xaxis.range[0]": 19.754500310366232, "xaxis.range[1]": 25.88733705772812}` |
| **pan** (dragmode `pan`) | 8 `plotly_relayouting`, 1 `plotly_relayout` | `{"xaxis.range[0]": 21.299627560521415, "xaxis.range[1]": 27.399627560521413, "yaxis.range[0]": 0, "yaxis.range[1]": 3026.821705426357}` |
| **double click** (1st, `doubleClick:'reset+autosize'` reset arm) | 1 `plotly_doubleclick`, 1 `plotly_relayout` | `{"xaxis.range": [-0.5, 129.5], "yaxis.autorange": true}` |
| **double click** (2nd, even → autosize arm) | **no event** in this harness — see the caveat below | — |
| **`xaxis.autorange: true`** (the even-click autosize arm, called directly) | 1 `plotly_relayout` | `{"xaxis.autorange": true}` → the axis becomes **`[-7.539309484193012, 136.539309484193]`**, i.e. the ~10 % **padded** autorange of research 313 §6.1 |
| **resize** (host 1838→1200 + `Plotly.Plots.resize`) | **none** | `plotLength` and `_fullLayout.width` stayed 1611 / 1838: the compiled layout carries an explicit `width`, so plotly's own resize does nothing. A card resize is the app's `ResizeObserver` (`ManagedChartRenderer.tsx:114-135`) **recompiling** the figure. |
| **`Plotly.relayout`** with `xaxis.tickvals`/`xaxis.ticktext` | 1 `plotly_relayout` carrying the applied attributes | the two attributes are `editType: 'ticks'` (`layout_attributes.js:103` for `tickvals`, `:615` for `ticktext`), so plotly performs a tick-only redraw (`plot_api.js:1784`) and no trace is recalculated |
| **`Plotly.react`** with new `tickvals`/`ticktext` and the same range | **no `plotly_relayout`** (only `plotly_afterplot`) | — |
| **`Plotly.react`** with a freshly compiled layout while zoomed | no `plotly_relayout`; the axis **snaps back** to `[-0.5, 129.5]` | — |

Four consequences that must drive the design:

1. **Fractional boundaries are native.** The event carries raw float category ordinals (`19.754500310366232`), the same coordinate space as the pinned `range`. No category-name resolution is needed; `categoryarray.indexOf` is only needed to turn an ordinal back into a key.
2. **`plotly_relayout` fires once per gesture; `plotly_relayouting` fires per mouse-move.** Subscribing only to `plotly_relayout` yields exactly one recompute per zoom/pan.
3. **Pan also edits the hidden y axis** (`yaxis.range[0]/[1]`). The weekly x-tick model must read only the x range and must not care that y moved.
4. **A reset that arrives as `autorange: true` unpins the axis** and reintroduces the 10 % padding that research 313 §7 item 3 and task 310 removed. Any handler must translate it back to `[-0.5, N-0.5]`.

**A fifth fact, discovered in the prototype and material to the boundary:** `Plotly.newPlot`/`relayout`/`react` **mutate the layout object they are given** and keep a reference to it (`plot_api.js:2669` `gd.layout = layout`; react-plotly.js's own README warns "this component may _mutate_ its `layout` and `data` props"). My first probe revision was invalidated by exactly this: a "pristine" baseline copy silently contained the user's zoom. The compiled figure held in `presentation.figure.layout` is therefore **not** an immutable value once it has been rendered, and 356 must treat it as such (never compare against it, never derive "what the figure would draw at full range" from it).

**Harness caveat on the double click.** Plotly registers a double click by counting mousedowns inside `doubleClickDelay` and, after `clickFn`, dispatches its own synthetic `click` on `initialTarget` (`dragelement/index.js:254-256`). With fully synthetic `MouseEvent`s that synthetic dispatch throws (`initialTarget` is null on the second pass), so the click train does not advance cleanly and the **even** (autosize) click produced no event. The odd click did produce `plotly_doubleclick` + `plotly_relayout` (recorded above), and the autosize arm was proved by calling `Plotly.relayout(gd, {'xaxis.autorange': true})` directly. A real user double click is not affected by this harness artifact.

---

## 4. Approach comparison on the locked version

### 4.1 (a) Stock tick configuration — **partially capable, and the missing half is the part we need**

| Candidate | Density adapts on zoom? | Text is the ISO Monday? | Verdict |
|---|---|---|---|
| **category axis, `tickmode:'auto'`, no `tickvals`** | **Yes.** Rendered: full range → 65 labels (`2024-W01, 2024-W03, …`), zoomed to a 6-week window → **6** labels. Plotly derives `nt = axisLength / bigFont(fontSize)` (`axes.js:736-751`) and a nice integer `dtick` over the visible span (`:764-765`, `:1152-1202`). | **No.** `formatCategory` prints `ax._categories[Math.round(x)]` (`axes.js:2130`), and `ticktext` is honoured **only** when `tickmode === 'array'` (`axes.js:1851, 1862-1878`). A category axis has no per-category custom text API. | Rejected: density is native, **text is impossible** without leaving the axis type. |
| **category axis + `ticklabelindex`** | Mechanism exists, but it is an **offset** ("draw the label for the minor tick that is n positions away"), not a stride. | No. | **Rejected: not coerced at all.** `axis_defaults.js:62-64` coerces `ticklabelindex` only for `type === 'date' || 'linear'`; the weekly axis is `type:'category'` (`layout_attributes.js:714-728`: "Only for axes with `type` *date* or *linear*"). Verified in the installed 4.3.1 source (audit F-10 confirmed independently). |
| **date axis, `tickmode:'auto'`** | Yes, but on the *date* grid: rendered at the full range it drew **9** labels at month-ish steps; zoomed to one week it drew **7 labels on 7 consecutive days**. | Format is `%d/%m/%Y`, but the labelled instants are no longer the ISO Mondays. | Rejected: week grid not preserved. |
| **date axis, `tickmode:'linear'`, `dtick: 7 d`, `tick0: 2024-01-01`** | **No.** Rendered at the full range: **108 ticks, 107 overlapping pairs** — linear mode draws every tick and hides none. Zoomed to a week: 1 tick. | Yes at the full range (every Monday), no at intermediate zooms. | Rejected: reintroduces the pre-168 overlap defect. |
| **date axis + `ticklabelindex: 2`** (the library's dedicated mechanism) | No. Rendered: still **108 labels, 107 overlaps** at the full range, and the labels are now **Wednesdays** (`03/01/2024, 10/01/2024, …`) because the attribute shifts the label to a neighbouring tick. | No — the offset breaks Monday alignment. | Rejected on both counts. |

**Date-axis semantic test (required by the task):**

| Question | Answer | Evidence |
|---|---|---|
| Ordering | Same visual order while every week is present (ISO order = chronological), **but** the identity changes: `categories` are ISO keys sorted by `localeCompare` (`managedChartV2Figure.ts:880`). Replacing keys with `DD/MM/YYYY` would sort lexicographically — `01/02/2024` before `02/01/2024` — so the change is only safe with `YYYY-MM-DD` values, and then every join key changes. | code + arithmetic |
| Hover ids | Changes. Bars' hover text embeds the category id in `customdata` (`series.label(category)` = `` `${category} · ${entity}` ``, `:900`, `:751-756`), so the first hover line stops being the ISO key. The prior-year trace uses `hovertemplate: '%{x}<br>%{customdata}…'` (`:917`) and would print a date instead of the key. Pinned in `managedWeeklyDisplayLabels.test.ts:275-295` (`customdata` lines) and `:614-626` (`bars.x`, `prior.x`). | code + pinned tests |
| Alignment | Bars would be positioned in milliseconds. Today the budget's `plotWidth / N` pitch assumes a **uniform category band**; on a date axis a week absent from the range leaves a hole twice as wide, and bar width is a time interval, not a band. The 310-pinned range `[-0.5, N-0.5]` is meaningless in date space. | code + research 313 §6.1 |
| Full-range export labels | Breaks the existing contract: 108 overlapping labels measured at the full range (needs ≈ 26 on the PNG, 33 on the PDF per `managedWeeklyDisplayLabels.test.ts:168-175`). `ticklabelindex` cannot repair it (it shifts, it does not skip). | rendered + pinned counts |

**Conclusion for (a):** the library's native category density mechanism adapts, but it can only print the category name; the library's native date-label mechanism can print dates, but only on a date axis whose identity, hover and alignment all change, and it does not adapt. No stock configuration delivers *both* halves. This is the **verified public-API limitation** to return under plan 93 rule 2 — and it is a limitation of the tick *text* mapping, not of the tick *density*.

### 4.2 (b) Public `plotly_relayout` → application recompute → apply — **works (primary candidate)**

Mechanism: subscribe to `plotly_relayout`; read `xaxis.range[0]`/`[1]`; map the fractional window to ordinals; recompute the budget on the **visible** pitch; apply the new tick set by `Plotly.relayout(gd, {'xaxis.tickvals': …, 'xaxis.ticktext': …})` (both attributes are `editType: 'ticks'` — `layout_attributes.js:103` and `:615` — so plotly performs a tick-only redraw, `plot_api.js:1784`), or by re-rendering through React (§4.3).

| Requirement | Result | Evidence |
|---|---|---|
| Weeks appear as space permits | Yes — 6/12/24/26 labels for 6/12/24/26-week windows, 0 overlaps | §2.3, `.ai/tmp/355/event-evidence.json` → `G_recompute` |
| Fractional boundaries | Yes — `from 19.754500310366232` → `ceil` → first labelled week 2024-W21; `to 25.887…` → `floor` → last labelled week 2024-W26 | §3, `G_recompute.zoomed` |
| Narrow end | Yes — 390 px, stride 4 at 26 weeks, 14.2 px clearance | §2.3 |
| Range partly outside the data | Yes — clamped, 6 labels, no crash | `G_recompute.outside` |
| Pan | Yes — re-derives once per gesture | `G_recompute.panned` |
| Reset | Yes — returns to the 65-label full-range subset | `G_recompute.fullReset` |
| Resize | The resize is a **recompile**, not a plotly event; the recompute must therefore be expressible as a pure function of `(range, plotWidth)` so a recompile at a new width lands on the right subset | §3 resize row; `M_widthRecompile` |
| Event loop | **None.** Per window: **2 handler calls, 1 application** — the second call is the handler seeing its own tick relayout, recomputing an identical set, and returning without applying. Over 7 windows: 14 handler calls, 7 applications. | `G_recompute`, `G totals` |
| ISO Monday text | Yes — unchanged `weeklyDateLabel(id, weekStarts)` over the recomputed ids | `G_recompute.*.labels` |
| Full-range export | Untouched: `figureFor` builds the export input with `{paletteId, dimensionMode, measureLabel, captions, viewport}` and **no range** (`managedDashboardExport.ts:679-707`), so exports keep the deterministic 65/33/26 subsets | code |
| Viewport preservation | If the range is also echoed into the layout, a recompile keeps the zoom (`H_reactTicks`: range `[20.3,26.4]` preserved, 6 ticks). Without it, a fresh compiled layout snaps back (`I_freshLayoutWhileZoomed`, `M_widthRecompile`). | rendered |

### 4.3 (c) Per-zoom re-render through React with the recomputed budget — **works, and is the better fit for this codebase**

Same model, different transport: store the range in component state, rebuild the figure with it (`weeklyLabelBudget` gains the window), let `react-plotly.js` re-render.

* `Plotly.react` with new ticks and the echoed range: rendered 6 correct labels, **no `plotly_relayout` emitted** (only `plotly_afterplot`) → the react path cannot feed itself. `H_reactTicks`.
* react-plotly.js only re-runs `Plotly.react` when a prop **identity** changes (`chunk-WUFMRSJ6.mjs:119`), so a re-render that produces the same figure object cannot loop.
* The figure stays a pure function of its inputs, which is the repository's existing pattern (`convertManagedChartPresentation`, memoised at `ManagedChartRenderer.tsx:206-209`) and the only form testable without a browser (`managedWeeklyDisplayLabels.test.ts` already compiles the real builder).
* It also fixes the resize gap for free: the range becomes part of the figure input, so a recompile at a new width draws the zoom-appropriate subset instead of snapping back (`M_widthRecompile` is today's behaviour: zoom → resize → `[-0.5,129.5]`, 33 ticks for 1200 px).

### 4.4 (d) Other supported mechanisms — all rejected, with reasons

| Mechanism | Why it does not satisfy the requirement |
|---|---|
| `xaxis.rangeslider` | Supported for category axes (`components/rangeslider/attributes.js:52-53` even documents numeric category ranges), but it adds a second preview axis and a control the product never asked for; it does not change the main axis' tick set. |
| `xaxis.automargin` / `automargin` hooks | Already `true` (`managedChartV2Figure.ts:268`); margins react to the drawn label box, not to a zoom. |
| `xaxis.nticks`, `tick0`/`dtick` on a category axis | `dtick` on a category axis is a category stride and **ignores `ticktext`** (`axes.js:1851`), so it can only thin ISO keys — the same text limitation as (a). |
| `uirevision` | Preserves a **user** GUI edit across `Plotly.react`: with a real drag and `uirevision` unchanged, a fresh compiled layout kept the zoom (`[19.7545…, 25.8873…]`) and drew the **stale 3 ticks**; without `uirevision` it snapped back. So it solves viewport retention but not tick recomputation, and it cannot drive the ticks itself. Useful only as belt-and-braces if the app owns the range anyway. |
| `layout.datarevision` | Forces data re-evaluation; irrelevant to layout ticks. |
| Vendor patch / fork | Prohibited by the task and unnecessary — see §7. |

---

## 5. The prototype (location, what is real)

| Artifact | Purpose |
|---|---|
| `.ai/tmp/355/probe355.test.ts` | Throwaway vitest probe: compiles the real G04 figure at 1838/1200/390 px through `convertManagedChartPresentation`, writes `out/figure-wide.json`, `figure-narrow.json`, `figure-phone.json`, `figure-dateaxis-linear.json`, `out/reproduction.json`, and asserts the static-subset symptom. **1 file / 1 test passed.** Run: `npx --prefix frontend vitest run --config .ai/tmp/355/vitest.config.ts --coverage.enabled=false`. |
| `.ai/tmp/355/vitest.config.ts` | Plain-object config (`include: ['.ai/tmp/355/**/*.test.ts']`, `environment: 'node'`) so the probe can live outside `frontend/` without entering the product gate. |
| `.ai/tmp/355/host/index.html` + `plotly.min.js` + `figure*.json` | The rendered probe: real plotly.js 4.3.1, real figure, real `MouseEvent` drags on `.nsewdrag`, real `plotly_relayout`/`react` calls, real label-box measurement. `window.runAll()` runs every scenario; `window.RESULT` holds them. |
| `.ai/tmp/355/event-evidence.raw.txt` → `event-evidence.json` | The decrypted `window.RESULT` of the final run (v3). |
| `.ai/tmp/355/event-evidence-summary.txt` | One-screen digest of the same, produced by `summarize-evidence.mjs`. |
| `.ai/tmp/355/unpack-evidence.mjs`, `summarize-evidence.mjs` | Throwaway helpers. |

**Real vs mocked:** everything in §2.3, §3 and §4 is real — real library build, real DOM, real events, real relayout. **Mocked: nothing.** What is *substituted* is the product route (no dashboard was served from this worktree) and the fixture (130 synthetic ISO weeks, identical to `managedWeeklyDisplayLabels.test.ts:23-45`). Replay: `.\frontend\node_modules\.bin\vite.cmd .ai/tmp/355/host --port 5199 --strictPort`, then `agent-browser open http://localhost:5199/` and `agent-browser eval "window.runAll()"`.

---

## 6. Interaction with the existing test suites (what 356 can honestly assert)

* `PlotlyChart.test.tsx:20-22` mocks `react-plotly.js`, so it can only prove that the wrapper **forwards** `onRelayout`/`revision` — the meaningful assertion for the wrapper change.
* `ManagedChartRenderer.test.tsx:30-31` mocks `./PlotlyChart` and records `{data, layout, config}` (`:26-28`). Extending that fake to record `onRelayout` lets 356 assert the wiring: "an event with `{'xaxis.range[0]':20.3,'xaxis.range[1]':26.4}` handed to the recorded prop yields a layout whose `tickvals` are the 6 visible weeks and whose `ticktext` are their Mondays".
* The tick model itself is assertable in `managedWeeklyDisplayLabels.test.ts` with no browser at all: `weeklyLabelBudget(ids, type, plotWidth, totals, { from, to })` must satisfy the realised-gap inequality for every window (research 313 §4.2), keep the identity when `capacity ≥ count`, and hold the endpoints.
* Rendered proof of zoom/pan/reset stays with 316, which may reuse `.ai/tmp/355/host`.
* `docs/07-frontend/architecture.md:298-321` documents the fixed-subset policy and the exact per-surface counts; it becomes false and has no owner in 356's `files:` (audit F-12).

---

## 7. Verdict — **go** (public APIs only; no vendor change)

The requirement is achievable on the locked plotly.js 4.3.1 with public APIs only, and a small, bounded seam. The proof is rendered, not inferred: 6/12/24/26-week windows draw 6/12/24/26 ISO Monday dates with 0 overlaps, fractional boundaries survive, pan and reset re-derive once, the narrow card holds the same inequality, and the recompute terminates.

### 7.1 The approach 356 must implement

**Model (pure, in `managedChartV2Figure.ts`).** Extend `weeklyLabelBudget` with an optional visible window and keep one owner for the inequality:

```
visibleWindow = { from, to }                 // fractional category ordinals from the axis range
pitch         = plotWidth / (to - from)      // NOT plotWidth / N when zoomed
stride        = max(1, ceil((footprint + clearance) / pitch))        // footprint = ceil(1.3 × axisPx)
first         = clamp(ceil(from), 0, N-1)
last          = clamp(floor(to),   0, N-1)
capacity      = span < 0 ? 0 : min(span + 1, floor(span / stride) + 1)
ordinals      = round(k × span / (capacity - 1))  for k = 0..capacity-1   // endpoints exact
ids           = ordinals.map(o => ids[o])         // ISO keys: unchanged identity
text          = ids.map(id => weeklyDateLabel(id, weekStarts))            // DD/MM/YYYY, unchanged
```

With no window, `from/to` default to `-0.5 / N-0.5`, so the full-range output is **bit-identical** to today (65/44/26/33/26/7 stay pinned) and every existing test keeps its meaning. `marketStack` passes `input.viewport`-adjacent state (a new optional field on `ManagedV2FigureInput`) into that call and writes the range into the axis (`range: [from, to]`, `autorange: false`).

**Event seam (opt-in, shared wrapper).** `PlotlyComponent.tsx` gains exactly two optional props, forwarded untouched: `onRelayout?: (event: PlotRelayoutEvent) => void` (the type is exported by the installed `plotly.js` — `src/types/core/events.d.ts:161`, `export type PlotRelayoutEvent = LayoutUpdate`, whose attribute-path values are typed `any` "because a range value can be a number or a date string") and `revision?: number`. Both props exist on react-plotly.js 4.1.0 (`dist/factory.d.ts:24, 57`). Charts that pass neither behave byte-for-byte as today, so the change is inert for G01/G02/G05–G11 and for the unmanaged `ChartRenderer`.

**Handler owner.** `ManagedChartRenderer.tsx` — the component that already owns the measured width (`useLogicalViewport`, `:102-136`) and the memoised presentation (`:206-209`), is instantiated once per chart, and is where `onContentWidth` already lives. Not `PlotlyComponent` (generic, shared by every chart), not the view (would need per-chart state at 30+ call sites), not the figure module (it must stay pure). `PlotlyChart.tsx` stays a re-export.

**Range → ordinals.** The event's `xaxis.range[0]`/`[1]` are already in the pinned range's coordinate space (verified: `19.754500310366232`). Accepted shapes, in priority order:
1. `event['xaxis.range[0]']` + `event['xaxis.range[1]']` → the new window;
2. `event['xaxis.range']` (array) → the new window (this is what the reset arm delivers);
3. `event['xaxis.autorange'] === true` → **clear** the window and re-pin to `[-0.5, N-0.5]` (plotly would otherwise leave `[-7.54, 136.54]`; verified).

Clamp the window to `[-0.5, N-0.5]` so a pan past the data cannot produce an empty tick set, and keep `ceil`/`floor` for the visible ordinals so a partially visible week is labelled only when its band centre is inside the viewport (plotly would not draw it otherwise).

**Loop prevention — three independent guards, each verified:**
1. Subscribe to `plotly_relayout` only, never `plotly_relayouting` (8× per drag vs 1×).
2. A **range signature** reducer: normalise to `[round(from, 3), round(to, 3), plotWidth, N]`; if unchanged, return the previous state object (so React does not re-render and `react-plotly.js` sees identical prop identities and skips `Plotly.react` — `chunk-WUFMRSJ6.mjs:119`).
3. Ignore events that carry no x range (legend clicks, `dragmode`, our own tick updates), which is also what makes the self-triggered case idempotent (measured: 2 handler calls, 1 application per window; the imperative variant never exceeded that).

`Plotly.react` was observed to emit `plotly_afterplot` but **not** `plotly_relayout` in every scenario tested, so the React-owned path has no feedback edge even before the guards.

**Viewport across resize.** Because the window becomes part of the figure input, a card resize recompiles at the new width **with** the zoomed window, and the pure model re-derives the subset for the new `plotWidth` (today: `M_widthRecompile` snaps back to the full range). If 356 prefers the imperative `Plotly.relayout` transport instead, it must additionally keep feeding the window into every recompile, or accept that resize drops the zoom.

**Export determinism.** The range lives only in the screen renderer's input. `managedDashboardExport.figureFor` (`managedDashboardExport.ts:679-707`) constructs its own input with no window, so PNG/PDF keep the exact full-range subsets the suite pins ("stable full-range export" is therefore structural, not a promise to be re-tested).

**Alignment.** `tickvals` remain ISO keys drawn from `categoryarray`; bars, prior points, annotations, `customdata` and the totals budget are untouched, so no trace identity moves.

### 7.2 Minimal files/functions 356 should touch

| File | Change | Why it is needed |
|---|---|---|
| `frontend/src/shared/components/PlotlyComponent.tsx` | add optional `onRelayout`, `revision` to `PlotlyChartProps` (`:10-15`) and forward them (`:39-53`) | no event seam exists anywhere (audit F-09) |
| `frontend/src/features/dashboards/ui/charts/managedChartV2Figure.ts` | `weeklyLabelBudget` (`:1149-1174`) gains the optional window; `marketStack` (`:931-946`, `:960-963`) passes it and pins `range` to it | the pure model |
| `frontend/src/features/dashboards/ui/charts/managedChartPalette.ts` | `ManagedV2FigureInput` (`:12-74`) gains the optional window field, documented as a rendering input only (like `viewport`, `:22-30`) | typed carrier |
| `frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.tsx` | hold the window per chart, wire `onRelayout`, clamp/repin, feed `input` | handler owner |
| `frontend/src/features/dashboards/ui/charts/managedWeeklyDisplayLabels.test.ts` | window cases: 6/12/26/65, fractional first/last, clamp, identity at `capacity ≥ N` | the model's falsifiable contract |
| `frontend/src/features/dashboards/ui/charts/ManagedChartRenderer.test.tsx` | extend the PlotlyChart fake to record `onRelayout`; one event → expected `tickvals`/`ticktext`; assert the handler is not re-entered with an identical range | wiring |
| `frontend/src/features/dashboards/ui/charts/PlotlyChart.test.tsx` | wrapper forwards `onRelayout`/`revision` | seam |
| `docs/07-frontend/architecture.md:298-321` | restate the policy: the subset is now a function of the **visible** window, with the full-range counts unchanged | audit F-12 (no doc target exists in 356 today) |

**No dependency change, no fork, no patch.** Out of scope and untouched: `managedChartConversion.ts` (V1 legacy builder), `chartConversion.ts` (unmanaged), the export seam, the segments/palette path of task 347.

### 7.3 What 356 must *not* do

* Do not change the axis type, the category ids, `bars.x`, `prior.x`, the hover `customdata` or the annotations' x ordinals (date-axis candidate rejected in §4.1).
* Do not remove the pinned range; a reset must re-pin it, never leave plotly's padded autorange.
* Do not treat `presentation.figure.layout` as immutable — plotly mutates it (§3, fifth fact).
* Do not add `uirevision` as a second authority for the viewport: once the window is part of the figure input, `uirevision` would compete with it (it protects GUI edits from the layout, exactly what the model needs to control). Verified consequence if relied on alone: the zoom survives but the tick set stays stale (§4.4, §8.6).
* Do not send the window into the export input.

---

## 8. Verified public-API limitations (returned under plan 93 rule 2)

1. **A `type:'category'` axis cannot draw per-category custom text unless `tickmode === 'array'`.** Text is `ax._categories[Math.round(x)]` otherwise (`axes.js:2130`; `ticktext` honoured only in array mode `:1851, 1862-1878`). Consequence: **the tick text can never be library-derived dynamically; it must be recomputed by the application.** No vendor fix is required and none is requested.
2. **`ticklabelindex` — the library's only "label a subset of drawn ticks" attribute — is coerced only for `type:'date'|'linear'`** (`axis_defaults.js:62-64`; documented `layout_attributes.js:714-728`). On the date axis it is an *offset*, not a stride: rendered `ticklabelindex: 2` produced 108 labels with 107 overlaps and shifted every label onto a Wednesday. It is not a solution on any axis type.
3. **`tickmode:'auto'` on a category axis does adapt density** (65 → 6 labels on a real zoom) **but labels ISO keys only** — so the density half of THF-11 is native and the text half is not.
4. **A date axis is not semantically compatible** with the shipped contract: hover identity (`customdata` / prior `%{x}`), the ISO-key join, the uniform category band the budget assumes, and the full-range export subset (108 overlapping labels measured) all change.
5. **`Plotly.react` mutates and retains the layout object** the caller passes, so a compiled figure cannot serve as an immutable baseline.
6. **A user zoom is reset by any recompile** (a freshly compiled layout carrying the pinned full range): measured with a real drag, `Plotly.react` with a fresh figure snapped the axis back to `[-0.5, 129.5]`. Keeping `uirevision` unchanged across that react does preserve the viewport (measured: `[19.7545…, 25.8873…]` kept) **but the drawn ticks stay the stale full-range subset** (3 labels), because `uirevision` protects axis ranges, not `tickvals`/`ticktext`; and a *programmatic* relayout leaves no GUI edit for `uirevision` to protect, so the same react still resets (measured). Preserving the viewport **and** the correct ticks is therefore the application's job, not an attribute's.
7. **Residual product-level limit (not a limitation of plotly):** a week that is only partially visible is labelled only if its band centre is inside the viewport — the same rule plotly uses to draw a tick at all. A window narrower than one category shows one date.

---

## 9. Confidence and what was not obtained

| Claim | Confidence | Basis |
|---|---|---|
| Installed versions 4.3.1 / 4.3.1 / 4.1.0 | **HIGH** | `package-lock.json` + `Plotly.version` at runtime |
| Event payload shapes and cadence | **HIGH** | installed source (`dragbox.js:758-765`, `plot_api.js:1764-1802`) **and** real emitted payloads (§3) |
| Static-subset reproduction (3 of 6 weeks in a fitting window) | **HIGH** | built figure arithmetic **and** rendered DOM |
| Recompute delivers weeks as space permits, fractional, pan, reset, no loop | **HIGH** | rendered, 7 windows, 0 overlaps, 14 handler calls / 7 applications |
| Narrow-card behaviour of the same model | **MEDIUM** | rendered at 390 px, but the measured plot length (191) differs from the builder's model (162); both yield no overlaps, and the stride differs by one step |
| Even (`autosize`) double-click arm | **MEDIUM** | the arm's payload and padded result were captured by calling `Plotly.relayout(gd, {'xaxis.autorange': true})` directly; a second synthetic double click produced **no** event because plotly's own post-click synthetic `click` dispatch throws on `initialTarget = null` with hand-built `MouseEvent`s (§3 caveat), so the click-count path for the even arm is unverified through a click |
| Date-axis rejection | **HIGH** for density/text/alignment; **MEDIUM** that no exotic date-axis configuration exists beyond those tested (auto, linear 7 d, `ticklabelindex` were the three plausible ones) |

**Not obtained:** the product route (no dashboard served from this worktree), PDF/PNG artifacts, device-pixel-ratio scaling, touch/scroll-zoom (off by default for cartesian), the real card width, and the effect of a legend visibility toggle on a zoomed axis. Those belong to 316.

## 10. Cited documentation and version relevance

| Source | Fetched / read | What it establishes here |
|---|---|---|
| https://plotly.com/javascript/plotlyjs-events/ | fetched 2026-12-10 | `plotly_relayout` "emits only the `xaxis` and `yaxis` ranges which were directly changed"; the documented Cartesian update shape is exactly `{xaxis.range[0], xaxis.range[1]}` and, "upon autosizing", `{xaxis.autorange: true}` — matching the payloads measured in §3 |
| https://plotly.com/javascript/plotlyjs-function-reference/ | fetched 2026-12-10 | `Plotly.relayout(graphDiv, update)` with attribute-string paths (`'xaxis.range': [0,5]`, `'yaxis.range[1]': 15`); `Plotly.react` as the efficient update path used by react-plotly.js |
| https://plotly.com/javascript/uirevision/ | fetched 2026-12-10 | "Adding a `uirevision` attribute and then keeping it the same during the next call to `Plotly.react` ensures that user interactions persist"; changing it resets them — the basis for §4.4's uirevision row and §7.1's "not a substitute for app-owned state" |
| `frontend/node_modules/react-plotly.js/README.md` (installed 4.1.0) | read | `onRelayout` → `plotly_relayout`, `revision` prop, "this component may _mutate_ its `layout` and `data` props", and the `===`-identity refresh rule the wrapper's loop analysis relies on |
| plotly.js 4.3.1 `src/` (installed) | read | The authoritative attribute semantics for the locked version: `axes.js` (`prepTicks` auto `nt`, `calcTicks`, `formatCategory`, `ticklabelindex` handling), `axis_defaults.js:62-64` (ticklabelindex coercion), `layout_attributes.js:103, 615, 349-352, 714-728`, `dragbox.js:758-765, 770-854`, `dragelement/index.js:112-262`, `plot_api.js:1748-1802, 2462-2519, 2620-2672`, `rangeslider/attributes.js:52-53` |

**Version relevance, stated honestly:** the documentation site currently advertises **JavaScript v4.1.1** in its header while the installed build is **4.3.1**. Every API used here (`plotly_relayout`, `Plotly.relayout` attribute paths, `tickmode`/`tickvals`/`ticktext`, `xaxis.range`, `uirevision`, `ticklabelindex`) is present and unchanged between those versions as far as the installed schema shows, and each behavioural claim in §3–§4 was verified against the **installed 4.3.1 sources and a running 4.3.1 build**, not against the docs alone. Where the docs and the installed source could disagree (e.g. exact `ticklabelindex` semantics), the installed source and the rendered measurement win. The `xaxis` reference page itself was **not** fetched; the attribute list was read from the installed schema, which is the same source plotly generates that page from.

---

## 11. Signed evidence summary

Signed: Researcher (DeepSeek V4.1 Flash), 2026-12-10, revision `6116c7574aeaaaf4352ffc7acdca4ec912cffb74`.
Evidence: `.ai/tmp/355/probe355.test.ts` (1/1 passed) → `out/figure-*.json`, `out/reproduction.json`; `.ai/tmp/355/host` + `agent-browser 0.45.0` (Chrome 158) → `event-evidence.json` (12 recorded scenarios) and `event-evidence-summary.txt`; plotly.js 4.3.1 sources named inline (`src/plots/cartesian/axes.js`, `axis_defaults.js`, `layout_attributes.js`, `src/plots/cartesian/dragbox.js`, `src/components/dragelement/index.js`, `src/plot_api/plot_api.js`, `src/components/rangeslider/attributes.js`); react-plotly.js 4.1.0 (`dist/factory.d.ts`, `dist/chunk-WUFMRSJ6.mjs`, `README.md`). Read-only: no source, test, doc, config, compose, task or plan file was modified; the only writes are this report and the throwaway artifacts under `.ai/tmp/355/`.
