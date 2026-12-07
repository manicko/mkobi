import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { TableChart } from './TableChart'
import { paginateRows, TABLE_PAGE_SIZE } from './tablePaging'

/** Builds `count` numbered rows, one per page-slice element. */
function numberedRows(count: number): Array<{ key: number }> {
  return Array.from({ length: count }, (_, index) => ({ key: index + 1 }))
}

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

  // --- B19: bounded local paging ---

  describe('local paging', () => {
    it('slices and clamps through the shared helper', () => {
      // The helper is the single slicing rule; direct invocation and the
      // component must agree, so it is asserted on its own here.
      const rows = numberedRows(250)
      expect(TABLE_PAGE_SIZE).toBe(100)
      expect(paginateRows(rows, 1).rows.map((row) => row.key)).toEqual(
        Array.from({ length: 100 }, (_, index) => index + 1),
      )
      expect(paginateRows(rows, 3).rows.map((row) => row.key)).toEqual(
        Array.from({ length: 50 }, (_, index) => index + 201),
      )
      // Out-of-range positions clamp instead of throwing or going empty.
      expect(paginateRows(rows, 99).page).toBe(3)
      expect(paginateRows(rows, 0).page).toBe(1)
      expect(paginateRows([], 5)).toEqual({ page: 1, pageCount: 1, rows: [] })
    })

    it('renders only the first bounded page and announces page one', () => {
      const { container } = render(<TableChart data={{ rows: numberedRows(250) }} />)
      expect(bodyRows(container)).toHaveLength(TABLE_PAGE_SIZE)
      expect(container.querySelector('tbody td')?.textContent).toBe('1')
      expect(screen.getByRole('status')).toHaveTextContent('Page 1 of 3')
      const navigation = screen.getByRole('navigation', { name: 'Table pagination' })
      expect(navigation).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Previous page' })).toBeDisabled()
      expect(screen.getByRole('button', { name: 'Next page' })).toBeEnabled()
    })

    it('reaches every returned row through the pager', async () => {
      const user = userEvent.setup()
      const { container } = render(<TableChart data={{ rows: numberedRows(250) }} />)

      await user.click(screen.getByRole('button', { name: 'Next page' }))
      expect(container.querySelector('tbody td')?.textContent).toBe('101')
      expect(screen.getByRole('status')).toHaveTextContent('Page 2 of 3')

      await user.click(screen.getByRole('button', { name: 'Next page' }))
      const rows = bodyRows(container)
      expect(rows).toHaveLength(50)
      expect(rows[0][0]).toBe('201')
      expect(rows.at(-1)?.[0]).toBe('250')
      expect(screen.getByRole('status')).toHaveTextContent('Page 3 of 3')
      expect(screen.getByRole('button', { name: 'Next page' })).toBeDisabled()

      await user.click(screen.getByRole('button', { name: 'Previous page' }))
      expect(screen.getByRole('status')).toHaveTextContent('Page 2 of 3')
    })

    it('renders no pager when every row fits on one page', () => {
      render(<TableChart data={{ rows: numberedRows(100) }} />)
      expect(screen.queryByRole('navigation')).not.toBeInTheDocument()
    })

    it('clamps to the last page when the rows shrink instead of showing an empty page', async () => {
      const user = userEvent.setup()
      const { container, rerender } = render(
        <TableChart data={{ rows: numberedRows(250) }} />,
      )
      await user.click(screen.getByRole('button', { name: 'Next page' }))
      await user.click(screen.getByRole('button', { name: 'Next page' }))
      expect(screen.getByRole('status')).toHaveTextContent('Page 3 of 3')

      // A filter refresh returns fewer rows: 150 rows is two pages, so the
      // third page no longer exists and the position reconciles to page two.
      rerender(<TableChart data={{ rows: numberedRows(150) }} />)

      expect(screen.getByRole('status')).toHaveTextContent('Page 2 of 2')
      const rows = bodyRows(container)
      expect(rows).toHaveLength(50)
      expect(rows[0][0]).toBe('101')
    })
  })
})
