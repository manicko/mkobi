# Dashboard chart presentation follow-ups

Reported on 2026-12-15. Apply the numeric display and incomplete-year label rules across all chart types in current and future dashboard templates. Apply the comparison line style wherever a weekly chart shows a previous-year series. Theiss is the reproduction case for these rules.

## Reproduction

- Open the [current Theiss dashboard](http://localhost:5173/dashboard/fd995cf9-5c3e-441e-9a53-2785a452ee18) with its existing data.
- Compare numeric axis labels and data labels with tooltips for an absolute chart, a percentage chart, and the weekly chart with a previous-year comparison.
- Inspect each chart that includes an incomplete latest year and check its visible year label against the chart's actual data coverage.
- Match the post-upload chip shown in `Screenshot_7.webp` on an isolated dashboard with a successful upload.
- Reporter attachments are `image(20261215-152555).webp`, `image(20261215-153127).webp`, and `image(20261215-153328).webp`.

## 1. Round displayed numbers according to the metric unit

Finding `DCP-01`.

- Round non-percentage measures to the nearest whole number. Show percentages as whole percentages, for example `5%` or `34%`. Convert a ratio to percentage points before applying the display format. For example, `0.34231` represents `34.231%` and displays as `34%`.
- Up to three decimal places in percentage points are sufficient before display. Database-side rounding is optional at the final aggregate boundary. If used, verify that it changes absolute totals by at most three units and keeps the precision needed for intermediate sums and ratios.

## 2. Group digits in large numbers

Finding `DCP-02`.

Use a visible thousands separator consistently for chart measures. For example, `12345.6` displays as `12 346` and `-12345.6` displays as `-12 346`. Calendar labels and identifiers keep their own formats.

## 3. Match tooltip and chart formatting

Finding `DCP-03`.

Use the same unit-aware formatting policy for numeric axis ticks, data labels, and hover tooltips. A percentage tooltip must include `%`, and an absolute tooltip must use the same rounding and digit grouping as its chart labels. Preserve the distinction between zero and unavailable data. Reuse the shared chart formatting path so future templates inherit the policy.

## 4. Make the previous-year weekly comparison line distinct

Finding `DCP-04`.

Draw the previous-year series as a solid line without point markers. Choose a stroke with enough contrast to stay legible across the weekly bar colors and the plot background in supported palettes. Preserve weekly alignment, gaps for missing weeks, and hover access to comparison values.

## 5. Show the cutoff date for an incomplete latest year

Finding `DCP-05`.

On every chart that includes an incomplete latest year, show the inclusive data cutoff in the compact form `2026 (по 30.11)`. Use the latest year shown and the actual last covered date for that chart under the applied filters. Format the day and month as zero-padded `DD.MM`. Put the text in the visible year label, or use a short on-chart caption when the chart has no year label. Show complete years as `YYYY`.

## 6. Remove the post-upload chip from the dashboard

Finding `DCP-06`.

Remove the chip shown in `Screenshot_7.webp` from the dashboard after a successful upload. The dashboard should display the published data without that chip or a replacement badge. The persistent managed publication success line is the candidate identified in code. Confirm the match before editing the component. Keep actionable upload errors and refresh guidance discoverable through their existing flow.

## Acceptance

- Verify grouped whole numbers and whole percentages on chart labels and in tooltips, including a negative value, zero, and an unavailable value. Exercise the shared formatter and figure generation so the checks apply beyond Theiss.
- Verify that the weekly comparison trace uses a solid stroke without markers, retains its week alignment and hover values, and is clearly visible on the reproduction dashboard.
- Verify the exact text `2026 (по 30.11)` for an incomplete latest year covered through November 30, a plain year label for a complete year, and an updated cutoff when the chart's applied data coverage changes.
- Verify that the reported chip is absent after successful publication and after a reload. Verify separately that failed publication and failed refresh still give actionable feedback.
- Document the shared presentation rules in the frontend architecture when the fixes land.
