import { useCallback, useEffect } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import type { AuthResponse, UserProfile } from '../../../shared/types/api.types'
import {
  login as apiLogin,
  registerRequest as apiRegisterRequest,
  getProfile as apiGetProfile,
  logout as apiLogout,
  logoutClient,
  refreshToken as apiRefreshToken,
} from '../api/authApi'
import {
  AuthSessionSupersededError, beginAuthenticatedSession, getAuthenticatedSessionAuthority,
  getToken, isAuthenticatedSessionCurrent, removeToken, setToken, useAuthToken,
} from '../../../shared/auth/tokenStore'
import {
  authIdentityQueryKey,
  registerIdentityLoader,
  useAuthIdentity,
} from '../../../shared/auth/identity'
import { registerLogoutHandler, logout as performLogout } from '../../../shared/auth/actions'
import { classifyIdentityFailure, IdentityFailureKind } from '../../../shared/auth/identityFailure'

/**
 * Fetch the signed-in profile for the shared identity cache.
 *
 * With no access token, a silent refresh is attempted first so a reload with a
 * live refresh cookie restores the session. Failures are rethrown untouched:
 * the shared identity surface classifies them, so a transient outage keeps the
 * session authority and a credential rejection ends only the current session.
 */
async function loadIdentity(revision: number, signal: AbortSignal): Promise<UserProfile> {
  const requireCurrent = () => {
    signal.throwIfAborted()
    if (!isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
  }
  requireCurrent()
  const token = getToken()
  if (!token) {
    const refreshed = await apiRefreshToken(revision)
    requireCurrent()
    setToken(refreshed.access_token)
  }
  const profile = await apiGetProfile(revision, signal)
  requireCurrent()
  return profile
}

// Register once at module load. The shared layer reads identity through the
// registered loader; the auth feature never has to be imported by `shared/`.
// Terminal-vs-transient handling lives in that shared surface, so the loader
// stays free of credential decisions.
registerIdentityLoader(loadIdentity)

registerLogoutHandler(async (context) => {
  try {
    await apiLogout(context)
  } catch {
    // Local revocation is already effective. Remote cleanup may be uncertain.
  } finally {
    logoutClient(context.revision)
  }
})

export function useAuth() {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { user, isLoading, bootFailure, retry } = useAuthIdentity()
  const accessToken = useAuthToken()

  // Security: a forced password change (admin reset) must land on the change
  // form. The redirect watches the single cached identity, so it fires once per
  // identity state rather than once per mounted component.
  useEffect(() => {
    if (user?.force_password_change) {
      void navigate('/profile/change-password?force=true')
    }
  }, [user?.force_password_change, navigate])

  const setIdentity = useCallback(
    (revision: number, profile: UserProfile | null) => {
      if (isAuthenticatedSessionCurrent(revision)) {
        queryClient.setQueryData(authIdentityQueryKey(revision), profile)
      }
    },
    [queryClient],
  )

  const getProfile = useCallback(async () => {
    const { revision } = getAuthenticatedSessionAuthority()
    try {
      const profile = await apiGetProfile(revision)
      if (!isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
      setIdentity(revision, profile)
    } catch (error) {
      // Only an authoritative credential rejection ends the session. A
      // transient fault keeps the current identity so the caller can retry.
      if (classifyIdentityFailure(error) === IdentityFailureKind.TERMINAL &&
          isAuthenticatedSessionCurrent(revision)) {
        removeToken()
        setIdentity(revision, null)
      }
      throw error
    }
  }, [setIdentity])

  const login = useCallback(
    async (email: string, password: string): Promise<AuthResponse> => {
      const { revision } = getAuthenticatedSessionAuthority()
      try {
        return await apiLogin(email, password, revision, (response) => {
          if (getAuthenticatedSessionAuthority().revision !== revision) throw new AuthSessionSupersededError()
          const acceptedRevision = beginAuthenticatedSession(response.access_token, (nextRevision) => {
            setIdentity(nextRevision, response.user)
          })
          if (!isAuthenticatedSessionCurrent(acceptedRevision)) throw new AuthSessionSupersededError()
          queryClient.removeQueries({ queryKey: authIdentityQueryKey(revision), exact: true })
        })
      } catch (error) {
        if (isAuthenticatedSessionCurrent(revision) && !(error instanceof AuthSessionSupersededError)) {
          removeToken()
          setIdentity(revision, null)
        }
        throw error
      }
    },
    [queryClient, setIdentity],
  )

  const registerRequest = useCallback(async (email: string) => {
    await apiRegisterRequest(email)
  }, [])

  const logout = useCallback(() => {
    const { revision } = getAuthenticatedSessionAuthority()
    const completion = performLogout()
    queryClient.removeQueries({ queryKey: authIdentityQueryKey(revision), exact: true })
    return completion
  }, [queryClient])

  return {
    user,
    accessToken,
    isLoading,
    bootFailure,
    retry,
    login,
    logout,
    registerRequest,
    getProfile,
  }
}
