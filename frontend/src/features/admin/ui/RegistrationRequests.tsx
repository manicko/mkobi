import { useState, useMemo, useCallback } from 'react'
import { DataGrid, GridActionsCellItem, type GridRenderCellParams } from '@mui/x-data-grid'
import type { GridColDef } from '@mui/x-data-grid'
import { Box, Chip, Dialog, DialogTitle, DialogContent, DialogContentText, DialogActions, Button, Typography } from '@mui/material'
// Deep imports, not the `@mui/icons-material` barrel: the barrel resolves every
// icon module and costs ~100 s of test-module graph in this environment.
import ApproveIcon from '@mui/icons-material/Check'
import RejectIcon from '@mui/icons-material/Close'
import { getRegistrationRequests, approveRequest, rejectRequest, retrieveTempPassword, adminUsersQueryKey } from '../api/adminApi'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { ConfirmDialog } from '../../../shared/components/ConfirmDialog'
import { ResetPasswordResultDialog } from './ResetPasswordResultDialog'
import { formatDate } from '../../../shared/utils/formatDate'
import { toast } from 'react-hot-toast'
import type { RegistrationRequestItem } from '../../../shared/types/api.types'

/** The registration-request list: one key for the query and both decisions. */
const REGISTRATION_REQUESTS_QUERY_KEY = ['admin', 'registration-requests'] as const

interface RetrievePasswordDialogProps {
  open: boolean
  retrievalToken: string
  userEmail: string
  onClose: () => void
  onPasswordRetrieved: (tempPassword: string, userEmail: string) => void
}

function RetrievePasswordDialog({
  open,
  retrievalToken,
  userEmail,
  onClose,
  onPasswordRetrieved,
}: RetrievePasswordDialogProps) {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(false)

  const handleRetrieve = async () => {
    setLoading(true)
    setError(false)
    try {
      const data = await retrieveTempPassword(retrievalToken)
      onPasswordRetrieved(data.temp_password, userEmail)
    } catch {
      // This dialog stays open, so its inline text is the one message for the
      // failure; the request opted out of the interceptor toast.
      setError(true)
    } finally {
      setLoading(false)
    }
  }

  return (
    <Dialog open={open} onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Retrieve Password</DialogTitle>
      <DialogContent>
        <DialogContentText>
          Click "Show Password" to retrieve the temporary password for {userEmail}. This can only
          be done once.
        </DialogContentText>
        {error && (
          <DialogContentText color="error" sx={{ mt: 2 }}>
            Password expired or already retrieved.
          </DialogContentText>
        )}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button onClick={() => { void handleRetrieve() }} variant="contained" disabled={loading}>
          {loading ? 'Retrieving...' : 'Show Password'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

export function RegistrationRequests() {
  const [selectedRequest, setSelectedRequest] = useState<RegistrationRequestItem | null>(null)
  const [actionType, setActionType] = useState<'approve' | 'reject'>('approve')
  const [confirmDialogOpen, setConfirmDialogOpen] = useState(false)

  const [pendingRetrievalToken, setPendingRetrievalToken] = useState<string | null>(null)
  const [approvedEmail, setApprovedEmail] = useState<string>('')
  const [showPasswordMode, setShowPasswordMode] = useState(false)

  const [tempPassword, setTempPassword] = useState<string | null>(null)
  const [tempPasswordEmail, setTempPasswordEmail] = useState<string | null>(null)

  const queryClient = useQueryClient()

  const { data: requests = [], isLoading } = useQuery({
    queryKey: REGISTRATION_REQUESTS_QUERY_KEY,
    queryFn: getRegistrationRequests,
    refetchOnMount: 'always',
  })

  const approveMutation = useMutation({
    mutationFn: approveRequest,
    onSuccess: (data) => {
      // An approval creates a user: the request list loses its pending row and
      // an already-open user list must show the new account.
      void queryClient.invalidateQueries({ queryKey: REGISTRATION_REQUESTS_QUERY_KEY })
      void queryClient.invalidateQueries({ queryKey: adminUsersQueryKey })
      setPendingRetrievalToken(data.retrieval_token)
      setApprovedEmail(selectedRequest?.email ?? '')
      setShowPasswordMode(true)
      setConfirmDialogOpen(false)
      toast.success('Request approved successfully')
    },
    onError: () => {
      toast.error('Failed to approve request')
    },
  })

  const rejectMutation = useMutation({
    mutationFn: rejectRequest,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: REGISTRATION_REQUESTS_QUERY_KEY })
      setConfirmDialogOpen(false)
      toast.success('Request rejected successfully')
    },
    onError: () => {
      toast.error('Failed to reject request')
    },
  })

  const handleApprove = useCallback((row: RegistrationRequestItem) => {
    setSelectedRequest(row)
    setActionType('approve')
    setConfirmDialogOpen(true)
  }, [])

  const handleReject = useCallback((row: RegistrationRequestItem) => {
    setSelectedRequest(row)
    setActionType('reject')
    setConfirmDialogOpen(true)
  }, [])

  const handlePasswordRetrieved = useCallback(
    (password: string, email: string) => {
      setTempPassword(password)
      setTempPasswordEmail(email)
    },
    [],
  )

  const columns: GridColDef[] = useMemo(
    () => [
      { field: 'email', headerName: 'Email', width: 250 },
      {
        field: 'status',
        headerName: 'Status',
        width: 130,
        renderCell: (params) => {
          const status = params.value as string
          const color = status === 'approved' ? 'success' : status === 'rejected' ? 'error' : 'warning'
          return <Chip label={status} color={color} size="small" />
        },
      },
      { field: 'created_at', headerName: 'Created', width: 180 },
      {
        field: 'actions',
        headerName: 'Actions',
        width: 150,
        sortable: false,
        filterable: false,
        renderCell: ({ row }: GridRenderCellParams<RegistrationRequestItem>) => (
          <>
            {row.status === 'pending' && (
              <>
                <GridActionsCellItem
                  icon={<ApproveIcon />}
                  label="Approve"
                  onClick={() => handleApprove(row)}
                />
                <GridActionsCellItem
                  icon={<RejectIcon />}
                  label="Reject"
                  onClick={() => handleReject(row)}
                />
              </>
            )}
          </>
        ),
      },
    ],
    [handleApprove, handleReject],
  )

  const rows = requests.map((req) => ({
    id: req.id,
    email: req.email,
    status: req.status,
    created_at: formatDate(req.created_at),
  }))

  function NoRegistrationRequestsOverlay() {
    return (
      <Typography sx={{ p: 3, textAlign: 'center', color: 'text.secondary' }}>
        No pending registration requests
      </Typography>
    )
  }

  return (
    <Box>
      <DataGrid
        rows={rows}
        columns={columns}
        loading={isLoading}
        autoHeight
        pageSizeOptions={[10, 25, 50]}
        initialState={{
          pagination: { paginationModel: { pageSize: 25 } },
        }}
        slots={{ noRowsOverlay: NoRegistrationRequestsOverlay }}
      />

      <ConfirmDialog
        open={confirmDialogOpen}
        title={`${actionType === 'approve' ? 'Approve' : 'Reject'} Registration Request`}
        message={`Are you sure you want to ${actionType} the request for ${selectedRequest?.email}?`}
        onConfirm={() => {
          if (selectedRequest) {
            if (actionType === 'approve') {
              approveMutation.mutate(selectedRequest.id)
            } else {
              rejectMutation.mutate(selectedRequest.id)
            }
          }
        }}
        onCancel={() => setConfirmDialogOpen(false)}
        loading={approveMutation.isPending || rejectMutation.isPending}
        confirmLabel={actionType === 'approve' ? 'Approve' : 'Reject'}
      />

      <RetrievePasswordDialog
        open={showPasswordMode}
        retrievalToken={pendingRetrievalToken ?? ''}
        userEmail={approvedEmail}
        onClose={() => {
          setShowPasswordMode(false)
          setPendingRetrievalToken(null)
        }}
        onPasswordRetrieved={handlePasswordRetrieved}
      />

      <ResetPasswordResultDialog
        open={tempPassword !== null}
        tempPassword={tempPassword ?? ''}
        userEmail={tempPasswordEmail ?? ''}
        onClose={() => {
          setTempPassword(null)
          setTempPasswordEmail(null)
          setShowPasswordMode(false)
        }}
      />
    </Box>
  )
}