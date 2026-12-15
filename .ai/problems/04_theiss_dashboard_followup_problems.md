# Theiss dashboard follow-up

Reported on 2026-12-08 for the managed dashboard created from the `theiss` package. These follow-ups are tracked directly in the task queue outside the current roadmap milestones.

## Reproduction

- Start with the [current Theiss reproduction dashboard](05_dashboard_chart_presentation_problems.md#reproduction). Read its data without resetting it.
- If the dashboard or its data is unavailable, create a separate disposable dashboard via Admin → Dashboard Management → Create Dashboard → Package and pick `theiss`. Use Upload Data → Start and confirm Load if prompted. Start with 5–7 `.csv.gz` archives from `C:\py_dev\mkobi\data\tmp_uploads\theiss\data`. Record the new dashboard ID, input filenames and their date coverage. Prefer a subset that exercises the required brands, categories and date boundaries. Use a deterministic small fixture when a subset cannot reproduce a specific condition.
- Run shared-stack uploads, publication and upload-dependent measurements sequentially. Wait for publication before reading results or starting the next upload. Read-only analysis and isolated frontend checks can run independently.
- The original local dashboard URL returned HTTP 200 when triaged, which confirms that Vite served that route. Authenticated dashboard data and the reported symptoms were unverified in that triage. No upload was started.

## 1. Move the action row above the top filters

Finding ID `THEISS-01`.

Keep the upload and reset buttons, publication outcome, dashboard PDF export and palette selector together in the same top panel. Place the whole row before the first filter. Keep Apply and Discard under the filter fields. Task 301.

## 2. Give neighboring chart series distinct colors

Finding ID `THEISS-02`.

On G01 (annual volume), LESNOY BALZAM and TISSWELL have the same fill and legend swatch. Their adjacent 2026 segments visually merge. The symptom occurs in multiple categories and may be a regression. The screenshots show the pair in both a full legend and a smaller legend with Others. Palette E (Spectrum Deep) is the visible palette in the dashboard capture. Task 302.

## 3. Reconcile missing facts and the web coverage warning

Finding ID `THEISS-03`.

G01 shows `Partial coverage` and `Partial: 26515 of 26763 facts observed`, a difference of 248 facts. The count is identical with 14 named series and with four named series plus Others. Account for the difference and include all matching source observations with valid measures in the web chart. The reporter expects the limitation for brands that exceed PDF page capacity to be presented in the PDF flow. Keep PDF layout limits distinct from the chart's source-data accounting. Tasks 303–305.

## 4. Apply profile-year switches immediately

Finding ID `THEISS-04`.

The lower-level Year selector (2024, 2025, 2026 in the capture) should refresh its charts immediately within the last applied main filter scope. Main filter edits continue to require Apply and remain in the draft while switching years. Task 306.

## 5. Measure whether a coarser stored grain is sufficient

Finding ID `THEISS-05`.

The input archives contain daily, program-level and creative-level detail. Inventory what reaches PostgreSQL and map it to the axes, filters and calculations for G01–G11. Evaluate whether weekly totals split at calendar-month boundaries can replace day-level aggregate rows and quantify the tradeoff. The current spec requires exact day endpoints and partial weeks. Use those semantics when testing candidates and document any contract change that would require approval. Tasks 307–309.

## 6. Label the weekly axis with start dates

Finding ID `THEISS-06`.

G04 currently shows ISO year/week keys such as `2024-W01`. Display the actual start date of each week using the reference's `DD/MM/YYYY` format and make axis labels nearly vertical. On the long reference range (130 weeks), show at least every other week. On shorter ranges, label each week as space permits. Task 310.
