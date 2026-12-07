import { useForm, useWatch } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { useNavigate, Navigate, Link } from 'react-router-dom'
import { Box, Button, TextField, Typography, Alert } from '@mui/material'
import { useState, useEffect } from 'react'
import { loginSchema, type LoginFormData } from '../../../shared/types/formSchemas'
import { extractApiError, type ErrorExtractionResult } from '../../../shared/api/errorHandler'
import { DEFAULT_ERROR_MESSAGE } from '../../../shared/api/errorMessages'
import { ErrorCode } from '../../../shared/types/enums'
import { authErrorMessages } from '../model/errorMessages'
import { useAuth } from '../model/useAuth'

/**
 * The login failure states that own distinct inline copy. A server code and an
 * HTTP status both identify them, so the form never depends on one signal alone.
 */
type LoginFailureKind = 'invalid-credentials' | 'throttled' | 'unavailable'

const UNAVAILABLE_STATUS_MIN = 500
const MAX_SERVER_DETAIL_LENGTH = 200
const CODE_ECHO_PATTERN = /^[A-Z][A-Z0-9_]*$/
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i
const STACK_TRACE_PATTERN = /(?:\bat\s+\S+\s*\(|Traceback|File "[^"]+", line \d+)/

/**
 * Last-resort copy per failure state. The auth map owns the credential and
 * throttle wording; only an unavailable service needs a sentence of its own
 * because the auth feature claims no code for it.
 */
const LOGIN_FAILURE_MESSAGES: Readonly<Record<LoginFailureKind, string>> = {
  'invalid-credentials': authErrorMessages[ErrorCode.AUTHENTICATION_FAILED] ?? 'Invalid email or password',
  throttled: authErrorMessages[ErrorCode.RATE_LIMIT_EXCEEDED] ?? 'Too many login attempts. Please try again later.',
  unavailable: 'Sign-in is temporarily unavailable. Please try again shortly.',
}

/** The served problem document, if this error carried one. */
function readResponseBody(error: unknown): Record<string, unknown> | undefined {
  if (typeof error !== 'object' || error === null || !('response' in error)) {
    return undefined
  }
  const response = (error as { response?: { data?: unknown } }).response
  const data = response?.data
  return typeof data === 'object' && data !== null ? (data as Record<string, unknown>) : undefined
}

/** The HTTP status the server answered with, if any. */
function readResponseStatus(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null || !('response' in error)) {
    return undefined
  }
  const response = (error as { response?: { status?: unknown } }).response
  return typeof response?.status === 'number' ? response.status : undefined
}

/**
 * The served problem text. When the body is a problem document the extractor
 * already composed the human-readable message from `detail`, `title` or the
 * validation fields; otherwise only an explicit string member is accepted. A
 * non-object body (proxy HTML) never becomes a message.
 */
function readServerDetail(error: unknown, extracted: ErrorExtractionResult): string | undefined {
  const body = readResponseBody(error)
  if (!body) return undefined
  if ('code' in body || 'errors' in body) return extracted.message
  if (typeof body.detail === 'string') return body.detail
  if (typeof body.title === 'string') return body.title
  return undefined
}

/**
 * A detail is usable only when a human can read it as guidance: non-empty,
 * bounded, not a raw code echo, not an internal identifier and not a stack
 * trace or raw body dump.
 */
function usableServerDetail(detail: string | undefined, code: ErrorCode): string | undefined {
  const text = detail?.trim()
  if (!text || text.length > MAX_SERVER_DETAIL_LENGTH) return undefined
  if (text === code || CODE_ECHO_PATTERN.test(text) || UUID_PATTERN.test(text)) return undefined
  if (text === DEFAULT_ERROR_MESSAGE || STACK_TRACE_PATTERN.test(text) || text.includes('\n')) return undefined
  return text
}

/** Which of the three states a failed login belongs to. */
function classifyLoginFailure(status: number | undefined, code: ErrorCode): LoginFailureKind {
  if (status === 429 || code === ErrorCode.RATE_LIMIT_EXCEEDED) return 'throttled'
  if (status === undefined || status >= UNAVAILABLE_STATUS_MIN || code === ErrorCode.SERVICE_UNAVAILABLE) {
    return 'unavailable'
  }
  return 'invalid-credentials'
}

/**
 * Resolve the single inline sentence for a failed login from the server
 * contract: the auth map for a known code, then a usable served detail, then
 * the copy the failure state owns.
 */
function describeLoginFailure(error: unknown): string {
  const extracted = extractApiError(error)
  const kind = classifyLoginFailure(readResponseStatus(error), extracted.code)
  return (
    authErrorMessages[extracted.code] ??
    usableServerDetail(readServerDetail(error, extracted), extracted.code) ??
    LOGIN_FAILURE_MESSAGES[kind]
  )
}

export function LoginForm() {
  const navigate = useNavigate()
  const { login, accessToken } = useAuth()
  const [error, setError] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const {
    control,
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<LoginFormData>({
    resolver: zodResolver(loginSchema),
  })

  // Clear error when user modifies form fields
  const watchedFields = useWatch({ control })
  useEffect(() => {
    if (error) {
      // Use setTimeout to defer state update outside of effect
      setTimeout(() => setError(null), 0)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [watchedFields.email, watchedFields.password])

  const onSubmit = async (data: LoginFormData) => {
    try {
      setError(null)
      setIsSubmitting(true)
      const response = await login(data.email, data.password)
      if (response.user.force_password_change) {
        void navigate('/profile/change-password?force=true')
      } else {
        void navigate('/dashboards')
      }
    } catch (err: unknown) {
      setError(describeLoginFailure(err))
    } finally {
      setIsSubmitting(false)
    }
  }

  // Redirect authenticated users away from login page
  // Check after hooks to comply with React rules of hooks
  // If accessToken exists, user is authenticated
  if (accessToken) {
    return <Navigate to="/dashboards" replace />
  }

  return (
    <Box component="form" onSubmit={(e) => void handleSubmit(onSubmit)(e)} sx={{ maxWidth: 400, mx: 'auto', mt: 4, p: 3 }}>
      <Typography variant="h4" component="h1" gutterBottom>
        Login
      </Typography>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      <TextField
        label="Email"
        fullWidth
        margin="normal"
        {...register('email')}
        error={!!errors.email}
        helperText={errors.email?.message}
      />

      <TextField
        label="Password"
        type="password"
        fullWidth
        margin="normal"
        {...register('password')}
        error={!!errors.password}
        helperText={errors.password?.message}
      />

      <Button type="submit" variant="contained" fullWidth sx={{ mt: 2 }} disabled={isSubmitting}>
        {isSubmitting ? 'Loading...' : 'Login'}
      </Button>

      <Typography sx={{ mt: 2, textAlign: 'center' }}>
        {"Don't have an account? "}
        <Link to="/register">
          Create an account
        </Link>
      </Typography>
    </Box>
  )
}
