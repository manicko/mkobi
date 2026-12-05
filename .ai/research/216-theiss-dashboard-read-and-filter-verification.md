# 216 - Theiss dashboard read and filter verification

**Date:** 2026-12-04. **Verifier:** Codex. **Source tested:** `feat/react` at
`72ba1e3f`. **Delivery:** `f4548445`, reachable from `feat/react` through merge
`43f88e41`. **Decision:** return 215 to rework for the active search defect below.
Keep 216 open for the live acceptance checks and comparable timing campaign.

## Active search is lost from the results after a check

1. Choose an audience and apply it. Open the brand checkbox panel and type
   a search that leaves a few matches.
2. Check one of the matching brands and let the draft options refresh.
3. The search input still shows the term. The list shows the unfiltered first
   page for the new draft, alongside the retained selected brand.

The task 215 browser notes record the visible behavior. The request and response
bodies in `check2-7.har` independently confirm it: the search sends the term,
then the checkbox edit requests seven unfiltered control pages. Of the 20
returned brands in the replacement page, 19 fail the still-visible search term.
The current `ManagedDashboardView.tsx` keeps the text when the draft context
clears the searched page. It requests a filtered page again on another input
event. `onLoadMore` also takes its search term from the page overlay, so the
missing overlay can send an unfiltered page while the field is populated.

Rework should carry the search term into the new context and its pagination,
show an explicit pending state while the matching page is fetched, and reject
superseded search results. Verify that selected values remain visible and
removable and that the edit still issues zero chart requests. The existing
test checks that the text survives the edit. It needs a matching-results
assertion in the new context.

## Evidence checked

The prior live pass used the populated test dashboard
`4c0685b0-59db-4e44-b196-ed8550742785`, revision 1, reset epoch 0. The verifier
read 23 package-query entries from the four saved HAR files without copying
their headers or raw bodies into this report. The logs are from the delivery
worktree's `.ai/tmp/215/live/`. These figures describe recorded requests.

| Scenario | Reconciled result |
|---|---|
| Fresh dashboard open | One options-only request and zero chart requests. The live notes show the explicit audience prompt. |
| Multiple draft edits | Five options-only requests and zero chart requests across two category checks, a brand check and search interactions. |
| Apply category and brand draft | Exactly two chart requests, one market and one structure. Both contain both category IDs and the selected entity ID. Chart requests carry no option pages. |
| Year-only Apply | One options-only refresh at 1.960 s, followed by one structure chart request at 11.098 s. No market request. The options read validates the selected profile year. |
| Saved valid audience | Options-only discovery completed before any chart requests. Two saved reload captures then returned all 11 complete charts. |
| Saved invalid audience | Two archived attempts rejected `W 99+`. Both sent zero chart requests, and neither body substituted another audience. The live notes show the explicit prompt. |
| Retention and unchanged Apply | Prior browser notes show 11 retained plots under the old caption during a replacement and no new request or storage write for unchanged Apply. |

The two saved reload traces use identical market and structure request bodies.
The four market chart responses, including 205 rows and coverage, are identical.
The seven structure charts return the same 83 rows with matching IDs, statuses,
generation, scope and coverage. Their 108 differing numeric values agree at
`isclose(rel_tol=1e-12, abs_tol=1e-12)`. The maximum absolute difference is
`2.183e-11`. This checks repeatability within the delivery. The baseline raw
timing log has no chart response bodies for a before-and-after value comparison.
The two saved backend option golden files have identical SHA-256 digests
(`638fd4850d056f032f99fbe201fecf90d296d29c0cc5d1cf9f1cd67f56fdb596`).

## Timing evidence and limits

| Baseline API scenario | Task 214 warm median and range |
|---|---:|
| A - six option pages | 6.048 s (5.410-6.439, n=3, alternating cost-split series) |
| B - category option page | 2.887 s (2.579-2.991, n=3) |
| C - broad market | 9.764 s (6.611-16.861, n=6) |
| D - broad structure, 2026 | 11.395 s (8.912-15.031, n=6) |
| E - narrow market and structure 2025 | 8.306 s (7.873-15.129, n=3) and 9.392 s (7.004-13.635, n=3) |

The implementation's SQL evidence compares the no-selection path at 10
statements before and 3 after. Its grouped vocabulary statement touches about
80,000 buffers in the recorded plan. The response-time series remains open.
The before baseline and the available after traces use different bodies and
cache/load conditions. The first after open sent seven option pages and took
13.360 s. The two saved narrow opens spent 2.137/7.074/9.692 s and
1.282/7.107/12.149 s on discovery, market and structure, respectively.
These observations lack a comparable wall-clock baseline and a fresh first-plot
or all-plots timing. The chart-request reduction is established by the recorded
workflow. A dashboard latency improvement still needs the matched campaign.

## Independent checks and remaining gates

- ESLint, TypeScript build mode and the production Vite build passed on the
  host. Vite reported a large Plotly chunk. The build was written under
  `.ai/tmp/216-verification/dist`.
- A fresh focused Vitest run passed 259 tests in six files after the shared
  dependencies became available. The run covered the dashboard view and
  filters, admission, generation fences, draft state and export snapshots.
- The broad Windows dashboard test run did not pass. Three unchanged PNG/PDF
  inspection cases could not create the required link aliases. Later workers
  intermittently lost access to entries in the shared `node_modules`.
- Three direct Pydantic checks passed for options without an audience, rejection
  of charts without an audience, and transport of multiple category and entity
  IDs. Windows backend API test collection failed because `libmagic` was
  unavailable. The Linux integration suites reported by the implementor are
  prior evidence.
- Docker engine access was denied. Direct access to `127.0.0.1:5173` and
  `127.0.0.1:8010` returned a socket access error, and the session's approval
  policy rejected elevated retries. The test PostgreSQL port `15434` also
  returned `WinError 10013`, blocking the options and deadline integration tests.
  The verifier made no container, database, publication or fixture changes.
- Resume on the existing revision-1 fixture with an authorized Docker and
  browser session. Run the A-J scenarios in roadmap 82 sequentially. Use at
  least three comparable samples per performance scenario and record cache
  conditions, adjacent Docker load, request counts, first plot and all 11 plots.
  Prior warm and cold readings remain separate. Reuse the publication.
- After the search fix, exercise live search and paging on an owned fixture with
  over 100 options, a single-audience fixture without saved preferences, an
  empty publication, one controlled chart failure and Retry, and summary/export
  consistency. The real Theiss vocabulary is too small to exercise paging.
  The existing view and filter tests cover the single-audience, empty, retry,
  and paging paths with simulated responses.

## Independent synthetic live check on 2026-12-04

Docker, loopback and browser access worked on the owned C01 target at
`72ba1e3f`. An isolated browser opened a successful 35-member synthetic
publication with one available audience and no saved selection. It displayed
zero plots before selecting the audience and after choosing it. Explicit
Apply produced 11 plots. A fresh frontend build and six focused files passed
**248 tests**. The task 214 request bodies were located in the retained
worktree and the populated publication exists in the dev database. The
synthetic check did not produce matched performance samples. The active
search fix in 215 still blocks 216. The populated comparison and remaining
live cases follow that fix.

## Integrated revision b1eaf35d

Accepted 214 as baseline research. The targeted dashboard view run passed
112 checks. Docker access was restored. Codex made an owned copy from the
stopped PG19 development volume using a read-only source mount. The copy
opened at migration 000000000006 with two dashboards and 11 aggregate rows.
The original populated dashboard ID was absent. The 35 source members are
available. A matched before/after run therefore requires republishing them
into an isolated PG19 fixture. Baseline timings above remain historical.
