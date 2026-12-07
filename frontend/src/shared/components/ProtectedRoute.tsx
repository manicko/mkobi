import { Navigate, useLocation } from 'react-router-dom'
import { Alert, Box, Button, CircularProgress } from '@mui/material'
import { useAuthIdentity } from '../auth/identity'
import { useAuthToken } from '../auth/tokenStore'

interface ProtectedRouteProps {
  children: React.ReactNode
}

/** The local recovery surface owns the copy for an unverifiable boot. */
const IDENTITY_UNAVAILABLE_MESSAGE =
  'Your session could not be verified. Check your connection and try again.'
const IDENTITY_RETRY_LABEL = 'Try again'

export function ProtectedRoute({ children }: ProtectedRouteProps) {
  const { isLoading, bootFailure, retry } = useAuthIdentity()
  const accessToken = useAuthToken()
  const location = useLocation()

  if (isLoading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '100vh' }}>
        <CircularProgress />
      </Box>
    )
  }

  // A recoverable identity fault is neither signed in nor signed out: offering a
  // retry keeps a transient outage from redirecting the visitor to the login
  // page. This also covers a reload whose refresh cookie is still being checked.
  if (bootFailure) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '100vh', p: 2 }}>
        <Alert
          severity="warning"
          action={
            <Button color="inherit" size="small" onClick={retry}>
              {IDENTITY_RETRY_LABEL}
            </Button>
          }
        >
          {IDENTITY_UNAVAILABLE_MESSAGE}
        </Alert>
      </Box>
    )
  }

  if (!accessToken) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  return <>{children}</>
}
