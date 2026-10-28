/**
 * One managed chart card: the chart body plus its truthful scope/coverage chrome
 * and an explicit, visible state.
 *
 * The card folds the accepted {@link ChartResult} into a titled surface that
 * states the selected measure, audience and effective period, the server ISO
 * scope (with the reference date/timezone and the current partial-week note) and
 * the OBSERVED_ONLY coverage/gaps — never a completeness claim. The chart body
 * itself is rendered by {@link ManagedChartRenderer}, which owns the
 * capability-driven Plotly conversion; the card adds no analytical value.
 *
 * An OUTPUT_LIMIT card shows the TRUE row count and carries no partial
 * data/summary/annotation. Every other gap state (empty, no prior/current data,
 * zero denominator, missing ISO week, no defined AWW) stays visibly distinct
 * through {@link classifyManagedChart}.
 *
 * The card is deliberately presentation-only: it dispatches on the declared
 * chart capability through the renderer and never on a chart code or local id,
 * so it holds no brand/audience/year knowledge.
 */

import { Paper, Stack, Typography, Chip } from '@mui/material'
import type {
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartResult,
  CoverageMetadata,
  QueryScope,
} from '../../../../shared/types/managedDashboard.types'
import {
  classifyManagedChart,
  type ManagedChartPresentationState,
} from '../charts/managedChartConversion'
import { ManagedChartRenderer } from '../charts/ManagedChartRenderer'

export interface ManagedChartCardProps {
  /** The declared chart definition supplying the capability metadata and title. */
  chart: PackageChartDefinition
  /** The accepted result for this chart within the current generation. */
  result: ChartResult
  /** The selected measure label, if the caller resolved one. */
  measureLabel?: string | null
  /** The selected audience, if the caller resolved one. */
  audience?: string | null
  /** The effective period label, if the caller resolved one. */
  effectivePeriod?: string | null
  /** The server reference date; never derived from the browser clock. */
  referenceDate?: string | null
  /** The server business timezone for the reference date. */
  businessTimezone?: string | null
  /** The generation coverage metadata, when the caller has it. */
  coverage?: CoverageMetadata | null
}

/** A compact `label: value` fragment; omitted entirely when the value is absent. */
function ScopeFragment({ label, value }: { label: string; value: string }) {
  return (
    <Typography variant="caption" color="text.secondary" component="span">
      {`${label}: ${value}`}
    </Typography>
  )
}

/** The server ISO scope line: the ISO week window and partial-week note. */
function isoScopeText(scope: QueryScope): string | null {
  if (scope.iso_year === null) return null
  const start = scope.iso_week_start ?? 1
  const end = scope.iso_week_end ?? start
  const partial = scope.current_partial_week ? ' (current partial week)' : ''
  return `${scope.iso_year} ISO W${start}–W${end}${partial}`
}

/** The observed-range coverage line, never a completeness claim. */
function coverageText(coverage: CoverageMetadata | null | undefined): string | null {
  if (!coverage) return null
  const range =
    coverage.observed_start || coverage.observed_end
      ? `${coverage.observed_start ?? '—'}…${coverage.observed_end ?? '—'}`
      : 'no observed dates'
  const gaps = coverage.observed_gaps ? ', with gaps' : ''
  return `${coverage.coverage.toUpperCase()} ${range} (${coverage.observed_date_count} dates)${gaps}`
}

/** The visible state chip label. */
function stateChip(state: ManagedChartPresentationState): { label: string; color: 'info' | 'warning' | 'default' } {
  switch (state.kind) {
    case 'ready':
      return { label: 'Ready', color: 'default' }
    case 'output_limit':
      return { label: 'Output limit', color: 'warning' }
    case 'empty':
      return { label: 'No data', color: 'info' }
    default:
      return { label: 'Unavailable', color: 'warning' }
  }
}

/**
 * Render one managed chart card with scope/coverage chrome and an explicit
 * state. The chart body reuses {@link ManagedChartRenderer} unchanged.
 */
export function ManagedChartCard({
  chart,
  result,
  measureLabel,
  audience,
  effectivePeriod,
  referenceDate,
  businessTimezone,
  coverage,
}: ManagedChartCardProps) {
  const state = classifyManagedChart(result)
  const chip = stateChip(state)
  const isoScope = isoScopeText(result.scope)
  const coverageLine = coverageText(coverage)
  const isOutputLimit = state.kind === 'output_limit'

  return (
    <Paper
      variant="outlined"
      data-testid={`managed-chart-card-${chart.id}`}
      data-chart-state={state.kind}
      sx={{ p: 2, height: '100%', display: 'flex', flexDirection: 'column' }}
    >
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'flex-start', mb: 1 }}>
        <Typography variant="subtitle1" component="h3">
          {chart.title}
        </Typography>
        <Chip size="small" label={chip.label} color={chip.color} variant="outlined" />
      </Stack>

      <Stack direction="row" spacing={2} sx={{ flexWrap: 'wrap', mb: 1 }}>
        {measureLabel && <ScopeFragment label="Measure" value={measureLabel} />}
        {audience && <ScopeFragment label="Audience" value={audience} />}
        {effectivePeriod && <ScopeFragment label="Period" value={effectivePeriod} />}
      </Stack>

      <Stack direction="row" spacing={2} sx={{ flexWrap: 'wrap', mb: 1 }}>
        {isoScope && <ScopeFragment label="ISO scope" value={isoScope} />}
        {referenceDate && (
          <ScopeFragment
            label="Reference"
            value={businessTimezone ? `${referenceDate} (${businessTimezone})` : referenceDate}
          />
        )}
        {coverageLine && <ScopeFragment label="Coverage" value={coverageLine} />}
      </Stack>

      {isOutputLimit && (
        <Typography
          variant="body2"
          color="warning"
          data-testid={`managed-chart-card-limit-${chart.id}`}
          sx={{ mb: 1 }}
        >
          {`Showing no partial data: ${result.true_row_count.toLocaleString('en-US')} rows exceed the display limit.`}
        </Typography>
      )}

      <ManagedChartRenderer chart={chart} result={result} />
    </Paper>
  )
}
