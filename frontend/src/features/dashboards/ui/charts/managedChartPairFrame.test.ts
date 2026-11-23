import { describe, expect, it } from 'vitest'
import { estimatedTickWidth, resolvePairFrame, wrapPairLabel } from './managedChartPairFrame'

/**
 * Task 160 repair: a paired horizontal frame shares one label gutter, one
 * reserved top band and one row pitch, and the shared gutter comes from a wrap
 * length chosen against the REAL slot width, so a narrow card wraps its labels
 * into shorter lines instead of spending a constant 620 px on them.
 *
 * These are frame-level (logical-pixel) assertions over the real frame math; the
 * rendered-box check stays with Codex.
 */
describe('paired chart frame (task 160 repair)', () => {
  const axisPx = 12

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
      topBands: { 'duration-mix': 76, 'segment-share': 122 },
      rowPitches: { 'duration-mix': 24, 'segment-share': 24 },
      slotWidth: 620,
      ...overrides,
    })
  }

  it('shares one gutter, one top band and one row pitch across the pair', () => {
    const resolved = frame()
    // One shared top band: the larger of the two, counted once.
    expect(resolved.topBand).toBe(122)
    expect(resolved.rowPitch).toBe(24)
    // One shared gutter wide enough for the widest wrapped member.
    const shareLines = share.labels.flatMap((label) => wrapPairLabel(label, resolved.wrapLength))
    const widest = shareLines.reduce((best, line) => Math.max(best, estimatedTickWidth(line, axisPx) + 16), 20)
    expect(resolved.labelGutter).toBe(widest)
    // The gutter really is reserved from the labels, not a constant.
    expect(resolved.labelGutter).toBeGreaterThan(20)
  })

  it('derives the wrap and gutter from the real slot width', () => {
    const wide = frame({ slotWidth: 620 })
    const narrow = frame({ slotWidth: 300 })
    // A narrower real slot has to wrap the long names shorter and reserves less.
    expect(narrow.wrapLength).toBeLessThan(wide.wrapLength)
    expect(narrow.labelGutter).toBeLessThan(wide.labelGutter)
    // The shared row pitch and band are width-independent: rows still align.
    expect(narrow.rowPitch).toBe(wide.rowPitch)
    expect(narrow.topBand).toBe(wide.topBand)
  })

  it('provides no plot-width map: the slot width is the only width input', () => {
    // The frame used to carry an unconsumed `plotWidths` redistribution; the width
    // now only shapes the wrap and gutter, so no invented per-chart width remains.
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
      charts: [duration], axisPx,
      topBands: { 'duration-mix': 76 }, rowPitches: { 'duration-mix': 24 }, slotWidth: 620,
    })
    expect(resolved.topBand).toBe(76)
    expect(resolved.labelGutter).toBeGreaterThanOrEqual(20)
  })

  it('never drops characters when wrapping a long label', () => {
    const label = 'Синтетический длинный бренд один с наименованием'
    const lines = wrapPairLabel(label, 10)
    expect(lines.join(' ').replaceAll(/\s+/g, '')).toBe(label.replaceAll(/\s+/g, ''))
    expect(lines.every((line) => Array.from(line).length <= 10)).toBe(true)
  })
})
