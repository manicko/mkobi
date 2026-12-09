import { useState } from 'react'
import { DataGrid } from '@mui/x-data-grid'
import type { GridColDef } from '@mui/x-data-grid'
import {
  Box,
  Select,
  MenuItem,
  FormControl,
  InputLabel,
  Button,
  Chip,
  Stack,
  Alert,
} from '@mui/material'
import { LocalizationProvider } from '@mui/x-date-pickers/LocalizationProvider'
import { AdapterDateFns } from '@mui/x-date-pickers/AdapterDateFns'
import { DatePicker } from '@mui/x-date-pickers/DatePicker'
import { getLogs } from '../api/adminApi'
import { useQuery } from '@tanstack/react-query'
import type { LogFilters } from '../../../shared/types/api.types'
import { ProcessingStatus } from '../../../shared/types/enums'
import { useAuthenticatedSessionAuthority } from '../../../shared/auth/tokenStore'
import { useRetainedQueryState } from '../../../shared/hooks/useRetainedQueryState'
import { isAuthoritativeFailure } from '../../../shared/api/authoritativeFailure'
import { formatDate } from '../../../shared/utils/formatDate'

/** Shown when the failure carries no served problem document of its own. */
export const LOGS_LOAD_FAILED_MESSAGE = 'Failed to load logs.'

/**
 * The served problem sentence for a failure, never the transport's own text.
 *
 * An RFC 9457 body carries `detail` and `title`; only those are eligible. A
 * transport fault has no response body, so its message — axios's
 * `Request failed with status code 500` or the platform's network wording —
 * must not reach the operator, and the fixed sentence answers instead.
 */
function readProblemMessage(error: unknown): string {
  if (typeof error !== 'object' || error === null || !('response' in error)) {
    return LOGS_LOAD_FAILED_MESSAGE
  }
  const data = (error as { response?: { data?: unknown } }).response?.data
  if (typeof data !== 'object' || data === null) return LOGS_LOAD_FAILED_MESSAGE
  const detail = (data as { detail?: unknown }).detail
  if (typeof detail === 'string' && detail.length > 0) return detail
  const title = (data as { title?: unknown }).title
  if (typeof title === 'string' && title.length > 0) return title
  return LOGS_LOAD_FAILED_MESSAGE
}

const statusOptions = Object.values(ProcessingStatus)

const columns: GridColDef[] = [
  { field: 'id', headerName: 'ID', width: 100 },
  { field: 'dashboard_name', headerName: 'Dashboard', width: 200 },
  {
    field: 'status',
    headerName: 'Status',
    width: 130,
    renderCell: (params) => {
      const status = params.value as string
      const color = status === 'completed' ? 'success'
        : status === 'failed' ? 'error'
        : 'warning'
      return <Chip label={status} color={color} size="small" />
    },
  },
  { field: 'message', headerName: 'Message', width: 300 },
  { field: 'started_at', headerName: 'Started', width: 180 },
  { field: 'finished_at', headerName: 'Finished', width: 180 },
]

export function LogViewer() {
  const [filters, setFilters] = useState<LogFilters>({})
  const [appliedFilters, setAppliedFilters] = useState<LogFilters>({})

  // The logs key is shared across sessions, so retention is bound to the
  // authenticated revision: a result read under one session is never kept after
  // the session changes.
  const { revision } = useAuthenticatedSessionAuthority()
  const { data: logs, isLoading, error, dataUpdatedAt, refetch } = useQuery({
    queryKey: ['admin', 'logs', appliedFilters],
    queryFn: () => getLogs(appliedFilters),
  })
  const {
    data: retainedLogs,
    isInitialError,
    isStale,
    staleMessage,
  } = useRetainedQueryState({ data: logs, error, dataUpdatedAt }, { boundary: revision })

  const handleApplyFilters = () => {
    setAppliedFilters(filters)
  }

  const handleClearFilters = () => {
    setFilters({})
    setAppliedFilters({})
  }

  const rows = (retainedLogs ?? []).map((log) => ({
    id: log.id.slice(0, 8),
    dashboard_name: log.dashboard_name || 'N/A',
    status: log.status,
    message: log.message || '',
    started_at: formatDate(log.started_at),
    finished_at: formatDate(log.finished_at),
  }))

  // Retry is offered only for a retryable classification: an authoritative
  // refusal (a rejected credential or a withdrawn grant) will refuse again, so
  // the operator is not invited to repeat it.
  const retryable = isInitialError && !isAuthoritativeFailure(error)

  return (
    <Box>
      <LocalizationProvider dateAdapter={AdapterDateFns}>
        <Stack direction="row" spacing={2} sx={{ mb: 3, alignItems: 'center' }}>
          <FormControl size="small" sx={{ minWidth: 200 }}>
            <InputLabel>Dashboard</InputLabel>
            <Select
              value={filters.dashboard_id || ''}
              label="Dashboard"
              onChange={(e) => setFilters({ ...filters, dashboard_id: e.target.value || undefined })}
            >
              <MenuItem value="">All</MenuItem>
              {/* TODO: Load dashboards for filter */}
            </Select>
          </FormControl>

          <FormControl size="small" sx={{ minWidth: 150 }}>
            <InputLabel>Status Filter</InputLabel>
<Select
               value={filters.status_filter || ''}
               label="Status Filter"
               onChange={(e) => {
                 const value = e.target.value
                 setFilters({ ...filters, status_filter: value || undefined })
               }}
             >
              <MenuItem value="">All</MenuItem>
              {statusOptions.map((status) => (
                <MenuItem key={status} value={status}>{status}</MenuItem>
              ))}
            </Select>
          </FormControl>

          <DatePicker
            label="Date From"
            value={filters.date_from ? new Date(filters.date_from) : null}
            onChange={(date) => setFilters({ ...filters, date_from: date ? date.toISOString() : undefined })}
            slotProps={{ textField: { size: 'small' } }}
          />

          <DatePicker
            label="Date To"
            value={filters.date_to ? new Date(filters.date_to) : null}
            onChange={(date) => setFilters({ ...filters, date_to: date ? date.toISOString() : undefined })}
            slotProps={{ textField: { size: 'small' } }}
          />

          <Button variant="contained" onClick={handleApplyFilters}>
            Apply
          </Button>
          <Button onClick={handleClearFilters}>Clear</Button>
        </Stack>
      </LocalizationProvider>

      {isInitialError && (
        <Alert
          severity="error"
          sx={{ mb: 2 }}
          action={
            retryable ? (
              <Button color="inherit" size="small" onClick={() => { void refetch() }}>
                Retry
              </Button>
            ) : undefined
          }
        >
          {readProblemMessage(error)}
        </Alert>
      )}

      {isStale && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          {staleMessage}
        </Alert>
      )}

      <DataGrid
        rows={rows}
        columns={columns}
        loading={isLoading}
        autoHeight
        pageSizeOptions={[10, 25, 50]}
        initialState={{
          pagination: { paginationModel: { pageSize: 10 } },
        }}
      />
    </Box>
  )
}
