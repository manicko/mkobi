import { describe, expect, it } from 'vitest'
import { estimatedTickWidth, resolvePairFrame, wrapPairLabel } from './managedChartPairFrame'
import { pairFramesFor, type PairFrameChartSource } from '../managed/managedDashboardPairFrames'
import { groupRowPitch } from './managedChartV2Figure'
import { MANAGED_PDF_FIGURE_TYPE, MANAGED_SCREEN_FIGURE_TYPE } from './managedChartFigureType'
import type { PackageLayoutDefinition } from '../../../../shared/types/api.types'

/**
 * Task 160 repair: a paired horizontal frame shares one label gutter, one
 * reserved top band and one row pitch, and the shared gutter comes from a wrap
 * length chosen against the REAL slot width, so a narrow card wraps its labels
 * into shorter lines instead of spending a constant 620 px on them.
 *
 * The row pitch is no longer a constant: it follows the real wrapped label
 * heights at the selected typography, so a narrow card whose labels wrap to
 * several lines deepens its rows instead of overlapping them.
 *
 * These are frame-level (logical-pixel) assertions over the real frame math; the
 * rendered-box check stays with Codex.
 */
describe('paired chart frame (task 160 repair)', () => {
  const axisPx = 12
  const type = MANAGED_SCREEN_FIGURE_TYPE

  /** G05: short numeric duration labels. G06: long group names that wrap more. */
  const duration = {
    chartId: 'duration-mix',
    labels: ['5 s', '10 s', '15 s', '20 s', '25 s', '30 s'],
  }
  const share = {
    chartId: 'segment-share',
    labels: [
      'Синтетический длинный бренд один с наименованием',
      'Синтетический длинный бренд два с наименованием',
    ],
  }

  function frame(overrides: Partial<Parameters<typeof resolvePairFrame>[0]> = {}) {
    return resolvePairFrame({
      charts: [duration, share],
      axisPx,
      typography: type,
      topBands: { 'duration-mix': 76, 'segment-share': 122 },
      slotWidth: 620,
      ...overrides,
    })
  }

  it('shares one gutter, one top band and one row pitch across the pair', () => {
    const resolved = frame()
    // One shared top band: the larger of the two, counted once.
    expect(resolved.topBand).toBe(122)
    // One shared gutter wide enough for the widest wrapped member.
    const shareLines = share.labels.flatMap((label) => wrapPairLabel(label, resolved.wrapLength))
    const widest = shareLines.reduce((best, line) => Math.max(best, estimatedTickWidth(line, axisPx) + 16), 20)
    expect(resolved.labelGutter).toBe(widest)
    // The gutter really is reserved from the labels, not a constant.
    expect(resolved.labelGutter).toBeGreaterThan(20)
    // The pitch is the figure's own ruler over the SHARED wrapped labels, not a constant.
    const sharedLabels = [duration, share].flatMap((chart) =>
      chart.labels.flatMap((label) => wrapPairLabel(label, resolved.wrapLength).join('<br>')))
    expect(resolved.rowPitch).toBe(groupRowPitch(sharedLabels, type))
  })

  it('derives a row pitch from the wrapped line count that fails the fixed-24 rule', () => {
    // A 320 px slot wraps these long names into seven rows each; a fixed 24 px
    // pitch overlaps them, so the shared pitch must hold the FULL label.
    const resolved = frame({ slotWidth: 320 })
    const wrapped = [duration, share].flatMap((chart) =>
      chart.labels.flatMap((label) => wrapPairLabel(label, resolved.wrapLength).join('<br>')))
    const tallest = wrapped.reduce((most, label) => Math.max(most, label.split('<br>').length), 1)
    expect(tallest).toBeGreaterThan(2)
    // The pitch is the row-pitch owner's answer for those real wrapped labels.
    // Seven rows at the screen profile: 7 x ceil(12 x 1.3) + 4 = 116 px — one
    // line ADVANCE per rendered line plus the inter-row gap.
    expect(resolved.rowPitch).toBe(groupRowPitch(wrapped, type))
    expect(resolved.rowPitch).toBe(tallest * Math.ceil(axisPx * 1.3) + 4)
    expect(resolved.rowPitch).toBeGreaterThan(24)
  })
  it('pays one line advance per rendered line: a real three-line 46.2 px tick takes 52 px, not 76', () => {
    // Codex measured a real THREE-line 12 px tick as a 46.2 px box
    // (`46.19921875 / (12 x 1.3) = 2.96 -> 3`). Plotly advances each line by
    // `fontPx x 1.3` and the first line's own box is inside that advance, so the
    // figure must charge 3 x ceil(12 x 1.3) = 48 px plus the 4 px gap = 52 px.
    // The pre-repair rule read it as two lines AND added a line box per line
    // (2 x ceil(12 x 1.3 + 12 x 0.7) = 48) — a coincidence that doubled the box.
    const threeLineTick = 'Обычный<br>бренд 1<br>компании'
    const measuredBoxPx = 46.19921875
    expect(threeLineTick.split('<br>')).toHaveLength(3)
    expect(Math.ceil(measuredBoxPx / (axisPx * 1.3))).toBe(3)
    expect(groupRowPitch([threeLineTick], type)).toBe(52)
    // The measured box fits the pitch with a real gap and never overlaps.
    expect(groupRowPitch([threeLineTick], type) - 3 * Math.ceil(axisPx * 1.3)).toBe(4)
    // The PDF profile pays the same one-advance rule: 3 x ceil(17 x 1.3) + 4 = 73.
    expect(groupRowPitch([threeLineTick], MANAGED_PDF_FIGURE_TYPE))
      .toBe(3 * Math.ceil(MANAGED_PDF_FIGURE_TYPE.axisPx * 1.3) + 4)
    // A narrow pair whose shared wrap needs three lines no longer pays 24 px per line.
    expect(groupRowPitch([threeLineTick], type)).toBeLessThan(3 * 24 + 4)
  })
  it('keeps labels that never wrap on the smallest legal pitch', () => {
    // A single-row label fits its own category band, so the shared pitch stays the
    // smallest legal one instead of inventing a taller row. The pitch is now a FLOOR
    // for the in-bar label band too (task 160 d2fb5359), so a long in-bar string can
    // raise it; the frame without one keeps the floor.
    const resolved = frame({ charts: [
      { chartId: 'a', labels: ['Alpha', 'Beta'] },
      { chartId: 'b', labels: ['Gamma', 'Delta'] },
    ] })
    expect(resolved.wrapLength).toBe(5)
    expect(resolved.rowPitch).toBeGreaterThanOrEqual(24)
    expect(groupRowPitch(['Alpha', 'Beta'], type)).toBe(24)
  })
  it('derives the wrap and gutter from the real slot width', () => {
    const wide = frame({ slotWidth: 620 })
    const narrow = frame({ slotWidth: 300 })
    // A narrower real slot has to wrap the long names shorter and reserves less.
    expect(narrow.wrapLength).toBeLessThan(wide.wrapLength)
    expect(narrow.labelGutter).toBeLessThan(wide.labelGutter)
    // The frame takes the max of the member bands it is GIVEN (it packs nothing
    // itself), so these two declared bands stay equal at any slot: the legend
    // band now depends on each member's own paper width, which the figure packs
    // and forwards as its input (task 160 4d8ce734).
    expect(narrow.topBand).toBe(wide.topBand)
    expect(narrow.topBand).toBe(122)
    // A narrower card wraps more lines, so its row pitch is never smaller.
    expect(narrow.rowPitch).toBeGreaterThanOrEqual(wide.rowPitch)
  })


  it('provides no plot-width map: the slot width is the only width input', () => {
    // The frame used to carry an unconsumed `plotWidths` redistribution; the width
    // now only shapes the wrap, gutter and row pitch, so no invented per-chart width remains.
    expect(Object.keys(frame())).not.toContain('plotWidths')
  })

  it('chooses a shared wrap length from the actual labels, not a universal constant', () => {
    const short = frame({ charts: [
      { chartId: 'a', labels: ['Alpha', 'Beta'] },
      { chartId: 'b', labels: ['Gamma', 'Delta'] },
    ] })
    const long = frame({ charts: [duration, share] })
    // Short identical-length labels wrap at their own length; long ones wrap shorter.
    expect(short.wrapLength).toBe(5)
    expect(long.wrapLength).toBeLessThan(Math.max(...share.labels.map((label) => Array.from(label).length)))
  })

  it('is deterministic for identical input', () => {
    expect(frame()).toEqual(frame())
  })

  it('handles a single chart without inventing a shared frame it does not need', () => {
    const resolved = resolvePairFrame({
      charts: [duration], axisPx, typography: type,
      topBands: { 'duration-mix': 76 }, slotWidth: 620,
    })
    expect(resolved.topBand).toBe(76)
    expect(resolved.labelGutter).toBeGreaterThanOrEqual(20)
  })

  it('follows the selected typography: the PDF profile reserves taller rows', () => {
    const screen = frame({ slotWidth: 320 })
    const pdf = frame({ slotWidth: 320, axisPx: MANAGED_PDF_FIGURE_TYPE.axisPx, typography: MANAGED_PDF_FIGURE_TYPE })
    expect(pdf.rowPitch).toBeGreaterThan(screen.rowPitch)
  })

  it('never drops characters when wrapping a long label', () => {
    const label = 'Синтетический длинный бренд один с наименованием'
    const lines = wrapPairLabel(label, 10)
    expect(lines.join(' ').replaceAll(/\s+/g, '')).toBe(label.replaceAll(/\s+/g, ''))
    expect(lines.every((line) => Array.from(line).length <= 10)).toBe(true)
  })
})

/**
 * Task 369: the derived frames are values, not per-render allocations.
 *
 * A frame feeds a chart's figure input, and `react-plotly.js` re-plots on any new
 * input identity, so an unrelated re-derivation would re-plot every paired chart.
 * These cases pin the three properties that make that impossible: the same inputs
 * return the same map, an unchanged section keeps its own frame object when a
 * SIBLING section's results change, and a measured width change does re-derive the
 * geometry.
 */
describe('paired frame memoisation (task 369)', () => {
  const type = MANAGED_SCREEN_FIGURE_TYPE

  function source(
    chartId: string,
    labels: readonly string[],
    orientation: 'h' | 'v' = 'h',
  ): PairFrameChartSource {
    return {
      result: { chart_id: chartId, groups: labels.map((label) => ({ id: label, label })) },
      definition: { id: chartId, kind: 'stacked_bar', orientation },
    }
  }

  const layout: Pick<PackageLayoutDefinition, 'sections'> = {
    sections: [
      { id: 'market', chart_ids: ['a1', 'a2'], filter_ids: [] },
      { id: 'structure', chart_ids: ['b1', 'b2'], filter_ids: [] },
    ],
  }

  function results(): Map<string, PairFrameChartSource> {
    return new Map<string, PairFrameChartSource>([
      ['a1', source('a1', ['Alpha', 'Beta'])],
      ['a2', source('a2', ['Gamma', 'Delta'])],
      ['b1', source('b1', ['One', 'Two'])],
      ['b2', source('b2', ['Three', 'Four'])],
    ])
  }

  it('returns the identical map for identical layout, sources and widths', () => {
    const sources = results()
    const first = pairFramesFor(layout, sources, type, 620)
    const second = pairFramesFor(layout, sources, type, 620)
    expect(second).toBe(first)
    // The frame objects are the same values too, not copies.
    expect(second.get('a1')).toBe(first.get('a1'))
  })

  it('compares the measured widths by value, not by the reader closure', () => {
    const sources = new Map<string, PairFrameChartSource>([
      ['a1', source('a1', ['Синтетический длинный бренд один', 'Синтетический длинный бренд два'])],
      ['a2', source('a2', ['Синтетический длинный бренд три', 'Синтетический длинный бренд четыре'])],
      ['b1', source('b1', ['One', 'Two'])],
      ['b2', source('b2', ['Three', 'Four'])],
    ])
    const first = pairFramesFor(layout, sources, type, (id) => (id.startsWith('a') ? 620 : 400))
    // A new reader function with the same answers is the same measurement.
    const second = pairFramesFor(layout, sources, type, (id) => (id.startsWith('a') ? 620 : 400))
    expect(second).toBe(first)

    // A different answer re-derives, and the narrower slot wraps more.
    const narrowed = pairFramesFor(layout, sources, type, (id) => (id.startsWith('a') ? 300 : 400))
    expect(narrowed).not.toBe(first)
    expect(narrowed.get('a1')!.wrapLength).toBeLessThan(first.get('a1')!.wrapLength)
  })

  it('keeps an unchanged section frame when a sibling section result changes', () => {
    const sources = results()
    const first = pairFramesFor(layout, sources, type, 620)

    const changed = new Map(sources)
    changed.set('b1', source('b1', ['Completely different label', 'Another different label']))
    const next = pairFramesFor(layout, changed, type, 620)

    expect(next).not.toBe(first)
    // The market section nobody touched keeps its own frame object.
    expect(next.get('a1')).toBe(first.get('a1'))
    expect(next.get('a2')).toBe(first.get('a2'))
    // The changed section really re-derived.
    expect(next.get('b1')).not.toBe(first.get('b1'))
  })
})
