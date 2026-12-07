import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Box, Typography, Button, Alert, Dialog, DialogTitle, DialogContent, DialogContentText, DialogActions } from '@mui/material'
import { useQuery } from '@tanstack/react-query'
import { getProfile, deleteAccount } from '../api/userApi'
import { useAuth } from '../../auth/model/useAuth'
import { toast } from 'react-hot-toast'
import {
  getAuthenticatedSessionAuthority, isAuthenticatedSessionCurrent, isRevokedSessionCurrent, useAuthenticatedSessionAuthority,
} from '../../../shared/auth/tokenStore'
import { useRetainedQueryState } from '../../../shared/hooks/useRetainedQueryState'

// getProfile is re-exported from authApi.ts to maintain backwards compatibility

export function UserProfile() {
  const navigate = useNavigate()
  const { logout } = useAuth()
  const { revision: activeRevision, revoked } = useAuthenticatedSessionAuthority()
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const { data, isLoading, error, dataUpdatedAt, refetch } = useQuery({
    queryKey: ['profile', activeRevision],
    queryFn: ({ signal }) => getProfile(activeRevision, signal),
    enabled: !revoked,
  })
  // A revoked session must not keep showing the previous profile: retention is
  // disabled outright, and the session boundary gates every retained read.
  const { data: profile, isInitialError, isStale, staleMessage } = useRetainedQueryState(
    { data, error, dataUpdatedAt },
    { retain: !revoked, boundary: activeRevision },
  )

  const handleDeleteClick = () => {
    setDeleteDialogOpen(true)
  }

  const handleDeleteCancel = () => {
    setDeleteDialogOpen(false)
    setDeleteError(null)
  }

  const handleDeleteConfirm = async () => {
    const { revision, revoked } = getAuthenticatedSessionAuthority()
    if (revoked) return
    try {
      setDeleteError(null)
      await deleteAccount(revision)
      if (!isAuthenticatedSessionCurrent(revision)) return
      toast.success('Account deleted successfully')
      setDeleteDialogOpen(false)
      const revokedRevision = await logout()
      if (isRevokedSessionCurrent(revokedRevision)) void navigate('/login')
    } catch (err) {
      if (!isAuthenticatedSessionCurrent(revision)) return
      const message = err instanceof Error ? err.message : 'Failed to delete account'
      setDeleteError(message)
      toast.error(message)
    } finally {
      if (isAuthenticatedSessionCurrent(revision)) setDeleteDialogOpen(false)
    }
  }

  if (isLoading) {
    return (
      <Box sx={{ p: 3 }}>
        <Typography>Loading...</Typography>
      </Box>
    )
  }

  if (isInitialError) {
    return (
      <Box sx={{ p: 3 }}>
        <Alert
          severity="error"
          action={
            <Button color="inherit" size="small" onClick={() => { void refetch() }}>
              Retry
            </Button>
          }
        >
          Failed to load profile
        </Alert>
      </Box>
    )
  }

  const isAdmin = profile?.role === 'admin'

  return (
    <Box sx={{ p: 3, maxWidth: 600 }}>
      <Typography variant="h4" gutterBottom>
        User Profile
      </Typography>

      {isStale && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          {staleMessage}
        </Alert>
      )}

      <Box sx={{ mb: 3 }}>
        <Typography variant="subtitle2" color="text.secondary">
          Email
        </Typography>
        <Typography variant="body1" sx={{ p: 1, bgcolor: 'grey.100', borderRadius: 1 }}>
          {profile?.email}
        </Typography>
      </Box>

      <Box sx={{ mb: 3 }}>
        <Typography variant="subtitle2" color="text.secondary">
          Display Name
        </Typography>
        <Typography variant="body1" sx={{ p: 1, bgcolor: 'grey.100', borderRadius: 1 }}>
          {profile?.display_name}
        </Typography>
      </Box>

      <Box sx={{ mb: 3 }}>
        <Typography variant="subtitle2" color="text.secondary">
          Global Role
        </Typography>
        <Typography variant="body1" sx={{ p: 1, bgcolor: 'grey.100', borderRadius: 1 }}>
          {profile?.role}
        </Typography>
      </Box>

      <Box sx={{ mt: 4 }}>
        <Button
          variant="outlined"
          onClick={() => void navigate('/profile/change-password')}
        >
          Change Password
        </Button>
      </Box>

      {!isAdmin && (
        <Box sx={{ mt: 4 }}>
          {deleteError && (
            <Alert severity="error" sx={{ mb: 2 }}>
              {deleteError}
            </Alert>
          )}
          <Button
            variant="contained"
            color="error"
            onClick={handleDeleteClick}
          >
            Delete Account
          </Button>
        </Box>
      )}

      <Dialog
        open={deleteDialogOpen}
        onClose={handleDeleteCancel}
      >
        <DialogTitle>Confirm Account Deletion</DialogTitle>
        <DialogContent>
          <DialogContentText>
            Are you sure you want to delete your account? This action cannot be undone.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={handleDeleteCancel}>Cancel</Button>
          <Button onClick={() => void handleDeleteConfirm()} color="error" autoFocus>
            Delete
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}
