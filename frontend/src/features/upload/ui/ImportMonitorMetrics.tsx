/**
 * Import Monitor performance comparison and confirmed data quality.
 *
 * PURE presentation over the 473 projection. Performance bars compare only
 * measured closed service intervals and exclude the action-required user wait;
 * data quality uses only committed publication counts, with no ratio for a zero
 * source-row denominator and aggregate rows kept separate.
 */

import { Box, Typography } from '@mui/material'
import type { ImportMonitorProjection } from '../model/managedBatchState'
import {
  formatOptionalCount,
  formatOptionalDuration,
  formatOptionalPercent,
  UNAVAILABLE_VALUE,
} from './importMonitorFormat'

function PerformanceBreakdown({ projection }: { projection: ImportMonitorProjection }) {
  const performance = projection.performance
  const measured = performance.measured
  const maxDuration = measured.reduce((max, entry) => Math.max(max, entry.durationMs), 0)
  const slowest = performance.slowest
  const hasUserWait = projection.actionRequired.active ||
    performance.userWaitMs !== null ||
    projection.stages.steps.some((step) => step.userWait)

  return (
    <Box component="section" aria-label="Performance breakdown">
      <Typography variant="h6" component="h3">Performance breakdown</Typography>
      {slowest !== null ? (
        <Typography variant="body2" component="p" sx={{ mt: 0.5 }}>
          {`Slowest measured stage: ${slowest.label} (${formatOptionalDuration(slowest.durationMs)}).`}
        </Typography>
      ) : (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 0.5 }}>
          No measured stage durations are available yet.
        </Typography>
      )}
      {measured.length > 0 && (
        <Box
          component="ul"
          aria-label="Measured stage durations"
          sx={{ listStyle: 'none', p: 0, m: 0, mt: 1, display: 'grid', gap: 0.75 }}
        >
          {measured.map((entry, index) => {
            const width = maxDuration > 0 ? Math.max(2, (entry.durationMs / maxDuration) * 100) : 0
            const isSlowest = slowest !== null &&
              slowest.stage === entry.stage &&
              slowest.durationMs === entry.durationMs
            return (
              <Box
                component="li"
                key={`${entry.stage}:${String(entry.durationMs)}:${String(index)}`}
                sx={{
                  display: 'grid',
                  gridTemplateColumns: 'minmax(90px, 140px) minmax(0, 1fr) auto',
                  gap: 1,
                  alignItems: 'center',
                  typography: 'body2',
                }}
              >
                <Typography variant="body2" component="span" sx={{ fontWeight: isSlowest ? 600 : 400 }}>
                  {entry.label}
                </Typography>
                <Box aria-hidden="true" sx={{ height: 8, borderRadius: 1, bgcolor: 'action.hover', overflow: 'hidden' }}>
                  <Box
                    sx={{
                      display: 'block',
                      height: '100%',
                      width: `${String(width)}%`,
                      bgcolor: isSlowest ? 'primary.main' : 'text.disabled',
                      borderRadius: 1,
                    }}
                  />
                </Box>
                <Typography
                  variant="body2"
                  component="span"
                  sx={{ fontVariantNumeric: 'tabular-nums', textAlign: 'right' }}
                >
                  {formatOptionalDuration(entry.durationMs)}
                </Typography>
              </Box>
            )
          })}
        </Box>
      )}

      <Typography variant="body2" component="p" sx={{ mt: 1, fontVariantNumeric: 'tabular-nums' }}>
        {`Measured service time ${formatOptionalDuration(performance.serviceMeasuredMs)} (excludes user wait).`}
      </Typography>
      {(hasUserWait || projection.actionRequired.active) && (
        <Typography variant="body2" color="warning.main" component="p" sx={{ mt: 0.5 }}>
          {`Action required: waiting for your confirmation. User wait ${formatOptionalDuration(performance.userWaitMs)} (separate from service time).`}
        </Typography>
      )}
      <Typography variant="caption" color="textSecondary" component="p" sx={{ mt: 0.5 }}>
        Past-attempt timings are unavailable; recorded attempts include the current claim, and
        observed spans are not a complete per-attempt history (a preserved confirmation pause can
        appear in the chain).
      </Typography>
    </Box>
  )
}

function DataQuality({ projection }: { projection: ImportMonitorProjection }) {
  const quality = projection.quality
  const publication = projection.publication
  const counts = quality.counts

  return (
    <Box component="section" aria-label="Data quality">
      <Typography variant="h6" component="h3">Data quality</Typography>
      {publication.state === 'committed' && counts !== null ? (
        <>
          <Box
            component="ul"
            aria-label="Publication counts"
            sx={{ listStyle: 'none', p: 0, m: 0, mt: 1, display: 'grid', gap: 0.5 }}
          >
            {([
              ['Source rows', counts.source_rows],
              ['Eligible rows', counts.eligible_rows],
              ['Excluded rows', counts.excluded_rows],
              ['Aggregate rows', counts.aggregate_rows],
            ] as const).map(([label, value]) => (
              <Box
                component="li"
                key={label}
                sx={{ display: 'flex', justifyContent: 'space-between', gap: 1, typography: 'body2' }}
              >
                <span>{label}</span>
                <span style={{ fontVariantNumeric: 'tabular-nums' }}>{formatOptionalCount(value)}</span>
              </Box>
            ))}
          </Box>
          {counts.source_rows > 0 && quality.eligibleProportion !== null ? (
            <Typography variant="body2" component="p" sx={{ mt: 1 }}>
              {`Eligible share ${formatOptionalPercent(quality.eligibleProportion * 100)} ` +
                `(${formatOptionalCount(quality.eligibleRows)} of ${formatOptionalCount(quality.sourceRows)} source rows). ` +
                'Excluded rows are neutral, not errors.'}
            </Typography>
          ) : (
            <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 1 }}>
              Eligible share is unavailable: the source row count is zero.
            </Typography>
          )}
          <Typography variant="caption" color="textSecondary" component="p">
            Aggregate rows are the published grain and are separate from the eligible share.
          </Typography>
          {counts.eligible_rows === 0 && (
            <Typography variant="body2" component="p" sx={{ mt: 0.5 }}>
              No data was published: the batch produced no eligible rows.
            </Typography>
          )}
          {publication.publishedRevision !== null && (
            <Typography variant="body2" component="p" sx={{ mt: 0.5 }}>
              {`Publication revision ${String(publication.publishedRevision)}`}
            </Typography>
          )}
        </>
      ) : (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 0.5 }}>
          {publication.state === 'indeterminate'
            ? 'Final row counts appear when the server confirms publication.'
            : publication.settled
              ? `Publication result is ${UNAVAILABLE_VALUE} for this terminal outcome.`
              : `Final row counts appear when the server confirms publication.`}
        </Typography>
      )}
      {publication.state === 'not_published' && (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 0.5 }}>
          No data was published for this batch.
        </Typography>
      )}
      {quality.counts === null && publication.state === 'committed' && (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 0.5 }}>
          Publication counts are unavailable for this batch.
        </Typography>
      )}
    </Box>
  )
}

export function ImportMonitorMetrics({ projection }: { projection: ImportMonitorProjection }) {
  return (
    <>
      <PerformanceBreakdown projection={projection} />
      <DataQuality projection={projection} />
    </>
  )
}
