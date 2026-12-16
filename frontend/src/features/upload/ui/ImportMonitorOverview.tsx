/**
 * Import Monitor summary, responsive stage timeline and publication activity.
 *
 * PURE presentation over the 473 typed projection (`ImportMonitorProjection`).
 * Every value is either a confirmed projection field or the unavailable mark;
 * no component here computes a second percentage, estimate or server read.
 */

import { Box, LinearProgress, Typography } from '@mui/material'
import { IngestionBatchStatus } from '../../../shared/types/enums'
import type {
  BatchFinalizationPresentation,
  BatchViewSuccess,
  ImportMonitorProjection,
  ImportMonitorStageStep,
} from '../model/managedBatchState'
import { UNESTABLISHED_TRANSFER_LABEL } from '../model/managedBatchState'
import {
  byteTotalNote,
  formatByteTotal,
  formatOptionalCount,
  formatOptionalDuration,
  formatOptionalPercent,
  importMonitorStatusTitle,
  stageStateLabel,
} from './importMonitorFormat'

/** The server phase wording kept from the accepted managed status labels. */
const PHASE_LABELS: Readonly<Partial<Record<IngestionBatchStatus, string>>> = Object.freeze({
  [IngestionBatchStatus.ADMITTING]: 'Server: admitting the batch',
  [IngestionBatchStatus.QUEUED]: 'Server: queued',
  [IngestionBatchStatus.PREPARING]: 'Server: preparing',
  [IngestionBatchStatus.AWAITING_CONFIRMATION]: 'Server: awaiting your confirmation',
  [IngestionBatchStatus.PUBLISHING]: 'Server: publishing',
  [IngestionBatchStatus.COMPLETED]: 'Server: completed',
  [IngestionBatchStatus.FAILED]: 'Server: failed',
  [IngestionBatchStatus.CANCELLED]: 'Server: cancelled',
  [IngestionBatchStatus.EXPIRED]: 'Server: expired',
})

const STAGE_SERVER_LABELS: Readonly<Record<string, string>> = Object.freeze({
  admitting: 'admitting the batch',
  queued: 'queued',
  preparing: 'preparing files',
  awaiting_confirmation: 'awaiting your confirmation',
  finalizing: 'finalizing publication',
})

const STAGE_DISPLAY_LABELS: Readonly<Record<string, string>> = Object.freeze({
  admitting: 'Upload and admission',
  queued: 'Queue',
  preparing: 'Preparation',
  awaiting_confirmation: 'Confirmation wait',
  finalizing: 'Publication',
})

const REDUCED_MOTION_SX = {
  '@media (prefers-reduced-motion: reduce)': {
    animation: 'none',
    '& .MuiLinearProgress-bar': { animation: 'none' },
    '& .MuiLinearProgress-bar1': { animation: 'none' },
    '& .MuiLinearProgress-bar2': { animation: 'none' },
  },
} as const

function serverPhaseLabel(view: BatchViewSuccess | null): string | null {
  if (view === null) return null
  if (view.stage !== null) {
    return `Server: ${STAGE_SERVER_LABELS[view.stage] ?? view.stage}`
  }
  const status = view.status
  return PHASE_LABELS[status] ?? null
}

function statusSubtitle(projection: ImportMonitorProjection): string {
  if (projection.status === null) {
    return projection.rows.length > 0
      ? 'Review the selected files before starting.'
      : 'Choose .csv or .csv.gz files to import.'
  }
  if (projection.actionRequired.active) {
    return 'Publication is waiting for your confirmation.'
  }
  switch (projection.status) {
    case IngestionBatchStatus.COMPLETED:
      return 'The server published this batch as one committed operation.'
    case IngestionBatchStatus.FAILED:
      return 'The batch ended without publishing data.'
    case IngestionBatchStatus.CANCELLED:
      return 'No publication was committed for this batch.'
    case IngestionBatchStatus.EXPIRED:
      return projection.publication.state === 'committed'
        ? 'The committed publication is preserved.'
        : 'No publication was committed for this batch.'
    case IngestionBatchStatus.ADMITTING:
      return 'Admitting the batch and sending files to the server.'
    case IngestionBatchStatus.QUEUED:
      return 'The server queued this batch for preparation.'
    case IngestionBatchStatus.PREPARING:
      return 'The server is preparing the batch for publication.'
    case IngestionBatchStatus.PUBLISHING:
      return 'The server is publishing the batch.'
    case IngestionBatchStatus.AWAITING_CONFIRMATION:
      return 'Publication is waiting for your confirmation.'
    default:
      return 'Monitoring the server-reported state.'
  }
}

function Metric({
  label,
  value,
  note,
}: {
  label: string
  value: string
  note?: string
}) {
  return (
    <Box>
      <Typography component="dt" variant="caption" color="textSecondary">
        {label}
      </Typography>
      <Box component="dd" sx={{ m: 0 }}>
        <Typography
          component="span"
          variant="body1"
          sx={{ display: 'block', fontWeight: 600, fontVariantNumeric: 'tabular-nums', wordBreak: 'break-word' }}
        >
          {value}
        </Typography>
        {note !== undefined && (
          <Typography variant="caption" color="textSecondary" component="span" sx={{ display: 'block' }}>
            {note}
          </Typography>
        )}
      </Box>
    </Box>
  )
}

function Summary({ projection, view }: { projection: ImportMonitorProjection; view: BatchViewSuccess | null }) {
  const counts = projection.counts
  const phaseLabel = serverPhaseLabel(view)
  const selected = projection.bytes.selected
  const stored = projection.bytes.stored
  const timing = projection.timing

  return (
    <Box component="section" aria-label="Import summary">
      <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, alignItems: 'baseline', justifyContent: 'space-between' }}>
        <Box>
          <Typography variant="h6" component="h2">
            {importMonitorStatusTitle(projection)}
          </Typography>
          <Typography variant="body2" color="textSecondary" component="p">
            {statusSubtitle(projection)}
          </Typography>
          {phaseLabel !== null && (
            <Typography
              variant="body2"
              color="textSecondary"
              component="p"
              data-testid="import-monitor-server-phase"
            >
              {phaseLabel}
            </Typography>
          )}
        </Box>
      </Box>

      <Box
        component="dl"
        aria-label="Import summary metrics"
        sx={{
          display: 'grid',
          gridTemplateColumns: { xs: 'repeat(2, minmax(0, 1fr))', md: 'repeat(5, minmax(0, 1fr))' },
          gap: 1.5,
          m: 0,
          mt: 1.5,
          p: 1.5,
          border: '1px solid',
          borderColor: 'divider',
          borderRadius: 1,
        }}
      >
        <Metric
          label={counts !== null ? 'Files received' : 'Files selected'}
          value={counts !== null
            ? `${String(counts.uploaded)} / ${String(counts.total)}`
            : formatOptionalCount(projection.rows.length)}
          note={counts !== null ? 'Server received count' : 'Local selection'}
        />
        <Metric
          label="Selected size"
          value={formatByteTotal(selected)}
          note={byteTotalNote(selected, 'All selected files observed')}
        />
        <Metric
          label="Stored size"
          value={formatByteTotal(stored)}
          note={byteTotalNote(stored, 'All stored bytes observed')}
        />
        <Metric
          label="Elapsed"
          value={formatOptionalDuration(timing.overallElapsedMs)}
          note={timing.frozen
            ? 'Frozen at the last accepted observation'
            : timing.finishedAt !== null
              ? 'Total batch duration'
              : 'Measured from creation'}
        />
        <Metric
          label="Attempts recorded"
          value={formatOptionalCount(projection.attempts.recorded)}
          note="Includes the current claim"
        />
      </Box>

      {counts !== null && (
        <Box sx={{ mt: 1 }}>
          <Typography variant="body2" component="p">
            {`${String(counts.uploaded)} of ${String(counts.total)} files transferred to the server.`}
          </Typography>
          <Typography variant="caption" color="textSecondary" component="p">
            This count includes files the server received even if they later failed.
          </Typography>
        </Box>
      )}

      {timing.frozen && (
        <Typography variant="body2" color="warning.main" component="p" sx={{ mt: 1 }}>
          The status may be stale; active elapsed time is frozen at the last accepted observation.
        </Typography>
      )}
    </Box>
  )
}

function StageStep({ step, index }: { step: ImportMonitorStageStep; index: number }) {
  const active = step.state === 'active' || step.state === 'action_required'
  const label = STAGE_DISPLAY_LABELS[step.stage] ?? step.label
  const elapsed = step.elapsedMs !== null
    ? step.state === 'action_required'
      ? `Waiting ${formatOptionalDuration(step.elapsedMs)}`
      : `Elapsed ${formatOptionalDuration(step.elapsedMs)}`
    : null
  const closed = step.durationMs !== null
    ? `Completed in ${formatOptionalDuration(step.durationMs)}`
    : null
  return (
    <Box
      component="li"
      aria-current={active ? 'step' : undefined}
      sx={{
        listStyle: 'none',
        p: 1,
        border: '1px solid',
        borderColor: active ? 'primary.main' : 'divider',
        borderRadius: 1,
        minWidth: 0,
      }}
    >
      <Typography variant="body2" sx={{ fontWeight: 600 }}>
        {`${String(index + 1)}. ${label}`}
      </Typography>
      <Typography variant="body2" component="p">
        {stageStateLabel(step.state)}
      </Typography>
      {elapsed !== null && (
        <Typography variant="caption" component="p" sx={{ fontVariantNumeric: 'tabular-nums' }}>
          {elapsed}
        </Typography>
      )}
      {closed !== null && (
        <Typography variant="caption" component="p" sx={{ fontVariantNumeric: 'tabular-nums' }}>
          {closed}
        </Typography>
      )}
      {elapsed === null && closed === null && (
        <Typography variant="caption" color="textSecondary" component="p">
          {'\u2014'}
        </Typography>
      )}
      {step.userWait && step.state !== 'skipped' && step.state !== 'pending' && (
        <Typography variant="caption" color="warning.main" component="p">
          User wait (separate from service time)
        </Typography>
      )}
      {step.overlapsTransfer && (
        <Typography variant="caption" color="textSecondary" component="p">
          Overlaps local transfer
        </Typography>
      )}
    </Box>
  )
}

function StageTimeline({
  projection,
  view,
  finalization,
}: {
  projection: ImportMonitorProjection
  view: BatchViewSuccess | null
  finalization: BatchFinalizationPresentation | null
}) {
  const percent = projection.localTransfer.percent
  const steps = projection.stages.steps
  return (
    <Box component="section" aria-label="Stage timeline" sx={{ mt: 2 }}>
      <Typography variant="h6" component="h3">Stages</Typography>

      {percent !== null && (
        <Box sx={{ mt: 1 }}>
          <Typography variant="body2" component="p">
            {`Local transfer progress ${formatOptionalPercent(percent)}`}
          </Typography>
          <LinearProgress
            variant="determinate"
            value={percent}
            aria-label="Transfer progress"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={percent}
            sx={{ mt: 0.5, ...REDUCED_MOTION_SX }}
          />
          <Typography variant="caption" color="textSecondary" component="p">
            Client-side byte ledger; local transfer duration is not measured.
          </Typography>
        </Box>
      )}
      {view !== null && percent === null && view.transfer.mode === 'unestablished' && (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 1 }}>
          {UNESTABLISHED_TRANSFER_LABEL}
        </Typography>
      )}
      {(projection.localTransfer.admissionOverlaps || projection.stages.admissionTransferOverlap) && (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 1 }}>
          Server admission overlapped local transfer; the admission span includes the transfer
          interval and the two clocks are never added.
        </Typography>
      )}

      {projection.stages.supported && steps.length > 0 ? (
        <Box
          component="ol"
          aria-label="Processing stages"
          sx={{
            display: 'grid',
            gridTemplateColumns: { xs: '1fr', md: `repeat(${String(steps.length)}, minmax(0, 1fr))` },
            gap: 1,
            m: 0,
            mt: 1,
            p: 0,
          }}
        >
          {steps.map((step, index) => (
            <StageStep key={`${step.stage}:${step.startedAt ?? ''}:${String(index)}`} step={step} index={index} />
          ))}
        </Box>
      ) : (
        <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 1 }}>
          {view === null
            ? 'Start the batch to observe server stages.'
            : 'The server published no stage evidence for this batch.'}
        </Typography>
      )}

      {projection.publication.state === 'indeterminate' && (
        <Box component="section" aria-label="Publication activity" sx={{ mt: 1.5 }}>
          <Typography variant="body2" component="p">
            {`Publication is still running. Its internal progress is not measured. Elapsed ${formatOptionalDuration(projection.timing.overallElapsedMs)}; no percentage or estimate is shown.`}
          </Typography>
          {finalization?.finalizing === true && (
            <Typography variant="body2" color="textSecondary" component="p" sx={{ mt: 0.5 }}>
              {finalization.notice}
            </Typography>
          )}
          <LinearProgress
            variant="indeterminate"
            aria-label="Publication activity"
            sx={{ mt: 1, ...REDUCED_MOTION_SX }}
          />
        </Box>
      )}
    </Box>
  )
}

export interface ImportMonitorOverviewProps {
  readonly projection: ImportMonitorProjection
  readonly view: BatchViewSuccess | null
  readonly finalization: BatchFinalizationPresentation | null
}

export function ImportMonitorOverview({
  projection,
  view,
  finalization,
}: ImportMonitorOverviewProps) {
  return (
    <>
      <Summary projection={projection} view={view} />
      <StageTimeline projection={projection} view={view} finalization={finalization} />
    </>
  )
}
