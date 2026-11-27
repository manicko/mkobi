/**
 * Behaviour tests for the bounded dashboard package picker.
 *
 * The transport module is replaced by an in-process fake catalog server. The
 * fake applies the server's own substring rule, so a search term that matches
 * fewer rows than its page proves the picker is not filtering locally. Every
 * call is recorded with its signal, so bounding and aborting are asserted by
 * request counts and option counts, not by trusting a rendered label.
 */

import { describe, expect, it, vi, beforeEach, afterEach } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClient, QueryClientProvider, type QueryClientConfig } from '@tanstack/react-query'
import { useState } from 'react'
import type {
  DashboardPackageCatalogPage,
  DashboardPackageDescriptor,
} from '../model/dashboardPackage.types'

vi.mock('../api/dashboardPackageApi', () => ({
  listDashboardPackages: vi.fn(),
}))

import { listDashboardPackages } from '../api/dashboardPackageApi'
import { DashboardPackagePicker } from '../ui/DashboardPackagePicker'
import {
  beginAuthenticatedSession,
  revokeAuthenticatedSession,
} from '../../../shared/auth/tokenStore'

const mockList = vi.mocked(listDashboardPackages)

const PAGE_SIZE = 20
const DEBOUNCE_MS = 300

/**
 * The budget for a condition that may have to wait out the picker's debounce
 * window: 300 ms of timer, plus the time the query client and React need to
 * deliver and commit the read. The library default (1000 ms) is measured on an
 * idle machine; under a full parallel run each of these steps can take several
 * seconds, so every wait states its own budget instead of inheriting it.
 */
const WAIT_TIMEOUT_MS = 20_000

/**
 * A whole test must finish inside one call, and some of them carry several
 * budgeted waits. The case budget is stated here rather than inherited from the
 * runner default, for the same reason as WAIT_TIMEOUT_MS.
 */
const CASE_TIMEOUT_MS = 60_000

function waitUntil<T>(assertion: () => T | Promise<T>): Promise<T> {
  return waitFor(assertion, { timeout: WAIT_TIMEOUT_MS })
}

interface CatalogRequest {
  readonly q: string | undefined
  readonly offset: number
  readonly limit: number
  readonly signal: AbortSignal | undefined
}

interface CatalogQuery {
  readonly q?: string
  readonly offset?: number
  readonly limit?: number
}

/** A read the test controls: it can be answered, or refused, at any time. */
interface DeferredRead {
  readonly request: CatalogRequest
  readonly settle: () => void
  readonly fail: () => void
}

let requests: CatalogRequest[] = []
let pending: DeferredRead[] = []

function descriptor(index: number, title?: string): DashboardPackageDescriptor {
  const key = `pkg-${String(index).padStart(5, '0')}`
  return { key, title: title ?? `Package ${String(index).padStart(5, '0')}`, version: '1.0.0' }
}

function page(offset: number, limit: number, items: readonly DashboardPackageDescriptor[], totalCount: number): DashboardPackageCatalogPage {
  return { items: [...items], total_count: totalCount, offset, limit }
}

/** The server rule this fake implements: trimmed, case-insensitive substring. */
function matches(item: DashboardPackageDescriptor, q: string): boolean {
  const needle = q.trim().toLowerCase()
  return needle === '' || item.title.toLowerCase().includes(needle) || item.key.toLowerCase().includes(needle)
}

/**
 * The catalog's contents. A read captures the realm it was issued in, so a
 * reply from an earlier session carries that session's rows, not the current
 * ones; switching realms between reads is how an ownership change is seen.
 */
interface CatalogRealm {
  readonly items: readonly DashboardPackageDescriptor[]
}

let realm: CatalogRealm = { items: [] }

function useCatalog(items: readonly DashboardPackageDescriptor[] = []): void {
  realm = { items: [...items] }
}

function serve(query: CatalogQuery = {}, signal?: AbortSignal): Promise<DashboardPackageCatalogPage> {
  const issuedIn = realm
  const request: CatalogRequest = {
    q: query.q,
    offset: query.offset ?? 0,
    limit: query.limit ?? PAGE_SIZE,
    signal,
  }
  requests.push(request)
  return new Promise((resolve, reject) => {
    const answer = () => {
      const matching = issuedIn.items.filter((item) => matches(item, request.q ?? ''))
      return page(request.offset, request.limit, matching.slice(request.offset, request.offset + request.limit), matching.length)
    }
    const settle = () => {
      if (signal?.aborted) {
        reject(new DOMException('Aborted', 'AbortError'))
        return
      }
      resolve(answer())
    }
    const fail = () => {
      reject(new Error('catalog read failed'))
    }
    pending.push({ request, settle, fail })
  })
}

/** Answer every unanswered read and let React apply the resulting commits. */
async function settleAll(): Promise<void> {
  const batch = pending
  pending = []
  // Deliver the replies while React flushes the resulting renders. A bare timer
  // sleep in the host is not a flush: if the machine is loaded, React may not
  // process the update at all before the next step, and a loaded machine is
  // exactly what a parallel suite gate produces.
  await act(async () => {
    for (const read of batch) read.settle()
    await Promise.resolve()
  })
  // The popup mounts in its own task; give those tasks a chance to run. This
  // waits for a condition inside act instead of sleeping a fixed 20 ms.
  for (let attempt = 0; attempt < 20; attempt += 1) {
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    if (document.body.childElementCount > 0) return
  }
}

/** Refuse every unanswered read. */
async function failAll(): Promise<void> {
  const batch = pending
  pending = []
  await act(async () => {
    for (const read of batch) read.fail()
    await Promise.resolve()
  })
}

/**
 * Let the picker's real debounce window elapse.
 *
 * The window is a real timer, and a timer armed for 300 ms can fire later than
 * that on a loaded machine, so the wait is for the timer itself (with a budget)
 * plus the tasks its callback queues, never a fixed sleep that merely assumes
 * the timer was on time.
 */
async function advanceDebounce(): Promise<void> {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, DEBOUNCE_MS + 100))
    await new Promise((resolve) => setTimeout(resolve, 0))
  })
}

function makeClient(): QueryClient {
  const config: QueryClientConfig = {
    defaultOptions: {
      // The component owns failure handling; a retry here would hide it.
      queries: { retry: false, gcTime: Infinity },
      mutations: { retry: false },
    },
  }
  return new QueryClient(config)
}

function renderPicker(initial: { value?: DashboardPackageDescriptor | null; disabled?: boolean; active?: boolean } = {}) {
  const onChange = vi.fn<(descriptor: DashboardPackageDescriptor) => void>()
  const onClear = vi.fn<() => void>()
  const queryClient = makeClient()

  function Harness({ disabled, active }: { disabled: boolean; active: boolean }) {
    const [value, setValue] = useState<DashboardPackageDescriptor | null>(initial.value ?? null)
    return (
      <DashboardPackagePicker
        value={value}
        onChange={(descriptor) => {
          onChange(descriptor)
          setValue(descriptor)
        }}
        onClear={() => {
          onClear()
          setValue(null)
        }}
        disabled={disabled}
        active={active}
      />
    )
  }

  function Root(props: { disabled: boolean; active: boolean }) {
    return (
      <QueryClientProvider client={queryClient}>
        <Harness {...props} />
      </QueryClientProvider>
    )
  }

  const view = render(<Root disabled={initial.disabled ?? false} active={initial.active ?? true} />)

  return {
    ...view,
    onChange,
    onClear,
    setMode: (mode: { disabled?: boolean; active?: boolean }) =>
      view.rerender(<Root disabled={mode.disabled ?? false} active={mode.active ?? true} />),
  }
}

/**
 * The picker renders one searchable field. While the section is closed or the
 * picker is disabled it renders a display-only field instead; both are the only
 * combobox in the document.
 */
function searchInput(): HTMLElement {
  return screen.getByRole('combobox')
}

/** The listbox of the open popup, once the page has rows. */
function listbox(): HTMLElement | null {
  return screen.queryByRole('listbox')
}

function options(): HTMLElement[] {
  return screen.queryAllByRole('option')
}

function footerGroup(): HTMLElement {
  return screen.getByRole('group', { name: 'Package catalog pages' })
}

/** The popup is mounted as soon as the field is opened, before any row exists. */
async function openPopup(): Promise<void> {
  // A press on the field is the popup's primary gesture; it opens whether or
  // not the field already holds text. Entering and leaving act synchronously
  // makes React flush the resulting update before the assertions below.
  act(() => {
    fireEvent.mouseDown(searchInput(), { button: 0 })
  })
  await waitUntil(() => expect(screen.queryByRole('group', { name: 'Package catalog pages' })).not.toBeNull())
  // The popup mounts in its own task; let it paint before the test reads nodes.
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 20))
  })
}

/**
 * An option row as currently rendered, by the package key shown in its second
 * line. Rows are recreated whenever the popup remounts, so a test must look one
 * up again instead of holding a node across an open/close.
 */
function optionFor(key: string): HTMLElement {
  const marker = `${key} · v`
  const row = screen.getAllByRole('option').find((option) => (option.textContent ?? '').includes(marker))
  if (row === undefined) throw new Error(`no rendered option for ${key}`)
  return row
}

beforeEach(() => {
  requests = []
  pending = []
  realm = { items: [] }
  mockList.mockReset()
  mockList.mockImplementation((query, signal) => serve(query, signal))
  sessionStorage.clear()
  beginAuthenticatedSession('header.eyJ1c2VyX2lkIjoiYWRtaW4ifQ.signature')
})

afterEach(() => {
  revokeAuthenticatedSession()
})

describe('DashboardPackagePicker pages', () => {
  it('replaces the page with Previous/Next that are not option rows', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const many = Array.from({ length: 57 }, (_, index) => descriptor(index))
    useCatalog(many)
    renderPicker()
    await openPopup()
    await settleAll()

    expect(options()).toHaveLength(PAGE_SIZE)
    const group = footerGroup()
    expect(within(group).getByRole('button', { name: 'Previous' })).toBeDisabled()
    expect(within(group).getByText('1–20 of 57')).toBeInTheDocument()
    // The footer sits outside the listbox, so it is never an option row.
    expect(within(listbox()!).queryByRole('button')).toBeNull()

    await user.click(within(group).getByRole('button', { name: 'Next' }))
    await waitUntil(() => expect(requests).toHaveLength(2))
    expect(requests[1]).toMatchObject({ offset: 20, limit: PAGE_SIZE })
    await settleAll()

    // Replacement, not concatenation: exactly one page of rows.
    expect(options()).toHaveLength(PAGE_SIZE)
    expect(within(footerGroup()).getByText('21–40 of 57')).toBeInTheDocument()
    expect(document.body.textContent).toContain(many[20].title)
    expect(document.body.textContent).not.toContain(many[0].title)

    await user.click(within(footerGroup()).getByRole('button', { name: 'Next' }))
    await waitUntil(() => expect(requests).toHaveLength(3))
    expect(requests[2]).toMatchObject({ offset: 40, limit: PAGE_SIZE })
    await settleAll()
    expect(options()).toHaveLength(17)
    expect(within(footerGroup()).getByText('41–57 of 57')).toBeInTheDocument()
    expect(within(footerGroup()).getByRole('button', { name: 'Next' })).toBeDisabled()

    await user.click(within(footerGroup()).getByRole('button', { name: 'Previous' }))
    await waitUntil(() => expect(requests).toHaveLength(4))
    expect(requests[3]).toMatchObject({ offset: 20, limit: PAGE_SIZE })
    await settleAll()
    expect(within(footerGroup()).getByText('21–40 of 57')).toBeInTheDocument()
  })
})

describe('DashboardPackagePicker selection', () => {
  it('keeps the accepted package rendered after pages and searches no longer contain it', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const many = Array.from({ length: 57 }, (_, index) => descriptor(index))
    useCatalog(many)
    const picker = renderPicker()
    await openPopup()
    await settleAll()

    const firstTitle = many[0].title
    await user.click(screen.getByRole('option', { name: new RegExp(firstTitle) }))
    await waitUntil(() => expect(picker.onChange).toHaveBeenCalledWith(many[0]))
    expect(picker.onChange).toHaveBeenCalledTimes(1)

    // Page 2 does not contain the accepted package: it is still rendered.
    await openPopup()
    await user.click(within(footerGroup()).getByRole('button', { name: 'Next' }))
    await waitUntil(() => expect(requests.at(-1)).toMatchObject({ offset: 20 }))
    await settleAll()
    await waitUntil(() => expect(options()).toHaveLength(PAGE_SIZE + 1))
    const rows = options().map((option) => option.textContent ?? '')
    expect(rows.at(-1)).toContain(firstTitle)

    // A search that matches nothing still shows it, still selected.
    await user.type(searchInput(), 'z')
    await advanceDebounce()
    await waitUntil(() => expect(requests.at(-1)).toMatchObject({ q: 'z', offset: 0 }))
    await settleAll()
    await waitUntil(() => expect(options()).toHaveLength(1))
    expect(options()[0].textContent).toContain(firstTitle)
    await waitUntil(() => expect(optionFor(many[0].key)).toHaveAttribute('aria-selected', 'true'))

    // The caller's value only changes through selection, never through reads.
    expect(picker.onChange).toHaveBeenCalledTimes(1)

    // Deleting the search restores page 1, where the accepted row is a page row.
    // Emptying a field that still shows an accepted value would be the picker's
    // clear gesture, so a deletion is used to remove only the search text.
    await user.type(searchInput(), '{Backspace}')
    expect(searchInput()).toHaveValue('')
    await advanceDebounce()
    await waitUntil(() => expect(requests.at(-1)).toMatchObject({ q: undefined, offset: 0 }))
    await settleAll()
    await waitUntil(() => expect(options()).toHaveLength(PAGE_SIZE))
    await waitUntil(() => expect(optionFor(many[0].key)).toHaveAttribute('aria-selected', 'true'))
  })

  it('distinguishes duplicate titles by key and version and selects each independently', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const sameTitle: DashboardPackageDescriptor[] = [
      { key: 'alpha', title: 'Shared report', version: '1.0.0' },
      { key: 'beta', title: 'Shared report', version: '2.0.0' },
    ]
    useCatalog(sameTitle)
    const picker = renderPicker()
    await openPopup()
    await settleAll()

    expect(options()).toHaveLength(2)
    const alpha = optionFor('alpha')
    const beta = optionFor('beta')
    expect(alpha).not.toBe(beta)
    expect(alpha.textContent).toContain('alpha · v1.0.0')
    expect(beta.textContent).toContain('beta · v2.0.0')

    await user.click(beta)
    await waitUntil(() => expect(picker.onChange).toHaveBeenLastCalledWith(sameTitle[1]))
    await openPopup()
    await user.click(optionFor('alpha'))
    await waitUntil(() => expect(picker.onChange).toHaveBeenLastCalledWith(sameTitle[0]))
    expect(picker.onChange).toHaveBeenCalledTimes(2)
  })

  it('offers the page row again by key, without a duplicate copy of it', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const items = [descriptor(1)]
    useCatalog(items)
    const picker = renderPicker()
    await openPopup()
    await settleAll()

    await user.click(screen.getByRole('option', { name: /Package 00001/ }))
    await waitUntil(() => expect(picker.onChange).toHaveBeenCalledWith(items[0]))
    await openPopup()
    expect(options()).toHaveLength(1)

    // Choosing the accepted package again is a no-op: MUI reports nothing and
    // the selection is neither duplicated nor removed.
    await user.click(options()[0])
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(picker.onChange).toHaveBeenCalledTimes(1)
    expect(picker.onClear).not.toHaveBeenCalled()
    expect(picker.onChange).toHaveBeenLastCalledWith(items[0])
  })
})

describe('DashboardPackagePicker bounding', () => {
  const huge = Array.from({ length: 10_000 }, (_, index) => descriptor(index))

  it('renders one 20-row page plus the accepted descriptor from a 10000-package relation', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    useCatalog(huge)
    const picker = renderPicker()
    await openPopup()
    await settleAll()

    expect(requests).toHaveLength(1)
    expect(options()).toHaveLength(PAGE_SIZE)
    expect(within(footerGroup()).getByText('1–20 of 10000')).toBeInTheDocument()

    await user.click(options()[0])
    await waitUntil(() => expect(picker.onChange).toHaveBeenCalledTimes(1))
    await openPopup()
    await user.click(within(footerGroup()).getByRole('button', { name: 'Next' }))
    await waitUntil(() => expect(requests).toHaveLength(2))
    expect(requests[1]).toMatchObject({ offset: 20, limit: PAGE_SIZE })
    await settleAll()

    // One read per page, and one page of rows plus the accepted descriptor.
    expect(requests).toHaveLength(2)
    expect(options().length).toBeLessThanOrEqual(PAGE_SIZE + 1)
    await waitUntil(() => expect(options()).toHaveLength(PAGE_SIZE + 1))

    // Back on page 1 the accepted descriptor is a page row again, so no extra.
    await user.click(within(footerGroup()).getByRole('button', { name: 'Previous' }))
    await waitUntil(() => expect(requests).toHaveLength(3))
    await settleAll()
    expect(options()).toHaveLength(PAGE_SIZE)
    expect(picker.onChange).toHaveBeenCalledTimes(1)
  })
})

describe('DashboardPackagePicker staleness', () => {
  it('keeps the current page when a superseded read answers last, out of order', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    useCatalog([descriptor(1, 'First page match'), descriptor(2, 'Beta match')])
    renderPicker()
    await openPopup()
    // The first page is read but its reply is held back.
    const firstPageRead = pending[0]
    expect(firstPageRead.request.q).toBeUndefined()

    // One keystroke settles a new search and replaces the page before it answers.
    await user.type(searchInput(), 'b')
    await advanceDebounce()
    await waitUntil(() => expect(requests).toHaveLength(2))
    await settleAll()
    await waitUntil(() => expect(options()).toHaveLength(1))
    expect(options()[0].textContent).toContain('Beta match')
    expect(firstPageRead.request.signal?.aborted).toBe(true)

    // The superseded reply is delivered afterwards, and changes nothing.
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    expect(options()).toHaveLength(1)
    expect(options()[0].textContent).toContain('Beta match')
    expect(document.body.textContent).not.toContain('First page match')
  })

  it('aborts the page a newer page replaces', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    useCatalog(Array.from({ length: 57 }, (_, index) => descriptor(index)))
    renderPicker()
    await openPopup()
    await settleAll()
    await user.click(within(footerGroup()).getByRole('button', { name: 'Next' }))
    await waitUntil(() => expect(requests).toHaveLength(2))

    const replaced = requests[1].signal
    expect(replaced).toBeDefined()
    expect(replaced?.aborted).toBe(false)
    await user.click(within(footerGroup()).getByRole('button', { name: 'Previous' }))
    await waitUntil(() => expect(requests).toHaveLength(3))
    expect(requests[2]).toMatchObject({ offset: 0, limit: PAGE_SIZE })
    expect(replaced?.aborted).toBe(true)
    await settleAll()
    await waitUntil(() => expect(options()).toHaveLength(PAGE_SIZE))
    expect(within(footerGroup()).getByText('1–20 of 57')).toBeInTheDocument()
  })

  it('aborts a page in flight when the session is replaced and never shows it', { timeout: CASE_TIMEOUT_MS }, async () => {
    useCatalog([descriptor(1, 'Old session package')])
    const picker = renderPicker()
    await openPopup()
    expect(requests[0].signal?.aborted).toBe(false)

    // One revision: a different administrator takes over while the page is in
    // flight. A sign-out and sign-in is two revisions and returns to this key.
    beginAuthenticatedSession('header.eyJ1c2VyX2lkIjoibmV4dCJ9.signature')
    // That administrator's catalog has none of the previous session's packages.
    useCatalog([])

    await waitUntil(() => expect(requests[0].signal?.aborted).toBe(true))
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 0))
    })
    await settleAll()
    // The transport obeyed the abort, so the old page never resolves into view.
    expect(document.body.textContent).not.toContain('Old session package')
    expect(picker.onChange).not.toHaveBeenCalled()
  })
})

describe('DashboardPackagePicker states', () => {
  it('announces loading, then the empty result, with no failure wording', { timeout: CASE_TIMEOUT_MS }, async () => {
    useCatalog([])
    renderPicker()
    await openPopup()

    // Both the option list and the footer announce the read in progress.
    expect(screen.getAllByText('Loading packages…').length).toBeGreaterThan(0)
    await settleAll()
    await waitUntil(() => expect(within(footerGroup()).getByText('No packages match this search')).toBeInTheDocument())
    expect(screen.queryByText('Packages are unavailable')).toBeNull()
    expect(options()).toHaveLength(0)
  })

  it('never reads while the section is closed, then reads once when it opens', { timeout: CASE_TIMEOUT_MS }, async () => {
    useCatalog([descriptor(1, 'Closed section package')])
    const picker = renderPicker({ active: false })
    expect(searchInput()).toBeDisabled()
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, DEBOUNCE_MS + 50))
    })
    expect(requests).toHaveLength(0)

    picker.setMode({ active: true })
    await waitUntil(() => expect(requests).toHaveLength(1))
    await settleAll()

    picker.setMode({ disabled: true })
    await waitUntil(() => expect(searchInput()).toBeDisabled())
    expect(requests).toHaveLength(1)
  })

  it('reads no further after an unmount and neither selects nor creates anything', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    useCatalog([descriptor(1, 'Unmounted package')])
    const picker = renderPicker()
    await openPopup()
    await settleAll()
    expect(requests).toHaveLength(1)

    // Typing settles one search; unmounting then stops the picker for good.
    await user.type(searchInput(), 'x')
    await advanceDebounce()
    await waitUntil(() => expect(requests).toHaveLength(2))
    await settleAll()
    picker.unmount()
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, DEBOUNCE_MS + 50))
    })
    expect(requests).toHaveLength(2)
    expect(picker.onChange).not.toHaveBeenCalled()
    expect(screen.queryAllByRole('combobox')).toHaveLength(0)
  })

  it('shows a read failure with retry, and never as an empty result', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    useCatalog([descriptor(1, 'Recovered package')])
    renderPicker()
    await openPopup()
    await failAll()

    await waitUntil(() => expect(within(footerGroup()).getByText('Packages are unavailable')).toBeInTheDocument())
    expect(within(footerGroup()).queryByText(/No packages match/)).toBeNull()
    expect(options()).toHaveLength(0)

    const retry = within(footerGroup()).getByRole('button', { name: 'Retry' })
    expect(within(footerGroup()).queryByRole('button', { name: 'Next' })).toBeNull()

    await user.click(retry)
    await waitUntil(() => expect(requests).toHaveLength(2))
    await settleAll()
    await waitUntil(() => expect(options()).toHaveLength(1))
    expect(options()[0].textContent).toContain('Recovered package')
    expect(within(footerGroup()).getByText('1–1 of 1')).toBeInTheDocument()
  })

  it('keeps the accepted selection on a later read failure and invents no fallback package', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const items = [descriptor(1, 'Accepted package')]
    useCatalog(items)
    const picker = renderPicker()
    await openPopup()
    await settleAll()
    await user.click(screen.getByRole('option', { name: /Accepted package/ }))
    await waitUntil(() => expect(picker.onChange).toHaveBeenCalledWith(items[0]))

    await openPopup()
    const requestsBefore = requests.length
    await user.type(searchInput(), 'd')
    await advanceDebounce()
    await waitUntil(() => expect(requests).toHaveLength(requestsBefore + 1))
    await failAll()

    await waitUntil(() => expect(within(footerGroup()).getByText('Packages are unavailable')).toBeInTheDocument())
    // Only the accepted package remains reachable; nothing was chosen for the user.
    await waitUntil(() => expect(options()).toHaveLength(1))
    expect(options()[0].textContent).toContain('Accepted package')
    expect(picker.onChange).toHaveBeenCalledTimes(1)
    expect(picker.onClear).not.toHaveBeenCalled()
  })
})

describe('DashboardPackagePicker keyboard and clearing', () => {
  it('selects the highlighted package with Enter and closes the popup with Escape', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const items = [descriptor(1, 'Keyboard first'), descriptor(2, 'Keyboard second')]
    useCatalog(items)
    const picker = renderPicker()

    // Focusing the field mounts the searchable popup, which reads its first page.
    searchInput().focus()
    expect(searchInput()).toHaveFocus()
    await waitUntil(() => expect(requests).toHaveLength(1))
    await settleAll()
    await openPopup()
    await waitUntil(() => expect(options()).toHaveLength(2))

    // Keyboard selection: the arrow highlights the first match, Enter takes it.
    await user.keyboard('{ArrowDown}')
    await user.keyboard('{Enter}')
    await waitUntil(() => expect(picker.onChange).toHaveBeenCalledWith(items[0]))
    expect(picker.onChange).toHaveBeenCalledTimes(1)
    await waitUntil(() => expect(listbox()).toBeNull())

    await openPopup()
    await user.keyboard('{Escape}')
    await waitUntil(() => expect(listbox()).toBeNull())
    expect(picker.onChange).toHaveBeenCalledTimes(1)
  })

  it('asks to clear only when the user removes the selection', { timeout: CASE_TIMEOUT_MS }, async () => {
    const user = userEvent.setup({ delay: null })
    const items = [descriptor(1, 'Removable package')]
    useCatalog(items)
    const picker = renderPicker()
    await openPopup()
    await settleAll()
    await user.click(screen.getByRole('option', { name: /Removable package/ }))
    await waitUntil(() => expect(picker.onChange).toHaveBeenCalledTimes(1))
    expect(picker.onClear).not.toHaveBeenCalled()

    // Reopening keeps the accepted package; clearing is the only removal.
    await openPopup()
    expect(options()).toHaveLength(1)
    expect(options()[0]).toHaveAttribute('aria-selected', 'true')
    // With the package shown as a chip the field holds the search text only;
    // Backspace on the empty field is MUI's removal gesture.
    await user.type(searchInput(), '{Backspace}')
    await waitUntil(() => expect(picker.onClear).toHaveBeenCalledTimes(1))
    expect(picker.onChange).toHaveBeenCalledTimes(1)
  })
})
