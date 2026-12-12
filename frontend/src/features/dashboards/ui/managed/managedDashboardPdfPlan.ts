/**
 * Render geometry and page planning for the managed V2 dashboard PDF (task 011).
 *
 * 009's planner is pure but needs two inputs only the caller can supply: the
 * logical size each figure is rendered at and the figure's own text size. Both
 * are fixed contract values of this application, imported here rather than
 * restated, so the plan the caller preflights and the plan the encoder places
 * describe the same images. The text size is the PDF typography profile's
 * smallest visible size, not the screen profile's (task 038).
 *
 * This module is deliberately free of React, of the DOM and of pdfmake: the
 * dashboard header action and the shared export command set both read it.
 *
 * **Coverage.** The plan's only coverage input is the frozen per-chart metric
 * coverage an accepted chart read recorded in the snapshot; the response's
 * query-coverage metadata never enters it. That metadata states `uncomputed` on
 * an options-only read, and neither its range nor its counters may become a line
 * here: a printed page must never claim "zero dates observed" for a calculation
 * nobody ran.
 */

import type { DashboardPackageBinding } from '../../../../shared/types/api.types'
import type { ManagedExportSnapshotV1 } from '../../model/managedDashboardExport'
import {
  MANAGED_PDF_DOCUMENT_TITLE,
  managedFigureSmallestTextPx,
  managedPdfSnapshotContext,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPlanResult,
} from '../../model/managedDashboardPdfPlan'
import { MANAGED_PDF_FIGURE_TYPE } from '../charts/managedChartFigureType'
import { MANAGED_PDF_VIEWPORT } from './managedDashboardPdf'

/**
 * The logical size every dashboard-PDF figure is rendered at.
 *
 * Deliberately the encoder's own constant, not a second literal: 010 measures
 * the chart label it will place as `labelPt × (slot / source)`, so the source
 * size must be the size 007 actually rendered (Tech Lead ruling #3).
 */
export const MANAGED_DASHBOARD_PDF_VIEWPORT = MANAGED_PDF_VIEWPORT

/**
 * The physical size of one logical CSS pixel in PostScript points (1 px = 1/96
 * in, 1 pt = 1/72 in), i.e. 0.75 pt.
 *
 * A figure is rendered in logical CSS pixels, so a label drawn at N CSS px
 * inside it is N × 0.75 pt at the image's natural size; the planner's 9pt floor
 * is in points, so the conversion must happen here, once.
 */
export const MANAGED_CSS_PX_TO_PT = 0.75

/**
 * The typography every dashboard-PDF figure is compiled with.
 *
 * The live chart and the per-chart PNG keep the approved 11–12 px design; the
 * PDF path draws the same chart data, palette and snapshot through the same
 * figure builder with this profile, because an A3 placement shrinks an 11 px
 * label to 5.89 pt — under 009's 9 pt floor. The profile is passed explicitly,
 * never merged into the shared screen constant (task 038).
 */
export const MANAGED_DASHBOARD_PDF_FIGURE_TYPE = MANAGED_PDF_FIGURE_TYPE

/**
 * The profile the planner measures: the smallest size the PDF figure draws.
 *
 * Both sizes of the profile are equal, but this names the measured size as the
 * figure's *label* — the value a reader sees after placement.
 */
export const MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX = managedFigureSmallestTextPx(MANAGED_DASHBOARD_PDF_FIGURE_TYPE)

/**
 * The measured render geometry of every drawable position.
 *
 * The figure is rendered at {@link MANAGED_DASHBOARD_PDF_VIEWPORT} with its
 * text drawn from {@link MANAGED_DASHBOARD_PDF_FIGURE_TYPE}, so the planner is
 * told that profile. It derives the smallest visible size from the profile —
 * including Plotly's uniform-text hiding — and checks the 9pt floor on the
 * scaled value, the exact number a reader sees after placement.
 **/
export function managedDashboardPdfGeometry(
  snapshot: ManagedExportSnapshotV1,
): Record<string, ManagedPdfChartGeometry> {
  const labelPt = MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX * MANAGED_CSS_PX_TO_PT
  const geometry: Record<string, ManagedPdfChartGeometry> = {}
  for (const position of snapshot.positions) {
    if (position.kind !== 'chart') continue
    geometry[position.chartId] = {
      width: MANAGED_DASHBOARD_PDF_VIEWPORT.width,
      height: MANAGED_DASHBOARD_PDF_VIEWPORT.height,
      labelPt,
      typography: MANAGED_DASHBOARD_PDF_FIGURE_TYPE,
    }
  }
  return geometry
}


/**
 * 009's accepted page plan for one frozen snapshot.
 *
 * Resolution is pure, so the result is reproducible and the encoder receives
 * exactly the plan the caller preflighted. A planner refusal is returned as-is;
 * the caller reports it instead of starting a command.
 */
export function planManagedDashboardPdf(
  binding: DashboardPackageBinding,
  snapshot: ManagedExportSnapshotV1,
): ManagedPdfPlanResult {
  return planManagedPdfPages({
    snapshot,
    binding,
    charts: managedDashboardPdfGeometry(snapshot),
    title: MANAGED_PDF_DOCUMENT_TITLE,
    context: managedPdfSnapshotContext(snapshot),
  })
}
