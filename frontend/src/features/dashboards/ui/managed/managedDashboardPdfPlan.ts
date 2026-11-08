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
  MANAGED_PDF_DOCUMENT_TITLE,
  managedPdfSnapshotContext,
  planManagedPdfPages,
  type ManagedPdfChartGeometry,
  type ManagedPdfPlanResult,
} from '../../model/managedDashboardPdfPlan'
import { MANAGED_V2_FIGURE_TYPE } from '../charts/managedChartV2Figure'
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
 * Taken from the figure module's own constant, never restated: the size the
 * planner measures is, by construction, the size the V2 figure draws (Tech Lead
 * ruling 011-follow-up #2b). At 17 px the placed label is
 * `17 × 0.75 × 0.7141 = 9.10 pt`, above 009's 9 pt floor.
 */
export const MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX = MANAGED_V2_FIGURE_TYPE.labelPx

/**
 * The measured render geometry of every drawable position.
 *
 * The figure is rendered at {@link MANAGED_DASHBOARD_PDF_VIEWPORT} with its
 * smallest in-figure text at {@link MANAGED_DASHBOARD_PDF_FIGURE_LABEL_PX}, so
 * the planner is told that size in points
 * (`px × {@link MANAGED_CSS_PX_TO_PT}`) and checks the 9pt floor on the scaled
 * value — the exact number a reader sees after placement.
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
