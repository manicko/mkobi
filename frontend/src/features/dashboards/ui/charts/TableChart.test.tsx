import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import { TableChart } from './TableChart'

/**
 * Renders a single-cell table and returns the text of the data cell. The
 * display value is asserted through the DOM because `getDisplayValue` is a
 * module-private helper; the cell content is its only observable surface.
 */
function renderCell(value: unknown): string {
  const { container } = render(<TableChart data={{ rows: [{ col: value }] }} />)
  const cell = container.querySelector('tbody td')
  return cell?.textContent ?? ''
}

/** The header labels of the rendered table, in display order. */
function columnHeaders(container: HTMLElement): Array<string | null> {
  return Array.from(container.querySelectorAll('thead th')).map((cell) => cell.textContent)
}

/** Every body row's cell texts, in display order. */
function bodyRows(container: HTMLElement): Array<Array<string | null>> {
  return Array.from(container.querySelectorAll('tbody tr')).map((row) =>
    Array.from(row.querySelectorAll('td')).map((cell) => cell.textContent),
  )
}

describe('TableChart', () => {
  it('renders absent cells (null and undefined) as the marker', () => {
    // `undefined` and `null` are distinguishable inside the reader but render
    // as the same gap, so both assertions expect the same marker.
    render(<TableChart data={{ rows: [{ a: null, b: undefined }] }} />)
    expect(screen.getAllByText('—')).toHaveLength(2)
  })

  it('renders a zero cell as 0, not the marker', () => {
    // Discriminates a real zero from absence: today both are indistinguishable.
    expect(renderCell(0)).toBe('0')
  })

  it('renders an empty-string cell as empty, distinct from the marker', () => {
    expect(renderCell('')).toBe('')
  })

  it('renders a non-numeric string through String()', () => {
    expect(renderCell('abc')).toBe('abc')
  })

  it('renders an object cell as JSON', () => {
    expect(renderCell({ a: 1 })).toBe('{"a":1}')
  })

  it('renders a date-shaped string through formatDate', () => {
    expect(renderCell('2024-06-15T10:30:00Z')).toBe('15/06/2024')
  })

  it('renders the shared no-rows message when there are no rows', () => {
    render(<TableChart data={{ rows: [] }} />)
    expect(screen.getByText('No data available for this chart')).toBeInTheDocument()
  })

  // --- B17: served columns, the layout title and the row-zero fallback ---

  it('shows a later-row column and marks the earlier missing value', () => {
    // The defect this block fixes: columns inferred from row zero drop `value`,
    // so a column that first appears on a later row is lost.
    const { container } = render(
      <TableChart
        data={{
          columns: ['category', 'value'],
          rows: [{ category: 'A' }, { category: 'B', value: 2 }],
        }}
      />,
    )
    expect(columnHeaders(container)).toEqual(['category', 'value'])
    // The missing earlier value is a gap marker, never an empty cell.
    expect(bodyRows(container)).toEqual([
      ['A', '—'],
      ['B', '2'],
    ])
  })

  it('uses the served column order instead of the row-zero key order', () => {
    const { container } = render(
      <TableChart
        data={{ columns: ['value', 'category'], rows: [{ category: 'A', value: 1 }] }}
      />,
    )
    expect(columnHeaders(container)).toEqual(['value', 'category'])
    expect(bodyRows(container)).toEqual([['1', 'A']])
  })

  it('keeps the row-zero column fallback when no served columns are passed', () => {
    // The pre-contract payload: row zero is the only column authority.
    const { container } = render(
      <TableChart data={{ rows: [{ first: 'a', second: 'b' }] }} />,
    )
    expect(columnHeaders(container)).toEqual(['first', 'second'])
  })

  it('renders the served layout title as the heading and the accessible table name', () => {
    render(<TableChart title="Sales by Category" data={{ rows: [{ a: 1 }] }} />)
    expect(screen.getByRole('heading', { name: 'Sales by Category' })).toBeInTheDocument()
    expect(
      screen.getByRole('grid', { name: 'Data table: Sales by Category' }),
    ).toBeInTheDocument()
  })
})
