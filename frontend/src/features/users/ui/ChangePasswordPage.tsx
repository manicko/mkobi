import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Box, Button, TextField, Typography, Alert } from '@mui/material'
import { useState } from 'react'
import { changePasswordSchema, type ChangePasswordFormData } from '../../../shared/types/formSchemas'
import { changePassword } from '../api/userApi'
import { revokeLocalAuthenticatedSession } from '../../../shared/auth/actions'
import {
  getAuthenticatedSessionAuthority, isAuthenticatedSessionCurrent, isRevokedSessionCurrent, useAuthenticatedSessionAuthority,
} from '../../../shared/auth/tokenStore'
import { toast } from 'react-hot-toast'

/**
 * The single success sentence for a completed password change.
 *
 * It carries the sign-in instruction, so it is also the only success
 * notification the page raises: the session is revoked and the page navigates
 * to /login, and one message must explain both.
 */
const SIGN_IN_AGAIN_MESSAGE =
  'Password changed successfully. Please sign in again with your new password.'

export function ChangePasswordPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const isForceMode = searchParams.get('force') === 'true'
  const [error, setError] = useState<string | null>(null)
  const [submittingRevision, setSubmittingRevision] = useState<number | null>(null)
  const { revision: activeRevision } = useAuthenticatedSessionAuthority()
  const isSubmitting = submittingRevision === activeRevision

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ChangePasswordFormData>({
    resolver: zodResolver(changePasswordSchema),
  })

  const onFormSubmit = async (data: ChangePasswordFormData) => {
    const { revision, revoked } = getAuthenticatedSessionAuthority()
    if (revoked) return
    try {
      setError(null)
      setSubmittingRevision(revision)
      await changePassword(data, revision)
      if (!isAuthenticatedSessionCurrent(revision)) return
      // The password change already invalidated the server session.
      const revokedRevision = revokeLocalAuthenticatedSession()
      if (!isRevokedSessionCurrent(revokedRevision)) return
      // Exactly one success message, and it carries the sign-in instruction.
      // The page leaves for /login at once, so a single toast is the surface
      // that can describe both the outcome and the next step.
      toast.success(SIGN_IN_AGAIN_MESSAGE)
      void navigate('/login')
    } catch (err) {
      if (!isAuthenticatedSessionCurrent(revision)) return
      // One inline failure owns the error. The request opted out of the
      // interceptor toast, so no second surface repeats the same occurrence.
      setError(err instanceof Error ? err.message : 'Failed to change password')
    } finally {
      if (isAuthenticatedSessionCurrent(revision)) setSubmittingRevision(null)
    }
  }

  const handleCancel = () => {
    void navigate('/profile')
  }

  return (
    <Box sx={{ p: 3, maxWidth: 400, mx: 'auto' }}>
      <Typography variant="h4" component="h1" gutterBottom>
        Change Password
      </Typography>

      {isForceMode && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Password change is required. Please set a new password to continue.
        </Alert>
      )}

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      <Box component="form" onSubmit={(e) => void handleSubmit(onFormSubmit)(e)}>
        <TextField
          label="Current Password"
          type="password"
          fullWidth
          margin="normal"
          {...register('current_password')}
          error={!!errors.current_password}
          helperText={errors.current_password?.message}
        />

        <TextField
          label="New Password"
          type="password"
          fullWidth
          margin="normal"
          {...register('new_password')}
          error={!!errors.new_password}
          helperText={errors.new_password?.message}
        />

        <TextField
          label="Confirm New Password"
          type="password"
          fullWidth
          margin="normal"
          {...register('confirm_password')}
          error={!!errors.confirm_password}
          helperText={errors.confirm_password?.message}
        />

        <Box sx={{ display: 'flex', gap: 2, mt: 3 }}>
          <Button
            variant="contained"
            type="submit"
            disabled={isSubmitting}
          >
            {isSubmitting ? 'Changing...' : 'Change Password'}
          </Button>
          <Button
            variant="outlined"
            onClick={handleCancel}
            disabled={isSubmitting || isForceMode}
          >
            Cancel
          </Button>
        </Box>
      </Box>
    </Box>
  )
}
