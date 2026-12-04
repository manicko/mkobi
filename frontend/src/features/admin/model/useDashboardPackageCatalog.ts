/**
 * The bounded catalog read behind the dashboard package picker: one page of a
 * server-side search, keyed by the session revision so a selection made in one
 * session can never be served from another session's pages.
 *
 * The hook owns "what the server said"; it owns no selection and no rendering.
 * Three rules make a stale read unable to become current:
 *
 * - The query key carries every input (session revision, normalized search,
 *   offset, page size). A changed input is a different cache entry, so there is
 *   no "previous query" data to show while the new page loads.
 * - `placeholderData` is never used, so a row from the previous page or search
 *   cannot be rendered as part of the current one.
 * - The query function is fenced to the session revision captured before
 *   dispatch. It refuses to start under a stale session and refuses to publish a
 *   reply that lands after the session moved. A reply for a superseded key is
 *   also discarded by the query client, which aborts its signal.
 */

import { useQuery } from '@tanstack/react-query'
import { listDashboardPackages } from '../api/dashboardPackageApi'
import type { DashboardPackageCatalogPage } from './dashboardPackage.types'

/** One page of 20: a client page preference, and the only size the picker renders. */
export const PACKAGE_CATALOG_PAGE_SIZE = 20

/** The transport may take a shape we do not control; keep only well-formed rows. */
function readPage(value: unknown): DashboardPackageCatalogPage {
  if (typeof value !== 'object' || value === null) {
    throw new TypeError('The dashboard package catalog returned an unusable page')
  }
  const page = value as Record<string, unknown>
  if (!Array.isArray(page.items)) {
    throw new TypeError('The dashboard package catalog returned a page without items')
  }
  const items = page.items.flatMap((item: unknown) => {
    if (typeof item !== 'object' || item === null) return []
    const candidate = item as Record<string, unknown>
    const { key, title, version } = candidate
    if (typeof key !== 'string' || typeof title !== 'string' || typeof version !== 'string') return []
    return [{ key, title, version }]
  })
  const totalCount = typeof page.total_count === 'number' && Number.isFinite(page.total_count)
    ? page.total_count
    : items.length
  // A page is self-consistent: its envelope numbers the rows it actually carries.
  return { items, total_count: totalCount, offset: 0, limit: items.length }
}

/**
 * The one search string a request is sent with.
 *
 * The server already trims and casefolds; removing outer whitespace here only
 * keeps two identical searches from becoming two cache entries.
 */
export function normalizePackageSearch(search: string): string {
  return search.trim()
}

/** Every input that makes one catalog page distinct. */
export const packageCatalogQueryKey = (
  revision: number,
  search: string,
  offset: number,
  limit: number = PACKAGE_CATALOG_PAGE_SIZE,
) => ['admin', 'package-catalog', revision, normalizePackageSearch(search), offset, limit] as const

export interface DashboardPackageCatalogState {
  /** The visible page, or `null` before one is read and after a failed first read. */
  readonly page: DashboardPackageCatalogPage | null
  readonly isLoading: boolean
  /** The visible page could not be refreshed; a shown page stays usable. */
  readonly isRefreshing: boolean
  /** The current page could not be read at all. */
  readonly isError: boolean
  readonly error: unknown
  readonly retry: () => void
}

/**
 * Read the page at `offset` for `search` under the given session revision.
 *
 * Callers mount this only while the control needs a page. `staleRevision`
 * suppresses the read entirely; `isCurrent` is the live check the query
 * function uses to fence its own reply.
 */
export function useDashboardPackageCatalog({
  search,
  offset,
  revision,
  isCurrent,
  staleRevision,
}: {
  readonly search: string
  readonly offset: number
  readonly revision: number
  /** Whether `revision` is still the unrevoked authenticated session. */
  readonly isCurrent: () => boolean
  /** A revision this hook must never read or show (e.g. from before a sign-out). */
  readonly staleRevision: number | null
}): DashboardPackageCatalogState {
  const suppressed = staleRevision === null
  const query = useQuery({
    queryKey: packageCatalogQueryKey(revision, search, offset),
    queryFn: async ({ signal }) => {
      if (!isCurrent()) {
        throw new Error('The authenticated session changed before the catalog read')
      }
      const data = readPage(await listDashboardPackages(
        { q: normalizePackageSearch(search) || undefined, offset, limit: PACKAGE_CATALOG_PAGE_SIZE },
        signal,
      ))
      if (!isCurrent()) {
        throw new Error('The authenticated session changed during the catalog read')
      }
      return data
    },
    enabled: suppressed,
    retry: false,
  })

  // `isEnabled` is re-checked on every field: a disabled entry may still carry
  // `isRestoring`/default data, which must never be published as this page.
  const active = suppressed && query.isEnabled
  const page = active ? query.data ?? null : null
  const failedNow = active && query.isError

  return {
    page,
    // A first read of this page has no data to show yet.
    isLoading: active && query.isPending,
    // A refresh of an already shown page failed: keep showing it, offer retry.
    isRefreshing: failedNow && page !== null,
    // No usable page exists for this key; the picker shows its error state.
    isError: failedNow && page === null,
    error: active ? query.error : null,
    retry: () => {
      if (active) void query.refetch()
    },
  }
}