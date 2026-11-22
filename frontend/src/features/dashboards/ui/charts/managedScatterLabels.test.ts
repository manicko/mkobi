import { describe, expect, it } from 'vitest'
import {
  LABEL_CANDIDATE_LIMIT,
  LABEL_COMPARISON_LIMIT,
  LABEL_HEIGHT_ATTEMPT_LIMIT,
  placeScatterLabels,
  type ScatterLabelInput,
} from './managedScatterLabels'

/**
 * The G11 label placer, tested as a pure function: no React, no Plotly, no
 * browser. Every expectation is derived from the contract in task 163, never
 * from the helper's own output.
 */

/** A 1440 × 460 logical card with the G11 margin bands and the caption strips. */
function plot(overrides: Partial<ScatterLabelInput['plot']> = {}): ScatterLabelInput['plot'] {
  return { x: 96, y: 64, width: 1304, height: 324, ...overrides }
}

function point(
  label: string,
  observedWeeks: number,
  aww: number,
  index: number,
): ScatterLabelInput['points'][number] {
  return { key: `brand:${index}`, label, observedWeeks, aww, x: index * 40, y: index * 30 }
}

/** Two points at identical coordinates and two more a few pixels apart. */
function collidingPoints(): ScatterLabelInput['points'] {
  return [
    point('Синтетический бренд с длинным названием один', 10, 5, 0),
    point('Синтетический бренд с длинным названием два', 10, 5, 1),
    point('Трейтий бренд рядом', 11, 5, 2),
    point('Ещё один близкий бренд', 11, 5, 3),
  ]
}

const screen: ScatterLabelInput = {
  points: [],
  plot: plot(),
  markerSize: 16,
  typography: { axisPx: 12, labelPx: 11 },
  reserved: [
    { x: 96, y: 64 + 324, width: 1304, height: 30 },
    { x: 50, y: 64, width: 30, height: 324 },
  ],
}

describe('placeScatterLabels — contract', () => {
  it('places every label of the collision fixture as a disjoint rectangle', () => {
    const input: ScatterLabelInput = { ...screen, points: collidingPoints() }
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(result.labels).toHaveLength(input.points.length)
    // Every full identity survives, in input order, untouched by truncation.
    expect(result.labels.map((label) => label.key)).toEqual(input.points.map((entry) => entry.key))
    for (const label of result.labels) {
      expect(label.rect.width).toBeGreaterThan(0)
      expect(label.rect.height).toBeGreaterThan(0)
    }
    for (let i = 0; i < result.labels.length; i += 1) {
      for (let j = i + 1; j < result.labels.length; j += 1) {
        expect(intersects(result.labels[i].rect, result.labels[j].rect)).toBe(false)
      }
    }
  })

  it('is deterministic: identical input yields identical output', () => {
    const input: ScatterLabelInput = { ...screen, points: collidingPoints() }
    expect(placeScatterLabels(input)).toEqual(placeScatterLabels(input))
  })

  it('keeps every identity distinct even when points are reordered', () => {
    const forward: ScatterLabelInput = { ...screen, points: collidingPoints() }
    const reversed: ScatterLabelInput = { ...screen, points: [...collidingPoints()].reverse() }
    const a = placeScatterLabels(forward)
    const b = placeScatterLabels(reversed)
    expect(a.kind).toBe('placed')
    expect(b.kind).toBe('placed')
    if (a.kind !== 'placed' || b.kind !== 'placed') return
    // Every identity is present exactly once in both runs and is a rectangle of
    // its own; placement is deterministic per input, so a reshuffle may place the
    // same identity differently, but never drops or merges one.
    expect(new Set(a.labels.map((label) => label.key)).size).toBe(forward.points.length)
    expect(new Set(b.labels.map((label) => label.key)).size).toBe(reversed.points.length)
    for (const label of b.labels) expect(a.labels.some((other) => other.key === label.key)).toBe(true)
    expect(new Set(a.labels.map((label) => rectangleKey(label.rect))).size).toBe(a.labels.length)
  })

  it('leaves well-separated interior labels where they are, without a leader', () => {
    // Three short labels in the middle of a large plot: nothing to avoid.
    const input: ScatterLabelInput = {
      ...screen,
      plot: plot({ x: 0, y: 0, width: 1440, height: 460 }),
      reserved: [],
      points: [
        { ...point('One', 10, 5, 0), x: 300, y: 200 },
        { ...point('Two', 30, 10, 1), x: 720, y: 230 },
        { ...point('Three', 50, 15, 2), x: 1140, y: 260 },
      ],
    }
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    for (const label of result.labels) {
      expect(label.leader).toBeNull()
      expect(label.displaced).toBe(false)
      expect(label.offset).toEqual({ dx: 0, dy: 0 })
    }
  })

  it('never returns an analytical coordinate: offsets are display deltas only', () => {
    const result = placeScatterLabels({ ...screen, points: collidingPoints() })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    for (const label of result.labels) {
      expect(label).not.toHaveProperty('x')
      expect(label).not.toHaveProperty('y')
      expect(label).not.toHaveProperty('observedWeeks')
      expect(label).not.toHaveProperty('aww')
      expect(Object.keys(label.offset).sort()).toEqual(['dx', 'dy'])
    }
  })

  it('bounds every search: candidate and comparison counters stay under the limits', () => {
    const result = placeScatterLabels({ ...screen, points: collidingPoints() })
    expect(result.stats.candidatesPerLabel).toBeLessThanOrEqual(LABEL_CANDIDATE_LIMIT)
    expect(result.stats.comparisons).toBeLessThanOrEqual(LABEL_COMPARISON_LIMIT)
    expect(result.stats.heightAttempts).toBeLessThanOrEqual(LABEL_HEIGHT_ATTEMPT_LIMIT)
    expect(LABEL_CANDIDATE_LIMIT).toBe(64)
    expect(LABEL_COMPARISON_LIMIT).toBe(100_000)
    expect(LABEL_HEIGHT_ATTEMPT_LIMIT).toBe(8)
  })

  it('grows the height in bounded steps when the current band is too short', () => {
    // Thirty labels into a very short plot: the fixed height cannot hold them.
    const points = Array.from({ length: 30 }, (_, index) => point(`Brand ${index}`, 10, 5, index))
    const result = placeScatterLabels({ ...screen, points, plot: plot({ height: 40 }) })
    if (result.kind === 'placed') {
      expect(result.stats.heightAttempts).toBeLessThanOrEqual(LABEL_HEIGHT_ATTEMPT_LIMIT)
      expect(result.height).toBeGreaterThanOrEqual(result.minimumHeight)
    } else {
      // A typed limitation, never a hidden entity: the failure names the ceiling.
      expect(result.kind).toBe('presentation_limit')
      expect(result.reason).toBe('height_ceiling')
    }
  })

  it('returns a typed presentation limit at the ceiling instead of hiding labels', () => {
    const points = Array.from({ length: 30 }, (_, index) =>
      point(`Coincident synthetic brand with a very long name ${index}`, 10, 5, index))
    const result = placeScatterLabels({
      ...screen, points, plot: plot({ height: 60 }), maxHeight: 120, stepPx: 8,
    })
    expect(result.kind).toBe('presentation_limit')
    if (result.kind !== 'presentation_limit') return
    expect(result.reason).toBe('height_ceiling')
    // The limit is finite and reports the failed attempt count, never a row count.
    expect(result.stats.heightAttempts).toBeLessThanOrEqual(LABEL_HEIGHT_ATTEMPT_LIMIT)
    expect(result.stats.candidatesPerLabel).toBeLessThanOrEqual(LABEL_CANDIDATE_LIMIT)
    expect(result).not.toHaveProperty('trueRowCount')
  })

  it('is callable for an empty point set', () => {
    const result = placeScatterLabels({ ...screen, points: [] })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(result.labels).toEqual([])
  })
})

function intersects(
  a: { x: number; y: number; width: number; height: number },
  b: { x: number; y: number; width: number; height: number },
): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height
}

/** A stable key for a rectangle, used to assert that no two labels share one. */
function rectangleKey(rect: { x: number; y: number; width: number; height: number }): string {
  return `${rect.x},${rect.y},${rect.width},${rect.height}`
}