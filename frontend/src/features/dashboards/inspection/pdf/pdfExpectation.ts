/**
 * The expected-layout projection for the dashboard PDF inspection (task 085).
 *
 * This module is the **fixture side** of the inspection, never its oracle. It
 * reads the production planner's accepted page plan — the same plan the encoder
 * renders — and turns it into the `*.expect.json` contract the inspector compares
 * against:
 *
 * ```json
 * { "format": 1, "page_count": 3, "page_size_pt": { "width": 1190.55, "height": 841.89 },
 *   "tolerance_pt": 1.5, "expected_fonts": ["Roboto-Regular", "Roboto-Medium"],
 *   "expected_text_sha256": "<hex>", "blocks": [ … ], "expected_labels": [ … ],
 *   "snapshot_sha256": "<hex>", "snapshot_bytes": 71 }
 * ```
 *
 * Everything the inspector *measures* (digest, byte count, PDF version, page box,
 * font rows) stays out of this document: the expectation is what the dashboard
 * *intends*, the measurement is what the file *is*. Keeping the two in separate
 * files is what lets the same expectation verify a Vite-dev download and a
 * production-build download of the same export.
 *
 * Text is digested, not stored: the expectation names the digest of the exact
 * planned lines, so it can be committed or shared without carrying dashboard
 * labels.
 */

import { createHash } from 'node:crypto'

import type { ManagedPdfPagePlan } from '../../model/managedDashboardPdfPlan'
import { MANAGED_PDF_PAGE } from '../../model/managedDashboardPdfPlan'
import type {
  PdfInspectionExpectedBlock,
  PdfInspectionLayoutFacts,
} from './pdfInspectionEvidence.ts'

/** The expectation format version; a reader refuses any other value. */
export const PDF_EXPECTATION_FORMAT = 1 as const

/** The geometry tolerance in points: pdfmake rounds its MediaBox to 1/100 pt. */
export const PDF_GEOMETRY_TOLERANCE_PT = 1.5

/** The bundled weights the export embeds; the inspector requires them all. */
export const PDF_EXPECTED_FONT_FAMILIES = ['Roboto-Regular', 'Roboto-Medium'] as const

/** One block's planned text, before it is digested. */
interface PlannedLines {
  page: number
  kind: string
  lines: readonly string[]
  labelPt: number | null
  /** The chart the block belongs to, when it is a caption. */
  chartId: string | null
}

function sha256(text: string): string {
  return createHash('sha256').update(new TextEncoder().encode(text)).digest('hex')
}

/**
 * Every planned line of the document, page by page and block by block.
 *
 * The order is the render order the encoder uses: a heading as its own line, a
 * title/context block as its planned lines, a chart caption as its planned lines
 * followed by the drawn image, and a status card as its caption and status lines.
 * The `labelPt` of a chart block is `image.scaledLabelPt`, the planner's own
 * post-fit size — a layout input, never a measurement from the PDF.
 */
function plannedLines(plan: ManagedPdfPagePlan): PlannedLines[] {
  const blocks: PlannedLines[] = []
  for (const page of plan.pages) {
    for (const block of page.blocks) {
      if (block.kind === 'heading') {
        blocks.push({ page: page.number, kind: 'heading', lines: [block.heading], labelPt: null, chartId: null })
        continue
      }
      if (block.kind === 'title') {
        blocks.push({ page: page.number, kind: 'title', lines: block.lines, labelPt: null, chartId: null })
        continue
      }
      if (block.kind === 'context') {
        blocks.push({ page: page.number, kind: 'context', lines: block.lines, labelPt: null, chartId: null })
        continue
      }
      if (block.kind === 'status') {
        blocks.push({
          page: page.number, kind: 'status', lines: [...block.captionLines, ...block.statusLines], labelPt: null,
          chartId: block.position.chartId,
        })
        continue
      }
      blocks.push({
        page: page.number, kind: 'caption', lines: block.captionLines, labelPt: block.image.scaledLabelPt,
        chartId: block.position.chartId,
      })
    }
  }
  return blocks
}

/**
 * Project an accepted page plan and its frozen snapshot into the expectation.
 *
 * Pure: it reads no file, writes no file and touches no clock. The caller (the
 * fixture generator) writes the returned JSON next to the PDF, and then discards
 * the planner — the inspector never sees a page plan.
 *
 * The label list is every caption *line* of every chart block, each with the
 * chart's post-fit label size, so a missing caption line fails with the chart it
 * belongs to and the planned type size stays visible as a layout input.
 */
export function pdfExpectationFromPlan(plan: ManagedPdfPagePlan, serializedSnapshot: string): PdfInspectionLayoutFacts {
  const blocks = plannedLines(plan)
  const allLines = blocks.flatMap((block) => block.lines)
  const snapshotBytes = new TextEncoder().encode(serializedSnapshot)
  return {
    pageCount: plan.pageCount,
    pageSizePt: { width: MANAGED_PDF_PAGE.widthPt, height: MANAGED_PDF_PAGE.heightPt },
    tolerancePt: PDF_GEOMETRY_TOLERANCE_PT,
    expectedFonts: [...PDF_EXPECTED_FONT_FAMILIES],
    expectedTextSha256: sha256(allLines.join('\n')),
    blocks: blocks.map(
      (block): PdfInspectionExpectedBlock => ({
        page: block.page,
        kind: block.kind,
        textSha256: sha256(block.lines.join('\n')),
        labelPt: block.labelPt,
      }),
    ),
    expectedLabels: blocks.flatMap((block) =>
      block.chartId === null
        ? []
        : block.lines.map((line) => ({
            chartId: block.chartId as string,
            labelPt: block.labelPt,
            labelSha256: sha256(line),
          })),
    ),
    snapshotSha256: sha256(serializedSnapshot),
    snapshotBytes: snapshotBytes.length,
  }
}

/**
 * The digest the inspector recomputes over the drawn text it measured.
 *
 * The same one-line rule as the checker's `extractedTextDigest`, declared here
 * too on purpose: the fixture side and the oracle must agree on the rule, not
 * import each other's implementation, so a defect in either cannot cancel out.
 */
export function pdfTextDigest(lines: readonly string[]): string {
  return sha256(lines.join('\n'))
}

/** The serializable `*.expect.json` document. */
export interface PdfExpectationJson {
  format: typeof PDF_EXPECTATION_FORMAT
  page_count: number
  page_size_pt: { width: number; height: number }
  tolerance_pt: number
  expected_fonts: readonly string[]
  expected_text_sha256: string
  blocks: readonly { page: number; kind: string; text_sha256: string; label_pt: number | null }[]
  expected_labels: readonly { chart_id: string; label_pt: number | null; label_sha256: string }[]
  snapshot_sha256: string
  snapshot_bytes: number
}

/** Serialize an expectation as the `*.expect.json` document. */
export function pdfExpectationJson(layout: PdfInspectionLayoutFacts): PdfExpectationJson {
  return {
    format: PDF_EXPECTATION_FORMAT,
    page_count: layout.pageCount,
    page_size_pt: layout.pageSizePt,
    tolerance_pt: layout.tolerancePt,
    expected_fonts: layout.expectedFonts,
    expected_text_sha256: layout.expectedTextSha256,
    blocks: layout.blocks.map((block) => ({
      page: block.page,
      kind: block.kind,
      text_sha256: block.textSha256,
      label_pt: block.labelPt,
    })),
    expected_labels: layout.expectedLabels.map((label) => ({
      chart_id: label.chartId,
      label_pt: label.labelPt,
      label_sha256: label.labelSha256,
    })),
    snapshot_sha256: layout.snapshotSha256,
    snapshot_bytes: layout.snapshotBytes,
  }
}
