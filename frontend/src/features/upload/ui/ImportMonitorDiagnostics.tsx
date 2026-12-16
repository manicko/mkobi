/**
 * Expandable, copy-safe Import Monitor diagnostics.
 *
 * The payload is rendered and copied ONLY from the 473 fixed-allowlist
 * serializer (`resolveImportMonitorDiagnostics`). Raw snapshot fields never
 * reach the clipboard: filenames, draft ids, file contents, local sizes,
 * blank-cell headers/samples, raw failure details, notice text, overlap/load
 * digests and scope/auth identifiers stay out by construction.
 */

import { useCallback, useState } from 'react'
import { Box, Button, Typography } from '@mui/material'
import {
  resolveImportMonitorDiagnostics,
  type BatchViewResult,
} from '../model/managedBatchState'

export interface ImportMonitorDiagnosticsProps {
  readonly view: BatchViewResult | null
  /** Forward an accessible live announcement through the region's status node. */
  readonly onAnnounce: (message: string) => void
}

type CopyState = 'idle' | 'copied' | 'failed'

const COPIED_MESSAGE = 'Diagnostics copied.'
const FAILED_MESSAGE = 'Diagnostics could not be copied. Select the payload to copy it manually.'

export function ImportMonitorDiagnostics({
  view,
  onAnnounce,
}: ImportMonitorDiagnosticsProps) {
  const [copyState, setCopyState] = useState<CopyState>('idle')
  const payload = resolveImportMonitorDiagnostics({ view })
  const serialized = JSON.stringify(payload, null, 2)

  const copy = useCallback(() => {
    const write = async (): Promise<void> => {
      if (typeof navigator === 'undefined' ||
        navigator.clipboard === undefined ||
        typeof navigator.clipboard.writeText !== 'function') {
        throw new Error('clipboard unavailable')
      }
      await navigator.clipboard.writeText(serialized)
    }
    void write().then(
      () => {
        setCopyState('copied')
        onAnnounce(COPIED_MESSAGE)
      },
      () => {
        setCopyState('failed')
        onAnnounce(FAILED_MESSAGE)
      },
    )
  }, [serialized, onAnnounce])

  return (
    <Box component="section" aria-label="Diagnostics" sx={{ mt: 2 }}>
      <details data-testid="import-monitor-diagnostics">
        <summary style={{ cursor: 'pointer', fontWeight: 600 }}>Diagnostics</summary>
        <Typography variant="caption" color="textSecondary" component="p" sx={{ mt: 1 }}>
          Copies only the allowlisted batch metadata. Filenames, file contents, local sizes,
          raw error details, notices, blank-cell labels, report digests and session identifiers
          are never included.
        </Typography>
        <Button
          variant="outlined"
          size="small"
          sx={{ mt: 1 }}
          onClick={copy}
        >
          Copy diagnostics
        </Button>
        <Typography
          variant="body2"
          component="p"
          data-testid="import-monitor-copy-feedback"
          sx={{ mt: 0.5, minHeight: '1.2em' }}
        >
          {copyState === 'copied' ? COPIED_MESSAGE : copyState === 'failed' ? FAILED_MESSAGE : ''}
        </Typography>
        <Box
          component="pre"
          data-testid="import-monitor-diagnostics-payload"
          sx={{
            m: 0,
            mt: 1,
            p: 1,
            maxHeight: 240,
            overflow: 'auto',
            maxWidth: '100%',
            fontSize: '0.75rem',
            bgcolor: 'action.hover',
            borderRadius: 1,
          }}
        >
          {serialized}
        </Box>
      </details>
    </Box>
  )
}
