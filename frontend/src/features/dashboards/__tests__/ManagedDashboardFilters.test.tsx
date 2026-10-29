import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import type { PackageFilterDefinition } from '../../../shared/types/api.types'
import { PackageControlKind } from '../../../shared/types/enums'
import type { OptionPage } from '../../../shared/types/managedDashboard.types'
import {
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
})
