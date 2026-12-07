import { axiosInstance } from '../../../shared/api/axiosInstance'
import type { AxiosRequestConfig } from 'axios'
import type { AuthResponse, Token, UserProfile, RegistrationResponse, SuccessResponse } from '../../../shared/types/api.types'
import type { LogoutContext } from '../../../shared/auth/actions'
import {
  AuthSessionSupersededError, getAuthenticatedSessionAuthority, isAuthenticatedSessionCurrent,
  isRevokedSessionCurrent, isTokenExpired, removeToken, subscribeToken,
} from '../../../shared/auth/tokenStore'
import { registerFeatureErrorMessages } from '../../../shared/api/errorSurfaces'
import { registerRefreshHandler } from '../../../shared/api/refreshHandler'
import { authErrorMessages } from '../model/errorMessages'

// The auth feature owns its error wording: register the pure map at this API
// boundary so it is present exactly when the feature loads, never as a global
// side effect. Every request below carries the same scope for the interceptor.
registerFeatureErrorMessages('auth', authErrorMessages)

const WRITER_TIMEOUT_MS = 15_000
const RESERVATION_TIMEOUT_MS = 30_000
const MAX_PENDING_WRITERS = 2

type CookieWriterKind = 'login' | 'refresh' | 'logout'

interface CookieWriter {
  kind: CookieWriterKind
  revision: number
  expiresAt: number
  admissionTimer?: ReturnType<typeof setTimeout>
  controller?: AbortController
  run: (signal: AbortSignal) => Promise<void>
  reject: (error: unknown) => void
}

let activeWriter: CookieWriter | undefined
const pendingWriters: CookieWriter[] = []
let lastLogoutRevision: number | undefined
let sharedRefresh: { revision: number; result: Promise<Token> } | undefined

function writerIsCurrent({ kind, revision }: Pick<CookieWriter, 'kind' | 'revision'>): boolean {
  if (kind === 'logout') return isRevokedSessionCurrent(revision)
  if (kind === 'refresh') return isAuthenticatedSessionCurrent(revision)
  return getAuthenticatedSessionAuthority().revision === revision
}

function rejectPendingWriter(writer: CookieWriter, error: Error): void {
  const index = pendingWriters.indexOf(writer)
  if (index < 0) return
  pendingWriters.splice(index, 1)
  clearTimeout(writer.admissionTimer)
  writer.reject(error)
}

// One credentialed cookie writer in this document. Wait for terminal transport
// handling after abort before releasing its slot to a successor.
function dispatchNextWriter(): void {
  if (activeWriter) return
  const writer = pendingWriters.shift()
  if (!writer) return
  clearTimeout(writer.admissionTimer)
  if (!writerIsCurrent(writer) || Date.now() >= writer.expiresAt) {
    writer.reject(new AuthSessionSupersededError('Cookie writer reservation expired or became stale'))
    dispatchNextWriter()
    return
  }
  activeWriter = writer
  const controller = new AbortController()
  writer.controller = controller
  const deadline = setTimeout(() => controller.abort(), WRITER_TIMEOUT_MS)
  void (async () => {
    try {
      await writer.run(controller.signal)
    } catch (error) {
      writer.reject(error)
    } finally {
      clearTimeout(deadline)
      if (activeWriter === writer) {
        activeWriter = undefined
        dispatchNextWriter()
      }
    }
  })()
}

function reserveWriter<T>(
  kind: CookieWriterKind,
  revision: number,
  send: (signal: AbortSignal) => Promise<T>,
  onAccepted?: (response: T) => void,
): Promise<T> {
  const occupied = activeWriter?.kind === kind && activeWriter.revision === revision
  if (!writerIsCurrent({ kind, revision }) || occupied ||
      pendingWriters.length >= MAX_PENDING_WRITERS || pendingWriters.some((writer) => writer.kind === kind) ||
      (kind === 'refresh' && activeWriter !== undefined)) {
    return Promise.reject(new AuthSessionSupersededError('Cookie writer reservation was refused'))
  }
  return new Promise<T>((resolve, reject) => {
    const writer: CookieWriter = {
      kind, revision, expiresAt: Date.now() + RESERVATION_TIMEOUT_MS, reject,
      run: async (signal) => {
        const response = await send(signal)
        // A successful sign-in publishes authority before releasing this slot.
        writer.controller = undefined
        signal.throwIfAborted()
        if (!writerIsCurrent(writer)) throw new AuthSessionSupersededError()
        onAccepted?.(response)
        resolve(response)
      },
    }
    writer.admissionTimer = setTimeout(() => {
      rejectPendingWriter(writer, new AuthSessionSupersededError('Cookie writer reservation expired'))
    }, RESERVATION_TIMEOUT_MS)
    pendingWriters.push(writer)
    dispatchNextWriter()
  })
}

subscribeToken(() => {
  if (activeWriter && activeWriter.kind !== 'logout' && !writerIsCurrent(activeWriter)) {
    activeWriter.controller?.abort()
  }
  for (const writer of [...pendingWriters]) {
    if (!writerIsCurrent(writer)) rejectPendingWriter(writer, new AuthSessionSupersededError())
  }
})

function writerConfig(authSessionRevision: number, signal: AbortSignal): AxiosRequestConfig {
  return {
    authSessionRevision, signal, timeout: WRITER_TIMEOUT_MS,
    skipAuthRefresh: true, skipErrorToast: true, errorScope: 'auth',
  }
}

/**
 * Sign-in is owned by the inline form: the request opts out of interceptor
 * toasts so a failed attempt renders exactly one problem sentence in
 * `LoginForm`, never a toast plus an alert.
 */
export function login(
  email: string,
  password: string,
  revision = getAuthenticatedSessionAuthority().revision,
  onAccepted?: (response: AuthResponse) => void,
): Promise<AuthResponse> {
  return reserveWriter('login', revision, async (signal) => {
    const response = await axiosInstance.post<AuthResponse>('/auth/login', { email, password }, writerConfig(revision, signal))
    return response.data
  }, onAccepted)
}

export function refreshToken(revision = getAuthenticatedSessionAuthority().revision): Promise<Token> {
  if (!isAuthenticatedSessionCurrent(revision)) return Promise.reject(new AuthSessionSupersededError())
  if (sharedRefresh?.revision === revision) return sharedRefresh.result
  const result = reserveWriter('refresh', revision, async (signal) => {
    const response = await axiosInstance.post<Token>('/auth/refresh', undefined, writerConfig(revision, signal))
    return response.data
  })
  const owner = { revision, result }
  sharedRefresh = owner
  const release = () => { if (sharedRefresh === owner) sharedRefresh = undefined }
  void result.then(release, release)
  return result
}

/**
 * Registration is owned by the inline form: the request opts out of interceptor
 * toasts so a refused registration renders exactly one problem sentence in
 * `RegisterForm`, never a toast plus an inline alert.
 */
export async function registerRequest(email: string): Promise<RegistrationResponse> {
  const response = await axiosInstance.post<RegistrationResponse>(
    '/auth/register-request', { email }, { errorScope: 'auth', skipErrorToast: true },
  )
  return response.data
}

/**
 * Identity reads are owned by the shared identity surface: the request opts out
 * of interceptor toasts so a transient outage renders exactly one local
 * recovery message instead of a generic notification.
 */
export async function getProfile(revision = getAuthenticatedSessionAuthority().revision, signal?: AbortSignal): Promise<UserProfile> {
  const response = await axiosInstance.get<UserProfile>('/auth/me', {
    authSessionRevision: revision, signal, errorScope: 'auth', skipErrorToast: true,
  })
  return response.data
}

export function logout({ accessToken, revision }: LogoutContext): Promise<SuccessResponse> {
  if (!isRevokedSessionCurrent(revision) || revision === lastLogoutRevision || !accessToken || isTokenExpired(accessToken)) {
    return Promise.reject(new AuthSessionSupersededError('Remote logout requires its live captured credential'))
  }
  lastLogoutRevision = revision
  return reserveWriter('logout', revision, async (signal) => {
    const response = await axiosInstance.post<SuccessResponse>('/auth/logout', undefined, {
      ...writerConfig(revision, signal), preserveLogoutAuthorization: true,
      headers: { Authorization: `Bearer ${accessToken}` },
    })
    return response.data
  })
}

export function logoutClient(revision: number): void {
  if (isRevokedSessionCurrent(revision)) removeToken()
}

// Register the refresh handler to break circular dependency
// This must happen after refreshToken is defined
registerRefreshHandler(refreshToken)
