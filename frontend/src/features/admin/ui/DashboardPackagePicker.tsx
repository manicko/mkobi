/**
 * Dashboard package selection: one bounded page of a server-side search at a
 * time, with the accepted selection kept outside those pages.
 *
 * The control only selects. It never creates, submits or mutates anything, and
 * it reads a page only while the section is open, the field is enabled and the
 * session that owned the search is still current. Rendered options are exactly
 * the visible page plus the accepted descriptor, so a catalog of any size costs
 * at most 21 rows. Pagination, result count and retry live in the popup footer,
 * below the listbox and outside every selectable option row.
 */

import { useMemo, useState, type ElementType, type JSXElementConstructor, type ReactNode } from 'react'
import Autocomplete from '@mui/material/Autocomplete'
import Avatar from '@mui/material/Avatar'
import Box from '@mui/material/Box'
import Button from '@mui/material/Button'
import Chip from '@mui/material/Chip'
import CircularProgress from '@mui/material/CircularProgress'
import type { PaperProps } from '@mui/material/Paper'
import Paper from '@mui/material/Paper'
import TextField from '@mui/material/TextField'
import Typography from '@mui/material/Typography'
import {
  isAuthenticatedSessionCurrent,
  useAuthenticatedSessionAuthority,
} from '../../../shared/auth/tokenStore'
import { useDebounce } from '../../../shared/hooks/useDebounce'
import type { DashboardPackageDescriptor } from '../model/dashboardPackage.types'
import {
  PACKAGE_CATALOG_PAGE_SIZE,
  useDashboardPackageCatalog,
} from '../model/useDashboardPackageCatalog'

const SEARCH_DEBOUNCE_MS = 300

/**
 * Declared on the Autocomplete paper slot so the footer is a typed prop of the
 * slot rather than an untyped extra field.
 */
declare module '@mui/material/Autocomplete' {
  interface AutocompletePaperSlotPropsOverrides {
    readonly footer?: ReactNode
  }
}

export interface DashboardPackagePickerProps {
  /** The accepted package, or `null` when nothing is selected. */
  readonly value: DashboardPackageDescriptor | null
  /** Receives the chosen descriptor; what a selection means is the caller's business. */
  readonly onChange: (descriptor: DashboardPackageDescriptor) => void
  /** Asked to drop the accepted selection when the user clears the field. */
  readonly onClear?: () => void
  /** While `true` nothing is read and nothing can be changed. */
  readonly disabled?: boolean
  /** The section owning the control; while `false` no page is read. */
  readonly active?: boolean
  readonly label?: string
}

/** A package as the picker's option: the descriptor itself, identified by `key`. */
type CatalogOption = DashboardPackageDescriptor

/** The label a package is shown and announced with: title, key and version. */
function packageOptionLabel(descriptor: DashboardPackageDescriptor): string {
  return `${descriptor.title} — ${descriptor.key} (v${descriptor.version})`
}

/**
 * The rows the listbox may show: the visible page, plus the accepted selection
 * only when that page does not already carry it. Nothing else is retained.
 */
function pickerOptions(
  pageItems: readonly CatalogOption[],
  selection: DashboardPackageDescriptor | null,
): CatalogOption[] {
  if (selection === null || pageItems.some((item) => item.key === selection.key)) {
    return [...pageItems]
  }
  return [...pageItems, selection]
}

/** The user's last search-box action, as far as the page and request are concerned. */
type SearchIntent = 'idle' | 'typed' | 'cleared' | 'blurred'

function PackageOption({ descriptor, isSelection }: { descriptor: DashboardPackageDescriptor; isSelection: boolean }) {
  return (
    <Box component="span" sx={{ display: 'flex', alignItems: 'center', gap: 1, minWidth: 0, width: '100%' }}>
      <Avatar sx={{ width: 24, height: 24, fontSize: 12 }} aria-hidden="true">
        {descriptor.title.charAt(0).toUpperCase()}
      </Avatar>
      <Box component="span" sx={{ minWidth: 0, flexGrow: 1 }}>
        <Typography component="span" variant="body2" sx={{ display: 'block' }} noWrap>
          {descriptor.title}
        </Typography>
        <Typography component="span" variant="caption" color="text.secondary" sx={{ display: 'block' }} noWrap>
          {descriptor.key} · v{descriptor.version}
        </Typography>
      </Box>
      {isSelection ? <Chip size="small" label="Selected" /> : null}
    </Box>
  )
}

interface PageFooterProps {
  readonly page: number
  readonly firstRow: number
  readonly lastRow: number
  readonly count: number
  readonly hasSearch: boolean
  readonly isLoading: boolean
  readonly isError: boolean
  readonly refreshFailed: boolean
  readonly onRetry: () => void
  readonly onPageChange: (page: number) => void
}

/**
 * Result count, retry and Previous/Next. A failure is its own state: it never
 * reads as "no templates", and an already shown page stays usable with a retry.
 */
function PageFooter({
  page,
  firstRow,
  lastRow,
  count,
  hasSearch,
  isLoading,
  isError,
  refreshFailed,
  onRetry,
  onPageChange,
}: PageFooterProps) {
  const summary = isLoading
    ? 'Loading templates…'
    : isError
      ? 'Templates are unavailable'
      : count === 0
        ? hasSearch
          ? 'No templates match this search'
          : 'No templates available'
        : `${firstRow}–${lastRow} of ${count}${refreshFailed ? ' · refresh failed' : ''}`

  return (
    <Box
      role="group"
      aria-label="Template catalog pages"
      sx={{
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
        gap: 1,
        px: 2,
        py: 1,
        borderTop: 1,
        borderColor: 'divider',
      }}
    >
      <Typography variant="caption" color="text.secondary" aria-live="polite">
        {summary}
      </Typography>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
        {isLoading ? <CircularProgress size={16} aria-label="Loading templates" /> : null}
        {isError ? (
          <Button size="small" onClick={onRetry}>
            Retry
          </Button>
        ) : (
          <>
            <Button size="small" disabled={page === 0} onClick={() => onPageChange(page - 1)}>
              Previous
            </Button>
            <Button size="small" disabled={lastRow >= count} onClick={() => onPageChange(page + 1)}>
              Next
            </Button>
          </>
        )}
      </Box>
    </Box>
  )
}

interface CatalogPaperProps extends PaperProps {
  /** The page footer, rendered after Autocomplete's own children. */
  readonly footer?: ReactNode
}

/**
 * The popup shell. MUI 9 exposes no listbox render hook, so the paper slot is
 * the extension point: Autocomplete's `children` (listbox, loading and
 * no-options rows) stay as they are and the footer is appended after them.
 */
const CatalogPaper: JSXElementConstructor<CatalogPaperProps> = ({ children, footer, ...paperProps }) => (
  <Paper {...paperProps}>
    {children}
    {footer}
  </Paper>
)

const CHIP_COMPONENT: ElementType = 'div'

/**
 * The popup for one page. Search text and the accepted package are both owned
 * by the parent: text arrives as `inputValue`, the package as `value`, keyed by
 * the package key. `filterOptions` is the identity function, because matching
 * happens on the server and the page must be shown exactly as received.
 */
function PackageCatalogPopup({
  search,
  onSearch,
  page,
  selection,
  onPageChange,
  onSelect,
  onClearSelection,
  disabled,
  label,
}: {
  readonly search: string
  readonly onSearch: (text: string) => void
  readonly page: number
  readonly selection: DashboardPackageDescriptor | null
  readonly onPageChange: (page: number) => void
  readonly onSelect: (descriptor: DashboardPackageDescriptor) => void
  readonly onClearSelection: () => void
  readonly disabled: boolean
  readonly label: string
}) {
  const { revision } = useAuthenticatedSessionAuthority()

  const offset = page * PACKAGE_CATALOG_PAGE_SIZE
  const catalog = useDashboardPackageCatalog({
    search,
    offset,
    revision,
    isCurrent: () => isAuthenticatedSessionCurrent(revision),
    staleRevision: null,
  })

  // Exactly one page plus its total, from whichever read is currently shown.
  const pageItems = catalog.page?.items
  const pageTotal = catalog.page?.total_count
  const pageFailed = catalog.page === null && catalog.isError
  const strip = useMemo<CatalogStrip>(() => {
    if (pageItems !== undefined && pageTotal !== undefined) {
      return { offset, items: pageItems, totalCount: pageTotal }
    }
    // A failure is never reported as an empty result: -1 is not a valid count.
    if (pageFailed) return { offset, items: [], totalCount: -1 }
    // Nothing has been read yet; a zero count is what the footer names as empty.
    return { offset, items: [], totalCount: 0 }
  }, [pageItems, pageTotal, pageFailed, offset])

  const selectedKey = selection?.key
  const values = pickerOptions(strip.items, selection)

  const footer = (
    <PageFooter
      page={page}
      firstRow={strip.items.length > 0 ? strip.offset + 1 : 0}
      lastRow={strip.offset + strip.items.length}
      count={strip.totalCount}
      hasSearch={search.trim().length > 0}
      isLoading={catalog.isLoading}
      isError={catalog.isError}
      refreshFailed={catalog.isRefreshing}
      onRetry={catalog.retry}
      onPageChange={onPageChange}
    />
  )

  return (
    <Autocomplete<CatalogOption, false, true, false>
      options={values}
      value={selection ?? undefined}
      // The typed text is controlled here and echoed back with a 300 ms delay;
      // only user typing and the user's clear reach the parent, never MUI's
      // own 'reset' (from a selection or a blur).
      inputValue={search}
      onInputChange={(_, text, reason) => {
        if (reason === 'input' || reason === 'clear') onSearch(text)
      }}
      // The accepted package is shown as a chip, so the field holds only the
      // search text. That is also what makes an empty field an unambiguous
      // clear: deleting the last character removes the text, not the package.
      renderValue={(option, getItemProps) => (
        <Chip {...getItemProps()} size="small" label={packageOptionLabel(option)} />
      )}
      disabled={disabled}
      loading={catalog.isLoading}
      loadingText="Loading templates…"
      noOptionsText={
        catalog.isError
          ? 'Templates are unavailable'
          : search.trim().length > 0
            ? 'No templates match this search'
            : 'No templates available'
      }
      // Matching happens on the server: the page is listed exactly as received.
      filterOptions={(pageOptions) => pageOptions}
      // `props` carries MUI's `role="option"`, index, hover and click handlers.
      // It must reach the option's root element, or pointer selection is dead.
      getOptionLabel={(option) => (typeof option === 'string' ? option : packageOptionLabel(option))}
      getOptionKey={(option) => (typeof option === 'string' ? option : option.key)}
      isOptionEqualToValue={(option, candidate) => option.key === candidate.key}
      renderOption={(props, option) => (
        <li {...props}>
          <PackageOption descriptor={option} isSelection={option.key === selectedKey} />
        </li>
      )}
      onChange={(_, option) => {
        // The option is the descriptor itself, so nothing synthetic is delivered.
        // An empty input reaches here as a null, which is the user's clear.
        if (typeof option === 'string') return
        if (option === null) onClearSelection()
        else onSelect(option)
      }}
      slots={{ paper: CatalogPaper }}
      slotProps={{
        chip: CHIP_SLOT_PROPS.chip,
        paper: { footer },
      }}
      renderInput={(params) => (
        <TextField {...params} label={label} placeholder="Search by title or key" fullWidth />
      )}
    />
  )
}

/**
 * A page as actually displayed, bound to the offset it was read from.
 */
interface CatalogStrip {
  readonly offset: number
  readonly items: readonly DashboardPackageDescriptor[]
  readonly totalCount: number
}


/** Module-level identities: the popup must not re-render because these changed. */
const CHIP_SLOT_PROPS = { chip: { component: CHIP_COMPONENT } } as const

/**
 * The picker. The search text lives here so the debounced value can reset the
 * page in the same render that replaces the query; the accepted descriptor never
 * enters the search state, so no page read can change or clear it.
 */
export function DashboardPackagePicker({
  value,
  onChange,
  onClear,
  disabled = false,
  active = true,
  label = 'Dashboard template',
}: DashboardPackagePickerProps) {
  const [searchText, setSearchText] = useState('')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(0)
  const [intent, setIntent] = useState<SearchIntent>('idle')
  const debouncedSearch = useDebounce(searchText, SEARCH_DEBOUNCE_MS)

  const { revision, revoked } = useAuthenticatedSessionAuthority()

  // The session that owned the accepted selection. A picker without a selection
  // owns nothing; a picker holding one is bound to the session it was chosen in.
  const [owningRevision, setOwningRevision] = useState<number | null>(() =>
    value !== null && !revoked ? revision : null,
  )
  if (value !== null && owningRevision === null && !revoked) {
    setOwningRevision(revision)
  }
  if (value === null && owningRevision !== null) {
    setOwningRevision(null)
  }
  const selectionIsStale = owningRevision !== null && !isAuthenticatedSessionCurrent(owningRevision)

  // A search change replaces the query in the same render that resets the page,
  // so no read is sent for an old search on a new page, or the reverse.
  if (intent === 'typed' || intent === 'cleared') {
    setIntent('idle')
    if (page !== 0) setPage(0)
    if (debouncedSearch !== search) setSearch(debouncedSearch)
  } else if (debouncedSearch !== search) {
    if (intent === 'blurred') {
      // Leaving the field without typing: the search stays as it was.
      setIntent('idle')
      setSearchText(search)
    } else {
      setSearch(debouncedSearch)
    }
  }

  const wantsPage = active && !disabled && !selectionIsStale
  const selection = selectionIsStale ? null : value

  return (
    <Box>
      {wantsPage ? (
        <PackageCatalogPopup
          search={searchText}
          onSearch={(text) => {
            setIntent(text.length === 0 && searchText.length > 0 ? 'cleared' : 'typed')
            setSearchText(text)
          }}
          page={page}
          selection={selection}
          onPageChange={setPage}
          onSelect={onChange}
          onClearSelection={() => {
            if (value !== null && onClear !== undefined && !disabled) {
              onClear()
              setOwningRevision(null)
            }
          }}
          disabled={disabled}
          label={label}
        />
      ) : (
        <Autocomplete
          options={[]}
          open={false}
          disabled={disabled || !active}
          value={selection ?? undefined}
          onChange={(_, option) => {
            if (option === null && onClear !== undefined && !disabled) onClear()
          }}
          getOptionLabel={(option) => (typeof option === 'string' ? option : packageOptionLabel(option))}
          isOptionEqualToValue={(option, candidate) => option.key === candidate.key}
          renderInput={(params) => <TextField {...params} label={label} fullWidth />}
        />
      )}
      {selectionIsStale ? (
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
          The session changed; choose the template again.
        </Typography>
      ) : null}
    </Box>
  )
}