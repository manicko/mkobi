---
id: frontend-architecture
domain: frontend
tags:
  - react
  - typescript
  - spa
  - routing
  - state-management
  - http-client
  - tanstack-query
related:
  - fsd-structure
  - ui-pages
  - frontend-auth-flow
  - frontend-security
  - auth-api
---

# Frontend Architecture

Configuration and client contracts follow the approved [project-wide configuration standard](../06-backend/configuration-management-standard.md).
The approved implementation tasks track delivery of enforcement.

## Overview

The frontend is a React 18+ Single Page Application (SPA) built with TypeScript and Vite. It communicates with the FastAPI backend exclusively through a REST API over HTTPS/JSON.

**Architectural pattern:** Clean Architecture + Feature-Sliced Design (FSD)

## System Context

```
Browser (React SPA)
       ↓ HTTPS/JSON
FastAPI (REST API)
       ↓
Service Layer
       ↓
PostgreSQL
```

## Key Principles

1. **Separation of Concerns** — React is responsible only for UI and visualization. FastAPI handles all business logic and data operations.
2. **Stateless Backend** — The backend does not store sessions. JWT tokens carry authentication state.
3. **Type Safety** — TypeScript on the frontend, Pydantic v2 on the backend. Shared types via OpenAPI.
4. **No Overengineering** — Proven libraries are used; no unnecessary abstraction layers.
5. **Business Logic Boundary** — All business logic resides in the FastAPI service layer. React contains only UI state.
6. **Internationalization** — Full Cyrillic and Latin character support. The standard user-facing date format is `dd/mm/yyyy`.

## Technology Stack

| Layer | Technology |
| --- | --- |
| Framework | React 18+ with TypeScript |
| Build Tool | Vite |
| UI Kit | Material UI v5 |
| State Management (server) | TanStack Query (React Query) |
| State Management (client) | React hooks (`useState`, `useReducer`) |
| Forms | React Hook Form + Zod |
| Charts | Plotly.js React |
| Export (client-side) | Plotly `toImage` (PNG) + `pdfmake` 0.3.13 (PDF) |
| File Upload | react-dropzone |
| HTTP Client | Axios (with JWT interceptors) |
| Notifications | react-hot-toast |
| Routing | React Router v7 |

**Note:** Redux/Zustand is intentionally not used. TanStack Query is sufficient for all server state management.

## Application Bootstrap

The application is composed in `frontend/src/app/providers.tsx`:

```
QueryClientProvider (TanStack Query)
  └─ BrowserRouter (React Router)
       └─ ThemeProvider (MUI)
            └─ CssBaseline
                 └─ Toaster (react-hot-toast)
                      └─ AppRoutes
```

- **QueryClient** is configured with `retry: 1` and `staleTime: 5 minutes`.
- **Theme** uses MUI's light mode by default.

## Routing

All routes are defined in `frontend/src/app/routes.tsx` using React Router v7. The root path (`/`) redirects to `/dashboards`. Unmatched routes render a `NotFound` component.

| Path | Component | Access |
| --- | --- | --- |
| `/login` | `LoginForm` | Public |
| `/register` | `RegisterForm` | Public |
| `/dashboards` | `DashboardList` | Authenticated |
| `/dashboard/:id` | `DashboardView` | Authenticated |
| `/admin` | `AdminPanel` | Admin only |
| `/profile` | `UserProfile` | Authenticated |
| `/profile/change-password` | `ChangePasswordPage` | Authenticated |
| `*` | `NotFound` | Public |

## HTTP Client

A single Axios instance (`frontend/src/shared/api/axiosInstance.ts`) is configured with:

- **Base URL:** resolved by `getApiBaseUrl()` from `frontend/src/shared/config/env.ts`. When the `VITE_API_URL` environment variable is set and non-empty, its value is used; otherwise the same-origin default `/api/v1` applies. That default is the single declared backend prefix (`src/mkobi/app.py::API_PREFIX`), checked for drift by the cross-language parity test in `env.test.ts`.
- **Credentials:** `withCredentials: true`
- **Request interceptor:** Attaches `Authorization: Bearer <token>` header after checking token expiration.
- **Response interceptor:** An expired credential is omitted from the request without clearing the session; on a `401` response, the permitted refresh replaces it and replays the request. A refresh the server answers as a terminal credential rejection removes the token, shows the single session-expired toast, and navigates to `/login`; a transport fault, throttling or an unavailable backing service keeps the credential so the caller can retry the same session (`classifyIdentityFailure`). Explicit logout, a new authenticated session (actor change), the identity read's terminal rejection and a failed sign-in attempt also clear the session.

**Managed V2 read transport policy.** Two bounds apply to managed V2 reads only; neither is set on the shared instance:

- **One physical read at a time per scope.** `createManagedReadAdmission` (`features/dashboards/model/managedDashboardReadAdmission.ts`; one instance held by `features/dashboards/api/managedDashboardApi.ts`) admits one `POST …/package-query` per actor + session revision + dashboard. Market, structure, option-page and post-write replacement reads of the same dashboard therefore serialize instead of competing for the same server budget; different actors or dashboards never block one another. The data generation is deliberately not part of the scope, so each request keeps its own generation check. A lease is released only in the operation's `finally` after settlement; a queued or already-aborted caller is refused before dispatch with the signal's own abort reason, and an abort alone never frees a lease. There is no per-waiter queue deadline: a waiter's wait is the sum of the admitted reads ahead of it, covered by the query's existing loading state, and admission adds no failure of its own.
- **A finite per-request ceiling.** Each managed V2 read POST carries the named `MANAGED_READ_TIMEOUT_MS` ceiling (45 000 ms) with `transitional.clarifyTimeoutError`; a clarified Axios `ETIMEDOUT` maps to the existing `timeout` failure kind. The ceiling starts at dispatch, so admission queue time is not bounded by it. The 30 s server work budget is unchanged and remains authoritative — a server-side timeout arrives first as its existing `503`.

The process-wide Axios instance stays unbounded, and legacy V1 host reads (`requestManagedQuery`, `requestManagedOptions`, `enumerateAllOptionValues`) are neither admitted nor bounded.

### Environment Variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `VITE_API_URL` | No | `/api/v1` (same-origin) | Overrides the API base URL for cross-origin setups. When unset, the SPA defaults to `/api/v1`, which the backend serves in both the dev Vite proxy and the production edge. |

## State Management Strategy

| State Type | Tool | Scope |
| --- | --- | --- |
| Server state | TanStack Query | API data (dashboards, users, etc.) |
| Auth state | `useAuth` hook | Current user, login/logout |
| UI state | React hooks | Form inputs, toggles, local UI |
| Global client state | None (intentionally) | — |

## Data Flow

```
User Action → React Component → API Call (Axios) → FastAPI Endpoint
     ↑                                                      │
     └─────────────── UI Update ←── TanStack Query ←────────┘
```

1. User interacts with a component.
2. Component calls an API function (via TanStack Query or direct call).
3. Axios sends the request with JWT token to FastAPI.
4. FastAPI processes the request and returns JSON.
5. TanStack Query caches the response; component re-renders.

## Admin dashboard creation (trusted template only)

`Admin → Dashboard Management → Create Dashboard` opens one dialog that
requires a **trusted template** selection; there is no Blank mode and no generic
layout selector. The dialog is owned by
`features/admin/ui/CreateDashboardDialog.tsx` and wired by
`features/admin/ui/DashboardManagement.tsx`.

| Concern | Where it lives |
| --- | --- |
| Required template validation, request projection | `features/admin/model/dashboardCreation.ts` (pure; no React, no transport) |
| Package catalog read | `features/admin/api/dashboardPackageApi.ts` (`listDashboardPackages`) with `features/admin/model/useDashboardPackageCatalog.ts` |
| Package creation call | `dashboardPackageApi.createDashboardFromPackage` — one `POST`, `skipAuthRefresh`, session-fenced |
| Package selection control | `features/admin/ui/DashboardPackagePicker.tsx` (bounded page + accepted selection; loading, empty, unavailable-with-retry and selection states) |

**Form.** The trusted template picker is required and renders explicit loading,
empty, unavailable-with-retry and selection states against the bounded package
catalog. Name and optional description stay editable; the template owns the
charts, filters and layout.

**Submission.** The dialog dispatches the apply client once — no preliminary
blank dashboard, no preview, no post-create metadata update. A synchronous
in-flight ref plus disabled controls freeze the form, so a duplicate click,
`Enter` and a re-render cannot send twice. The dialog never retries and never
replays after a `401`. A definite server `VALIDATION_ERROR` shows the bounded
server detail; unknown outcomes (transport failure, lost response, server error)
state the dashboard may have been created, disable inline resubmission and offer
a check of the dashboard list; a superseded session neither navigates nor writes
the next session's cache.

**Completion.** Success invalidates exactly `['admin', 'dashboards']` and
`['dashboards', 'my']`, closes the dialog and navigates once to
`/dashboard/{dashboard_id}` through the existing router; no second detail
request is a condition of navigation. The dialog is keyed per open, so every
open is a fresh form with no leaked selection or error.
## Managed V2 surface

The managed (packaged) dashboard has three capabilities that are **client-side
by design**: export, managed batch upload, and the post-write cache fence. Each is
a framework-agnostic callable or pure function; the React hook or component above
it is only wiring. A headless test can drive the same callable, which is what the
Agent-First rule requires — see
[API capability inventory → Client-Side Capabilities](../99-reference/api-capability-inventory.md#client-side-capabilities-no-backend-operation)
for the callable → test map.

### Chart series colour default

All default series colours for managed V2 charts are assigned in
`features/dashboards/ui/charts/managedChartPalette.ts`; no builder derives a
*categorical* series colour independently. The G11 single-point marker
(`brand[0]`) and the prior-year comparison line (`COMPARISON_LINE_COLOR` in
`managedChartPlotValues.ts`) are declared constants, not per-series assignments.
Two catalogue sources feed it: the ten `brand` slots plus `palette.others` for
entity stacks, and the field-specific lists in `segmentColors` for segment stacks.
`theissV2PaletteSlots.json` is the only semantic slot catalogue: a label listed
for a field is pinned to that list's index, and every other label is unlisted.

**Catalogue pins are reserved first and are absolute.** A rendered entity keeps
its hash slot unless an earlier rendered entity that physically touches it holds
that colour (`P14`). A segment whose label is in the field's slot map keeps
`colors[slotIndex]` and never moves; no unlisted segment may take a pinned colour
and no unlisted label ever displaces a canonical one. This matters where a short
list meets a longer category set: `distribution` has two colours, `prime_status`
four, `ad_type` has no slot list and `duration_seconds` six.

**The unlisted walk adds only the difference.** After the pins are reserved,
unlisted segments are walked once in the declared `segment_order` filtered to
segments with rows (otherwise the sorted rendered keys), taking the first free
catalogue slot from the slot their own stable hash prefers and avoiding every
pin and every earlier unlisted fill. Because per-brand presence can omit any
intermediate segment, the rule is all rendered segments pairwise distinct, not
merely consecutive in nominal order. `segmentSeriesStyle` stays the single-label
resolver and the pin source; chart-wide assignment goes through
`assignSegmentSeriesStyles`, and `profileStack`'s `?? segmentSeriesStyle(...)` is
a defensive single-label fallback because the walk list is exactly the traced
segment set.

**Overflow is a bounded perceptual derived solid.** On catalogue exhaustion the
segment takes a colour from a deterministic, bounded candidate space over hue,
lightness and saturation — not a single fixed S/L ring — keyed by
`${field}:${segment}`: eighteen lightness/saturation levels, each with
twenty-four golden-angle hue steps from the segment's own stable hash, for 432
candidates. Candidate Lab values and every used colour's Lab value are cached, so
the walk converts each distinct colour once instead of once per comparison, and
the inner loop compares squared CIE76 distances. The walk returns the first
candidate that clears the module-private `perceptualDistance76` helper
(sRGB→linear→XYZ→Lab D65, CIE76) at ΔE76 ≥ 10 against every colour used in that
chart: pins, catalogue slots and any earlier derived colour. Exact distinctness is
unconditional at every cardinality: catalogue colours are only required to differ
exactly, and the ΔE76 ≥ 10 guarantee holds for every derived colour whenever a
clear candidate exists. The shipped 209-segment `channel-mix` export stress
fixture against its 17-colour catalogue is such a case: the bounded search clears
the guard for all 192 derived fills (measured min ΔE76 10.55). Only a population
beyond the 432-candidate space's separable capacity takes the deterministic
maximum-separation exactly-distinct colour, which is the recorded best-effort
residual rather than a perceptual guarantee. If even the maximum-separation colour is perceptually identical to a used colour,
the walk widens deterministically across the eighteen levels to the first unused
colour, so exact distinctness never depends on the guard. A derived colour is
palette-independent and outside the approved catalogue; the entity
`overflowSeriesStyle` keeps `P14`'s exact-string blocking and is unchanged.
`culori` is not imported.

**Surfaces.** Entity stacks G01/G02/G04 keep the `P14` walk. Segment stacks
G05–G10 (including horizontal stacks) adopt the segment rule through the single
`profileStack` call site. Comparable bars G03 stay pinned to their year slots:
`yearSeriesStyle` slots on `year % 3`, so three consecutive years stay distinct
while any two years congruent modulo 3 (for example 2023 and 2026) share a slot
whenever both render, and a four-year comparison is the recorded residual. The
legacy V1 `buildGroupColorMap` path is retained for V1 bindings; the retired
unmanaged `ChartRenderer` colorway and G11 (single colour, legend hidden) are
out of scope. PNG and PDF
consume the compiled figure, so they inherit every fill unchanged.

**Residuals.** Legend toggles cannot re-open a pure figure assignment: hiding an
intervening series can leave two now-adjacent series sharing a fill, so this is
an accepted limitation, not coverage. Under PDF population truncation a
`segment_order`-bearing `channel` fixture keeps every surviving fill because the
walk list is declared, while a row-derived order can move a later unlisted
label's fill when a middle label vanishes (research 346 R2). Entity charts above
ten rendered identities can still show a duplicate legend swatch for two entities
that never touch (`P14`). The `duration_seconds` key normalisation
(`String(Number(segment))`) can pin two spellings of one numeric duration — `5`,
`05`, `5.0` — to the same slot and would duplicate if both rendered; integer
duration data cannot reach it.

### Export (PNG and PDF)

Both formats share **one** versioned snapshot projection,
`captureManagedExportSnapshot` in
`features/dashboards/model/managedDashboardExportSnapshot.ts`. It is a
synchronous, read-only projection over already-accepted state: the trusted
binding, the two scoped query responses, the active palette and the shared label
resolver. It issues no request and never mutates its input.

**A dense dashboard is bounded, not refused.** A PDF job bounds each drawable
chart's population *before* measuring it. `boundManagedPopulation`
(`model/managedExportRenderPlan.ts`) compiles one chart at the candidate width
for the PDF typography and compares its height with
`managedPdfImageHeightCeilingPx`: the tallest source image that still clears the
9 pt floor on a page carrying that one chart, derived from the A3 page, its
margins, the section heading and the caption line count (the measured
eleven-chart fixture yields 1031–1085 px). Caption lines are counted with the
page planner's own greedy wrap, and the ceiling is evaluated against the caption
printed *at that population* — the original label while the whole population
fits, the population note once it is reduced — so a note long enough to wrap to a
second line takes its height from the image instead of leaving the planner to
refuse the page. The export orchestrator's `planForInput`
(`model/managedDashboardExport.ts`) applies the bound to `pdf` jobs only, so a
PNG keeps the exact pre-task compile — a screen raster has no page ceiling to
clear.

A figure that already clears the ceiling is compiled once and used verbatim, so
every document below the threshold keeps its pre-task width, captions and page
count. An over-ceiling figure is reduced to the **largest** population that
clears it: a binary search over the chart's own population, then a directional
correction in each direction, so a height that is not perfectly monotonic in size
never retains more than it measured. The page then prints exactly what it draws:

| Family | Caption once the population is reduced |
| --- | --- |
| Any grouped family | `<caption> — Top N of M brands (X not shown)` |
| Labelled profile scatter | `<caption> — Labels for top N of M brands (X unlabelled)` |

The reduction truncates in the chart's own presented order — the order the chart
already shows — and never invents a pooled "Others" aggregate. A reduced grouped
family keeps its first N groups with their rows and group-keyed annotations, and
**drops** a group-less total annotation: that annotation describes the full
population, and re-aggregating it would misstate the page. The labelled scatter
keeps every point and bounds only its labels. The bounded snapshot — replaced
captions and truncated results — is what the renderer, admission and the encoder
all consume, so the page and the embedded snapshot metadata state the same
population.

**Readability is its own refusal.** A chart whose smallest population still
cannot clear the floor makes the plan refuse `readability_limit` — "The selection
is too large to print legibly, even after limiting each chart to its most
relevant items. Refine the selection before exporting." — rather than
`render_failed`, which now means a genuine render-port failure only ("A chart
could not be rendered for export."). Nothing was rendered in a readability
refusal, so the repair is a narrower selection, never a retry.

**Unchanged by the bound:** the 9 pt post-fit label floor, the 24-page cap, at
most two charts per page, the 48 MiB encoded job cap, 48 000 000 decoded pixels
per job, the 384 MiB working-buffer estimate, the 1920 × 2400 logical image
limits, the 1600 × 650 viewport contract, the nginx CSP that admits the export's
`blob:` image and worker sources, and the `pdfmake` encoder. Tests that pin the
pre-task geometry remain valid: below the threshold nothing changes.

| Stage | Module | Notes |
| --- | --- | --- |
| Snapshot (one projection) | `model/managedDashboardExportSnapshot.ts` | Serialized UTF-8 JSON key `mkobi.export.snapshot.v2` (version `2`); excludes actor, session revision and cache keys |
| Coverage classifier | `model/managedMetricCoverage.ts` | The single derivation of a chart's coverage state, shared by the card affordance and the snapshot, so artifact and screen cannot disagree |
| Commands + scheduling | `model/managedDashboardExport.ts` | `createManagedExportCommands(...)` → `exportManagedChartPng`, `exportManagedDashboardPdf`; one in-flight reservation (`busy` / `deferred`), no partial bytes |
| Content render plan | `model/managedExportRenderPlan.ts` | One immutable geometry plan feeds admission, rendering and PDF placement. Content mode compiles at most eight unique widths inside the caller's starting-width ceiling, using measured heights and bounded refinement across resource/readability transitions. For a PDF job each candidate is bounded first by `boundManagedPopulation`, so the measured height and the readability verdict describe the image that will actually be drawn (see *A dense dashboard is bounded* above). Fixed or omitted sizing retains explicit caller geometry. |
| Offscreen render | `ui/charts/managedChartExportRenderer.ts` | Plotly `toImage` on the library's own `-5000px` host; 2× scale; shared by both formats |
| Figure typography | `ui/charts/managedChartFigureType.ts` | Two profiles from one source: screen/PNG `12` px axis and `11` px label, PDF `17`/`17` px (the smallest size that clears the 9 pt floor at the A3 placement ratio) |
| PNG metadata | `model/managedPngMetadata.ts` | Single uncompressed `iTXt` chunk keyed `mkobi.export.snapshot.v2`, inserted before `IEND` |
| PDF page plan | `model/managedDashboardPdfPlan.ts` | Pure planner: A3 landscape, declared order, ≤2 charts per page, title/context/caption lines measured and wrapped once, 9 pt post-fit label floor (a refusal, never a clamp; a pair that would fall below 9 pt is refused and its charts are placed on their own pages, so no sub-floor image ever reaches a page), ≤24 pages |
| PDF encoder | `ui/managed/managedDashboardPdf.ts` | Browser-only `pdfmake@0.3.13`, each page a `stack` of planned leaves; renders the plan's measured title/context/status/caption lines rather than re-deriving them; bundled Roboto (format-4 cmap, as shipped); `info` carries the same snapshot string |
| Constructor inspection | `inspection/pdf/inspectManagedDashboardPdf.ts`, `inspection/png/inspectManagedChartPng.ts` | Read a stored artifact back under `mkobi.export.snapshot.v2`; a v1 artifact is read under `mkobi.export.snapshot.v1` and reports legacy coverage |
| UI wiring | `ui/managed/useManagedChartPngAction.ts`, `ui/managed/useManagedDashboardPdfAction.tsx`, `ui/managed/ManagedChartCard.tsx`, `ui/managed/ManagedDashboardView.tsx` | Card-level PNG action, action-panel PDF action; managed V1 and V2 cards use the one pipeline (the unmanaged card surface was retired) |

**Snapshot v2 embeds per-chart coverage.** The projection's `metadata` gained a
`charts` array of `{chart_id, state, note}` entries, one per included position,
in declared order, so an artifact can never claim a completeness the screen did
not show. Because the embedded metadata gained a field, the snapshot
**version moved `1 → 2`** and the key moved with it
(`mkobi.export.snapshot.v1` → `mkobi.export.snapshot.v2`). Both encoders read the
same constants. A **v1 artifact still parses as legacy**: a v1 metadata object is
simply a v2 object whose `charts` is absent, which
`parseManagedExportSnapshotMetadata` reports as `legacy: true` with no entries —
the reader shows the artifact exactly as before and never invents a state. `note`
is the shared coverage sentence the card displayed or `null`. Source facts and
rated weeks retain distinct units. Legacy v2 artifacts containing the earlier
short coverage words remain readable; the wording change does not change the
snapshot version.

**Figure geometry is shared and independently callable.** The screen, PNG and
PDF consume the same capability-driven figure builders. Numeric display labels
follow the shared policy below; analytical values and API ranking remain
unchanged. The PDF page caption owns its chart title, while a single-chart PNG
keeps its raster title.

**Numeric display is shared across managed chart versions.** One pure policy in
`ui/charts/managedChartPlotValues.ts` owns the displayed unit of every managed
V1 (`managedChartConversion.ts`) and V2 (`managedChartV2Figure.ts`) figure.
Absolute measures are rounded to whole amounts; a share fraction is converted to
percentage points before also being rounded to a whole percentage; duration
averages keep their `Av <seconds> s` unit. Rounding is nearest whole with ties
away from zero, `-0` normalizes to `0`, and an unavailable value is never coerced
to zero: drawn labels keep their blank form where they are blank, and hover
keeps its typed reason. Integer digits use exactly `U+202F` NARROW NO-BREAK SPACE
as the group separator (`12` U+202F `346`, `-12` U+202F `346`), so the text is
locale-independent and never wraps at a group boundary. The same formatter
supplies numeric axis ticks (explicit `tickvals`/`ticktext`, never Plotly's `~s`
abbreviation or a bare `%` suffix), data labels and hover tooltips, so tick,
label and tooltip agree for one unit. Calendar labels (`DD/MM/YYYY`, year categories) and identity
labels keep their own formats. Only display text is formatted: plotted
coordinates, aggregates and shares keep raw precision, and no database-side
rounding is applied. Hidden value axes stay hidden. The retired unmanaged
renderer (`ChartRenderer.tsx`/`chartConversion.ts`) was deleted with the legacy
surface and is no longer part of the product.

**Chart-level cutoff labels and captions are driven only by the accepted chart
range.** `ChartResult.observed_range` (not the query-level `CoverageMetadata` and
never the client clock) is the sole cutoff source. A computed (`observed_only`)
range whose `observed_end` belongs to the latest displayed year formats through
`formatYearCutoff`/`chartCutoffLabel` in `managedChartPlotValues.ts` as the exact
literal `YYYY (по DD.MM)` (Cyrillic `по`, ASCII spaces, zero-padded inclusive day
and month) for an incomplete year, or plain `YYYY` for a complete civil year
(December 31). A missing, `uncomputed`, bound-less (`null` bounds), malformed or
year-mismatched range produces no cutoff at all, and an empty, output-limit,
unavailable or `profile_centres_only` chart state shows none either.
`chartCutoffLabel` gates the range on the `observed_only` discriminator (the same
check as `coverageIsComputed`). Placement follows the chart family: year-label
charts
(managed V1 annual stacks/shares/grouped, V2 annual market stack, V2 comparable
bars) replace only the latest shown year label inside the plot (`ticktext` or
trace `name`); families without an in-plot year label (weekly comparison,
profile stacks, V1 and V2 scatter) expose `ManagedChartPresentation.cutoffCaption`
and `ManagedChartRenderer` renders it as a short caption before the plot
(`data-testid="managed-chart-cutoff-<chart id>"`), never duplicating a year-axis
label. Draft edits do not change the caption; it follows the accepted result
only after Apply, requires no extra request, and leaves the query coverage line
(`Coverage`/`Query coverage`) unchanged and separate. In all-years mode the
presented-year projection preserves each presented year's own `observed_range`;
switching years keeps the previously presented caption or label stable until the
after-paint reveal swaps the structure results, and no extra request or chart
prop is added.

**Previous-year weekly comparison style is shared.** Both managed weekly figures
— V1 `weeklyBarsWithPriorLine` and V2 `marketStack` — draw the prior ISO-year
total as one solid, marker-free trace (`mode: 'lines'`, no marker trace) using
the shared `COMPARISON_LINE_COLOR = '#000000'` token with a 2 px stroke, chosen
from palette contrast evidence (21:1 against the white plot background and at
least 2.92:1 against every supported palette bar fill, versus 1.02:1 for the
former grey). The trace keeps the same ISO-week category ids and legend name,
`connectgaps: false` preserves missing-week gaps, and hover values inherit the
numeric display policy above (grouped whole amounts with typed unavailable
reasons).

Each V2 renderer reports its measured content-host width through the optional
`onContentWidth(chartId, width)` callback. The view resolves paired sections from
their own members' widths, sharing wrapping, gutters and row spacing. Card chrome
and unrelated section grids never supply that measurement. One packed legend
requirement supplies both its reservation and its explicit overflow verdict;
complete legend entries are not silently hidden to satisfy a size limit. For the ISO-week
chart kind only, the axis draws each week's canonical Monday as a `DD/MM/YYYY`
label near vertical (`tickangle: -90`) and budgets two independent densities.
The axis capacity comes from the rotated label's horizontal footprint
(`ceil(1.3 x axis font)`, Plotly's line spacing) plus an 8 px clearance, from which
an integer stride and an evenly spaced subset of the ISO week ids follow. The
subset is a function of the **visible window**, not of the full range: when the host
zooms or pans, the renderer reads the axis range from the graph's own
`plotly_relayout` event — fractional category ordinals in the pinned range's own
coordinate space — and carries it into the figure input as a rendering input only,
like the viewport. It is not analytical scope, not a query key and not part of an
export snapshot: the PNG/PDF input carries no window, so their full-range labels are
unchanged by construction. The pitch becomes the visible band pitch (`plot width /
(to - from)`) and the stride is re-derived from it, so a zoomed axis labels the
weeks that actually fit. The fractional ends follow Plotly's own draw rule: a week
is labelled only when its band centre is inside the viewport, so `ceil(from)` is the
first and `floor(to)` the last labelled week, and a window panned past the data
clamps to `[-0.5, N - 0.5]` instead of producing an empty tick set. A window
whose span contains no band centre — narrower than one week and lying between two
centres — draws no tick at all, matching Plotly's draw rule; this zero-label case
is stated, not treated as a defect. The numeric
totals are drawn on a second, width-based stride of those labelled weeks at the
annotation font, so a wide total thins the totals and never the axis. The category
range is pinned to the visible window — `[-0.5, N - 0.5]` when nothing is zoomed —
so the modelled band pitch is the drawn pitch. A reset (`xaxis.autorange`) is
translated back to that pin rather than left at Plotly's padded autorange, and
because the window is part of the figure input, a card resize recompiles at the new
width with the zoom in place and re-derives its subset for that width — a recompile
with a fixed full range would otherwise snap the axis back. A payload with no x
range (a legend click, a `dragmode` change, the app's own tick update) leaves the
window untouched, and an identical range, reduced to a rounded `from`/`to`
signature, is not re-applied, so no update loop is generated. The seam is wired for
the ISO-week axis only; `uirevision` is deliberately not used as a second viewport
authority, because it keeps a zoom while leaving the tick set stale. Plotly mutates
and retains the layout object it is given, so a rendered figure layout is never
compared against and never used as a full-range baseline. The axis stays
`type: 'category'` with ISO-key `tickvals` and `DD/MM/YYYY` `ticktext` and no
date-axis conversion, so trace, hover and export identities do not move. The axis
text is the scope's `week_start` (split as text), with a pure-UTC ISO derivation
from the week key as the fallback — never the local-time civil helpers, never a
clipped `effective_start`; the ISO week key itself stays the category id for bars,
totals, the prior-year line and hover. The date band is 92 px on the screen profile
and 127 px in print, weekly-only: the weekly legend minimum is 458 px, so the
screen plot keeps 318 px, while the PDF frame stays capped at 650. With no window
the subset is unchanged by any of this: at 130 weeks it shows 65 dates on the
1838 px card, 44 at 1366, 26 in the 960 x 540 PNG, 33 in the 1600 x 650 PDF, 26 in
the 1151 px pair slot, 7 on the 390 px phone card and 1 in the 94 px PDF phone
case; any range of 65 weeks or fewer labels every week at the wide reference. If no
full numeric total fits, optional annotations are omitted while a
fitting tick subset remains. Missing totals have no verbose inline sentence; their
complete typed reasons remain in hover, and a measure no fact observed states its
`No observations` notice. Every plotted category, bar, prior value and
missing-prior state is kept, and every week's total stays in native hover. These
are presentation inputs and pure helpers, so
resizing and palette changes do not alter analytical queries.


**The PDF is encoded in the browser, not on the server.** There is no export
endpoint in the backend. `pdfmake` and its ~855 kB font bundle are imported
lazily on the first encode, so they stay in separate Vite chunks and out of the
dashboard's initial graph.

### Managed batch upload

The managed batch dialog is the sole upload path; the legacy `UploadModal` and
`uploadApi` client were deleted with the Generic upload route. The managed flow
lives in `features/upload/`:

| Layer | Module | Responsibility |
| --- | --- | --- |
| API client | `api/ingestionBatchApi.ts` | One typed callable per ingestion-batch route; captures the session revision before dispatch, never retries, never replays |
| Capability client | `api/batchCapabilitiesApi.ts` | Typed, runtime-validated read of the effective upload policy, cached per `(API origin, actor, session revision, dashboard)` and invalidated on any authority change; a failed or invalid read yields no policy, never a default |
| Pure model | `model/managedBatchState.ts` | Draft admission against the advertised capability (member ceiling and accepted extensions from `GET .../ingestion-batches/capabilities`, never a client default), status decoding, byte-100 ≠ completion, typed refusals, and the shared Import Monitor projection (`resolveImportMonitor`) with its fixed-allowlist diagnostics serializer (`resolveImportMonitorDiagnostics`) |
| Write-intent persistence | `model/managedBatchPersistence.ts` | Versioned known-batch / pending-write record and separate unknown-create / unknown-clear sentinels in authenticated session storage |
| Single-owner controller | `model/useManagedBatchController.ts` | `createManagedBatchController` — one lane per actor/dashboard/revision; observation with bounded polling, admission, single-send Load/Cancel, confirmed clear, reconciliation (including the snapshot's `readReconciliationAvailable` for a read-only Refresh), and the attempt-lifetime boundary that retires a settled terminal attempt before a new draft or admission |
| UI | `ui/ManagedBatchUploadModal.tsx`, `ui/BatchProgress.tsx`, `ui/BatchFileDropzone.tsx`, `ui/ImportMonitorOverview.tsx`, `ui/ImportFilesTable.tsx`, `ui/ImportMonitorMetrics.tsx`, `ui/ImportMonitorDiagnostics.tsx`, `ui/importMonitorFormat.ts` | Dialog, draft file selector, and the shared Import Monitor surface over the typed projection: summary and stage timeline, one semantic files table, measured performance and confirmed data quality, expandable allowlist diagnostics, and the recovery region. It renders only authoritative server state (no locally derived percentages); the presentation contract is [Upload UI → Managed batch dialog](upload-ui.md#managed-batch-dialog) |
| Composition | `features/dashboards/ui/managed/ManagedDashboardActions.tsx`, `ClearDashboardDataDialog.tsx` | Wires the controller, the fence and the explicit clear confirmation into the V2 host |

A second `createManagedBatchController` for the same lane is refused
`already_owned`. Hiding or navigating away never issues Cancel or Load. The
controller is exported from `features/upload/index.ts`, so the dialog and a
programmatic caller use the same commands.

The managed model consumes the server's typed `BatchStatus.overlap` report and
treats it as authoritative: it no longer infers an overlap from the incoming dates
or the client's own inventory, and the inventory no longer suppresses Load. The
template's declared `append_policy` decides the report: for the admitted `date_only`
policy (Theiss and Demo), bounds are compared first and exact represented dates only
inside an intersecting range, yielding `none` (publish silently) or `date_overlap`
with `confirmation_required=true` (the date warning that stops in
`AWAITING_CONFIRMATION`). `date_overlap` with `confirmation_required=false` is the
legacy informational notice and needs no decision; `key_overlap` is the reserved
full-key warning. For a confirmation-requiring report, **Append anyway** sends the
observed `{generation, warning_revision, report_digest}` and **Cancel upload** calls
the server cancel, which writes no aggregate row. Date-only mode runs no segment-key,
full-key or hash probe. The confirmation binds to the prepared batch and the report
the operator saw; its digest covers decision-relevant content only, and a moved
published revision re-prompts only while the applicable overlap still matches. A
stale tuple is a problem+json `400` carrying `details.current_report`. The upload
contract has no correction or rewrite step; `Reset data` is a separate operation.
The canonical rule is
[Processing API → Processing Modes](../03-processing/processing-api.md#the-append-overlap-contract-product-wide-standard);
the rendered behaviour is in
[Upload UI → Overlap warning and Load](upload-ui.md#overlap-warning-and-load-three-levels).

### Cache fence after a data write

`features/dashboards/api/managedDashboardApi.ts` exposes three functions the V2
host binds into the actions seam (`managedDashboardViewState.ts`):

- `refreshAfterBatch(...)` — cancel and drop the affected managed query keys, then
  force exactly one refetch; a fresh cache does not exempt the read.
- `acceptClearResult(...)` — accept an authoritative clear and admit the new
  (empty) generation.
- `reconcileCurrentData(...)` — re-read the current data when the outcome of a
  write is unknown, without replaying the write.

Saved V2 control selections are stored per actor and dashboard and keyed by the
data generation in authenticated session storage
(`managedDashboardState.ts`); a record from another actor or a stale epoch is
ignored, as is the legacy fingerprint-only record. The record is written by an
Apply or an accepted initial restore, and also by a profile-year commit and the
applied-year prune, but only while an applied audience exists (or the package
declares no audience control), so a commit before the first Apply cannot
overwrite a valid record with a null audience. An ordinary edit never writes it.

### Filter staging, Apply and options-first restore

The V2 host keeps a **draft** and an **applied** selection per mounted actor and
dashboard. `draft` is edited by the controls; `applied` alone feeds the scoped
chart request builders, the saved record, the summary and the export capture, so
a main-filter edit cannot dispatch a request structurally, rather than being
guarded after the fact. The profile year is the single exception
([`DIA-5`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)):
a year change commits immediately into `applied` — built from `applied`, never
from the dirty draft — with no Apply click and no chart read. The chart requests
derive from the applied main-filter projection, which excludes the year, and the
V2 structure chart read carries `all_profile_years: true` once for the whole
context; a year change then selects the cached per-year projection client-side
with zero HTTP and database reads while any dirty main-filter edit stays in the
draft. A year commit during `restorePending` is rejected, and a `null` deselect
is a valid commit meaning "no explicit year", which resolves to the latest
available year (or presents no year when the response has none).

| Concern | Module | Notes |
| --- | --- | --- |
| Draft/applied state and promotion | `model/managedDashboardState.ts` — `useManagedV2DashboardControls` (`draft`, `applied`, `dirty`, `restorePending`, `setSelection`, `apply`, `commitProfileYear`, `settleRestore`, `discard`) | `apply()` and `settleRestore()` promote a draft to `applied`; `audienceSelectionValidity` and `invalidSelectionValues` are pure, and a validity check still in flight is `null`, never a rejection. Promotion requires a typed validity record for the exact draft, written only from fresh per-control evidence, so enabling Apply is never cosmetic on its own. Apply is blocked only when the required audience's validity under the current context is not `true`, when a known-invalid value would be dispatched, or when a control with a non-empty selection whose declared option context moved has no fresh page — the evidence-based rule of [`DIA-3`](../00-overview/decision-register.md#dashboard-interaction-and-rendering). A pending read for an unaffected control refreshes labels and counts in the background and never blocks. An accepted page that reports the applied year invalid clears it in the same update as the draft prune and rewrites the record. |
| Option evidence and declared dependencies | `ui/managed/ManagedDashboardView.tsx` | One scoped options-only read per edit: the controls whose published `context_slots` the edit moved, plus — when no dependent moved — the edited multiselect's own candidate page as a display-only refresh that never blocks Apply; chart bodies pass `options: []`. Each control keeps one evidence record typed by the projection of the request onto its own declared slots, the data generation and the dashboard/actor/session authority, and validity is established per control from the complete relation — an accepted page is evidence, never itself a validity authority. A control whose context did not move reuses its established evidence and keeps its accepted page for values and labels, while an older record still supplies labels until its replacement loads. The declaration is the backend's ([`DIA-2`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)); when it is absent or unknown for a control, every slot is treated as read, so the failure mode is slow but correct, never stale authority. |
| Retained charts | `ui/managed/ManagedDashboardView.tsx` (`RetainedCharts`) | Stores the exact `{request, response}` per scope under the live generation. It is written only from an accepted, fenced response and only as one coherent pair. |
| Apply copy and outcomes | `ui/managed/managedDashboardViewState.ts` | The four pre-chart messages, the Apply refusal notices and the updating caption. |
| Summary of one accepted selection | `ui/managed/managedDashboardLayoutState.ts` (`v2SelectionSummary`) | Pure; used by the applied-selection caption and the updating indicator, always from the applied request. |

The user-facing workflow — Apply and Discard, restore, retention, Retry and the
option panel — is documented in
[Pages → Managed filters](pages.md#managed-filters-draft-apply-and-restore).
Each rule's status (approved requirement, current behaviour, known gap, planned
remediation) is stated once in
[Dashboard interaction standard](#dashboard-interaction-standard-normative); the
table above records the shipped implementation and its symbols, not a second
account of the rules.

### Dashboard interaction standard (normative)

This subsection is the approved standard for every dashboard template that renders
charts, not for the Theiss dashboard alone. Its rulings are
[`DIA-1`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-2`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-3`](../00-overview/decision-register.md#dashboard-interaction-and-rendering),
[`DIA-4`](../00-overview/decision-register.md#dashboard-interaction-and-rendering) and
[`DIA-5`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)
in the decision register. Where this subsection describes today's code, it says
so; nothing below is a description of shipped behaviour unless it is marked as
current. Every statement carries one of five statuses: approved requirement,
current behaviour, known gap, planned remediation or verified compliance.

**Draft/applied boundary — approved requirement.** A draft filter edit MUST NOT
reach the chart data or the chart rendering pipeline. Charts update only on an
explicit Apply, or on a
separately declared chart lifecycle event that is unrelated to draft editing. The
one approved exception is the profile-year commit
([`DIA-5`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)):
a year change commits immediately into `applied` — built from `applied`, never
from the dirty draft — with no chart read and no market read; the structure read
requests every available year once under a year-independent key, and a year
change selects the cached per-year projection client-side while dirty main-filter
edits stay in the draft.

**Immediate local interaction — approved requirement.** A local control MUST
acknowledge the user's action before any network result. A draft edit is
local-only state: no response,
validity snapshot or load state may be a precondition for the control showing the
new value or its own state. A profile-year commit updates the control state
immediately and swaps the chart presentation only after the committed control
state has had a paint opportunity ([`DIA-5`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)).

**Render isolation and stable identities — approved requirement
([`DIA-1`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)).**
Chart inputs MUST be referentially stable across draft edits, and chart
components MUST be isolated
from unrelated parent state. A parent re-render, a loading indicator, a validation
state change or an option-page update MUST NOT reconstruct a figure or trigger a
Plotly render while the legitimate chart inputs are unchanged. An additional chart
lifecycle trigger MUST be named in the contract; it MUST NOT be inferred from
rendering state.

**Declared dependencies — approved requirement
([`DIA-2`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)).**
Filter dependencies MUST be declared by the backend on the option-control
contract — `context_slots`, the request slots a
control's option context actually reads — and consumed by the client. The client
MUST NOT reconstruct or guess filtering semantics and MUST NOT hold a parity
oracle of its own. An edit revalidates only the controls whose declared context
changed, and a dependency the contract does not declare cannot exist.

**Evidence-based Apply — approved requirement
([`DIA-3`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)).**
Apply availability MUST depend on established selection validity, not on the
existence of a pending request. Validity evidence
stays reusable while its authoritative option context and data generation are
unchanged. An invalid value, or a potentially affected value whose validity is not
yet established, MUST still block Apply; a pending revalidation of an unaffected
control MUST NOT. A control being enabled is not by itself evidence that its
selection is valid. The contract is
[Managed Dashboard Query API → Interaction and computation contract](../02-dashboards/dashboards-managed-query-api.md#interaction-and-computation-contract).

#### Current implementation and known gaps

The requirement above is unchanged. Every statement below carries its own status:
*current behaviour* is shipped and observable, *known gap* is a surface the
standard binds that does not meet it, and *planned remediation* is the task that
owns closing it. None of it is verified compliance.

**Render isolation — current behaviour (tasks 369 and plan 105).** A draft edit
dispatches no chart read and produces no plot render while the applied selection
and every legitimate chart input are unchanged. `ManagedChartCard` is memoised
and every prop is referentially stable: the host memoises the per-chart figure
inputs, the caption object, the pair frames and the content-keyed export capture
(no write-only `applied` dependency), and the card receives a stable
`readExportCapture` reader plus an `exportCaptureReady` flag rather than a
changing capture prop. `ManagedChartRenderer` memoises its Plotly `layout` and
`config`, and `PlotlyComponent` memoises the objects it hands `react-plotly.js`.
The PDF action no longer freezes a snapshot or runs the page planner in render:
its render-time admission is the cheap shared capture inspection and the frozen
snapshot plus planner run once on press. The current structure year is projected
from the one loaded all-years response (`structureResponseForYear`, memoised per
response and presented year) for `results`, `segments`/paired figures, export
capture and year evidence; the raw response remains the retention/query identity.
A year click therefore issues zero HTTP reads, renders no card on the control
commit, and after the post-paint boundary replots only the structure charts once
each; market charts stay untouched. The behaviour is observable twice: a
DEV-only probe (`window.__mkobiPlotlyReactProbe`) counts completed `Plotly.react`
calls, and a test-only comparator counter (`resetPlotRenderCount` /
`readPlotRenderCount`) reproduces the wrapper's re-plot predicate. Measured on
the eleven-chart Theiss dashboard: 0 `Plotly.react` calls for a draft edit, Apply
re-plots each chart exactly once, and a year switch sends zero requests and
re-plots only the structure charts after the control paint boundary. Neither the
probe nor the counter is in the production bundle.

**Dependency declaration — current behaviour (tasks 371, 374 and 502).** The backend
publishes `context_slots` per option control: the request slots that control's
own option context reads, derived from the executed read and typed by
`OptionContextSlot`. Both managed host shapes build their invalidation set only
from that declaration (`contextStaleOptionControls` over
`optionDeclarationsFrom`): an edit re-reads exactly the controls whose declared
context moved, and every other control reuses its established evidence. The V2
request shape projects the entity-scope slots; the non-entity V1 request shape
projects its declared V1 slots (`category`, `advertisers`, `display_brands` and
the shared slots) without inferring a dependency map. When the declaration is
absent or names a slot the request shape cannot express, the fail-safe treats
every slot of that shape as read. The declaration rests on the backend's
predicate-accurate option-context key (`_option_context_key`): an entity
selection changes no vocabulary, and a dimension-mode change revalidates only
the entity control, whose own value expression it shapes. Measured on the
shipped Theiss package, an options-only read covering all seven controls is
three vocabulary statements plus one bounds statement. The normative read
contract is owned by
[Managed Dashboard Query API → Interaction and computation contract](../02-dashboards/dashboards-managed-query-api.md#interaction-and-computation-contract).

**Per-control validity and evidence-based Apply — current behaviour (tasks 373,
374 and 502).** Each control keeps one typed record, `ManagedV2ControlEvidence`, naming
the projection of the request onto its own declared slots, the required
audience's own selected value (every other control's own selection is
display-only and never stales its evidence), the data generation and the
actor/session/dashboard authority. Both managed host shapes share the same
draft/applied state engine and the same validity gate: the non-entity V1 host
uses `useManagedDraftControls` with its V1 transition and persistence adapter,
while the entity-scope V2 host uses that engine through
`useManagedV2DashboardControls`. A record is validity authority only while its
authority equals the one the current
draft produces; an accepted page whose authority moved still supplies values and
labels and never establishes validity. Promotion requires a record for the exact
draft (`applyValidity`, called with `ManagedV2ControlEvidence`), and the gate
(`optionGate`) blocks only when the required audience's validity under the
current context is not `true`, when a known-invalid value would be dispatched, or
when a control with a non-empty selection whose declared context moved has no
fresh page. A pending read for an unaffected control refreshes labels and counts
in the background and never blocks Apply. Charts and the export capture remain
built from `applied`, and a superseded context, generation or dashboard authority
writes neither evidence nor a displayed page.

**Options-only computation — current behaviour (tasks 370 and 372).** An
options-only read performs no chart calculation and no full-relation coverage
calculation: it returns index-supported observed bounds and states coverage as
`DashboardQueryCoverage.UNCOMPUTED`, which no consumer may read as an observed
zero (the card draws no coverage line for it). Chart reads keep
`DashboardQueryCoverage.OBSERVED_ONLY` with the exact counters. What the payload
must contain is the managed query document's rule, owned by task 380; this page
records only the shipped behaviour.

**Year presentation and export capture — current behaviour (plan 105,
[`DIA-5`](../00-overview/decision-register.md#dashboard-interaction-and-rendering)).**
`usePostPaintYearReveal` owns the presented year. A year commit updates the
control immediately while the chart projection stays on the previously presented
year; a double-`requestAnimationFrame` after-paint scheduler then reveals the new
year, coalescing rapid clicks to the latest committed year, cancelling a no-op
reveal, cancelling on unmount, and presenting the resolved active year
synchronously on initial load, restore, Apply or a main-filter/generation/
authority change. While a reveal is pending no loading indicator is shown because
nothing is loading. `segments`, paired geometry (`pairSources` → `pairFrames` →
`chartFigures`), year evidence and `exportCapture.structureResponse` all read the
projected response, so a paired figure cannot take its segment order from another
year's repeated entry. Export PNG uses the same invariant capture source through
the stable reader; the PDF action keeps its existing one-command, busy, abort,
URL-lifetime and refusal contract while moving snapshot/planner work from render
to press.

**Regression protection — current behaviour (task 377, extended by plan 105);
option-read protection owned by task 378.** `managedDashboardInteractionContract.test.tsx`
is the shared, template-agnostic contract suite that protects `DIA-1`, `DIA-2`,
`DIA-3` and the structure-year/export behaviour of `DIA-5` on the shared managed
surface. It drives the real managed host and fails on a draft-driven chart read
or plot render, a client-inferred invalidation set, a whole-store gate or a
pending-request Apply block, and on an out-of-order response that overwrites
newer state or evidence. Its cases include the draft-edit guard, the
declared-only entity, dimension-mode and category re-reads, both Apply outcomes,
the rapid-edit guard, the zero-request year switch with the control painted
before the structure-only plot render, the presented-year export capture and the
fail-safe missing-declaration case. Task 502 extended the same suite with a
minimal non-entity fixture and added actual Demo binding coverage in
`ManagedDashboardView.test.tsx`: a draft audience edit dispatches no chart read
and reconstructs no figure, Apply issues the applied-only read after established
per-control validity, declared `context_slots` control the revalidation set, and
stale answers and reset epochs stay fenced. The option-read contract and benchmark
protection belongs to task 378. Protection is not compliance: task 382 owns the
verdict.

**Non-entity template host — current behaviour (task 502).** The actual Demo
release is a shipped, non-entity package: its manifest declares
`required_capabilities: ["measure_selection"]`, not `entity_scope_v2`, and it
routes through the repaired `ManagedV1DashboardView`. The host was repaired
rather than routing Demo through the entity-scope V2 view because the V2 chart
scope omits Demo's non-entity chart shape and V2 requires capabilities Demo does
not declare, so repair preserves Demo's charts while sharing the draft/applied
engine; declaring `entity_scope_v2` for Demo or inferring dependencies in the
client was rejected. That host now shares the
draft/applied state engine, the per-control `context_slots` evidence projection
and the evidence-based Apply gate with the entity-scope host; its chart request is
built only from `applied` and retains the V1 request shape (no `entity_scope`
field is added and Demo's manifest and resources are unchanged). Draft edits
issue only scoped options-only reads for controls whose published declaration
moved and never issue a chart read; Apply issues one chart read after validity is
established. Theiss remains
the entity-scope V2 path, including its profile-year commit and structure-year
presentation rulings.

**Known gaps.** The former `C11`-`C13` accepted escalations for the Managed V1
host are closed by task 502: Demo is a registered, packaged non-entity release
and participates in the shared interaction standard instead of being an
unobserved exception. The unmanaged dashboard view and its draft/applied surface
were retired with the Generic dashboard paths: `DashboardView` is managed-only
and fails closed for a binding-less row, so the unmanaged-surface residuals no
longer describe a live product surface. A retained pre-2.0.0 binding keeps
routing to the repaired non-entity host until an operator re-applies, and the
082/088 acceptance stacks seed a frozen-V1 binding on purpose and stay
test-only. No rule in this subsection is claimed verified compliant; task 382
owns every verdict.

**Verified compliance.** No rule in this subsection is verified compliant.
Verification task 382 owns the before/after evidence and the options-only latency
evaluation, and until that gate reports, this subsection states an approved
requirement beside current behaviour and known gaps, not a compliant product.

The owning milestone is `DAI-01`, tasks 369–382: tasks 369–374 and 376–381
shipped the mechanisms, the compliance audit, the documentation and the authoring
guidance above, and only task 382 (integrated verification, which owns every
verdict) remains, tracked in
[R-05 Dashboard interaction architecture](../roadmap/r-05-dashboard-interaction-architecture.md#dai-01).

## Cross-References

- [FSD Structure](fsd-structure.md) — Detailed project folder tree
- [Pages](pages.md) — All 7 UI pages with endpoints and elements
- [Auth Flow](auth-flow.md) — JWT handling, role-based access, email validation
- [Upload UI](upload-ui.md) — Managed batch dialog
- [Frontend Security](frontend-security.md) — CORS, file upload security, JWT handling
- [API capability inventory](../99-reference/api-capability-inventory.md) — every operation and client-side callable with its verifying test
- [Authentication API](../01-auth/auth-api.md) — Backend auth endpoints
- [Processing API](../03-processing/processing-api.md) — Managed ingestion batches, processing modes and reset
- [System Overview](../00-overview/overview.md) — Technology stack and system context
