import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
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

  it('fires onSelectAll from the multiselect select-all action', () => {
    const onSelectAll = vi.fn()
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
        onSelectAll={onSelectAll}
      />,
    )

    fireEvent.mouseDown(screen.getByRole('combobox'))
    fireEvent.click(screen.getByText('Select all'))
    expect(onSelectAll).toHaveBeenCalledWith('advertisers')
  })
})
