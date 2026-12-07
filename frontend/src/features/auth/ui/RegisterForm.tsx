import { useForm } from 'react-hook-form'
import { zodResolver } from '@hookform/resolvers/zod'
import { Link } from 'react-router-dom'
import { useAuth } from '../model/useAuth'
import { Box, Button, TextField, Typography, Alert } from '@mui/material'
import { useState } from 'react'
import { registerSchema, type RegisterFormData } from '../../../shared/types/formSchemas'
import { extractApiError } from '../../../shared/api/errorHandler'
import { ErrorCode } from '../../../shared/types/enums'

/** The form's own sentence for a failure that carried no served problem. */
const REGISTRATION_RETRY_MESSAGE = 'Failed to submit registration request. Please try again.'

/**
 * The single inline sentence for a refused registration.
 *
 * Server policy is the only eligibility authority: a blocked domain, an existing
 * request and an existing account all answer with the same coarse problem
 * detail, so the form renders that served sentence and never infers a cause.
 * The extractor reports `INTERNAL_ERROR` when no problem document was served
 * (a transport failure or a non-problem body), so the form keeps its own retry
 * sentence instead of echoing transport text.
 */
function describeRegistrationFailure(error: unknown): string {
  const { code, message } = extractApiError(error)
  return code === ErrorCode.INTERNAL_ERROR ? REGISTRATION_RETRY_MESSAGE : message
}

export function RegisterForm() {
  const { registerRequest } = useAuth()
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)

  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<RegisterFormData>({
    resolver: zodResolver(registerSchema),
  })

  const onSubmit = async (data: RegisterFormData) => {
    try {
      setError(null)
      setIsSubmitting(true)
      await registerRequest(data.email)
      setSuccess(true)
    } catch (err: unknown) {
      setError(describeRegistrationFailure(err))
    } finally {
      setIsSubmitting(false)
    }
  }

  if (success) {
    return (
      <Box sx={{ maxWidth: 400, mx: 'auto', mt: 4, p: 3 }}>
        <Alert severity="success" sx={{ mb: 2 }}>
          Your request has been submitted. An administrator will review it.
        </Alert>
        <Typography sx={{ textAlign: 'center' }}>
          <Link to="/login">
            Back to login
          </Link>
        </Typography>
      </Box>
    )
  }

  return (
    <Box component="form" onSubmit={(e) => void handleSubmit(onSubmit)(e)} noValidate sx={{ maxWidth: 400, mx: 'auto', mt: 4, p: 3 }}>
      <Typography variant="h4" component="h1" gutterBottom>
        Register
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

      <Button type="submit" variant="contained" fullWidth sx={{ mt: 2 }}
        loading={isSubmitting} loadingPosition="start">
        {isSubmitting ? 'Sending...' : 'Submit Request'}
      </Button>

      <Typography sx={{ mt: 2, textAlign: 'center' }}>
        {"Already have an account? "}
        <Link to="/login">
          Login
        </Link>
      </Typography>
    </Box>
  )
}
