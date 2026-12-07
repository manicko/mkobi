import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'
import { toast } from 'react-hot-toast'
import {
  AuthSessionSupersededError, getAuthenticatedSessionAuthority, getTokenWithExpirationCheck,
  isAuthenticatedSessionCurrent, isTokenExpired, removeToken, setToken,
} from '../auth/tokenStore'
import { getRefreshHandler } from './refreshHandler'
import { extractApiError } from './errorHandler'
import { getErrorMessage } from './errorMessages'
import { getFeatureErrorMessage, SESSION_EXPIRED_MESSAGE } from './errorSurfaces'
import { classifyIdentityFailure, IdentityFailureKind } from '../auth/identityFailure'
import { getApiBaseUrl } from '../config/env'
import './axiosRequestConfig'

const apiBaseUrl = getApiBaseUrl()

export const axiosInstance = axios.create({
  baseURL: apiBaseUrl,
  withCredentials: true,
  headers: { 'Content-Type': 'application/json' },
  maxRedirects: 0,
})

function isExactPost(config: InternalAxiosRequestConfig | undefined, path: string): boolean {
  return config?.method === 'post' && config.url === path && config.baseURL === apiBaseUrl
}

axiosInstance.interceptors.request.use(
  (config) => {
    const authority = getAuthenticatedSessionAuthority()
    const capturedRevision = config.authSessionRevision
    const revision = capturedRevision ?? authority.revision
    config.authSessionRevision = revision
    if (revision !== authority.revision) throw new AuthSessionSupersededError()

    const login = isExactPost(config, '/auth/login')
    const registration = isExactPost(config, '/auth/register-request')
    const anonymousReport = isExactPost(config, '/client-errors')
    if (config.preserveLogoutAuthorization) {
      const header = config.headers.get('Authorization')
      const bearer = typeof header === 'string' && header.startsWith('Bearer ') ? header.slice(7) : null
      if (!isExactPost(config, '/auth/logout') || !authority.revoked || capturedRevision === undefined ||
          !config.skipAuthRefresh || !config.skipErrorToast || !bearer || isTokenExpired(bearer)) {
        throw new AuthSessionSupersededError('Logout requires its captured session credential')
      }
      return config
    }
    if (authority.revoked && !login && !registration && !anonymousReport) {
      throw new AuthSessionSupersededError()
    }
    if (anonymousReport || authority.revoked || login) {
      config.headers.delete('Authorization')
      return config
    }

    const token = getTokenWithExpirationCheck()
    if (!isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
    if (token) config.headers.set('Authorization', `Bearer ${token}`)
    else config.headers.delete('Authorization')
    return config
  },
  (error: unknown) => { throw error },
  { synchronous: true },
)

interface RefreshOwner {
  revision: number
  result: Promise<void>
}

let refreshOwner: RefreshOwner | undefined

/** Share a refresh only with requests that captured the same authority. */
function refreshAccess(revision: number): Promise<void> {
  if (refreshOwner?.revision === revision) return refreshOwner.result
  const result = (async () => {
    try {
      if (!isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
      const handler = getRefreshHandler()
      if (!handler) throw new Error('Refresh handler not registered')
      const token = await handler()
      if (!isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
      setToken(token.access_token)
    } catch (error) {
      // Only an authoritative credential rejection ends the session. A
      // transport fault, throttling or an unavailable dependency keeps the
      // credential so the caller can retry the same session in place.
      if (classifyIdentityFailure(error) === IdentityFailureKind.TERMINAL &&
          isAuthenticatedSessionCurrent(revision)) {
        removeToken()
        if (isAuthenticatedSessionCurrent(revision)) {
          toast.error(SESSION_EXPIRED_MESSAGE)
          window.location.href = '/login'
        }
      }
      throw error
    }
  })()
  const owner = { revision, result }
  refreshOwner = owner
  const release = () => { if (refreshOwner === owner) refreshOwner = undefined }
  void result.then(release, release)
  return result
}

axiosInstance.interceptors.response.use(
  (response) => {
    if (response.config.authSessionRevision !== getAuthenticatedSessionAuthority().revision) {
      throw new AuthSessionSupersededError()
    }
    return response
  },
  async (error: AxiosError) => {
    const status = error.response?.status
    const config = error.config
    const revision = config?.authSessionRevision
    if (status === 401) {
      if (config?.skipAuthRefresh || config?.authRefreshAttempted ||
          isExactPost(config, '/auth/login') || isExactPost(config, '/auth/refresh') ||
          isExactPost(config, '/auth/logout') || isExactPost(config, '/auth/register-request') ||
          isExactPost(config, '/client-errors')) {
        throw error
      }
      if (!config || revision === undefined || !isAuthenticatedSessionCurrent(revision)) throw error
      await refreshAccess(revision)
      if (!isAuthenticatedSessionCurrent(revision)) throw new AuthSessionSupersededError()
      config.authRefreshAttempted = true
      return axiosInstance(config)
    }

    // Late errors must not publish a toast under another session.
    if (revision !== undefined && revision !== getAuthenticatedSessionAuthority().revision) throw error
    if (status && status !== 429 && !config?.skipErrorToast && !isExactPost(config, '/auth/login')) {
      const { code, message } = extractApiError(error)
      const localizedMessage = getFeatureErrorMessage(code, config?.errorScope) ?? getErrorMessage(code)
      toast.error(message ? `${localizedMessage}: ${message}` : localizedMessage)
    }
    throw error
  },
)

export default axiosInstance
