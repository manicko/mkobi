/**
 * Ordered, responsive managed-dashboard layout.
 *
 * Consumes the activated package snapshot's frozen {@link PackageLayoutDefinition}
 * together with the declared charts and filters and renders the declared sections
 * in declared order. Two chart cards pair per row on desktop; a one-chart section
 * spans the full width; when ``stack_on_narrow_screens`` is true the pair
 * collapses to one column on narrow viewports. Each section's controls render
 * exactly once, above the section, and a section filter already promoted to the
 * layout's ``top_filter_ids`` is skipped so a shared control (the profile year)
 * never appears twice.
 *
 * A reference that resolves to no declared definition is shown as an explicit
 * error rather than silently dropped. Chart keys are the stable chart ids, never
 * array indices, so a reordered or filtered section never remounts a card.
 *
 * Only the component is exported from this module; the pure resolution helpers
 * live in ``managedDashboardLayoutState.ts`` for unit testing (the
 * ``react-refresh/only-export-components`` invariant).
 */

import { Alert, Box, Paper, Stack } from '@mui/material'
import type { ReactNode } from 'react'
import { PackageControlKind } from '../../../../shared/types/enums'
import type {
  PackageChartDefinition,
  PackageFilterDefinition,
  PackageLayoutDefinition,
} from '../../../../shared/types/api.types'
import type {
  MeasureOption,
  OptionPage,
} from '../../../../shared/types/managedDashboard.types'
import {
  isSupportedControl,
  type ManagedControlSelections,
  type ManagedControlValue,
  type ManagedObservedRange,
} from '../../model/managedDashboardState'
import { ManagedFilterControl, type ManagedOptionActions } from './ManagedDashboardFilters'
import {
  UNKNOWN_CHART_REFERENCE_MESSAGE,
  UNKNOWN_FILTER_REFERENCE_MESSAGE,
  UNSUPPORTED_SECTION_CONTROL_MESSAGE,
  resolveLayoutSections,
  sectionGridColumns,
} from './managedDashboardLayoutState'

export interface ManagedDashboardLayoutProps extends ManagedOptionActions {
  layout: PackageLayoutDefinition
  /** The declared charts, resolved to a card by chart id. */
  charts: PackageChartDefinition[]
  /** The declared filters; section references resolve against this set. */
  filters: PackageFilterDefinition[]
  selections: ManagedControlSelections
  onChange: (controlId: string, value: ManagedControlValue) => void
  optionPages: Record<string, OptionPage>
  invalidByControl: Record<string, string[]>
  measureCatalog: MeasureOption[]
  observedRange: ManagedObservedRange
  renderChart: (chart: PackageChartDefinition) => ReactNode
}

/**
 * Render the ordered managed layout: the declared sections, each with its own
 * once-rendered controls and paired/wide chart cards.
 */
export function ManagedDashboardLayout({
  layout,
  charts,
  filters,
  selections,
  onChange,
  optionPages,
  invalidByControl,
  measureCatalog,
  observedRange,
  renderChart,
  onSelectAll,
  onLoadMore,
  onRetryOptions,
  busyControlId,
  optionErrors,
  hasMoreOptions,
  optionActionsDisabled,
}: ManagedDashboardLayoutProps) {
  const sections = resolveLayoutSections(
    layout,
    charts,
    filters,
    layout.top_filter_ids,
  )

  return (
    <Stack spacing={3}>
      {sections.map((resolved) => {
        const { section, charts: sectionCharts } = resolved
        const hasUnknownCharts = resolved.unknownChartIds.length > 0
        const hasUnknownFilters = resolved.unknownFilterIds.length > 0
        const hasUnsupportedControls = resolved.filters.some(
          (filter) => !isSupportedControl(filter),
        )
        const isEmpty = sectionCharts.length === 0 && resolved.filters.length === 0

        if (isEmpty && !hasUnknownCharts && !hasUnknownFilters) {
          return null
        }

        return (
          <Box component="section" key={section.id} data-testid={`managed-section-${section.id}`}>
            {resolved.filters.length > 0 && (
              <Paper variant="outlined" elevation={0} sx={{ p: 2, mb: 2 }}>
                <Stack
                  direction={{ xs: 'column', md: 'row' }}
                  spacing={2}
                  sx={{ flexWrap: 'wrap' }}
                >
                  {resolved.filters.map((filter) => (
                    <Box
                      key={filter.id}
                      sx={filter.kind === PackageControlKind.DATE_INTERVAL
                        ? {
                          minWidth: { xs: 0, md: 440 },
                          width: { xs: '100%', md: 'auto' },
                          flex: { xs: '1 1 auto', md: '1 1 440px' },
                        }
                        : {
                          minWidth: { xs: 0, md: 200 },
                          width: { xs: '100%', md: 'auto' },
                          flex: { xs: '1 1 auto', md: '1 1 200px' },
                        }}
                    >
                      <ManagedFilterControl
                        filter={filter}
                        value={selections[filter.id]}
                        onChange={(value) => onChange(filter.id, value)}
                        options={optionPages[filter.id]?.values ?? []}
                        measureCatalog={measureCatalog}
                        invalidValues={invalidByControl[filter.id] ?? []}
                        observedRange={observedRange}
                        onSelectAll={onSelectAll}
                        onLoadMore={onLoadMore}
                        onRetryOptions={onRetryOptions}
                        hasMore={hasMoreOptions?.[filter.id]}
                        busy={busyControlId === filter.id}
                        actionError={optionErrors?.[filter.id]}
                        actionsDisabled={optionActionsDisabled || !!busyControlId}
                      />
                    </Box>
                  ))}
                </Stack>
              </Paper>
            )}

            {hasUnknownCharts && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                {`Section "${section.id}": ${UNKNOWN_CHART_REFERENCE_MESSAGE} (${resolved.unknownChartIds.join(', ')})`}
              </Alert>
            )}

            {hasUnknownFilters && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                {`Section "${section.id}": ${UNKNOWN_FILTER_REFERENCE_MESSAGE} (${resolved.unknownFilterIds.join(', ')})`}
              </Alert>
            )}

            {hasUnsupportedControls && (
              <Alert severity="warning" sx={{ mb: 2 }}>
                {`Section "${section.id}": ${UNSUPPORTED_SECTION_CONTROL_MESSAGE}`}
              </Alert>
            )}

            {sectionCharts.length > 0 && (
              <Box
                sx={{
                  display: 'grid',
                  gap: 2,
                  gridTemplateColumns: sectionGridColumns(
                    sectionCharts.length,
                    layout.stack_on_narrow_screens,
                  ),
                }}
              >
                {sectionCharts.map((chart) => (
                  <Box
                    key={chart.id}
                    data-testid={`managed-chart-slot-${chart.id}`}
                    sx={{ minWidth: 0 }}
                  >
                    {renderChart(chart)}
                  </Box>
                ))}
              </Box>
            )}
          </Box>
        )
      })}
    </Stack>
  )
}
