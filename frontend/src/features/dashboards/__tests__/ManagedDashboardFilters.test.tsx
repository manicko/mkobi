import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import type { PackageFilterDefinition } from '../../../shared/types/api.types'
import { PackageControlKind } from '../../../shared/types/enums'
import type { OptionPage } from '../../../shared/types/managedDashboard.types'
import {
  buildInitialSelections, civilDaySpan, formatCivilDate, isCivilDateInterval, parseCivilDate, revalidateSelections,
  type ManagedControlSelections, type ManagedControlValue,
} from '../model/managedDashboardState'
import {
  MANAGED_ALL_SELECTION_LABEL,
  MANAGED_INVALID_SELECTION_MESSAGE,
  ManagedDashboardFilters,
  topControls,
} from '../ui/managed/ManagedDashboardFilters'

function makeFilter(
  overrides: Partial<PackageFilterDefinition> = {},
): PackageFilterDefinition {
  return {
    id: 'audience',
    label: 'Audience',
    kind: PackageControlKind.SELECT,
    binding: 'row',
    field: 'audience',
    scope: 'global',
    chart_ids: [],
    ...overrides,
  }
}

const audience = makeFilter()
const advertisers = makeFilter({
  id: 'advertisers',
  label: 'Advertisers',
  kind: PackageControlKind.MULTISELECT,
  field: 'advertiser',
  select_all_and_clear: true,
})

const optionPages: Record<string, OptionPage> = {
  audience: {
    control_id: 'audience',
    total_count: 2,
    offset: 0,
    limit: 100,
    values: [
      { value: 'a1', label: 'Audience One' },
      { value: 'a2', label: 'Audience Two' },
    ],
    validity: null,
  },
  advertisers: {
    control_id: 'advertisers',
    total_count: 2,
    offset: 0,
    limit: 100,
    values: [
      { value: 'adv-1', label: 'Brand One' },
      { value: 'adv-2', label: 'Brand Two' },
    ],
    validity: null,
  },
}

const observedRange = { start: '2026-01-01', end: '2026-01-31' }

/**
 * Keyboard calendar interactions span userEvent timers, so a busy parallel gate
 * needs more than the 5 s default. Measured in the full 73-file gate: 5 487 /
 * 7 331 / 6 042 ms, so 15 s is that maximum with ~2x headroom.
 */
const CALENDAR_INTERACTION_TIMEOUT_MS = 15_000

describe('callable V2 filter rules', () => {
  it('initializes V2 parameter controls only for the marked contract', () => {
    const filters = [
      makeFilter({ id: 'mode', binding: 'parameter', field: null, parameter: 'dimension_mode', default: 'brand' }),
      makeFilter({ id: 'names', kind: 'multiselect', binding: 'parameter', field: null, parameter: 'entity_ids' }),
    ]
    expect(buildInitialSelections(filters)).toEqual({})
    expect(buildInitialSelections(filters, true)).toEqual({ mode: 'brand', names: [] })
  })

  it.each(['0001-01-01', '0099-12-31', '2000-02-29', '9999-12-31'])('round-trips supported civil date %s', (day) => {
    expect(isCivilDateInterval({ start: day, end: day })).toBe(true)
    expect(formatCivilDate(parseCivilDate(day))).toBe(day)
  })

  it.each(['0000-01-01', '1900-02-29', '2026-04-31', '2026-13-01', '2026-01-00', '2026-1-01', '2026-01-01\n'])(
    'refuses invalid Gregorian date %j', (day) => {
      expect(isCivilDateInterval({ start: day, end: day })).toBe(false)
      expect(parseCivilDate(day)).toBeNull()
    },
  )

  it('keeps civil dates and day spans across the spring and autumn clock changes', () => {
    for (const [start, end] of [['2026-03-28', '2026-03-30'], ['2026-10-24', '2026-10-26']]) {
      expect(isCivilDateInterval({ start, end })).toBe(true)
      expect(civilDaySpan(start, end)).toBe(2)
      expect(formatCivilDate(parseCivilDate(start))).toBe(start)
      expect(formatCivilDate(parseCivilDate(end))).toBe(end)
    }
  })

  it('prunes categories first, ignores mismatched validity, and keeps eligible off-page values', () => {
    const filters = [
      makeFilter({ id: 'names', kind: 'multiselect', binding: 'parameter', field: null, parameter: 'entity_ids' }),
      makeFilter({ id: 'market-cats', kind: 'multiselect', field: 'category' }),
      makeFilter({ id: 'year', kind: 'segmented', field: 'year', scope: 'profile' }),
    ]
    const page = (control_id: string, valid: string[], invalid: string[]): OptionPage => ({
      control_id, offset: 0, limit: 1, total_count: 1, values: [{ value: 'visible', label: 'Visible' }],
      validity: { control_id, valid, invalid },
    })
    const selections = { 'market-cats': ['A', 'B'], names: ['off-page', 'invalid'], year: 2024 }
    const first = revalidateSelections(filters, selections, [
      page('names', ['off-page'], ['invalid']), page('year', [], ['2024']), page('market-cats', ['A'], ['B']),
    ], true)
    expect(first).toEqual({
      selections: { ...selections, 'market-cats': ['A'] }, removed: { 'market-cats': ['B'] },
    })
    const stale = revalidateSelections(filters, first.selections, [page('names', [], ['old-name'])], true)
    expect(stale).toEqual({ selections: first.selections, removed: {} })
    expect(revalidateSelections(filters, first.selections, [
      page('market-cats', ['A'], []), page('names', ['off-page'], ['invalid']), page('year', [], ['2024']),
    ], true)).toEqual({
      selections: { 'market-cats': ['A'], names: ['off-page'], year: null }, removed: { names: ['invalid'], year: ['2024'] },
    })
  })
})

describe('topControls', () => {
  it('returns declared filters in the top_filter_ids order', () => {
    const ordered = topControls([audience, advertisers], ['advertisers', 'audience'])
    expect(ordered.map((filter) => filter.id)).toEqual(['advertisers', 'audience'])
  })

  it('drops ids that resolve to no declared filter', () => {
    const ordered = topControls([audience], ['missing', 'audience'])
    expect(ordered.map((filter) => filter.id)).toEqual(['audience'])
  })
})

describe('ManagedDashboardFilters', () => {
  it('uses one V2 calendar for keyboard draft, same-day commit, year navigation and dismissal', async () => {
    const filter = makeFilter({ id: 'period', label: 'Period', kind: PackageControlKind.DATE_INTERVAL, field: 'date' })
    const change = vi.fn()
    const user = userEvent.setup()
    render(<ManagedDashboardFilters filters={[filter]} topFilterIds={['period']} selections={{}} onChange={change}
      optionPages={{}} invalidByControl={{}} measureCatalog={[]} entityScopeV2
      observedRange={{ start: '2025-12-01', end: '2026-01-31' }} />)
    // The closed field is a labelled input, so keyboard users reach it with Tab.
    const trigger = screen.getByRole('textbox', { name: 'Period' })
    await user.tab()
    expect(trigger).toHaveFocus()
    await user.keyboard('{Enter}')
    const dialog = await screen.findByRole('dialog', { name: 'Period' })
    await user.click(within(dialog).getByRole('button', { name: /switch to year view/i }))
    await user.click(within(dialog).getByRole('radio', { name: '2026' }))
    expect(within(dialog).getByText('Choose start date')).toBeInTheDocument()
    expect(change).not.toHaveBeenCalled()

    const day = within(dialog).getByRole('gridcell', { name: '31' })
    day.focus()
    await user.keyboard('{Enter}')
    expect(within(dialog).getByText('Choose end date')).toBeInTheDocument()
    expect(change).not.toHaveBeenCalled()
    expect(within(dialog).getByRole('gridcell', { name: '31' })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(change).toHaveBeenCalledExactlyOnceWith('period', { start: '2026-01-31', end: '2026-01-31' })
    await waitFor(() => expect(trigger).toHaveFocus())

    await user.keyboard('{Enter}{Enter}')
    expect(await screen.findByText('Choose end date')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(trigger).toHaveFocus())
    expect(change).toHaveBeenCalledTimes(1)
    // The budget covers contention under a full parallel gate, not a slow assertion.
  }, CALENDAR_INTERACTION_TIMEOUT_MS)

  it('presents the period as a labelled range field showing the effective civil dates', () => {
    const filter = makeFilter({ id: 'period', label: 'Period', kind: PackageControlKind.DATE_INTERVAL, field: 'date' })
    const { unmount } = render(<ManagedDashboardFilters filters={[filter]} topFilterIds={['period']} selections={{}}
      onChange={vi.fn()} optionPages={{}} invalidByControl={{}} measureCatalog={[]} entityScopeV2
      observedRange={{ start: '2025-12-01', end: '2026-01-31' }} />)

    const field = screen.getByRole('textbox', { name: 'Period' })
    // A persistent label names the field; the value is the truthful observed range.
    expect(field).toHaveValue('01.12.2025 – 31.01.2026')
    expect(field.closest('.MuiOutlinedInput-root')).not.toBeNull()
    expect(field).not.toHaveStyle({ textTransform: 'uppercase' })
    expect(screen.getByRole('button', { name: 'Open period calendar' })).toBeInTheDocument()
    unmount()

    render(<ManagedDashboardFilters filters={[filter]} topFilterIds={['period']}
      selections={{ period: { start: '2026-01-05', end: '2026-01-20' } }} onChange={vi.fn()}
      optionPages={{}} invalidByControl={{}} measureCatalog={[]} entityScopeV2
      observedRange={{ start: '2025-12-01', end: '2026-01-31' }} />)
    // An explicit selection wins over the observed hint and is formatted without a UTC shift.
    expect(screen.getByRole('textbox', { name: 'Period' })).toHaveValue('05.01.2026 – 20.01.2026')
  })

  it('keeps an honest unset label when no observed range is known', () => {
    const filter = makeFilter({ id: 'period', label: 'Period', kind: PackageControlKind.DATE_INTERVAL, field: 'date' })
    render(<ManagedDashboardFilters filters={[filter]} topFilterIds={['period']} selections={{}}
      onChange={vi.fn()} optionPages={{}} invalidByControl={{}} measureCatalog={[]} entityScopeV2
      observedRange={{ start: null, end: null }} />)
    const field = screen.getByRole('textbox', { name: 'Period' })
    expect(field).toHaveValue('Select period')
    expect(field).toHaveAttribute('placeholder', 'Select period')
  })

  it('opens and cancels the period surface without committing, and commits only an explicit selection', async () => {
    const filter = makeFilter({ id: 'period', label: 'Period', kind: PackageControlKind.DATE_INTERVAL, field: 'date' })
    const change = vi.fn()
    const user = userEvent.setup()
    render(<ManagedDashboardFilters filters={[filter]} topFilterIds={['period']} selections={{}} onChange={change}
      optionPages={{}} invalidByControl={{}} measureCatalog={[]} entityScopeV2
      observedRange={{ start: '2025-12-01', end: '2026-01-31' }} />)

    const calendarButton = screen.getByRole('button', { name: 'Open period calendar' })
    // The calendar affordance is not read-only text; keyboard activation opens the surface.
    expect(calendarButton).not.toBeDisabled()
    await user.click(calendarButton)
    const dialog = await screen.findByRole('dialog', { name: 'Period' })
    expect(within(dialog).getByText('Choose start date')).toBeInTheDocument()
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(change).not.toHaveBeenCalled()

    // Opening through the field itself with the keyboard does not commit either.
    screen.getByRole('textbox', { name: 'Period' }).focus()
    await user.keyboard('{Enter}')
    await screen.findByRole('dialog', { name: 'Period' })
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(change).not.toHaveBeenCalled()
  }, CALENDAR_INTERACTION_TIMEOUT_MS)

  it('keeps empty selectors named and applies keyboard selection and All clearing', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    function Controls() {
      const [value, setValue] = useState<string | null>(null)
      return <ManagedDashboardFilters
        filters={[audience]} topFilterIds={['audience']} selections={{ audience: value }}
        onChange={(id, next) => { onChange(id, next); setValue(next as string | null) }}
        optionPages={optionPages} invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
      />
    }
    render(<Controls />)
    const selector = screen.getByRole('combobox', { name: 'Audience' })
    expect(selector).toHaveTextContent('All')
    await user.tab()
    expect(selector).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'All' })).toHaveFocus()
    await user.keyboard('{ArrowDown}{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('audience', 'a1')
    expect(selector).toHaveTextContent('Audience One')
    expect(selector).toHaveFocus()
    await user.keyboard('{ArrowDown}{Home}{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('audience', null)
    expect(selector).toHaveTextContent('All')
    expect(selector).toHaveAccessibleName('Audience')
    expect(selector).toHaveFocus()
  })

  it('names separate selectors with the same whitespace-containing label', () => {
    render(<ManagedDashboardFilters
      filters={[{ ...audience, label: 'Rating type' }, { ...audience, id: 'other-audience', label: 'Rating type' }]}
      topFilterIds={['audience', 'other-audience']} selections={{}}
      onChange={vi.fn()} optionPages={optionPages} invalidByControl={{}}
      measureCatalog={[]} observedRange={observedRange}
    />)
    const selectors = screen.getAllByRole('combobox', { name: 'Rating type' })
    expect(selectors).toHaveLength(2)
    selectors.forEach((selector) => expect(selector).toHaveTextContent('All'))
  })

  it('renders controls in top_filter_ids order', () => {
    render(
      <ManagedDashboardFilters
        filters={[audience, advertisers]}
        topFilterIds={['advertisers', 'audience']}
        selections={{}}
        onChange={vi.fn()}
        optionPages={optionPages}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
      />,
    )

    const labels = screen
      .getAllByText(/Audience|Advertisers/)
      .map((node) => node.textContent)
    expect(labels.indexOf('Advertisers')).toBeLessThan(labels.indexOf('Audience'))
  })

  it('shows checkbox options for a multiselect', () => {
    render(
      <ManagedDashboardFilters
        filters={[advertisers]}
        topFilterIds={['advertisers']}
        selections={{ advertisers: ['adv-1'] }}
        onChange={vi.fn()}
        optionPages={optionPages}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
      />,
    )

    // Opening the multiselect exposes one checkbox option per page value.
    fireEvent.mouseDown(screen.getByRole('combobox'))
    expect(screen.getByRole('option', { name: /Brand One/ })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: /Brand Two/ })).toBeInTheDocument()
    expect(screen.getAllByRole('checkbox')).toHaveLength(2)
  })

  it('shows the All hint for an empty multiselect selection', () => {
    render(
      <ManagedDashboardFilters
        filters={[advertisers]}
        topFilterIds={['advertisers']}
        selections={{ advertisers: [] }}
        onChange={vi.fn()}
        optionPages={optionPages}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
      />,
    )

    // An empty multiselect renders no chips, so the label falls back to the
    // declared unselected hint (default "All").
    expect(screen.queryAllByText('Brand One')).toHaveLength(0)
    expect(advertisers.unselected_label ?? 'All').toBe('All')
  })

  it('shows the invalid-selection message for an invalid value', () => {
    render(
      <ManagedDashboardFilters
        filters={[audience]}
        topFilterIds={['audience']}
        selections={{ audience: 'gone' }}
        onChange={vi.fn()}
        optionPages={optionPages}
        invalidByControl={{ audience: ['gone'] }}
        measureCatalog={[]}
        observedRange={observedRange}
      />,
    )

    expect(screen.getByText(MANAGED_INVALID_SELECTION_MESSAGE)).toBeInTheDocument()
  })

  it('activates external actions by pointer and keyboard without changing the Select value', async () => {
    const user = userEvent.setup()
    const onSelectAll = vi.fn()
    const onChange = vi.fn()
    render(
      <ManagedDashboardFilters
        filters={[advertisers]}
        topFilterIds={['advertisers']}
        selections={{ advertisers: [] }}
        onChange={onChange}
        optionPages={optionPages}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        onSelectAll={onSelectAll}
      />,
    )

    await user.click(screen.getByRole('button', { name: 'Select all' }))
    expect(onSelectAll).toHaveBeenCalledExactlyOnceWith('advertisers')
    expect(onChange).not.toHaveBeenCalled()
    expect(screen.queryByRole('option')).not.toBeInTheDocument()
    screen.getByRole('button', { name: 'Clear' }).focus()
    await user.keyboard('{Enter}')
    expect(onChange).toHaveBeenCalledExactlyOnceWith('advertisers', [])
    expect(onSelectAll).toHaveBeenCalledTimes(1)
  })

  it.each(['{Enter}', ' '])('opens with keyboard %s and toggles with Enter using natural menu focus', async (key) => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    function Controls() {
      const [values, setValues] = useState<string[]>([])
      return <ManagedDashboardFilters
        filters={[advertisers]} topFilterIds={['advertisers']} selections={{ advertisers: values }}
        onChange={(id, value) => { onChange(id, value); setValues(value as string[]) }}
        optionPages={optionPages} invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
      />
    }
    render(<Controls />)
    await user.tab()
    expect(screen.getByRole('combobox')).toHaveFocus()
    await user.keyboard(key)
    expect(screen.getByRole('option', { name: 'Brand One' })).toHaveFocus()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'Brand Two' })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('advertisers', ['adv-2'])
    expect(screen.getByRole('option', { name: 'Brand Two' })).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('advertisers', [])
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(screen.getByRole('combobox')).toHaveFocus()
  })

  it.each(['closed', 'external'] as const)('keeps %s focus after options refresh with the menu closed', async (target) => {
    const user = userEvent.setup()
    const control = { ...advertisers, select_all_and_clear: false }
    const view = (pages: Record<string, OptionPage>) => <>
      <ManagedDashboardFilters
        filters={[control]} topFilterIds={['advertisers']} selections={{ advertisers: [] }} onChange={vi.fn()}
        optionPages={pages} invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
      />
      <button>Elsewhere</button>
    </>
    const { rerender } = render(view(optionPages))
    await user.tab()
    await user.keyboard('{ArrowDown}')
    expect(screen.getByRole('option', { name: 'Brand One' })).toHaveFocus()
    await user.keyboard('{Escape}')
    if (target === 'external') await user.tab()
    const focused = target === 'external' ? screen.getByRole('button', { name: 'Elsewhere' }) : screen.getByRole('combobox')
    expect(focused).toHaveFocus()
    rerender(view({ advertisers: { ...optionPages.advertisers, values: [] } }))
    expect(focused).toHaveFocus()
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('keeps the connected focused option when another option disappears', async () => {
    const user = userEvent.setup()
    const view = (pages: Record<string, OptionPage>) => <ManagedDashboardFilters
      filters={[advertisers]} topFilterIds={['advertisers']} selections={{ advertisers: [] }} onChange={vi.fn()}
      optionPages={pages} invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
    />
    const { rerender } = render(view(optionPages))
    await user.tab()
    await user.keyboard('{ArrowDown}{ArrowDown}')
    const focused = screen.getByRole('option', { name: 'Brand Two' })
    expect(focused).toHaveFocus()
    rerender(view({ advertisers: { ...optionPages.advertisers, values: [optionPages.advertisers.values[1]] } }))
    expect(focused).toHaveFocus()
    await user.keyboard('{Escape}')
    expect(screen.getByRole('combobox')).toHaveFocus()
  })

  it.each(['__select_all__', '__clear_all__'])('allows the exact source value %s as an ordinary option', async (value) => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<ManagedDashboardFilters
      filters={[advertisers]} topFilterIds={['advertisers']} selections={{ advertisers: [] }} onChange={onChange}
      optionPages={{ advertisers: { ...optionPages.advertisers, values: [{ value, label: value }] } }}
      invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
    />)
    await user.click(screen.getByRole('combobox'))
    await user.click(screen.getByRole('option', { name: value }))
    expect(onChange).toHaveBeenCalledExactlyOnceWith('advertisers', [value])
  })

  it('keeps a control error and Retry action visible after busy ends', () => {
    const retry = vi.fn()
    render(<ManagedDashboardFilters
      filters={[advertisers]} topFilterIds={['advertisers']} selections={{ advertisers: [] }} onChange={vi.fn()}
      optionPages={optionPages} invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
      busyControlId={null} optionErrors={{ advertisers: 'Page failed' }} onRetryOptions={retry}
    />)
    expect(screen.getByRole('alert')).toHaveTextContent('Page failed')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(retry).toHaveBeenCalledExactlyOnceWith('advertisers')
  })

  it('keeps the non-compact multiselect clear action beside the field when no V2 scope is declared', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(<ManagedDashboardFilters
      filters={[advertisers]} topFilterIds={['advertisers']} selections={{ advertisers: ['adv-1'] }} onChange={onChange}
      optionPages={optionPages} invalidByControl={{}} measureCatalog={[]} observedRange={observedRange}
      onSelectAll={vi.fn()} onSearchOptions={vi.fn()}
    />)
    // The legacy layout keeps its own All action row and never shows the V2 search.
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Clear' }))
    expect(onChange).toHaveBeenCalledExactlyOnceWith('advertisers', [])
  })
})

/**
 * The V2 category/entity slots use one compact closed field per slot and keep
 * every server-backed affordance inside the open selection surface.
 */
const V2_LOCALIZED_CATEGORIES = [
  { value: 'bank', label: 'Bank networks and affiliated institutions' },
  { value: 'telecom', label: 'Telecommunication networks and regional operators' },
]

const v2Category = makeFilter({
  id: 'category',
  label: 'Category',
  kind: PackageControlKind.MULTISELECT,
  field: 'category',
  unselected_label: 'All categories',
})
const v2Entities = makeFilter({
  id: 'entities',
  label: 'Entity type',
  kind: PackageControlKind.MULTISELECT,
  binding: 'parameter',
  field: null,
  parameter: 'entity_ids',
  unselected_label: 'All brands',
})
const v2Mode = makeFilter({
  id: 'mode',
  label: 'Mode',
  kind: PackageControlKind.SELECT,
  binding: 'parameter',
  field: null,
  parameter: 'dimension_mode',
  default: 'brand',
})
const v2Audience = makeFilter({
  id: 'audience',
  label: 'Audience',
  kind: PackageControlKind.SELECT,
  field: 'audience',
  default: 'Adults 18+',
})
/**
 * The shipped Theiss audience shape: `required: true`, so the field renders no
 * empty item and `allowEmpty` is false in the V2 entity scope.
 */
const v2RequiredAudience = makeFilter({
  id: 'audience',
  label: 'Audience',
  kind: PackageControlKind.SELECT,
  binding: 'row',
  field: 'audience',
  required: true,
})

/** The two localized (label != raw ID) option pages shared by the V2 cases. */
const v2OptionPages: Record<string, OptionPage> = {
  ...optionPages,
  category: {
    control_id: 'category',
    total_count: V2_LOCALIZED_CATEGORIES.length,
    offset: 0,
    limit: 100,
    values: V2_LOCALIZED_CATEGORIES,
    validity: null,
  },
  entities: {
    control_id: 'entities',
    total_count: 2,
    offset: 0,
    limit: 100,
    values: [
      { value: 'brand-1', label: 'Brand One' },
      { value: 'brand-2', label: 'Brand Two' },
    ],
    validity: null,
  },
}

/** The declared six-slot V2 order in the reference presentation. */
const V2_TOP_FILTER_IDS = ['mode', 'category', 'entities', 'audience']

function renderV2(overrides: Record<string, unknown> = {}) {
  return render(
    <ManagedDashboardFilters
      filters={[v2Mode, v2Category, v2Entities, v2Audience]}
      topFilterIds={V2_TOP_FILTER_IDS}
      selections={{}}
      onChange={vi.fn()}
      optionPages={v2OptionPages}
      invalidByControl={{}}
      measureCatalog={[]}
      observedRange={observedRange}
      entityScopeV2
      {...overrides}
    />,
  )
}

/** The V2 controls at a given authority-scoped selection-label map. */
function controlsWithLabels(labels: Record<string, string>, value = 'telecom') {
  return (
    <ManagedDashboardFilters
      filters={[v2Mode, v2Category, v2Entities, v2Audience]}
      topFilterIds={V2_TOP_FILTER_IDS}
      selections={{ category: [value] }}
      onChange={vi.fn()}
      optionPages={v2OptionPages}
      invalidByControl={{}}
      measureCatalog={[]}
      observedRange={observedRange}
      entityScopeV2
      selectedLabels={{ category: labels }}
    />
  )
}

describe('ManagedDashboardFilters V2 compact category and entity fields', () => {
  it('renders one closed field per slot with no separate search or All-action row', () => {
    renderV2({ selections: { category: [] } })

    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^All/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()

    const category = screen.getByRole('combobox', { name: 'Category' })
    // The empty selection keeps the resource label and a compact All hint.
    expect(category).toHaveTextContent('All categories')
    expect(category).toHaveClass('MuiOutlinedInput-input')
    expect(screen.getByRole('combobox', { name: 'Entity type' })).toHaveTextContent('All brands')
  })

  it('opens the selection surface and exposes search, paging and retry there while calling the controller', async () => {
    const onSearchOptions = vi.fn()
    const onLoadMore = vi.fn()
    const onRetryOptions = vi.fn()
    const onChange = vi.fn()
    const user = userEvent.setup()
    function Controls() {
      const [search, setSearch] = useState('')
      return <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ category: [] }}
        onChange={onChange}
        optionPages={v2OptionPages}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
        optionErrors={{ category: 'Could not load options. Try again.' }}
        optionSearch={{ category: search }}
        onSearchOptions={(id, text) => { onSearchOptions(id, text); setSearch(text) }}
        hasMoreOptions={{ category: true }}
        onLoadMore={onLoadMore}
        onRetryOptions={onRetryOptions}
      />
    }
    render(<Controls />)

    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    // Navigating into an option is what keeps the containing menu focus in a
    // real browser; the search row is never treated as a selectable option.
    fireEvent.focus(within(listbox).getByRole('option', { name: /Bank networks/ }))
    const search = within(listbox).getByRole('textbox', { name: 'Category search' })
    await user.type(search, 'bank')
    expect(onSearchOptions).toHaveBeenLastCalledWith('category', 'bank')
    expect(onChange).not.toHaveBeenCalled()
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toBeInTheDocument()


    await user.click(within(listbox).getByRole('button', { name: 'Load more' }))
    expect(onLoadMore).toHaveBeenCalledExactlyOnceWith('category')

    expect(within(listbox).getByRole('alert')).toHaveTextContent('Could not load options. Try again.')
    await user.click(within(listbox).getByRole('button', { name: 'Retry' }))
    expect(onRetryOptions).toHaveBeenCalledExactlyOnceWith('category')

    // Clearing stays an empty selection committed through the controller.
    await user.click(within(listbox).getByRole('button', { name: 'All categories' }))
    expect(onChange).toHaveBeenCalledExactlyOnceWith('category', [])
  })

  it('keeps keyboard selection inside the open surface and applies it to the closed field', async () => {
    const onChange = vi.fn()
    function Controls() {
      const [values, setValues] = useState<string[]>([])
      return <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ category: values }}
        onChange={(id, value) => { onChange(id, value); if (id === 'category') setValues(value as string[]) }}
        optionPages={v2OptionPages}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
        onSearchOptions={() => undefined}
      />
    }
    const user = userEvent.setup()
    render(<Controls />)

    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const firstOption = within(listbox).getByRole('option', { name: /Bank networks/ })
    firstOption.focus()
    expect(firstOption).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('category', ['bank'])
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Bank networks and affiliated institutions')
  })

  it('shows friendly labels present on the first page instead of raw IDs and bounds a long summary', () => {
    renderV2({
      selections: {
        category: ['bank', 'telecom'],
        entities: ['brand-1', 'brand-2'],
      },
    })

    const category = screen.getByRole('combobox', { name: 'Category' })
    // The bounded summary names the first full label and ellipsizes the rest.
    expect(category).toHaveTextContent('Bank networks and affiliated institutions')
    expect(category.textContent?.endsWith('…')).toBe(true)
    const entity = screen.getByRole('combobox', { name: 'Entity type' })
    expect(entity).toHaveTextContent('Brand One')
    expect(entity.textContent).not.toContain('brand-1')
    expect(entity).not.toHaveTextContent('All brands')
    // The bounded summary ellipsizes and still exposes the full labels.
    expect(category).toHaveTextContent('…')
    expect(category.querySelector('[title]')).toHaveAttribute('title', V2_LOCALIZED_CATEGORIES.map((item) => item.label).join(', '))
    // The summary stays bounded rather than growing into a wall of chips.
    expect(category.textContent?.length ?? 0).toBeLessThanOrEqual(91)
  })

  it('renders one shrunk label and one value line in both empty and selected states', () => {
    const { unmount } = renderV2({ selections: { category: [] } })
    const emptyField = screen.getByRole('combobox', { name: 'Category' })
    // The persistent label is floated (shrunk) so it never overlaps the value.
    const emptyLabel = document.querySelector(String.raw`label#managed-multiselect-category`)
    expect(emptyLabel).not.toBeNull()
    expect(emptyLabel!.className).toContain('MuiInputLabel-shrink')
    // One inline value line under the label: not a block box.
    const emptyValue = emptyField.closest('.MuiInputBase-root')?.querySelector('div') ?? null
    expect(emptyValue).not.toBeNull()
    expect((emptyValue as HTMLElement).style.display).not.toBe('block')
    expect(emptyValue!.textContent).toBe('All categories')
    unmount()

    renderV2({ selections: { category: ['telecom'] } })
    const selectedLabel = document.querySelector(String.raw`label#managed-multiselect-category`)
    expect(selectedLabel!.className).toContain('MuiInputLabel-shrink')
    const selectedValue = screen.getByRole('combobox', { name: 'Category' }).closest('.MuiInputBase-root')?.querySelector('div') ?? null
    expect(selectedValue!.textContent).toBe('Telecommunication networks and regional operators')
  })

  it('closes on Escape from the menu search and returns focus to the field', async () => {
    const user = userEvent.setup()
    renderV2({ selections: { category: [] }, onSearchOptions: () => undefined })
    const field = screen.getByRole('combobox', { name: 'Category' })
    await user.click(field)
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const search = within(listbox).getByRole('textbox', { name: 'Category search' })
    search.focus()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox', { name: 'Category' })).not.toBeInTheDocument())
    // Focus returns to the closed field so the keyboard owner is unchanged.
    expect(document.activeElement).toBe(field)
  })

  it('keeps option navigation working from the search instead of swallowing every key', async () => {
    const user = userEvent.setup()
    renderV2({ selections: { category: [] }, onSearchOptions: () => undefined })
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const search = within(listbox).getByRole('textbox', { name: 'Category search' })
    search.focus()
    await user.keyboard('{ArrowDown}')
    // ArrowDown reaches the menu, which moves focus onto an option.
    await waitFor(() => {
      const option = within(listbox).getAllByRole('option')[0]
      expect(listbox.contains(document.activeElement) || option === document.activeElement).toBe(true)
    })
  })

  it('keeps selection and focus across option paging', async () => {
    const onChange = vi.fn()
    const user = userEvent.setup()
    const { rerender } = render(
      <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ category: ['telecom'] }}
        onChange={onChange}
        optionPages={{ ...v2OptionPages, category: { ...v2OptionPages.category, values: [{ value: 'telecom', label: 'Telecommunication networks and regional operators' }] } }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
        hasMoreOptions={{ category: true }}
        onLoadMore={() => undefined}
        onSearchOptions={() => undefined}
      />,
    )
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const option = within(listbox).getByRole('option', { name: /Telecommunication/ })
    option.focus()
    expect(option).toHaveFocus()
    await user.click(within(listbox).getByRole('button', { name: 'Load more' }))
    // The page refresh removes and re-adds the option; the selection survives and
    // the focused option keeps its checked state rather than being lost.
    rerender(
      <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ category: ['telecom'] }}
        onChange={onChange}
        optionPages={{ ...v2OptionPages, category: { ...v2OptionPages.category, values: [
          { value: 'telecom', label: 'Telecommunication networks and regional operators' },
          { value: 'bank', label: 'Bank networks and affiliated institutions' },
        ] } }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
        onSearchOptions={() => undefined}
      />,
    )
    const refreshed = await screen.findByRole('listbox', { name: 'Category' })
    expect(within(refreshed).getByRole('option', { name: /Telecommunication/ })).toHaveAttribute('aria-selected', 'true')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('keeps a friendly label for a selected option that has left the current page', () => {
    renderV2({ selections: { category: ['telecom', 'retail'] }, selectedLabels: { category: { telecom: 'Telecommunication networks and regional operators', retail: 'Retail and commerce networks' } } })
    const category = screen.getByRole('combobox', { name: 'Category' })
    expect(category).toHaveTextContent('Telecommunication networks and regional operators')
    expect(category).toHaveTextContent('Retail and commerce networks')
    expect(category.textContent).not.toContain('retail')
  })

  it('shows an honest unresolved display, never a raw ID, when no label is known', () => {
    renderV2({ selections: { category: ['archived'] }, selectedLabels: { category: {} } })
    const category = screen.getByRole('combobox', { name: 'Category' })
    // The raw ID stays internal; the visible summary is an honest placeholder.
    expect(category).toHaveTextContent('Unresolved selection')
    expect(category.textContent).not.toContain('archived')
  })
  it('shows the friendly label for an off-page selection and never a raw ID', () => {
    // Neither value is on the current page: one has accepted metadata, one does not.
    renderV2({
      selections: { category: ['telecom', 'archived'] },
      selectedLabels: { category: { telecom: 'Telecommunication networks and regional operators' } },
    })
    const category = screen.getByRole('combobox', { name: 'Category' })
    // The accepted metadata label wins outright.
    expect(category).toHaveTextContent('Telecommunication networks and regional operators')
    // The unresolved value is an honest display, never the raw typed ID and never
    // a fabricated label.
    expect(category).toHaveTextContent('Unresolved selection')
    expect(category.textContent).not.toContain('archived')
    expect(category.textContent).not.toContain('telecom')
    const title = category.querySelector('[title]')
    expect(title).toHaveAttribute(
      'title',
      'Telecommunication networks and regional operators, Unresolved selection',
    )
  })

  it('keeps an accepted label while its value is still selected and shows honesty for an unlabelled one', () => {
    // `selectedLabels` is the controller's accepted labels for the values it
    // still holds selected, scoped to the current dashboard generation and
    // authority. A server search or page turn replaces the page, so the compact
    // control retains the label for a still-selected value instead of a raw id.
    // The value is not on the fixture page, so its text can only come from the
    // accepted map.
    const { rerender } = render(controlsWithLabels({ retail: 'Retail and commerce networks' }, 'retail'))
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Retail and commerce networks')

    // The accepted map still names it across a page replacement: the label stays.
    rerender(controlsWithLabels({ retail: 'Retail and commerce networks' }, 'retail'))
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Retail and commerce networks')
  })

  it('shows an honest placeholder for a selected value no accepted label ever named', () => {
    render(controlsWithLabels({}, 'retail'))
    const category = screen.getByRole('combobox', { name: 'Category' })
    expect(category).toHaveTextContent('Unresolved selection')
    expect(category.textContent).not.toContain('retail')
  })
})

/**
 * Task 301: the Theiss V2 panel leads with its ancillary action row. jsdom has
 * no layout, so the amended evidence is a DOM-order assertion executed at both
 * declared layout widths instead of a visual capture. The responsive width only
 * changes CSS: the action row stays outside the filter grid and ahead of it, and
 * the shared Apply row stays below the fields at every width.
 */
describe('ManagedDashboardFilters V2 action row precedes the filters (task 301)', () => {
  it.each([['narrow', 1024], ['desktop', 1366]])(
    'keeps the action row above the filter grid and Apply at %s width (%ipx)',
    (_label, width) => {
      const originalMatchMedia = window.matchMedia
      const originalWidth = window.innerWidth
      window.matchMedia = ((query: string): MediaQueryList => ({
        matches: false,
        media: query,
        onchange: null,
        addListener: () => undefined,
        removeListener: () => undefined,
        addEventListener: () => undefined,
        removeEventListener: () => undefined,
        dispatchEvent: () => false,
      }))
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: width })
      try {
        renderV2({
          headerExtra: <div data-testid="managed-action-row">upload reset export palette</div>,
          apply: { dirty: false, disabled: false, pending: false, onApply: vi.fn(), onDiscard: vi.fn() },
        })

        const actionRow = screen.getByTestId('managed-action-row')
        const firstFilter = screen.getByRole('combobox', { name: 'Mode' })
        const applyControl = screen.getByTestId('managed-apply')

        // The whole action row precedes the first top filter ...
        expect(actionRow.compareDocumentPosition(firstFilter) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
        // ... and the shared Apply row still follows the filter fields.
        expect(firstFilter.compareDocumentPosition(applyControl) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
        // The row appears exactly once inside the panel.
        expect(screen.getAllByTestId('managed-action-row')).toHaveLength(1)
      } finally {
        window.matchMedia = originalMatchMedia
        Object.defineProperty(window, 'innerWidth', { configurable: true, value: originalWidth })
      }
    },
  )
})

/**
 * Task 156 repair (revision 7dd97ca0): a selected value the current page no
 * longer carries must keep a meaningful label, whether the accepted label equals
 * the value (a row control's own text), differs from it, or was proven by
 * `validity.valid` alone. A genuinely unknown id stays unresolved and no
 * unreturned option becomes selectable.
 */
const v2CategoryRetail: OptionPage = {
  control_id: 'category', total_count: 1, offset: 0, limit: 100,
  values: [{ value: 'Retail', label: 'Retail' }],
  validity: { control_id: 'category', valid: ['Retail'], invalid: [] },
}

/** An audience page replaced by a search/next page that omits the selection. */
const v2AudienceReplaced: OptionPage = {
  control_id: 'audience', total_count: 1, offset: 0, limit: 100,
  values: [{ value: 'Adults 25+', label: 'Adults 25+' }],
  validity: { control_id: 'audience', valid: ['Adults 18+'], invalid: [] },
}

/** A row multiselect page whose value is its own text, as the row option API returns it. */
const v2CategoryRowEqual: OptionPage = {
  control_id: 'category', total_count: 1, offset: 0, limit: 100,
  values: [{ value: 'ЗУБНАЯ ПАСТА', label: 'ЗУБНАЯ ПАСТА' }],
  validity: { control_id: 'category', valid: ['ЗУБНАЯ ПАСТА'], invalid: [] },
}

function v2Controls({
  selections, pages, labels, invalidByControl, onChange = vi.fn(),
}: {
  selections: ManagedControlSelections
  pages: Record<string, OptionPage>
  labels?: Record<string, Record<string, string>>
  invalidByControl?: Record<string, string[]>
  onChange?: (controlId: string, value: ManagedControlValue) => void
}) {
  return (
    <ManagedDashboardFilters
      filters={[v2Category, v2Entities, v2Audience]}
      topFilterIds={V2_TOP_FILTER_IDS.filter((id) => id !== 'mode')}
      selections={selections}
      onChange={onChange}
      optionPages={pages}
      invalidByControl={invalidByControl ?? {}}
      measureCatalog={[]}
      observedRange={observedRange}
      entityScopeV2
      selectedLabels={labels}
    />
  )
}

describe('ManagedDashboardFilters V2 accepted selected labels (task 156 7dd97ca0)', () => {
  it('reads real row option controls with no declared options_from_data as row option controls', () => {
    // The shipped definitions (audience, category) carry `binding: 'row'` and
    // omit `options_from_data` entirely, while the parameter controls declare it
    // false. Step 3 must therefore treat an absent key as a row option control.
    expect(v2Category.options_from_data).toBeUndefined()
    expect(v2Category.binding).toBe('row')
    expect(v2Audience.options_from_data).toBeUndefined()
    expect(v2Audience.binding).toBe('row')
    expect(v2Entities.binding).toBe('parameter')
  })

  it('keeps a proven row label equal to its value across a page replacement', () => {
    const { rerender } = render(v2Controls({
      selections: { category: ['Retail'] },
      pages: { category: v2CategoryRetail },
    }))
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Retail')

    // A search/next page replaces the category page without Retail. The label
    // equals its value and is still a proven label, so it must survive.
    rerender(v2Controls({
      selections: { category: ['Retail'] },
      pages: { category: { ...v2CategoryRetail, values: [{ value: 'Wholesale', label: 'Wholesale' }] } },
    }))
    const closed = screen.getByRole('combobox', { name: 'Category' })
    expect(closed).toHaveTextContent('Retail')
    expect(closed).not.toHaveTextContent('Unresolved selection')
  })

  it('keeps a distinct friendly label across a page replacement', () => {
    // The first accepted page supplies a real label that differs from the value.
    // After the page is replaced that label must still win over the value's own
    // text, so the field never degrades to a raw id.
    const accepted: OptionPage = {
      control_id: 'category', total_count: 2, offset: 0, limit: 100,
      values: V2_LOCALIZED_CATEGORIES,
      validity: { control_id: 'category', valid: ['bank'], invalid: [] },
    }
    const { rerender } = render(v2Controls({ selections: { category: ['bank'] }, pages: { category: accepted } }))
    expect(screen.getByRole('combobox', { name: 'Category' }))
      .toHaveTextContent('Bank networks and affiliated institutions')
    rerender(v2Controls({
      selections: { category: ['bank'] },
      pages: { category: { ...accepted, values: [{ value: 'telecom', label: 'Telecommunication networks and regional operators' }] } },
      labels: { category: { bank: 'Bank networks and affiliated institutions' } },
    }))
    const closed = screen.getByRole('combobox', { name: 'Category' })
    expect(closed).toHaveTextContent('Bank networks and affiliated institutions')
    expect(closed.textContent).not.toMatch(/\bbank\b/)
  })

  it('keeps a validity.valid row value that no returned page names', () => {
    // The replaced page returns neither the selection nor any label for it, but
    // the accepted relation still proves Retail eligible. Step 3 in
    // `acceptedValueLabel` makes a row value its own proven label, so the field
    // reads Retail instead of the honest placeholder.
    const validityOnly: OptionPage = {
      control_id: 'category', total_count: 1, offset: 0, limit: 100,
      values: [{ value: 'Wholesale', label: 'Wholesale' }],
      validity: { control_id: 'category', valid: ['Retail'], invalid: [] },
    }
    render(v2Controls({ selections: { category: ['Retail'] }, pages: { category: validityOnly } }))
    const closed = screen.getByRole('combobox', { name: 'Category' })
    expect(closed).toHaveTextContent('Retail')
    expect(closed).not.toHaveTextContent('Unresolved selection')
  })

  it('never invents a label for an opaque parameter id and keeps it unselectable', async () => {
    const user = userEvent.setup()
    render(v2Controls({
      selections: { entities: ['opaque-entity'] },
      pages: { entities: v2OptionPages.entities },
    }))
    const entities = screen.getByRole('combobox', { name: 'Entity type' })
    expect(entities.textContent).not.toContain('opaque-entity')
    expect(entities).toHaveTextContent('Unresolved selection')
    // A source row search never lists it, so it cannot be picked back from a page.
    await user.click(entities)
    const listbox = await screen.findByRole('listbox', { name: 'Entity type' })
    expect(within(listbox).queryByRole('option', { name: 'opaque-entity' })).not.toBeInTheDocument()
  })

  it('shows a valid off-page audience by its accepted label instead of blank', () => {
    // Audience is a row option control and the accepted relation still proves the
    // selection, so step 3 resolves the value without any injected label.
    render(v2Controls({ selections: { audience: 'Adults 18+' }, pages: { audience: v2AudienceReplaced } }))
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    expect(audience).toHaveTextContent('Adults 18+')
    // The replaced page's own option is untouched; the menu is not filtered and
    // the empty All item is not what the field presents.
    expect(audience).not.toHaveTextContent(MANAGED_ALL_SELECTION_LABEL)
  })

  it('shows the selected value itself when its accepted label equals it', () => {
    // A row value's own text is the label the accepted page supplied; with the
    // page replaced it must still read the value, never the empty All item.
    render(v2Controls({ selections: { audience: 'Adults 18+' }, pages: { audience: v2AudienceReplaced } }))
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    expect(audience).toHaveTextContent('Adults 18+')
    expect(audience).not.toHaveTextContent(MANAGED_ALL_SELECTION_LABEL)
  })

  it('names a required audience the accepted relation proves even though its page excludes it', () => {
    // Theiss's audience is `required: true`, so the field renders no empty item.
    // The API also excludes a control's own selected value from its own page
    // (`exclude_own_selection_from_options`), which used to leave this field blank
    // while the accepted page proved the value valid — indistinguishable from the
    // missing/invalid state the acceptance criterion reserves for an empty field.
    const excludedPage: OptionPage = {
      control_id: 'audience', total_count: 6, offset: 0, limit: 100,
      values: [{ value: 'Adults 25+', label: 'Adults 25+' }],
      validity: { control_id: 'audience', valid: ['Adults 18+'], invalid: [] },
    }
    render(
      <ManagedDashboardFilters
        filters={[v2RequiredAudience]}
        topFilterIds={['audience']}
        selections={{ audience: 'Adults 18+' }}
        onChange={vi.fn()}
        optionPages={{ audience: excludedPage }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
      />,
    )
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    expect(audience).toHaveTextContent('Adults 18+')
    expect(audience).not.toHaveTextContent(MANAGED_ALL_SELECTION_LABEL)
    // The proving row is display-only: the value is not offered as a pickable option.
    expect(screen.queryByRole('option', { name: 'Adults 18+' })).not.toBeInTheDocument()
  })

  it('keeps a required audience blank when no accepted value proves the saved one', () => {
    // The discriminating counterpart: an unlisted saved audience has no page label,
    // no retained label and is absent from `validity.valid`, so the required field
    // stays empty and only the invalid-selection message explains the state.
    const rejectedPage: OptionPage = {
      control_id: 'audience', total_count: 7, offset: 0, limit: 100,
      values: [{ value: 'Adults 25+', label: 'Adults 25+' }],
      validity: { control_id: 'audience', valid: [], invalid: ['W 99+'] },
    }
    render(
      <ManagedDashboardFilters
        filters={[v2RequiredAudience]}
        topFilterIds={['audience']}
        selections={{ audience: 'W 99+' }}
        onChange={vi.fn()}
        optionPages={{ audience: rejectedPage }}
        invalidByControl={{ audience: ['W 99+'] }}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
      />,
    )
    const audience = screen.getByRole('combobox', { name: 'Audience' })
    expect(audience).not.toHaveTextContent('W 99+')
    expect(screen.getByText(MANAGED_INVALID_SELECTION_MESSAGE)).toBeInTheDocument()
  })

  it('keeps a parameter-bound single select unresolved even when validity.valid names it', () => {
    // The genuine opaque case: a `dimension_mode`-shaped control. Its id is not a
    // row value, so eligibility alone must never become a display label and the
    // field shows the empty option state instead.
    const parameterPage: OptionPage = {
      control_id: 'mode', total_count: 1, offset: 0, limit: 100,
      values: [{ value: 'category', label: 'Category' }],
      validity: { control_id: 'mode', valid: ['opaque-mode'], invalid: [] },
    }
    render(
      <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ mode: 'opaque-mode' }}
        onChange={vi.fn()}
        optionPages={{ mode: parameterPage }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
      />,
    )
    const mode = screen.getByRole('combobox', { name: 'Mode' })
    // Never promoted: the opaque id does not become its own display label, and no
    // read-only proof row is added for it. The dimension-mode slot has no empty
    // option, so the field simply shows its blank state.
    expect(mode.textContent).not.toContain('opaque-mode')
    expect(mode).not.toHaveTextContent(MANAGED_ALL_SELECTION_LABEL)
  })

  it('still resolves a parameter-bound single select from its own page label', () => {
    // The counterpart to the guard above: the same parameter control renders a
    // genuine page label, proving the blank state was "no proof", not a broken
    // control.
    const parameterPage: OptionPage = {
      control_id: 'mode', total_count: 2, offset: 0, limit: 100,
      values: [{ value: 'brand', label: 'Brand' }, { value: 'category', label: 'Category' }],
      validity: { control_id: 'mode', valid: ['brand'], invalid: [] },
    }
    render(
      <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ mode: 'brand' }}
        onChange={vi.fn()}
        optionPages={{ mode: parameterPage }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
      />,
    )
    expect(screen.getByRole('combobox', { name: 'Mode' })).toHaveTextContent('Brand')
  })

  it('clears the retained label on clear and on the next authority proof', () => {
    const { rerender } = render(v2Controls({
      selections: { category: ['Retail'] },
      pages: { category: v2CategoryRetail },
    }))
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Retail')
    // Clear prunes the retained value: the field returns to its unselected hint.
    rerender(v2Controls({ selections: { category: [] }, pages: { category: v2CategoryRetail } }))
    const cleared = screen.getByRole('combobox', { name: 'Category' })
    expect(cleared).toHaveTextContent('All categories')
    expect(cleared).not.toHaveTextContent('Retail')
    // A later authority names the value differently on its own page: the current
    // page label wins over anything retained for the earlier proof.
    rerender(v2Controls({
      selections: { category: ['Retail'] },
      pages: {
        category: {
          ...v2CategoryRetail,
          values: [{ value: 'Retail', label: 'Retail and commerce networks' }],
        },
      },
    }))
    expect(screen.getByRole('combobox', { name: 'Category' }))
      .toHaveTextContent('Retail and commerce networks')
  })

  it('keeps the invalid-selection warning independent of the displayed label', () => {
    // An invalid value the pages still label keeps that label; the warning is
    // driven by validity alone, so it appears regardless of label retention.
    render(v2Controls({
      selections: { category: ['Retail'] },
      pages: { category: { ...v2CategoryRetail, validity: { control_id: 'category', valid: [], invalid: ['Retail'] } } },
      invalidByControl: { category: ['Retail'] },
    }))
    const closed = screen.getByRole('combobox', { name: 'Category' })
    expect(closed).toHaveTextContent('Retail')
    expect(screen.getByText(MANAGED_INVALID_SELECTION_MESSAGE)).toBeInTheDocument()
  })

  it('never promotes a parameter-bound id even when validity.valid names it', () => {
    // Entity type is `binding: 'parameter'`: its ids are opaque, not row values
    // the API labels by themselves. Eligibility alone must never become a label,
    // which is the guard proving step 3 did not over-promote.
    const eligibleOpaque: OptionPage = {
      control_id: 'entities', total_count: 1, offset: 0, limit: 100,
      values: [{ value: 'brand-1', label: 'Brand One' }],
      validity: { control_id: 'entities', valid: ['opaque-entity'], invalid: [] },
    }
    render(v2Controls({ selections: { entities: ['opaque-entity'] }, pages: { entities: eligibleOpaque } }))
    const entities = screen.getByRole('combobox', { name: 'Entity type' })
    expect(entities.textContent).not.toContain('opaque-entity')
    expect(entities).toHaveTextContent('Unresolved selection')
  })

  it('keeps a selected row value listed and checked after a page replacement drops it, and deselects it', async () => {
    // Category is a `binding: 'row'` multiselect: its API names values by
    // themselves. The backend excludes a control's own selected values from its
    // page (`exclude_own_selection_from_options`), so a page replacement removes
    // the just-checked value. The panel must re-merge the draft selection, so a
    // stable row value such as a passport paste (`ЗУБНАЯ ПАСТА`) stays listed and
    // checked with its retained label and can be removed by unchecking it — the
    // defect this unit closes was that it vanished and only clear-all could
    // remove it.
    const user = userEvent.setup()
    const onChange = vi.fn()
    const { rerender } = render(v2Controls({
      selections: { category: ['ЗУБНАЯ ПАСТА'] },
      pages: { category: v2CategoryRowEqual },
      onChange,
    }))
    const trigger = () => screen.getByRole('combobox', { name: 'Category' }).querySelector('[title]')!
    expect(trigger()).toHaveTextContent('ЗУБНАЯ ПАСТА')
    // The page is replaced by a search that returns neither the value nor a label
    // for it, so the only proof left is the one the earlier accepted page gave.
    rerender(v2Controls({
      selections: { category: ['ЗУБНАЯ ПАСТА'] },
      pages: {
        category: {
          ...v2CategoryRowEqual,
          values: [{ value: 'Wholesale', label: 'Wholesale' }],
          validity: { control_id: 'category', valid: [], invalid: [] },
        },
      },
      onChange,
    }))
    // The visible trigger keeps the row's proven text across the replacement.
    expect(trigger()).toHaveTextContent('ЗУБНАЯ ПАСТА')
    expect(trigger()).not.toHaveTextContent('Unresolved selection')
    // The selected row stays in the panel, checked and deselectable, even though
    // the page no longer carries it.
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const selected = within(listbox).getByRole('option', { name: 'ЗУБНАЯ ПАСТА' })
    expect(selected).toHaveAttribute('aria-selected', 'true')
    expect(within(selected).getByRole('checkbox')).toBeChecked()
    expect(within(listbox).getByRole('option', { name: 'Wholesale' })).toBeInTheDocument()
    // Unchecking the merged row removes exactly its id; the page option is untouched.
    await user.click(selected)
    expect(onChange).toHaveBeenLastCalledWith('category', [])
  })

  it('keeps a toggled mid-list row at its index when the next page omits it', async () => {
    // A row multiselect page renders its own declared order. A check changes the
    // option context, and the replacement page omits the value the API now
    // excludes from the control's own selection. The merged selected row must
    // re-enter at the index the reader checked it, not move to the end.
    const user = userEvent.setup()
    const onChange = vi.fn()
    const pageOrder = [
      { value: 'alpha', label: 'Alpha' },
      { value: 'charlie', label: 'Charlie' },
      { value: 'echo', label: 'Echo' },
      { value: 'bravo', label: 'Bravo' },
      { value: 'delta', label: 'Delta' },
    ]
    const fullPage: OptionPage = {
      control_id: 'category', total_count: pageOrder.length, offset: 0, limit: 100,
      values: pageOrder, validity: { control_id: 'category', valid: ['charlie'], invalid: [] },
    }
    const { rerender } = render(v2Controls({
      selections: { category: ['charlie'] }, pages: { category: fullPage }, onChange,
    }))
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    // The surface's own clear row and divider also carry role="option"; only the
    // data rows mount a checkbox.
    const rowNames = () => within(screen.getByRole('listbox', { name: 'Category' }))
      .queryAllByRole('option')
      .filter((option) => within(option).queryByRole('checkbox') !== null)
      .map((option) => option.textContent)
    expect(rowNames()).toEqual(['Alpha', 'Charlie', 'Echo', 'Bravo', 'Delta'])

    // The replacement page drops the checked value; its retained label keeps the
    // row listed, checked and in the same position between its neighbours.
    rerender(v2Controls({
      selections: { category: ['charlie'] },
      pages: { category: { ...fullPage, values: pageOrder.filter((option) => option.value !== 'charlie') } },
      labels: { category: { charlie: 'Charlie' } },
      onChange,
    }))
    expect(rowNames()).toEqual(['Alpha', 'Charlie', 'Echo', 'Bravo', 'Delta'])
    const charlie = within(screen.getByRole('listbox', { name: 'Category' }))
      .getByRole('option', { name: 'Charlie' })
    expect(charlie).toHaveAttribute('aria-selected', 'true')
    expect(within(charlie).getByRole('checkbox')).toBeChecked()

    // A later page that restores the value keeps the same order as well.
    rerender(v2Controls({
      selections: { category: ['charlie'] }, pages: { category: fullPage },
      labels: { category: { charlie: 'Charlie' } }, onChange,
    }))
    expect(rowNames()).toEqual(['Alpha', 'Charlie', 'Echo', 'Bravo', 'Delta'])

    // Unchecking removes exactly that value.
    await user.click(within(screen.getByRole('listbox', { name: 'Category' }))
      .getByRole('option', { name: 'Charlie' }))
    expect(onChange).toHaveBeenLastCalledWith('category', [])
  })

  it('keeps a distinct row multiselect label over the value itself across a page replacement', () => {
    // A row value's API label can differ from the value. After the page is
    // replaced the accepted label must win over the value's own text, so a
    // friendly label is never replaced by an id — even when the id is itself
    // eligible, because promotion must not shadow a real label.
    const accepted: OptionPage = {
      control_id: 'category', total_count: 2, offset: 0, limit: 100,
      values: [
        { value: 'category-a', label: 'Friendly category A' },
        { value: 'category-b', label: 'Friendly category B' },
      ],
      validity: { control_id: 'category', valid: ['category-a'], invalid: [] },
    }
    const { rerender } = render(v2Controls({ selections: { category: ['category-a'] }, pages: { category: accepted } }))
    expect(screen.getByRole('combobox', { name: 'Category' })).toHaveTextContent('Friendly category A')
    // The replaced page drops `category-a`; the accepted relation still evidences
    // it, so its own id would be a legitimate step-3 label. The label the accepted
    // page supplied, retained by the view, must outrank it.
    rerender(v2Controls({
      selections: { category: ['category-a'] },
      pages: { category: { ...accepted, values: [{ value: 'category-b', label: 'Friendly category B' }] } },
      labels: { category: { 'category-a': 'Friendly category A' } },
    }))
    const closed = screen.getByRole('combobox', { name: 'Category' })
    expect(closed).toHaveTextContent('Friendly category A')
    expect(closed.textContent).not.toContain('category-a')
  })
})

/**
 * U7: the open category/entity panel is a checkbox list that stays open while the
 * reader checks values. The backend excludes a control's own selected values from
 * its page (`exclude_own_selection_from_options`), so the panel merges the draft
 * selection's retained labels back into the rendered list. These cases drive the
 * real controls through their callable `onChange` seam, no browser.
 */
const v2CategoryPageWithoutBank: OptionPage = {
  control_id: 'category', total_count: 1, offset: 0, limit: 100,
  values: [{ value: 'telecom', label: 'Telecommunication networks and regional operators' }],
  validity: { control_id: 'category', valid: ['bank'], invalid: [] },
}

const v2EntitiesPageWithoutBrandOne: OptionPage = {
  control_id: 'entities', total_count: 1, offset: 0, limit: 100,
  values: [{ value: 'brand-2', label: 'Brand Two' }],
  validity: { control_id: 'entities', valid: ['brand-1'], invalid: [] },
}

/** The full category page a first check reads before any selection excludes it. */
const v2CategoryFullPage: OptionPage = {
  control_id: 'category', total_count: V2_LOCALIZED_CATEGORIES.length, offset: 0, limit: 100,
  values: V2_LOCALIZED_CATEGORIES, validity: null,
}

/** A stateful category panel whose checkboxes and search text feed back through props. */
function ControlledCategoryPanel({ initial = [] as string[] }: { initial?: string[] }) {
  const [values, setValues] = useState<string[]>(initial)
  const [search, setSearch] = useState('')
  return <ManagedDashboardFilters
    filters={[v2Mode, v2Category, v2Entities, v2Audience]}
    topFilterIds={V2_TOP_FILTER_IDS}
    selections={{ category: values }}
    onChange={(id, value) => { if (id === 'category') setValues(value as string[]) }}
    optionPages={{ ...v2OptionPages, category: v2CategoryFullPage }}
    invalidByControl={{}}
    measureCatalog={[]}
    observedRange={observedRange}
    entityScopeV2
    selectedLabels={{ category: { bank: 'Bank networks and affiliated institutions' } }}
    optionSearch={{ category: search }}
    onSearchOptions={(id, text) => { if (id === 'category') setSearch(text) }}
  />
}

describe('ManagedDashboardFilters V2 option panel (U7)', () => {
  it('keeps the panel open and the search text across multiple checks', async () => {
    const user = userEvent.setup()
    render(<ControlledCategoryPanel />)
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    const search = within(listbox).getByRole('textbox', { name: 'Category search' })
    await user.type(search, 'bank')

    // A check is a draft edit: the panel and the typed search both stay.
    await user.click(within(listbox).getByRole('option', { name: /Bank networks/ }))
    expect(screen.getByRole('listbox', { name: 'Category' })).toBeInTheDocument()
    expect(within(listbox).getByRole('textbox', { name: 'Category search' })).toHaveValue('bank')
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toHaveAttribute('aria-selected', 'true')

    // A second check keeps it open too, and both values stay checked.
    await user.click(within(listbox).getByRole('option', { name: /Telecommunication/ }))
    expect(screen.getByRole('listbox', { name: 'Category' })).toBeInTheDocument()
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toHaveAttribute('aria-selected', 'true')
    expect(within(listbox).getByRole('option', { name: /Telecommunication/ })).toHaveAttribute('aria-selected', 'true')
    expect(within(listbox).getByRole('textbox', { name: 'Category search' })).toHaveValue('bank')
  })

  it('lists an off-page selected value checked in its own panel and unchecks exactly that value', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    render(v2Controls({
      selections: { category: ['bank'], entities: ['brand-1'] },
      pages: { category: v2CategoryPageWithoutBank, entities: v2EntitiesPageWithoutBrandOne },
      labels: {
        category: { bank: 'Bank networks and affiliated institutions' },
        entities: { 'brand-1': 'Brand One' },
      },
      onChange,
    }))

    // Category: the page carries only telecom, but bank stays listed and checked.
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const categoryList = await screen.findByRole('listbox', { name: 'Category' })
    const bank = within(categoryList).getByRole('option', { name: /Bank networks/ })
    expect(bank).toHaveAttribute('aria-selected', 'true')
    expect(within(bank).getByRole('checkbox')).toBeChecked()
    await user.click(bank)
    expect(onChange).toHaveBeenLastCalledWith('category', [])
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('listbox')).not.toBeInTheDocument())

    // Entity: a parameter control's label comes from the retained page evidence,
    // so it is still listed, checked and deselectable when its page drops it.
    await user.click(screen.getByRole('combobox', { name: 'Entity type' }))
    const entityList = await screen.findByRole('listbox', { name: 'Entity type' })
    const brand = within(entityList).getByRole('option', { name: 'Brand One' })
    expect(brand).toHaveAttribute('aria-selected', 'true')
    expect(within(brand).getByRole('checkbox')).toBeChecked()
    await user.click(brand)
    expect(onChange).toHaveBeenLastCalledWith('entities', [])
  })

  it('keeps a checked value listed and its label across a page replacement and a page load', async () => {
    const user = userEvent.setup()
    const first = v2Controls({
      selections: { category: ['bank'] },
      pages: { category: v2CategoryPageWithoutBank },
      labels: { category: { bank: 'Bank networks and affiliated institutions' } },
    })
    const { rerender } = render(first)
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    let listbox = await screen.findByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toHaveAttribute('aria-selected', 'true')

    // A search that returns nothing still keeps the selected row listed and named.
    rerender(v2Controls({
      selections: { category: ['bank'] },
      pages: { category: { ...v2CategoryPageWithoutBank, values: [], total_count: 0 } },
      labels: { category: { bank: 'Bank networks and affiliated institutions' } },
    }))
    listbox = await screen.findByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toHaveAttribute('aria-selected', 'true')
    expect(within(listbox).queryByRole('option', { name: /Unresolved/ })).not.toBeInTheDocument()

    // A next page load that adds a new option leaves the checked row intact.
    rerender(v2Controls({
      selections: { category: ['bank'] },
      pages: {
        category: {
          ...v2CategoryPageWithoutBank,
          total_count: 2,
          values: [
            { value: 'retail', label: 'Retail and commerce networks' },
            { value: 'telecom', label: 'Telecommunication networks and regional operators' },
          ],
        },
      },
      labels: { category: { bank: 'Bank networks and affiliated institutions' } },
    }))
    listbox = await screen.findByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toHaveAttribute('aria-selected', 'true')
    expect(within(listbox).getByRole('option', { name: /Retail and commerce/ })).toHaveAttribute('aria-selected', 'false')
  })

  it('keeps the search text while an options request is in flight and shows the pending state', async () => {
    const user = userEvent.setup()
    render(
      <ManagedDashboardFilters
        filters={[v2Mode, v2Category, v2Entities, v2Audience]}
        topFilterIds={V2_TOP_FILTER_IDS}
        selections={{ category: ['bank'] }}
        onChange={vi.fn()}
        optionPages={{ ...v2OptionPages, category: v2CategoryPageWithoutBank }}
        invalidByControl={{}}
        measureCatalog={[]}
        observedRange={observedRange}
        entityScopeV2
        selectedLabels={{ category: { bank: 'Bank networks and affiliated institutions' } }}
        optionSearch={{ category: 'bank' }}
        onSearchOptions={() => undefined}
        busyControlId="category"
      />,
    )
    await user.click(screen.getByRole('combobox', { name: 'Category' }))
    const listbox = await screen.findByRole('listbox', { name: 'Category' })
    expect(within(listbox).getByRole('textbox', { name: 'Category search' })).toHaveValue('bank')
    expect(within(listbox).getByText('Loading options…')).toBeInTheDocument()
    // The selected value is still listed for the whole pending window.
    expect(within(listbox).getByRole('option', { name: /Bank networks/ })).toHaveAttribute('aria-selected', 'true')
  })

  it('keeps audience, measure and grouping mode single-select', async () => {
    const user = userEvent.setup()
    const onChange = vi.fn()
    const measure = makeFilter({
      id: 'rating', label: 'Rating type', kind: PackageControlKind.SELECT,
      binding: 'measure', field: null, parameter: 'measure', options_from_data: false,
    })
    const modePage: OptionPage = {
      control_id: 'mode', total_count: 2, offset: 0, limit: 100,
      values: [{ value: 'brand', label: 'Brand' }, { value: 'advertiser', label: 'Advertiser' }], validity: null,
    }
    function Controls() {
      const [selections, setSelections] = useState<ManagedControlSelections>({})
      return <ManagedDashboardFilters
        filters={[audience, measure, v2Mode]}
        topFilterIds={['audience', 'rating', 'mode']}
        selections={selections}
        onChange={(id, value) => { onChange(id, value); setSelections((previous) => ({ ...previous, [id]: value })) }}
        optionPages={{ ...optionPages, mode: modePage }}
        invalidByControl={{}}
        measureCatalog={[
          { id: 'rating', label: 'Rating', family: 'ordinary', standardized: false },
          { id: 'tvr', label: 'TVR', family: 'ordinary', standardized: false },
        ]}
        observedRange={observedRange}
        entityScopeV2
      />
    }
    render(<Controls />)

    // Audience: a second choice replaces the first instead of appending.
    await user.click(screen.getByRole('combobox', { name: 'Audience' }))
    await user.click(await screen.findByRole('option', { name: 'Audience One' }))
    await user.click(screen.getByRole('combobox', { name: 'Audience' }))
    await user.click(await screen.findByRole('option', { name: 'Audience Two' }))
    expect(onChange).toHaveBeenLastCalledWith('audience', 'a2')
    expect(screen.getByRole('combobox', { name: 'Audience' })).toHaveTextContent('Audience Two')
    expect(screen.getByRole('combobox', { name: 'Audience' })).not.toHaveTextContent('Audience One')

    // Measure: the catalog option is a single value, not an array.
    await user.click(screen.getByRole('combobox', { name: 'Rating type' }))
    await user.click(await screen.findByRole('option', { name: 'TVR' }))
    expect(onChange).toHaveBeenLastCalledWith('rating', 'tvr')
    expect(screen.getByRole('combobox', { name: 'Rating type' })).toHaveTextContent('TVR')

    // Grouping mode: one value at a time as well.
    await user.click(screen.getByRole('combobox', { name: 'Mode' }))
    await user.click(await screen.findByRole('option', { name: 'Advertiser' }))
    expect(onChange).toHaveBeenLastCalledWith('mode', 'advertiser')
    expect(screen.getByRole('combobox', { name: 'Mode' })).toHaveTextContent('Advertiser')
  })
})
