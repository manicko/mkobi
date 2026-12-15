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
 * Two coverage concepts stay separated. The OBSERVED_ONLY line reports the
 * observed eligible date range. The per-measure metric coverage (task 128) is a
 * second affordance derived by {@link describeMeasureCoverage} from the same
 * response data the export projection freezes: a measure no fact ever observed
 * says so and is never read as zero, a visible zero the response recorded as
 * observed is stated as a measured zero, and a chart whose remaining facts are
 * source blanks says nothing at all (the global completeness ruling of
 * 2026-12-10). A legacy response without `metric_coverage` carries neither
 * affordance and renders exactly as before.
 *
 * An OUTPUT_LIMIT card states the refusal sentence with the exact grouped-row
 * count and the effective limit from the typed payload, carries no partial
 * data/summary/annotation, and never shows a coverage statement beside the
 * refusal. Every other gap state (empty, no prior/current data, zero
 * denominator, missing ISO week, no defined AWW) stays visibly distinct through
 * {@link classifyManagedChart}.
 *
 * A marked V2 card with a drawable figure and an accepted capture source also
 * offers the PNG action, which is a thin button over
 * {@link useManagedChartPngAction} (005's shared callable). Plotly's own PNG
 * modebar button is removed only on exactly those plots, so V1 and unmanaged
 * cards keep the default modebar.
 *
 * The card is deliberately presentation-only: it dispatches on the declared
 * chart capability through the renderer and never on a chart code or local id,
 * so it holds no brand/audience/year knowledge.
 */

import { Box, Paper, Stack, Typography, Chip, IconButton, Tooltip } from '@mui/material'
// Deep import, not the `@mui/icons-material` barrel: the barrel resolves every
// icon module and costs ~100 s of test-module graph in this environment.
import DownloadIcon from '@mui/icons-material/FileDownload'
import InfoOutlinedIcon from '@mui/icons-material/InfoOutlined'
import { memo, useId, useState } from 'react'
import type {
  PackageChartDefinition,
} from '../../../../shared/types/api.types'
import type {
  ChartResult,
  CoverageMetadata,
  QueryScope,
  TypedValue,
} from '../../../../shared/types/managedDashboard.types'
import {
  classifyManagedChart,
  managedOutputLimitSentence,
  UNAVAILABLE_REASON_TEXT,
  type ManagedChartPresentationState,
} from '../charts/managedChartConversion'
import type { ManagedV2FigureInput } from '../charts/managedChartPalette'
import type { ManagedExportCaptureInput } from '../../model/managedDashboardExport'
import { coverageIsComputed } from '../../model/managedDashboardState'
import {
  classifyMeasureCoverage,
  describeMeasureCoverage,
  measureCoverageNote,
} from '../../model/managedMetricCoverage'
import { ManagedChartRenderer } from '../charts/ManagedChartRenderer'
import { useManagedChartPngAction } from './useManagedChartPngAction'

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
  /** Compact presentation for a trusted V2 result. */
  v2?: ManagedV2FigureInput
  /**
   * Stable reader of the accepted capture source for this card's V2 PNG export.
   *
   * The card reads the current capture only on press, so a changing capture
   * object never re-renders this card. Absent means the host has no coherent
   * current snapshot (V1, unmanaged, no authority yet), so the card offers no
   * export action at all.
   */
  readExportCapture?: () => ManagedExportCaptureInput | null
  /** Whether the host currently has a coherent accepted capture source. */
  exportCaptureReady?: boolean
  /**
   * Optional observer receiving the measured content-host width of this card's
   * marked V2 plot, keyed by the declared chart id (task 160g).
   *
   * Relayed verbatim from the renderer, which measures it; the card never
   * measures anything itself, so no card chrome can leak into the width.
   */
  onContentWidth?: (chartId: string, width: number) => void
}

/** The stable no-capture reader a V1/unmanaged or capture-less card uses. */
const NO_EXPORT_CAPTURE = (): ManagedExportCaptureInput | null => null

/** The accessible name of the routine scope/coverage disclosure toggle. */
const SCOPE_DETAILS_LABEL = 'Scope and observed coverage'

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
  return `${scope.iso_year} ISO W${scope.iso_week_start ?? '—'}–W${scope.iso_week_end ?? '—'} (current partial week: ${scope.current_partial_week ? 'yes' : 'no'})`
}

/** The observed-range coverage line, never a completeness claim. */
function coverageText(coverage: CoverageMetadata | null | undefined): string | null {
  // Only a computed payload states a range and a count. An options-only response
  // reports `uncomputed`: nothing was counted, so there is no line to draw and a
  // zero must not be invented for it.
  if (!coverageIsComputed(coverage)) return null
  const range =
    coverage.observed_start || coverage.observed_end
      ? `${coverage.observed_start ?? '—'}…${coverage.observed_end ?? '—'}`
      : 'no observed dates'
  const gaps = coverage.observed_gaps ? ', with gaps' : ''
  return `${coverage.coverage.toUpperCase()} ${range} (${coverage.observed_date_count} dates)${gaps}`
}

/** A reduced metric-coverage statement always warns; a complete one is not shown. */
const REDUCED_COVERAGE_COLOR = 'warning' as const

/** The visible state chip label. */
function stateChip(state: ManagedChartPresentationState): { label: string; color: 'info' | 'warning' | 'default' } {
  switch (state.kind) {
    case 'ready':
      return { label: 'Ready', color: 'default' }
    case 'output_limit':
      return { label: 'Output limit', color: 'warning' }
    case 'empty':
    case 'profile_empty_market':
      return { label: 'No data', color: 'info' }
    case 'profile_centres_only':
      return { label: 'No visible points', color: 'info' }
    case 'profile_year_unresolved':
      return { label: 'No structure year', color: 'info' }
    default:
      return { label: 'Unavailable', color: 'warning' }
  }
}

/**
 * The measured values one card actually draws, keyed by measure id.
 *
 * The card reads only the accepted result: a V2 chart draws the `value` mark of
 * a stacked/grouped/profile bar and the `share` mark of a share bar, so every
 * mark the returned rows carry is offered as evidence of what is on screen. A
 * value that is not a real observed zero never produces a zero statement.
 */
function measureDisplayValues(result: ChartResult): Record<string, TypedValue> {
  const values: Record<string, TypedValue> = {}
  for (const row of result.rows) {
    for (const [measureId, value] of Object.entries(row.values)) values[measureId] = value
  }
  return values
}

/**
 * Render one managed chart card with scope/coverage chrome and an explicit
 * state. The chart body reuses {@link ManagedChartRenderer} unchanged.
 *
 * The card owns its figure: it re-renders only when one of its inputs actually
 * changes (task 369), so a container-level state change — a draft filter edit, a
 * pending notice, an alert row — renders the container and leaves every chart
 * card, and therefore every plot, untouched. Every prop is either a primitive or
 * a value the host keeps referentially stable while it is unchanged; the memo is
 * the boundary that turns that discipline into work avoided.
 */
export const ManagedChartCard = memo(function ManagedChartCard({
  chart,
  result,
  measureLabel,
  audience,
  effectivePeriod,
  referenceDate,
  businessTimezone,
  coverage,
  v2,
  readExportCapture,
  exportCaptureReady = false,
  onContentWidth,
}: ManagedChartCardProps) {
  const entityScopeV2 = v2 !== undefined
  const state = classifyManagedChart(result, v2 ? chart : undefined)
  const chip = stateChip(state)
  const isoScope = isoScopeText(result.scope)
  const coverageLine = coverageText(coverage)
  // Metric coverage is a second, independent statement: the date-range line
  // above reports the observed eligible range, this one reports how much of the
  // selected measure the chart actually observed.
  const metricCoverage = classifyMeasureCoverage(result)
  const metricStatement = describeMeasureCoverage(result)
  const isOutputLimit = state.kind === 'output_limit'
  // A refused chart states the refusal and never a coverage statement: the two
  // used to co-render (`Output limit` beside a coverage chip) because the
  // statement condition ignored the status.
  const visibleStatement = !isOutputLimit && metricStatement && metricStatement.tone !== 'complete'
    ? metricStatement
    : null
  const zeroStatement = measureCoverageNote(result, measureDisplayValues(result))
  const scope = result.scope
  const priorScope = scope.prior_reason
    ? `Unavailable: ${UNAVAILABLE_REASON_TEXT[scope.prior_reason]}`
    : `${scope.prior_date_start ?? '—'} to ${scope.prior_date_end ?? '—'}`
  const reference = referenceDate && (businessTimezone ? `${referenceDate} (${businessTimezone})` : referenceDate)
  const dateRange = (scope.date_start || scope.date_end) && `${scope.date_start ?? '—'} to ${scope.date_end ?? '—'}`
  const comparable = result.comparable_ytd
  const hasScopeDetails = !!(isoScope || dateRange || scope.profile_year || coverageLine || reference || comparable)
  const [scopeDetailsOpen, setScopeDetailsOpen] = useState(false)
  const scopeDetailsId = useId()
  const png = useManagedChartPngAction({
    chart, result, v2,
    readExportCapture: readExportCapture ?? NO_EXPORT_CAPTURE,
    exportCaptureReady,
  })
  const replacePngModeBarButton = png.available || png.pending

  return (
    <Paper
      variant="outlined"
      data-testid={`managed-chart-card-${chart.id}`}
      data-chart-state={state.kind}
      data-metric-coverage={metricCoverage.kind}
      sx={{ p: 2, height: '100%', display: 'flex', flexDirection: 'column' }}
    >
      <Stack direction="row" sx={{ justifyContent: 'space-between', alignItems: 'flex-start', mb: 1, ...(entityScopeV2 && { gap: 1 }) }}>
        <Typography variant="subtitle1" component="h3" sx={entityScopeV2 ? { fontSize: 16, fontWeight: 600, minWidth: 0, overflowWrap: 'anywhere' } : undefined}>
          {chart.title}
        </Typography>
        <Stack direction="row" spacing={1} sx={{ alignItems: 'center', flexShrink: 0 }}>
          {(!entityScopeV2 || state.kind !== 'ready') && <Chip size="small" label={chip.label} color={chip.color} variant="outlined" />}
          {entityScopeV2 && hasScopeDetails && (
            <Tooltip title={SCOPE_DETAILS_LABEL}>
              <IconButton
                size="small"
                aria-expanded={scopeDetailsOpen}
                aria-controls={scopeDetailsId}
                aria-label={SCOPE_DETAILS_LABEL}
                onClick={() => setScopeDetailsOpen((open) => !open)}
                sx={{ color: 'text.secondary' }}
              >
                <InfoOutlinedIcon fontSize="small" />
              </IconButton>
            </Tooltip>
          )}
          {png.available && (
            <Tooltip title="Export chart as PNG">
              <IconButton
                size="small"
                aria-label="Export chart as PNG"
                disabled={png.pending}
                onClick={() => { void png.exportPng() }}
                data-testid={`managed-chart-png-${chart.id}`}
              >
                <DownloadIcon fontSize="small" />
              </IconButton>
            </Tooltip>
          )}
        </Stack>
      </Stack>

      {png.message && (
        <Typography variant="caption" color="warning" role="status" data-testid={`managed-chart-png-message-${chart.id}`} sx={{ mb: 1 }}>
          {png.message}
        </Typography>
      )}

      {visibleStatement && (
        <Stack
          direction="row"
          spacing={1}
          sx={{ alignItems: 'center', flexWrap: 'wrap', mb: 1 }}
          data-testid={`managed-chart-coverage-${chart.id}`}
        >
          <Chip
            size="small"
            variant="outlined"
            color={REDUCED_COVERAGE_COLOR}
            label={visibleStatement.label}
          />
          <Typography variant="caption" color="text.secondary" component="span">
            {visibleStatement.text}
          </Typography>
        </Stack>
      )}

      {zeroStatement && (
        <Typography
          variant="caption"
          color="text.secondary"
          component="p"
          role="note"
          data-testid={`managed-chart-coverage-zero-${chart.id}`}
          sx={{ mb: 1 }}
        >
          {`Observed zero: ${zeroStatement.text}`}
        </Typography>
      )}

      {!entityScopeV2 && <Stack direction="row" spacing={2} sx={{ flexWrap: 'wrap', mb: 1 }}>
        {measureLabel && <ScopeFragment label="Measure" value={measureLabel} />}
        {audience && <ScopeFragment label="Audience" value={audience} />}
        {effectivePeriod && scope.iso_year === null && <ScopeFragment label="Period" value={effectivePeriod} />}
      </Stack>}

      {!entityScopeV2 && <Stack direction="row" spacing={2} sx={{ flexWrap: 'wrap', mb: 1 }}>
        {isoScope && <ScopeFragment label="ISO scope" value={isoScope} />}
        {isoScope && <ScopeFragment label="Current ISO period" value={`${scope.date_start ?? '—'} to ${scope.date_end ?? '—'}`} />}
        {isoScope && <ScopeFragment label="Prior ISO period" value={priorScope} />}
        {reference && <ScopeFragment label="Reference" value={reference} />}
        {coverageLine && <ScopeFragment label="Coverage" value={coverageLine} />}
      </Stack>}

      {entityScopeV2 && hasScopeDetails && scopeDetailsOpen && (
        <Stack id={scopeDetailsId} component="section" aria-label={SCOPE_DETAILS_LABEL}
          spacing={0.5} sx={{ mb: 1, overflowWrap: 'anywhere' }}>
          {isoScope && <ScopeFragment label="ISO scope" value={isoScope} />}
          {dateRange && <ScopeFragment label={isoScope ? 'Current ISO period' : 'Effective period'} value={dateRange} />}
          {isoScope && <ScopeFragment label="Prior ISO period" value={priorScope} />}
          {scope.profile_year !== null && <ScopeFragment label="Structure year" value={String(scope.profile_year)} />}
          {reference && <ScopeFragment label="Reference" value={reference} />}
          {coverageLine && <ScopeFragment label="Query coverage" value={coverageLine} />}
          {comparable && <ScopeFragment label="Comparable YTD cutoff" value={comparable.cutoff} />}
          {comparable && <Stack component="ul" sx={{ pl: 2, my: 0 }}>
            {comparable.windows.map((window) => (
              <Typography component="li" variant="caption" key={window.year}>
                {`${window.year} requested ${window.start} to ${window.end}, observed ${window.observed_start} to ${window.observed_end}`}
              </Typography>
            ))}
          </Stack>}
        </Stack>
      )}

      {scope.weekly_periods.length > 0 && (
        <Box component="details" data-testid={`managed-chart-weekly-${chart.id}`}
          sx={{ mb: 1, '& > summary': { fontSize: 12, color: 'text.secondary', cursor: 'pointer' } }}>
          <summary>{`Weekly comparison periods (${scope.weekly_periods.length})`}</summary>
          <Stack component="ul" spacing={1} sx={{ pl: 2, my: 1 }}>
            {scope.weekly_periods.map((week) => (
              <Typography component="li" variant="caption" key={`${week.iso_year}-${week.iso_week}`} sx={{ overflowWrap: 'anywhere' }}>
                {`ISO ${week.iso_year}-W${String(week.iso_week).padStart(2, '0')}; Full week: ${week.week_start} to ${week.week_end}; Effective current: ${week.effective_start} to ${week.effective_end}; Current partial week: ${week.current_partial_week ? 'yes' : 'no'}; Prior full week: ${week.prior_reason ? `Unavailable: ${UNAVAILABLE_REASON_TEXT[week.prior_reason]}` : `${week.prior_start ?? '—'} to ${week.prior_end ?? '—'}`}`}
              </Typography>
            ))}
          </Stack>
        </Box>
      )}

      {isOutputLimit && (
        <Typography
          variant="body2"
          color="warning"
          data-testid={`managed-chart-card-limit-${chart.id}`}
          sx={{ mb: 1 }}
        >
          {managedOutputLimitSentence(result.true_row_count, result.output_limit)}
        </Typography>
      )}

      <ManagedChartRenderer chart={chart} result={result} showTitle={false} v2={v2}
        replacePngModeBarButton={replacePngModeBarButton} onContentWidth={onContentWidth} />
    </Paper>
  )
})
