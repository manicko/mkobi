import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import type { DashboardDetail } from '../../../shared/types/api.types'

const state = vi.hoisted(() => ({
  data: undefined as DashboardDetail | undefined,
  isLoading: false,
  error: null as Error | null,
  authority: null as { actorId: string; sessionRevision: number } | null,
}))

vi.mock('react-router-dom', () => ({
  useParams: () => ({ id: 'test-dashboard-id' }),
}))

vi.mock('../api/dashboardApi', () => ({
  useDashboard: () => ({
    data: state.data,
    isLoading: state.isLoading,
    error: state.error,
    authority: state.authority,
  }),
}))

vi.mock('../ui/managed/ManagedDashboardView', () => ({
  ManagedDashboardView: (props: {
    dashboardId: string
    dashboard: DashboardDetail
    authority: unknown
    metadataError: Error | null
  }) => (
    <div
      data-testid="managed-view"
      data-dashboard-id={props.dashboardId}
      data-dashboard-name={props.dashboard.name}
      data-metadata-error={props.metadataError?.message ?? ''}
    />
  ),
}))

import { DashboardView, DASHBOARD_UNBOUND_MESSAGE } from '../ui/DashboardView'
import { DASHBOARD_LOAD_FAILED_MESSAGE } from '../../../shared/api/errorSurfaces'

function dashboard(requiredCapabilities: string[] = [], withBinding = true): DashboardDetail {
  return {
    id: 'test-dashboard-id',
    name: 'Test Dashboard',
    description: 'A test dashboard for unit tests',
    config: {
      graph_types: ['bar'],
      ...(withBinding
        ? {
            package_binding: {
              package_key: 'theiss',
              schema_version: 1,
              version: '2.0.0',
              processor_key: 'theiss_v1',
              processor_version: 2,
              snapshot: {
                manifest: {
                  key: 'theiss',
                  schema_version: 1,
                  version: '2.0.0',
                  title: 'Theiss',
                  processor: 'theiss_v1',
                  processor_version: 2,
                  required_capabilities: requiredCapabilities,
                  files: {
                    processing: 'processing.json',
                    metrics: 'metrics.json',
                    charts: 'charts.json',
                    filters: 'filters.json',
                    layout: 'layout.json',
                  },
                },
                processing: {},
                metrics: {},
                charts: [],
                filters: [],
                layout: { top_filter_ids: [], sections: [], stack_on_narrow_screens: false },
              },
              fingerprint: 'fp',
              data_contract_fingerprint: 'contract',
              definition_revision: 1,
              runtime_ids: {},
            } as never,
          }
        : {}),
    },
    permission: 'edit',
    layout_id: null,
    layout: null,
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
  }
}

describe('DashboardView — managed-only host', () => {
  beforeEach(() => {
    state.data = undefined
    state.isLoading = false
    state.error = null
    state.authority = { actorId: 'actor-1', sessionRevision: 1 }
  })

  it('shows a loading indicator while the detail is unresolved', () => {
    state.isLoading = true
    render(<DashboardView />)
    expect(screen.getByRole('progressbar')).toBeInTheDocument()
    expect(screen.queryByTestId('managed-view')).toBeNull()
  })

  it('renders the managed view for a bound dashboard and passes the detail through', () => {
    state.data = dashboard()
    render(<DashboardView />)

    const managed = screen.getByTestId('managed-view')
    expect(managed).toHaveAttribute('data-dashboard-id', 'test-dashboard-id')
    expect(managed).toHaveAttribute('data-dashboard-name', 'Test Dashboard')
    expect(managed).toHaveAttribute('data-metadata-error', '')
  })

  it('shows the load failure alert when the detail read fails', () => {
    state.error = new Error('boom')
    render(<DashboardView />)
    expect(screen.getByText(DASHBOARD_LOAD_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByTestId('managed-view')).toBeNull()
  })

  it('shows the load failure alert when no detail is available', () => {
    render(<DashboardView />)
    expect(screen.getByText(DASHBOARD_LOAD_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByTestId('managed-view')).toBeNull()
  })

  it('fails closed for a row without a trusted template binding', () => {
    state.data = dashboard([], false)
    render(<DashboardView />)
    expect(screen.getByText(DASHBOARD_UNBOUND_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByTestId('managed-view')).toBeNull()
  })

  it('keeps the V2 metadata recovery arm for a V2 binding with a metadata error', () => {
    state.data = dashboard(['entity_scope_v2'])
    state.error = new Error('metadata failed')
    render(<DashboardView />)

    const managed = screen.getByTestId('managed-view')
    expect(managed).toHaveAttribute('data-metadata-error', 'metadata failed')
  })

  it('does not render the managed view for a non-V2 binding when the read errored', () => {
    state.data = dashboard()
    state.error = new Error('metadata failed')
    render(<DashboardView />)
    expect(screen.getByText(DASHBOARD_LOAD_FAILED_MESSAGE)).toBeInTheDocument()
    expect(screen.queryByTestId('managed-view')).toBeNull()
  })
})
