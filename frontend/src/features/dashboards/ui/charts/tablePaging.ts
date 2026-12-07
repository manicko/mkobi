/**
 * The local paging rule for the dashboard table chart.
 *
 * The table is rendered entirely on the client from the rows the server already
 * returned, so paging is a pure slicing problem over that in-memory list — never
 * a request. Keeping the rule in its own module (the `react-refresh` invariant:
 * a component file exports only components) lets the component and its direct
 * callers/tests share the exact same slice.
 */

/** The fixed number of data rows one local table page renders. */
export const TABLE_PAGE_SIZE = 100

/** One bounded page of table rows plus the position it resolves to. */
export interface TablePage<T> {
  /** The 1-based page actually shown, clamped into `1..pageCount`. */
  page: number
  /** The number of pages, always at least 1 even for an empty row list. */
  pageCount: number
  /** The rows on the shown page, at most one page slice long. */
  rows: T[]
}

/**
 * Slices `rows` into the bounded page `requestedPage`, clamped into range.
 *
 * A maximum of `pageSize` rows per page, 1-based page numbers, and a page always
 * inside `1..pageCount` so a shrunk row set can never render an empty page.
 * Every row of `rows` lands on exactly one page, so paging reaches all of them.
 * A non-positive or out-of-range `requestedPage` clamps rather than throwing.
 */
export function paginateRows<T>(
  rows: readonly T[],
  requestedPage: number,
  pageSize: number = TABLE_PAGE_SIZE,
): TablePage<T> {
  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize))
  const page = Math.min(Math.max(1, Math.trunc(requestedPage)), pageCount)
  const start = (page - 1) * pageSize
  return { page, pageCount, rows: rows.slice(start, start + pageSize) }
}
