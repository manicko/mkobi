/**
 * The managed Import Monitor files table (474).
 *
 * ONE semantic table covers every local draft row and every authoritative
 * server member row from selection through outcome. Rows come from the 473
 * projection (`resolveImportMonitor`), ordered by ordinal with stable keys;
 * duplicate basenames stay independent rows and identity is never derived
 * from a filename or a parsed draft id.
 *
 * Presentation only: local actions call the injected controller commands, and
 * the Errors filter is local view state over the already-projected rows.
 */

import { useMemo, useState } from 'react'
import {
  Box,
  Button,
  IconButton,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'
import ArrowDownwardIcon from '@mui/icons-material/ArrowDownward'
import ArrowUpwardIcon from '@mui/icons-material/ArrowUpward'
import DeleteIcon from '@mui/icons-material/Delete'
import type { ImportMonitorRow } from '../model/managedBatchState'
import {
  UNAVAILABLE_VALUE,
  filterImportMonitorRows,
  formatOptionalBytes,
  formatOptionalDuration,
  formatOptionalPercent,
  formatOptionalCount,
  importMonitorRowHasError,
} from './importMonitorFormat'

export type ImportFilesFilter = 'all' | 'errors'

export interface ImportFilesTableProps {
  readonly rows: readonly ImportMonitorRow[]
  /** True once the draft is frozen by an admission or unresolved write. */
  readonly frozen: boolean
  readonly onRemove: (draftId: string) => void
  readonly onMove: (from: number, to: number) => void
}

function transferLabel(row: ImportMonitorRow): string {
  switch (row.transfer.state) {
    case 'pending':
      return row.transfer.local ? 'Not sent' : 'Pending'
    case 'active':
      return row.transfer.percent === null
        ? 'Uploading'
        : `Uploading ${formatOptionalPercent(row.transfer.percent)}`
    case 'completed':
      return 'Transferred'
    case 'failed':
      return 'Transfer failed'
    case 'uncertain':
      return 'Outcome unknown'
    case 'unavailable':
      return 'Not observed'
  }
}

function preparationLabel(row: ImportMonitorRow): string {
  switch (row.preparation.state) {
    case 'pending':
      return 'Not started'
    case 'active':
      return 'Preparing'
    case 'completed':
      return 'Prepared'
    case 'failed':
      return 'Failed'
  }
}

function RowActions({
  row,
  total,
  frozen,
  onRemove,
  onMove,
}: {
  row: ImportMonitorRow
  total: number
  frozen: boolean
  onRemove: (draftId: string) => void
  onMove: (from: number, to: number) => void
}) {
  if (row.draftId === null) {
    return <Typography variant="body2" color="textSecondary">{UNAVAILABLE_VALUE}</Typography>
  }
  const draftId = row.draftId
  const position = row.ordinal + 1
  const last = row.ordinal >= total - 1
  return (
    <Box component="span" sx={{ display: 'inline-flex', alignItems: 'center' }}>
      <IconButton
        size="small"
        aria-label={`Move file ${String(position)} up`}
        disabled={frozen || row.ordinal === 0}
        onClick={() => { onMove(row.ordinal, row.ordinal - 1) }}
      >
        <ArrowUpwardIcon fontSize="small" />
      </IconButton>
      <IconButton
        size="small"
        aria-label={`Move file ${String(position)} down`}
        disabled={frozen || last}
        onClick={() => { onMove(row.ordinal, row.ordinal + 1) }}
      >
        <ArrowDownwardIcon fontSize="small" />
      </IconButton>
      <IconButton
        edge="end"
        size="small"
        aria-label={`Remove file ${String(position)}: ${row.filename}`}
        disabled={frozen}
        onClick={() => { onRemove(draftId) }}
      >
        <DeleteIcon fontSize="small" />
      </IconButton>
    </Box>
  )
}

export function ImportFilesTable({
  rows,
  frozen,
  onRemove,
  onMove,
}: ImportFilesTableProps) {
  const [filter, setFilter] = useState<ImportFilesFilter>('all')
  const errorCount = useMemo(
    () => rows.filter(importMonitorRowHasError).length,
    [rows],
  )
  const visible = useMemo(() => filterImportMonitorRows(rows, filter), [rows, filter])

  return (
    <Box component="section" aria-label="Files" sx={{ maxWidth: '100%', minWidth: 0 }}>
      <Box sx={{ mb: 1, display: 'flex', flexDirection: { xs: 'column', sm: 'row' }, gap: 1, alignItems: { xs: 'flex-start', sm: 'center' }, justifyContent: 'space-between' }}>
        <Box>
          <Typography variant="h6" component="h3">Files</Typography>
          <Typography variant="body2" color="textSecondary" component="p">
            {rows.length === 0
              ? 'No files selected.'
              : `${formatOptionalCount(visible.length)} of ${formatOptionalCount(rows.length)} files`}
          </Typography>
        </Box>
        <Box role="group" aria-label="Filter files" sx={{ display: 'flex', flexDirection: 'row', gap: 1 }}>
          <Button
            size="small"
            variant={filter === 'all' ? 'contained' : 'outlined'}
            aria-pressed={filter === 'all'}
            onClick={() => { setFilter('all') }}
          >
            All files
          </Button>
          <Button
            size="small"
            variant={filter === 'errors' ? 'contained' : 'outlined'}
            aria-pressed={filter === 'errors'}
            onClick={() => { setFilter('errors') }}
          >
            {`Errors (${formatOptionalCount(errorCount)})`}
          </Button>
        </Box>
      </Box>

      <TableContainer
        data-testid="import-files-scroll"
        role="region"
        aria-label="Import files table scroll area"
        tabIndex={0}
        sx={{
          maxWidth: '100%',
          width: '100%',
          maxHeight: 420,
          overflow: 'auto',
          border: '1px solid',
          borderColor: 'divider',
          borderRadius: 1,
          '&:focus-visible': {
            outline: '2px solid',
            outlineColor: 'primary.main',
            outlineOffset: 2,
          },
        }}
      >
        <Table
          stickyHeader
          size="small"
          aria-label="Import files"
          sx={{ minWidth: 780 }}
        >
          <TableHead>
            <TableRow>
              <TableCell align="right">#</TableCell>
              <TableCell>File name</TableCell>
              <TableCell align="right">Selected size</TableCell>
              <TableCell align="right">Stored size</TableCell>
              <TableCell>Transfer</TableCell>
              <TableCell>Processing</TableCell>
              <TableCell align="right">Preparation time</TableCell>
              <TableCell>Actions</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {visible.length === 0 ? (
              <TableRow>
                <TableCell colSpan={8}>
                  <Typography variant="body2" color="textSecondary">
                    {filter === 'errors' ? 'No file errors.' : 'No files selected.'}
                  </Typography>
                </TableCell>
              </TableRow>
            ) : visible.map((row) => {
              const hasError = importMonitorRowHasError(row)
              const failed = row.preparation.state === 'failed' || row.transfer.state === 'failed'
              return (
                <TableRow
                  key={row.key}
                  hover
                  sx={hasError ? { bgcolor: 'error.light' } : undefined}
                >
                  <TableCell align="right">{formatOptionalCount(row.ordinal + 1)}</TableCell>
                  <TableCell sx={{ whiteSpace: 'normal', wordBreak: 'break-word', minWidth: 180 }}>
                    <Typography variant="body2" component="span" title={row.filename}>
                      {row.filename}
                    </Typography>
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                    {formatOptionalBytes(row.selectedBytes)}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                    {formatOptionalBytes(row.storedBytes)}
                  </TableCell>
                  <TableCell>{transferLabel(row)}</TableCell>
                  <TableCell sx={{ whiteSpace: 'normal', minWidth: 150 }}>
                    <Typography
                      variant="body2"
                      component="p"
                      color={failed ? 'error' : 'text.primary'}
                    >
                      {preparationLabel(row)}
                    </Typography>
                    {row.failure !== null && (
                      <Box sx={{ mt: 0.5 }}>
                        <Typography variant="caption" color="error" component="p">
                          {`Error: ${row.failure.code}`}
                        </Typography>
                        <Typography
                          variant="body2"
                          color="error"
                          component="p"
                          sx={{ wordBreak: 'break-word' }}
                        >
                          {row.failure.detail}
                        </Typography>
                      </Box>
                    )}
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
                    {formatOptionalDuration(row.preparation.elapsedMs)}
                  </TableCell>
                  <TableCell>
                    <RowActions
                      row={row}
                      total={rows.length}
                      frozen={frozen}
                      onRemove={onRemove}
                      onMove={onMove}
                    />
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </TableContainer>
    </Box>
  )
}
