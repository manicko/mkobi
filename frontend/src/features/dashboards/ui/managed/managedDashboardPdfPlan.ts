/**
 * Render geometry and page planning for the managed V2 dashboard PDF (task 011).
 *
 * 009's planner is pure but needs two inputs only the caller can supply: the
 * logical size each figure is rendered at and the figure's own text size. Both
 * are fixed contract values of this application, imported here rather than
 * restated, so the plan the caller preflights and the plan the encoder places
 * describe the same images.
 *
 * This module is deliberately free of React, of the DOM and of pdfmake: the
 * dashboard header action and the shared export command set both read it.
 */

import type { DashboardPackageBinding } from '../../../../shared/types/api.types'
import type { ManagedExportSnapshotV1 } from '../../model/managedDashboardExport'
import {
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPlanResult,
} from '../../model/managedDashboardPdfPlan'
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
 * The figure's own text size in CSS pixels at natural size.
 *
 * The V2 figure draws in-plot data labels and its axis titles at 11 px and its
 * axis/tick/legend font at 12 px. The smallest text a reader must be able to
 * read is therefore 11 px, so that is the size the 9pt floor is measured on.
 */
export const MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX = 11

/**
 * The measured render geometry of every drawable position.
 *
 * The figure is rendered at {@link MANAGED_DASHBOARD_PDF_VIEWPORT} with its
 * smallest text at {@link MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX}, so the planner
 * is told that size in points
 * (`px × {@link MANAGED_CSS_PX_TO_PT}`) and checks the 9pt floor on the scaled
 * value — the exact number a reader sees after placement.
 *
 * At the frozen 1600 × 650 render size a figure is placed at ×0.714 of its
 * natural size, so its 12 px axis/tick/legend text reads at 6.4 pt and its
 * 11 px in-plot labels at 5.9 pt; the 9pt floor needs ≈ 16.8 px of in-figure
 * text at this render size. 009 therefore refuses every drawable figure and the
 * dashboard PDF action reports that refusal instead of emitting an unreadable
 * document. That is the truthful outcome of the frozen constants (Tech Lead
 * ruling #3 pins the render size), not a bug hidden by an optimistic
 * measurement.
 */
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
  return planManagedPdfPages({ snapshot, binding, charts: managedDashboardPdfGeometry(snapshot) })
}
