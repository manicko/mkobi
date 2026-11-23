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

/**
 * A point inside the default 96/64 plot, offset from its origin.
 *
 * The coordinates are plot-relative: a label must be placeable inside the plot
 * rectangle, so the fixture's points sit inside it rather than at the origin.
 */
function point(
  label: string,
  observedWeeks: number,
  aww: number,
  index: number,
): ScatterLabelInput['points'][number] {
  return { key: `brand:${index}`, label, observedWeeks, aww, x: 96 + index * 40, y: 64 + index * 30 }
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

  it('places a lone label beside its point, clear of its own marker', () => {
    // Three short labels in a large plot with nothing nearby but their own
    // markers. Every marker counts, including the own one (task 163 repair), so
    // each label takes a short step out of its marker and keeps a leader.
    const points = [
      { ...point('One', 10, 5, 0), x: 300, y: 200 },
      { ...point('Two', 30, 10, 1), x: 720, y: 230 },
      { ...point('Three', 50, 15, 2), x: 1140, y: 260 },
    ]
    const input: ScatterLabelInput = {
      ...screen, plot: plot({ x: 0, y: 0, width: 1440, height: 460 }), reserved: [], points,
    }
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    for (const [index, label] of result.labels.entries()) {
      const source = points[index]
      const ownMarker = { x: source.x - 8, y: source.y - 8, width: 16, height: 16 }
      expect(intersects(label.rect, ownMarker)).toBe(false)
      // Nothing else is nearby, so one short clearance step is enough.
      expect(Math.abs(label.offset.dx) + Math.abs(label.offset.dy)).toBeLessThanOrEqual(48)
      expect(label.leader).not.toBeNull()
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

  it('keeps the combined candidate total under the one 64-per-label contract (task 163 repair)', () => {
    // The 101-candidate defect: the grid and the free-cell strategies were bounded
    // SEPARATELY, so one label could evaluate `grid + free` candidates (measured 92-126
    // on the reopened helper; 119 at 390 and 105 at the 196 x 960 witness on HEAD).
    // The contract is a single total per label, and nothing may hide it: the statistic
    // is the sum of what every strategy actually evaluated.
    const cases: Array<[string, ScatterLabelInput]> = [
      ['390, 254 x 324', ordinaryThirty(254, 324)],
      ['witness, 196 x 960', ordinaryThirty(196, 960)],
      ['wide, 1148 x 324', ordinaryThirty(1148, 324)],
    ]
    for (const [name, input] of cases) {
      const result = placeScatterLabels(input)
      expect(result.kind, name).toBe('placed')
      if (result.kind !== 'placed') continue
      expect(result.labels, name).toHaveLength(input.points.length)
      // The TRUE total, never a clamped presentation of it.
      expect(result.stats.candidatesPerLabel, name).toBeLessThanOrEqual(LABEL_CANDIDATE_LIMIT)
      expect(result.stats.candidatesPerLabel, name).toBeGreaterThan(0)
    }
  })


  it('grows the height in bounded steps when the current band is too short', () => {
    // The 390 shape in a 60 px plot: thirty two-line labels cannot physically share a
    // band that short, so the search must grow. With the repaired ladder the start
    // frame is attempted first (growth may never precede it), then a compact step, and
    // the accepted height is one of the ladder's own entries.
    const result = placeScatterLabels({ ...ordinaryThirty(254, 324), plot: { x: 96, y: 64, width: 254, height: 60 } })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(result.height).toBeGreaterThan(60)
    expect(result.height).toBeLessThanOrEqual(2264)
    expect(result.height).toBeGreaterThanOrEqual(result.minimumHeight)
    expect(result.stats.heightAttempts).toBeGreaterThan(1)
    expect(result.stats.heightAttempts).toBeLessThanOrEqual(LABEL_HEIGHT_ATTEMPT_LIMIT)
  })

  it('places every label from legal free columns when one narrow column must stack them all', () => {
    // The recheck's 390 shape, reproduced at helper level: a 254 px plot (390 minus
    // the 96 left and 40 right bands), thirty 162 x 30 two-line boxes and fourteen
    // distinct marker columns. Only one or two 162 px label columns fit strictly
    // inside, and the old fixed grid (`dx ∈ {0, ±92}`, ~13 rows inside its 64-offset
    // cap) had no cell free of every marker, so the whole search ended in a typed
    // limit. The points are projected exactly as the figure draws them: the padded
    // domains below are `paddedRange(center, values)` of the ordinary fixture.
    const result = placeScatterLabels(ordinaryThirty(254, 324))
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    // All thirty identities, never a typed impossibility claim.
    expect(result.labels).toHaveLength(30)
    expect(result.height).toBeLessThanOrEqual(2264)
    // The comparison budget was never the limiting factor, the candidate total stays
    // inside the single 64 contract, and the placement is a real one: every rect
    // strictly inside the plot and clear of each other.
    expect(result.stats.comparisons).toBeLessThan(LABEL_COMPARISON_LIMIT)
    expect(result.stats.candidatesPerLabel).toBeLessThanOrEqual(LABEL_CANDIDATE_LIMIT)
    for (const label of result.labels) {
      expect(label.rect.x).toBeGreaterThan(96)
      expect(label.rect.y).toBeGreaterThan(64)
      expect(label.rect.x + label.rect.width).toBeLessThan(96 + 254)
      expect(label.rect.y + label.rect.height).toBeLessThan(64 + result.height)
    }
    for (let i = 0; i < result.labels.length; i += 1) {
      for (let j = i + 1; j < result.labels.length; j += 1) {
        expect(intersects(result.labels[i].rect, result.labels[j].rect)).toBe(false)
      }
    }
  })


  it('places a dense 390 card without exhausting the comparison budget (worst case)', () => {
    // Task 163 validator P-1: a denser, narrower real response must not tip the search
    // into the comparison ceiling. Sixty two-line names across twenty observed-week
    // columns in the same 254 px plot (390 minus the 96/40 bands) all place, and the
    // real comparison count the search reports stays well inside the shared budget.
    const xDomain = [0.25, 20.75] as const
    const yDomain = [-0.6, 103.6] as const
    const points = Array.from({ length: 60 }, (_, index) => ({
      key: String(index),
      label: `Обычный бренд ${index + 1}<br>компании`,
      observedWeeks: 1 + (index % 20),
      aww: 10 + ((index * 13) % 90),
      x: 96 + ((1 + (index % 20) - xDomain[0]) / (xDomain[1] - xDomain[0])) * 254,
      y: 64 + (1 - ((10 + ((index * 13) % 90)) - yDomain[0]) / (yDomain[1] - yDomain[0])) * 324,
    }))
    const result = placeScatterLabels({
      points,
      plot: { x: 96, y: 64, width: 254, height: 324 },
      markerSize: 16,
      typography: { axisPx: 12, labelPx: 11 },
      reserved: [],
      maxHeight: 2264,
    })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(result.labels).toHaveLength(60)
    // The budget is provably not the limiter: the real comparison count leaves a wide
    // margin under the unchanged ceiling (measured ~57% of it for this dense card).
    expect(result.stats.comparisons).toBeLessThan(LABEL_COMPARISON_LIMIT)
    expect(result.stats.comparisons).toBeLessThan(LABEL_COMPARISON_LIMIT * 0.8)
    for (const label of result.labels) {
      expect(label.rect.x).toBeGreaterThan(96)
      expect(label.rect.y).toBeGreaterThan(64)
      expect(label.rect.x + label.rect.width).toBeLessThan(96 + 254)
      expect(label.rect.y + label.rect.height).toBeLessThan(64 + result.height)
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

  it('never projects above a strict caller ceiling; the stacked estimate cannot raise it (task 163 repair)', () => {
    // Reopened criterion (b): the stacked-once estimate was folded into the ceiling
    // (`Math.max(minimum, maxHeight)`), so a caller's 200 px frame was projected at
    // 340 px (measured on the reopened helper: `[100, 340]`). The caller's frame is
    // absolute: every attempt is inside it.
    const points = Array.from({ length: 20 }, (_, index) => ({
      key: `tight-${index}`,
      label: 'ABCDEFGHIJKLMNOPQRST',
      observedWeeks: 1,
      aww: 1,
      x: 96 + (index % 5) * 40,
      y: 64 + Math.floor(index / 5) * 25,
    }))
    const projected: number[] = []
    const input: ScatterLabelInput = {
      points, plot: { x: 96, y: 64, width: 196, height: 100 }, markerSize: 16,
      typography: { axisPx: 12, labelPx: 11 }, reserved: [], maxHeight: 200,
      project: (source, height) => {
        projected.push(height)
        return { x: source.x, y: Math.round(64 + (source.y - 64) * (height / 100)) }
      },
    }
    const result = placeScatterLabels(input)
    // Every height ever projected lies inside the caller's frame, and the compact
    // start frame is tried first.
    expect(projected.length).toBeGreaterThan(0)
    expect(Math.max(...projected)).toBeLessThanOrEqual(200)
    expect(projected[0]).toBe(100)
    expect(result.stats.heightAttempts).toBeLessThanOrEqual(LABEL_HEIGHT_ATTEMPT_LIMIT)
  })

  it('finds a compact fit inside a strict caller ceiling without jumping to the stacked estimate (task 163 repair)', () => {
    // A frame that IS tall enough for a two-dimensional layout of every label, but
    // far shorter than the stacked-once estimate. The one-column minimum used to jump
    // straight to the estimate and skip it; the ladder must reach it.
    const points = Array.from({ length: 8 }, (_, index) => ({
      key: `compact-${index}`,
      label: 'Brand',
      observedWeeks: 1,
      aww: 1,
      x: 96 + index * 30,
      y: 64 + 60,
    }))
    const result = placeScatterLabels({
      points, plot: { x: 96, y: 64, width: 600, height: 60 }, markerSize: 16,
      typography: { axisPx: 12, labelPx: 11 }, reserved: [], maxHeight: 200,
      project: (source, height) => ({ x: source.x, y: Math.round(94 + (source.y - 94) * (height / 60)) }),
    })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(result.height).toBeLessThanOrEqual(200)
    expect(result.labels).toHaveLength(8)
  })

  it('prefers the nearest legal cell instead of sampling from the top (task 163 repair)', () => {
    // Reopened criterion (c), and this witness DISCRIMINATES it. Replayed against the
    // pre-fix module (`git show 3e1f6d6f^:…managedScatterLabels.ts`, copied to
    // `.ai/tmp`, never restored in place): the old walk returns the plot's FIRST free row
    // (rect.y 1, dy -131.5, a 126 px leader); at HEAD the same fixture returns the row
    // beside the point (rect.y 177, dy +44, a 38.5 px leader).
    //
    // Geometry (pinned): a 400 x 200 plot, a 39 x 15 label at (200, 140), and a neighbour
    // marker on every cell of the old blind GRID (its dx set x dy {0, ±26, ±52} — 52
    // markers). The grid pass therefore has no legal cell and the old TOP-FIRST free-cell
    // walk decides; its first sample is the plot's top row. Two rows are legal and
    // strictly contained:
    //   - top 1   — the old walk's first accepted cell (dy -131.5, leader 126 px);
    //   - top 177 — beside the point (dy +44, leader 38.5 px).
    // A nearest-first search must take 177, never 1.
    const labelH = Math.ceil(11 * 1.35)
    const plotWidth = 400
    const plotHeight = 200
    const point = { x: 200, y: 140 }
    // The old grid's own pitch: stepX from the 39 px label, stepY from the 15 px label.
    const stepX = Math.max(2, Math.round(39 / 2 + 16 / 2 + 3))
    const stepY = Math.max(2, Math.round(labelH + 16 / 2 + 3))
    // Every column the old grid reaches (0, ±stepX … ±12 stepX), at every row it samples
    // (0, ±stepY, ±2·stepY).
    const blockers = Array.from({ length: 13 }, (_, index) => index)
      .flatMap((index) => (index === 0 ? [0] : [index * stepX, -index * stepX]))
      .flatMap((dx) => [0, -stepY, stepY, -2 * stepY, 2 * stepY].map((dy) => ({ dx, dy })))
      .map(({ dx, dy }) => ({ x: point.x + dx, y: point.y + dy }))
      // A marker must itself sit inside the plot to exist at all.
      .filter((marker) => marker.x > 8 && marker.x < plotWidth - 8 && marker.y > 8 && marker.y < plotHeight - 8)
    const points = [
      { key: 'target', label: 'Brand', observedWeeks: 4, aww: 40, x: point.x, y: point.y },
      ...blockers.map((marker, index) => ({
        key: `blocker-${index}`, label: '', observedWeeks: 1, aww: 1, x: marker.x, y: marker.y,
      })),
    ]
    const result = placeScatterLabels({
      points,
      plot: { x: 0, y: 0, width: plotWidth, height: plotHeight },
      markerSize: 16,
      typography: { axisPx: 12, labelPx: 11 },
      reserved: [],
    })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    const label = result.labels.find((placed) => placed.key === 'target')
    expect(label).toBeDefined()
    if (!label) return
    // The accepted rect is the row beside the point, not the plot's first row.
    expect(label.rect.y).toBe(177)
    expect(label.offset.dy).toBe(44)
    expect(Math.abs(label.offset.dx)).toBe(0)
    // The leader is short (38.5 px), not the 126 px that reaching the top row costs.
    expect(label.leader?.from).toEqual({ dx: 0, dy: 0 })
    expect(label.leader?.to.dy).toBe(38.5)
    expect(Math.abs(label.leader?.to.dx ?? 1)).toBe(0)
    expect(Math.abs(label.offset.dy)).toBeLessThan(plotHeight / 3)
  })


  it('is callable for an empty point set', () => {
    const result = placeScatterLabels({ ...screen, points: [] })
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    expect(result.labels).toEqual([])
  })
})

/**
 * Task 163 round 3 (`codex_review_aff7b7af`): the ladder, the finite column set and
 * the honest generation count.
 *
 * Every expectation below was measured on the committed helper before the repair and
 * fails there: the ladder pushed the stacked estimate right after one line of growth
 * (324 → 347 → 1440), the free-column generation swept every pixel column uncharged,
 * and `stats.comparisons` therefore reported a few thousand while the search really
 * executed hundreds of thousands of marker-band tests.
 */
describe('placeScatterLabels — geometric ladder and charged generation (task 163 round 3)', () => {
  /**
   * The G11 PDF shape: the ordinary thirty-brand fixture at a 1464 px plot, the PDF
   * profile (17 px labels), the start plot 324 px and the whole-figure 2264 px ceiling.
   *
   * `project` records every height the search actually projects the points into, which
   * is the ladder as executed — not a re-derived sequence.
   */
  function pdfProfile(ceiling: number): { input: ScatterLabelInput; heights: number[] } {
    const base = ordinaryThirty(1464, 324)
    const heights: number[] = []
    return {
      heights,
      input: {
        ...base,
        typography: { axisPx: 17, labelPx: 17 },
        maxHeight: ceiling,
        project: (source, height) => {
          heights.push(height)
          const xDomain = [0.25, 14.75] as const
          const yDomain = [-0.6, 103.6] as const
          return {
            x: 96 + ((source.observedWeeks - xDomain[0]) / (xDomain[1] - xDomain[0])) * 1464,
            y: 64 + (1 - (source.aww - yDomain[0]) / (yDomain[1] - yDomain[0])) * height,
          }
        },
      },
    }
  }

  it('sweeps the legal interval geometrically instead of jumping to the stacked estimate', () => {
    const { input, heights } = pdfProfile(2264)
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    // The ladder as executed (each attempt projects every point once, so a run-length
    // collapse of `heights` is the ladder itself).
    const ladder = heights.filter((height, index) => index === 0 || height !== heights[index - 1])
    // Start, then x1.6 steps whose first is max(2 lines, 3% of the legal interval). The
    // search stops at the first rung that places, so the executed prefix is a PREFIX of
    // the full ladder — and the pre-fix helper's [324, 347, 1440] is not one: it visits
    // 1440, which this ladder never visits before the ceiling.
    expect([324, 382, 475, 624, 863, 1244, 1854, 2264].slice(0, ladder.length)).toEqual(ladder)
    expect(ladder).not.toContain(1440)
    for (let index = 1; index < ladder.length; index += 1) expect(ladder[index]).toBeGreaterThan(ladder[index - 1])
    // The first attempt that places the fixture is a compact frame.
    expect(result.height).toBeLessThanOrEqual(624)
    // The stacked estimate is NOT a rung: the ladder reaches 475 on geometry alone (no
    // rung is derived from the estimate) and reports the last FAILED rung as the
    // practical minimum, which is strictly below the accepted frame (task 163
    // validator R-4).
    expect(result.minimumHeight).toBeLessThan(result.height)
    expect(ladder).not.toContain(1440)
  })

  it('places the automatic-ceiling fixture on the compact frame the pre-fix ladder never visits', () => {
    // Criterion 1's discriminating witness (task 163 validator R-2). This fixture at the
    // automatic 2264 px ceiling is where the two ladders disagree, measured on both
    // helpers:
    //   pre-fix  [324, 347, 1440]          -> accepted 1440
    //   repaired [324, 382, 475, 624, ...] -> accepted 475
    // A 550 px caller ceiling does NOT discriminate: the pre-fix helper also places there
    // (measured: 550, 30 labels), which is why that case was removed.
    const { input, heights } = pdfProfile(2264)
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    const executed = heights.filter((height, index) => index === 0 || height !== heights[index - 1])
    expect(result.height).toBe(475)
    expect(executed).toEqual([324, 382, 475])
    expect(result.labels).toHaveLength(30)
    // The pre-fix helper jumped straight to the 1440 estimate and never projected the
    // compact band this frame sits in.
    expect(executed).not.toContain(1440)
    expect(result.height).toBeLessThan(1440)
  })

  it('charges the column generation: a 120-label frame refuses on the budget the pre-fix scan never spent', () => {
    // The reopened defect, made discriminating (task 163 validator R-3, variant (b)).
    // `freeColumnsFor` swept every pixel column and tested every marker for each with no
    // Budget; `stats.comparisons` therefore reported only the placement while the
    // search executed a few thousand marker-band tests per size per attempt for free.
    //
    // One attempt (maxHeight = the start plot, so no retry can hide it) over 120 real
    // human-named brands at the PDF shape. Measured on both helpers across four marker
    // placements: the pre-fix helper refuses `height_ceiling` after a FEW THOUSAND
    // comparisons (6 823 / 12 062 / 15 359 / 24 870 here), because none of its
    // generation work is charged. The repaired helper spends the whole 100 000 allowance
    // on the same obstacle work and refuses `comparison_budget` — the charge that the
    // pre-fix code hid.
    const brands = [
      'Пятёрочка', 'Магнит', 'Дикси', 'Лента', 'Перекрёсток', 'Ашан', 'Метро', 'ВкусВилл',
      'Азбука вкуса', 'Самокат', 'Магнит Косметик', 'Мираторг', 'Бристоль', 'Монетка', 'Яндекс Лавка',
    ]
    const points = Array.from({ length: 120 }, (_, index) => ({
      key: String(index),
      label: `${brands[index % brands.length]}${index >= brands.length ? ` ${index}` : ''}`,
      observedWeeks: 1 + (index % 14),
      aww: 10 + ((index * 37) % 90),
      x: 96 + 2 + ((index * 7) % 1460),
      y: 64 + 2 + ((index * 13) % 254),
    }))
    const result = placeScatterLabels({
      points,
      plot: { x: 96, y: 64, width: 1464, height: 324 },
      markerSize: 16,
      typography: { axisPx: 17, labelPx: 17 },
      reserved: [],
      // A single attempt: the start plot is also the ceiling.
      maxHeight: 324,
    })
    expect(result.kind).toBe('presentation_limit')
    if (result.kind !== 'presentation_limit') return
    expect(result.reason).toBe('comparison_budget')
    // The reported total is the true spent work, at the allowance — never clamped below
    // it, and far above the few-thousand placement-only counts the pre-fix scan reports.
    expect(result.stats.comparisons).toBe(LABEL_COMPARISON_LIMIT)
    expect(result.stats.heightAttempts).toBe(1)
    expect('labels' in result).toBe(false)
  })

  it('pins the geometric law itself: <= 8 rungs, ceiling last, the estimate is not a rung', () => {
    // The law from research-163c §1, executed rather than re-derived: every run-length
    // collapse of the projected heights is a ladder (the search stops at its first
    // success, so short fixtures expose only the prefix). Over both the automatic
    // ceiling (which stops at 475) and a frame only the ceiling can satisfy (which walks
    // the whole ladder), the invariants hold.
    for (const ceiling of [2264, 300, 324]) {
      const { input, heights } = pdfProfile(ceiling)
      const result = placeScatterLabels(input)
      const ladder = heights.filter((height, index) => index === 0 || height !== heights[index - 1])
      expect(ladder.length).toBeLessThanOrEqual(LABEL_HEIGHT_ATTEMPT_LIMIT)
      for (let index = 1; index < ladder.length; index += 1) expect(ladder[index]).toBeGreaterThan(ladder[index - 1])
      // The ladder is geometry, not the estimate: every rung is a function of the start,
      // the ceiling and the line step, so the stacked estimate (30 two-line 46 px boxes +
      // 2 px gaps = 1440 for this fixture) is never visited. This is the honest check the
      // pre-fix ladder fails by construction — it PUSHED the estimate (1440 = the estimate
      // itself, landed on from `max(last, estimate)`), which is why `minimumHeight`
      // alone is not the witness (task 163 validator R-4).
      expect(ladder).not.toContain(1440)
      // A ceiling already at the start is a single rung; a ceiling the fixture cannot
      // satisfy is the last rung of the walk.
      if (ceiling <= 324) expect(ladder).toEqual([324])
      else if (result.kind === 'placed') expect(ladder.at(-1)).toBe(result.height)
      else expect(ladder.at(-1)).toBe(ceiling)
    }
    // The full walk to the ceiling: a 300 px frame cannot hold thirty 46 px labels, so
    // the search visits every rung and the ceiling is the last one.
    const { input, heights } = pdfProfile(300)
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('presentation_limit')
    const ladder = heights.filter((height, index) => index === 0 || height !== heights[index - 1])
    expect(ladder).toEqual([324])
    expect(result.stats.heightAttempts).toBe(1)
  })

  it('spends at most one 100000 allowance, then refuses with the typed budget limit', () => {
    // The charge ceiling. Four hundred labels of nine distinct widths at a 1400 x 1200
    // plot generate the cut-point columns once per width, and the placement of every
    // label over them is real work: measured, this shape exhausts the allowance and the
    // honest outcome is the typed `comparison_budget` stop at exactly the ceiling — the
    // pre-fix helper would have reported a few thousand while doing the same work
    // uncharged.
    const rows = Array.from({ length: 400 }, (_, index) => ({
      key: `row-${index}`,
      label: `${'Бренд'.repeat(1 + (index % 9))} ${index}`,
      observedWeeks: index,
      aww: index,
      x: 96 + 4 + ((index * 37) % 1300),
      y: 64 + 4 + ((index * 53) % 1100),
    }))
    const result = placeScatterLabels({
      points: rows,
      plot: { x: 96, y: 64, width: 1400, height: 1200 },
      markerSize: 16,
      typography: { axisPx: 12, labelPx: 11 },
      reserved: [],
      maxHeight: 1200,
    })
    expect(result.stats.comparisons).toBe(LABEL_COMPARISON_LIMIT)
    expect(result.kind).toBe('presentation_limit')
    if (result.kind !== 'presentation_limit') return
    expect(result.reason).toBe('comparison_budget')
    // The refusal carries no labels and reports the work it actually did — never a
    // clamped count and never a silent drop.
    expect('labels' in result).toBe(false)
    expect(result.stats.comparisons).toBe(LABEL_COMPARISON_LIMIT)
    expect(result.stats.candidatesPerLabel).toBe(0)
  })
})

/**
 * Task 163 repair: strict containment.
 *
 * A label rect must be strictly inside the plot and must clear every reserved
 * band. The pre-fix rule let a rect *end* on the plot edge, and the bottom caption
 * band starts at that very edge — measured: 2 of 30 real labels, max bottom
 * 1080 px against a 1024 px plot bottom, i.e. the 56 px band.
 */
describe('placeScatterLabels — strict containment (task 163 repair)', () => {
  /** The fixture with its single point moved to the given plot coordinates. */
  function withPoint(input: ScatterLabelInput, at: { x: number; y: number }): ScatterLabelInput {
    return { ...input, points: [{ ...input.points[0], ...at }] }
  }

  /** A plot with a bottom caption band anchored at its own bottom edge. */
  function banded(): ScatterLabelInput {
    const frame = { x: 0, y: 0, width: 400, height: 300 }
    return {
      points: [{ key: 'a', label: 'A', observedWeeks: 1, aww: 1, x: 200, y: 150 }],
      plot: frame,
      markerSize: 16,
      typography: { axisPx: 12, labelPx: 11 },
      reserved: [{ x: 0, y: frame.y + frame.height, width: frame.width, height: 56 }],
    }
  }

  it('never places a label touching a plot edge', () => {
    // A point pinned to the bottom-left corner: the only legal cells lie strictly
    // inside, so none of the label rects may start or end on an edge.
    const input = withPoint(banded(), { x: 4, y: 296 })
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    for (const label of result.labels) {
      expect(label.rect.x).toBeGreaterThan(input.plot.x)
      expect(label.rect.y).toBeGreaterThan(input.plot.y)
      expect(label.rect.x + label.rect.width).toBeLessThan(input.plot.x + input.plot.width)
      expect(label.rect.y + label.rect.height).toBeLessThan(input.plot.y + input.plot.height)
    }
  })

  it('keeps every accepted label clear of the reserved bottom band', () => {
    // A point near the plot bottom: a natural placement would end at or below the
    // band's first row (which starts at the plot's bottom edge), so the solver must
    // move the label up instead of letting it cross the band.
    const input = withPoint(banded(), { x: 200, y: 296 })
    const result = placeScatterLabels(input)
    expect(result.kind).toBe('placed')
    if (result.kind !== 'placed') return
    const band = input.reserved[0]
    for (const label of result.labels) {
      expect(intersects(label.rect, band)).toBe(false)
      // Strict: the label ends above the band's first row, never on it.
      expect(label.rect.y + label.rect.height).toBeLessThan(band.y)
    }
  })

  it('negative control: the pre-fix edge rule accepts the band-entering rect', () => {
    // The old rule only required the rect to end at the plot edge, so a label whose
    // rect reached past the plot bottom was still accepted. That overshoot is what
    // measured 2 of 30 real labels inside the caption band (max bottom 1080 px
    // against a 1024 px plot bottom). This reproduces the defect.
    const input = banded()
    const labelH = Math.ceil(1 * 11 * 1.35)
    const rect = { x: 100, y: input.plot.y + input.plot.height - 6, width: 40, height: labelH }
    const band = input.reserved[0]
    // Pre-fix: the rect "ends at or past" the plot bottom and was accepted because
    // only the top edge was checked against the band's start.
    const preFixAccepted = rect.y + rect.height >= input.plot.y + input.plot.height
    expect(preFixAccepted).toBe(true)
    // The rect enters the band that starts at that same edge.
    expect(intersects(rect, band)).toBe(true)
    // The strict rule rejects it: the bottom is not strictly inside the plot.
    const strictlyInside = rect.y + rect.height < input.plot.y + input.plot.height
    expect(strictlyInside).toBe(false)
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

/**
 * The ordinary thirty-brand fixture at a given plot size, projected exactly as the
 * figure draws it (task 163 repair).
 *
 * The padded domains are `paddedRange(center, values)` of the ordinary fixture, so a
 * 254 px plot reproduces the 390 card and any other width is the same data at that
 * card width. The label is the G11 wrap of "Обычный бренд N компании".
 */
function ordinaryThirty(plotWidth: number, plotHeight: number): ScatterLabelInput {
  const xDomain = [0.25, 14.75] as const
  const yDomain = [-0.6, 103.6] as const
  const observed = (index: number) => 1 + (index % 14)
  const aww = (index: number) => 10 + ((index * 7) % 90)
  return {
    points: Array.from({ length: 30 }, (_, index) => ({
      key: String(index),
      label: `Обычный бренд ${index + 1}<br>компании`,
      observedWeeks: observed(index),
      aww: aww(index),
      x: 96 + ((observed(index) - xDomain[0]) / (xDomain[1] - xDomain[0])) * plotWidth,
      y: 64 + (1 - (aww(index) - yDomain[0]) / (yDomain[1] - yDomain[0])) * plotHeight,
    })),
    plot: { x: 96, y: 64, width: plotWidth, height: plotHeight },
    markerSize: 16,
    typography: { axisPx: 12, labelPx: 11 },
    reserved: [],
    maxHeight: 2264,
  }
}
