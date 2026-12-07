import { describe, it, expect } from 'vitest'
import type {
  AggregatedDataResponse,
  GraphDataWithConfig,
} from '../../../../shared/types/api.types'
import {
  DashboardDataState,
  GraphRenderState,
  classifyDashboard,
  classifyGraph,
  hasAbsentMeasure,
  resolveMeasureColumns,
  resolveServedColumns,
  resolveTableColumns,
} from './chartStates'

/**
 * Builds a graph fixture from the **server wire shape** for `data`: a list of
 * flat records, not Plotly traces. `GraphDataWithConfig.data` is declared as
 * `Data[]`, so the wire shape is bridged here with one documented cast at the
 * fixture boundary; the production classifiers never cast.
 */
function makeGraph(
  overrides: Partial<GraphDataWithConfig> & { data?: unknown[] } = {},
): GraphDataWithConfig {
  const { data = [], ...rest } = overrides
  return {
    graph_id: 'g1',
    type: 'bar',
    name: 'Test',
    returned_rows: data.length,
    total_rows: data.length,
    rows_truncated: false,
    ...rest,
    data,
  }
}

function makeResponse(graphs: GraphDataWithConfig[]): AggregatedDataResponse {
  return { graphs, total_rows: 0, truncated: false }
}

describe('resolveMeasureColumns', () => {
  it('puts the configured keys that occur in the served list first, in configured order', () => {
    const graph = makeGraph({
      data: [{ a: 1, b: 2, c: 3 }],
      metrics: ['a', 'b', 'c'],
      config: { metrics: ['b'] },
    })
    // Operator intent survives: `b` is drawn first, the remaining served keys
    // follow in served order.
    expect(resolveMeasureColumns(graph)).toEqual(['b', 'a', 'c'])
  })

  it('keeps several configured keys in configured order, then the remaining served keys', () => {
    const graph = makeGraph({
      data: [{ a: 1, b: 2, c: 3 }],
      metrics: ['c', 'a', 'b'],
      config: { metrics: ['b', 'a'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['b', 'a', 'c'])
  })

  it('renders every post-alias served key when the configured name is a pre-alias guess', () => {
    // The defect this block fixes: the client resolved only the first column, so
    // a post-alias measure the stored config never names was dropped.
    const graph = makeGraph({
      data: [{ category: 'A', revenue_sum: 10, cost_sum: 4 }],
      metrics: ['revenue_sum', 'cost_sum'],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['revenue_sum', 'cost_sum'])
  })

  it('keeps a repeated configured or served key once, at its first position', () => {
    const graph = makeGraph({
      data: [{ a: 1, b: 2 }],
      metrics: ['a', 'a', 'b'],
      config: { metrics: ['b', 'b'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['b', 'a'])
  })

  it('follows the served key order, not the row key order', () => {
    const graph = makeGraph({
      data: [{ a: 1, b: 2 }],
      metrics: ['b', 'a'],
      config: { metrics: [] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['b', 'a'])
  })

  it('uses the configured metrics observed on a legacy payload without measure metadata', () => {
    const graph = makeGraph({
      data: [{ revenue: 5 }],
      config: { metrics: ['revenue'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['revenue'])
  })

  it('treats an empty served list as no measure metadata', () => {
    const graph = makeGraph({
      data: [{ revenue: 5 }],
      metrics: [],
      config: { metrics: ['revenue'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['revenue'])
  })

  it('drops an unobserved configured metric when another configured metric is observed', () => {
    const graph = makeGraph({
      data: [{ b: 2 }],
      config: { metrics: ['a', 'b'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['b'])
  })

  it('honours config.y as the single selected measure on a legacy payload', () => {
    // CHT-012: `GraphConfigDict.y` documents a measure fallback that nothing
    // read. It is honoured on the legacy path only, and it is a single column.
    const graph = makeGraph({
      data: [{ category: 'A', total: 5 }],
      dimensions: ['category'],
      config: { x: 'category', y: ' total ' },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['total'])
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
  })

  it('prefers a configured metric observed on the rows over config.y', () => {
    // The chain order: observed configured metrics, then `config.y`, then the
    // literal `y`. A configured metric the rows carry always wins.
    const graph = makeGraph({
      data: [{ revenue: 5, total: 7 }],
      config: { metrics: ['revenue'], y: 'total' },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['revenue'])
  })

  it('ignores config.y when the served measure metadata resolves', () => {
    // A graph with served measures is untouched by the legacy fallback, even
    // when the operator also filled in `config.y`.
    const graph = makeGraph({
      data: [{ a: 1, b: 2, total: 3 }],
      metrics: ['a', 'b'],
      config: { metrics: ['b'], y: 'total' },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['b', 'a'])
  })

  it('keeps an absent config.y as the gap diagnostic instead of falling through to y', () => {
    // Neither the configured metrics nor `config.y` is on the rows. The named
    // column is the diagnostic, so the chart reports a named gap rather than
    // silently reading the unrelated literal `y` column.
    const graph = makeGraph({
      data: [{ category: 'A', y: 7 }],
      dimensions: ['category'],
      config: { x: 'category', y: 'total' },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['total'])
    expect(classifyGraph(graph)).toBe(GraphRenderState.MEASURE_ABSENT)
    expect(hasAbsentMeasure(graph)).toBe(true)
  })

  it('ignores a blank or non-string config.y on a legacy payload', () => {
    // `config.y` is user-supplied input: only a non-blank string names a column.
    const blank = makeGraph({ data: [{ y: 5 }], config: { y: '   ' } })
    expect(resolveMeasureColumns(blank)).toEqual(['y'])
    const nonString = makeGraph({
      data: [{ y: 5 }],
      config: { y: 42 as unknown as string },
    })
    expect(resolveMeasureColumns(nonString)).toEqual(['y'])
  })

  it('falls back to the literal y on a legacy payload when no configured metric is observed', () => {
    const graph = makeGraph({
      data: [{ y: 5 }],
      config: { metrics: ['revenue'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['y'])
  })

  it('falls back to the literal y when a legacy payload configures no metric', () => {
    const graph = makeGraph({ data: [{ x: 'A', y: 5 }] })
    expect(resolveMeasureColumns(graph)).toEqual(['y'])
  })

  it('keeps a configured-but-absent metric as the gap diagnostic when nothing resolves', () => {
    const graph = makeGraph({
      data: [{ category: 'A' }],
      config: { metrics: ['revenue'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['revenue'])
  })

  it('resolves no column when a legacy payload has neither a metric nor a literal y', () => {
    const graph = makeGraph({ data: [{ category: 'A' }] })
    expect(resolveMeasureColumns(graph)).toEqual([])
  })

  it('resolves a measure that is served only on a later row', () => {
    const graph = makeGraph({
      data: [{ a: 1 }, { b: 2 }],
      metrics: ['a', 'b'],
    })
    expect(resolveMeasureColumns(graph)).toEqual(['a', 'b'])
  })
})

describe('resolveServedColumns', () => {
  it('orders served dimensions before measures and deduplicates at first position', () => {
    const graph = makeGraph({
      data: [{ category: 'A', value: 1 }],
      dimensions: ['category', 'value'],
      metrics: ['value', 'cost_sum', 'value'],
    })
    // `value` is kept once, where the dimension list first named it.
    expect(resolveServedColumns(graph)).toEqual(['category', 'value', 'cost_sum'])
  })

  it('returns undefined when the payload carries no served lists', () => {
    const graph = makeGraph({ data: [{ category: 'A', value: 1 }] })
    expect(resolveServedColumns(graph)).toBeUndefined()
  })

  it('treats empty served lists as no served lists', () => {
    // An empty list carries no authority, matching the dimension resolver.
    const graph = makeGraph({ data: [{ category: 'A' }], dimensions: [], metrics: [] })
    expect(resolveServedColumns(graph)).toBeUndefined()
  })
})

describe('resolveTableColumns', () => {
  it('uses the served union when the payload carries served lists', () => {
    const graph = makeGraph({
      data: [{ category: 'A', revenue_sum: 1 }],
      dimensions: ['category'],
      metrics: ['revenue_sum'],
    })
    expect(resolveTableColumns(graph)).toEqual(['category', 'revenue_sum'])
  })

  it('falls back to the row-zero key set for an older payload without served lists', () => {
    const graph = makeGraph({ data: [{ category: 'A', value: 1 }] })
    expect(resolveTableColumns(graph)).toEqual(['category', 'value'])
  })

  it('resolves no column for rows without keys', () => {
    const graph = makeGraph({ data: [{}] })
    expect(resolveTableColumns(graph)).toEqual([])
  })
})

describe('chartStates', () => {
  it('classifies an empty graph list as NO_CHARTS and no graph state applies', () => {
    const response = makeResponse([])
    expect(classifyDashboard(response)).toBe(DashboardDataState.NO_CHARTS)
    // There is no graph to classify: the dashboard state names the whole graph
    // list being empty, which is the only signal for this state.
    expect(response.graphs).toHaveLength(0)
  })

  it('classifies a graph with no rows as NO_ROWS, not MEASURE_ABSENT or RENDERED', () => {
    const graph = makeGraph({ data: [], metrics: ['revenue'] })
    expect(classifyGraph(graph)).toBe(GraphRenderState.NO_ROWS)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.MEASURE_ABSENT)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.RENDERED)
  })

  it('classifies rows carrying only the dimension as MEASURE_ABSENT', () => {
    const graph = makeGraph({
      data: [{ category: 'A' }, { category: 'B' }],
      metrics: ['revenue'],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue'] },
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.MEASURE_ABSENT)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.NO_ROWS)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.RENDERED)
    expect(hasAbsentMeasure(graph)).toBe(true)
  })

  it('does not classify an unresolved configured column as NO_ROWS', () => {
    // Legacy payload without measure metadata: the configured metric is kept as
    // the gap diagnostic, so the graph reports a named gap rather than claiming
    // the server served no rows.
    const graph = makeGraph({
      data: [{ category: 'A' }],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue'] },
    })
    expect(resolveMeasureColumns(graph)).toEqual(['revenue'])
    expect(classifyGraph(graph)).toBe(GraphRenderState.MEASURE_ABSENT)
  })

  it('classifies rows that resolve no measure at all as NO_ROWS', () => {
    // Nothing to read and nothing to name: the same empty surface as a graph the
    // server served no rows for, never the absent-measure warning with a blank
    // column.
    const graph = makeGraph({ data: [{ category: 'A' }], dimensions: ['category'] })
    expect(resolveMeasureColumns(graph)).toEqual([])
    expect(classifyGraph(graph)).toBe(GraphRenderState.NO_ROWS)
  })

  it('classifies a graph whose every measure is on the rows as RENDERED', () => {
    const graph = makeGraph({
      data: [{ category: 'A', revenue: 1, cost: 2 }],
      metrics: ['revenue', 'cost'],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue', 'cost'] },
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
    expect(hasAbsentMeasure(graph)).toBe(false)
  })

  it('renders a measure that is served only on a later row and keeps the graph RENDERED', () => {
    // Partial absence affects only its own series: the first series is a gap at
    // row 0, the second is a gap at row 1, and neither blanks the other.
    const graph = makeGraph({
      data: [{ category: 'A', revenue: 1 }, { category: 'B', cost: 2 }],
      metrics: ['revenue', 'cost'],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue', 'cost'] },
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
    expect(hasAbsentMeasure(graph)).toBe(false)
  })

  it('classifies a present-zero measure as RENDERED, not MEASURE_ABSENT', () => {
    // The discriminator for the whole block: today this row is indistinguishable
    // from an absent one, because a `0` and a missing key both rendered as `0`.
    const graph = makeGraph({
      data: [{ category: 'A', revenue: 0 }],
      metrics: ['revenue'],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue'] },
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.MEASURE_ABSENT)
    expect(hasAbsentMeasure(graph)).toBe(false)
  })

  it('classifies a served column whose every cell is null as RENDERED, not absent', () => {
    // A present `null` is a gap in the series, but the column itself *is* in the
    // served data, so the "not in the served data" warning would be a false
    // claim. Absence is about the column, not about its values.
    const graph = makeGraph({
      data: [{ category: 'A', revenue: null }],
      metrics: ['revenue'],
      dimensions: ['category'],
      config: { x: 'category', metrics: ['revenue'] },
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
    expect(hasAbsentMeasure(graph)).toBe(false)
  })

  // --- B17: a table is classified by its rows and columns, not a measure ---

  it('classifies a measure-less dimension-only table as RENDERED, not NO_ROWS', () => {
    // A table draws the served rows themselves, so dimensions without a measure
    // are a complete table, never an empty chart.
    const graph = makeGraph({
      type: 'table',
      data: [{ category: 'A' }, { category: 'B' }],
      dimensions: ['category'],
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.NO_ROWS)
    expect(hasAbsentMeasure(graph)).toBe(false)
  })

  it('does not classify a table by an absent measure', () => {
    // A served measure the rows do not carry is a cell gap in the table, not
    // the chart-level absent-measure warning.
    const graph = makeGraph({
      type: 'table',
      data: [{ category: 'A' }],
      dimensions: ['category'],
      metrics: ['revenue'],
    })
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
    expect(classifyGraph(graph)).not.toBe(GraphRenderState.MEASURE_ABSENT)
    expect(hasAbsentMeasure(graph)).toBe(false)
  })

  it('classifies an older table payload without served lists by its row-zero keys', () => {
    // The row-zero fallback is the only column authority for a payload that
    // predates the served lists.
    const graph = makeGraph({ type: 'table', data: [{ category: 'A', value: 1 }] })
    expect(resolveTableColumns(graph)).toEqual(['category', 'value'])
    expect(classifyGraph(graph)).toBe(GraphRenderState.RENDERED)
  })

  it('classifies a table with no rows as NO_ROWS', () => {
    const graph = makeGraph({ type: 'table', data: [], dimensions: ['category'] })
    expect(classifyGraph(graph)).toBe(GraphRenderState.NO_ROWS)
  })

  it('classifies a table whose rows carry no columns as NO_ROWS', () => {
    // Nothing to render at all: the same empty surface as a graph with no rows.
    const graph = makeGraph({ type: 'table', data: [{}] })
    expect(resolveTableColumns(graph)).toEqual([])
    expect(classifyGraph(graph)).toBe(GraphRenderState.NO_ROWS)
  })

  it('is pairwise exclusive across one fixture per graph state', () => {
    const fixtures: Array<{ state: GraphRenderState; graph: GraphDataWithConfig }> = [
      {
        state: GraphRenderState.NO_ROWS,
        graph: makeGraph({ data: [], metrics: ['revenue'] }),
      },
      {
        state: GraphRenderState.MEASURE_ABSENT,
        graph: makeGraph({ data: [{ category: 'A' }], metrics: ['revenue'] }),
      },
      {
        state: GraphRenderState.RENDERED,
        graph: makeGraph({ data: [{ category: 'A', revenue: 0 }], metrics: ['revenue'] }),
      },
    ]
    for (const { state } of fixtures) {
      const matches = fixtures.filter((fixture) => classifyGraph(fixture.graph) === state)
      expect(matches).toHaveLength(1)
    }
  })
})
