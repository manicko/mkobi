import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ErrorCode } from '../../../shared/types/enums'
import { LoginForm } from '../ui/LoginForm'
import { RegisterForm } from '../ui/RegisterForm'

/**
 * Every case here drives the real auth screens,
 * so its cost is IO/CPU contention rather than assertion work. The measured
 * maximum in the full 73-file gate was 1762 ms.
 * The observed in-gate contention factor is 3.6x, so 8 s keeps ~2x headroom
 * over the slowest case and keeps the file off the 5 s default.
 */
const SUITE_TIMEOUT_MS = 8_000

// Create a wrapper with QueryClient
const createWrapper = () => {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  })
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  )
}

// Mock react-router-dom
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom')
  return {
    ...actual,
    useNavigate: () => vi.fn(),
    Navigate: ({ to }: { to: string }) => <div data-testid="navigate" data-to={to} />,
    Link: ({ to, children }: { to: string; children: React.ReactNode }) => (
      <a href={to} data-testid="link">
        {children}
      </a>
    ),
  }
})

// Mock auth API
vi.mock('../api/authApi', () => ({
  login: vi.fn(),
  registerRequest: vi.fn(),
  getProfile: vi.fn(),
  logout: vi.fn(),
  logoutClient: vi.fn(),
  refreshToken: vi.fn(),
}))

// The auth-screen mocks are hoisted so each case can hand the form the exact
// served problem document it must render.
const authModel = vi.hoisted(() => ({
  login: vi.fn(),
  registerRequest: vi.fn(),
}))

// Mock useAuth hook
vi.mock('../model/useAuth', () => ({
  useAuth: () => ({
    user: null,
    accessToken: null,
    isLoading: false,
    login: authModel.login,
    logout: vi.fn(),
    registerRequest: authModel.registerRequest,
    getProfile: vi.fn(),
  }),
}))

/**
 * An Axios-style rejection carrying a served RFC 9457 problem document, so the
 * form exercises the real extractor rather than a bare `Error` message.
 */
function servedFailure(status: number, body?: unknown): Error {
  return Object.assign(new Error(`Request failed with status code ${status}`), {
    isAxiosError: true,
    response: { status, statusText: 'Error', headers: {}, config: {}, data: body },
  })
}

/** A transport failure with no HTTP response at all. */
function networkFailure(): Error {
  return Object.assign(new Error('Network Error'), { isAxiosError: true })
}

function submitLogin(email: string, password: string): void {
  fireEvent.change(screen.getByLabelText(/email/i), { target: { value: email } })
  fireEvent.change(screen.getByLabelText(/password/i), { target: { value: password } })
  fireEvent.click(screen.getByRole('button', { name: /login/i }))
}

describe('AuthFlow - LoginForm', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
    authModel.login.mockReset()
    sessionStorage.clear()
  })

  it('renders login form with email and password fields', () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )

    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByLabelText(/password/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /login/i })).toBeInTheDocument()
  })

  it('renders registration link', () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )

    expect(screen.getByText(/create an account/i)).toBeInTheDocument()
  })

  it('shows validation error for invalid email format', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )

    const emailInput = screen.getByLabelText(/email/i)
    const passwordInput = screen.getByLabelText(/password/i)
    const submitButton = screen.getByRole('button', { name: /login/i })

    fireEvent.change(emailInput, { target: { value: 'invalid-email' } })
    fireEvent.change(passwordInput, { target: { value: 'password123' } })
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/invalid email format/i)).toBeInTheDocument()
    })
  })

  it('shows validation error for empty password', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )

    const emailInput = screen.getByLabelText(/email/i)
    const submitButton = screen.getByRole('button', { name: /login/i })

    fireEvent.change(emailInput, { target: { value: 'user@example.com' } })
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/password is required/i)).toBeInTheDocument()
    })
  })

  it('accepts valid email and password input', () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )

    const emailInput = screen.getByLabelText(/email/i)
    const passwordInput = screen.getByLabelText(/password/i)

    fireEvent.change(emailInput, { target: { value: 'user@example.com' } })
    fireEvent.change(passwordInput, { target: { value: 'password123' } })

    expect((emailInput as HTMLInputElement).value).toBe('user@example.com')
    expect((passwordInput as HTMLInputElement).value).toBe('password123')
  })

  it('renders the auth-map sentence for invalid credentials, not the transport text', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )
    authModel.login.mockRejectedValueOnce(
      servedFailure(401, {
        type: 'about:blank',
        title: 'Unauthorized',
        status: 401,
        detail: 'Invalid credentials',
        code: ErrorCode.AUTHENTICATION_FAILED,
      }),
    )

    submitLogin('user@example.com', 'wrong-password')

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid email or password')
    })
    // The auth map owns the wording; the served detail and the transport
    // sentence are both superseded.
    expect(screen.queryByText('Invalid credentials')).not.toBeInTheDocument()
    expect(screen.queryByText(/request failed with status code/i)).not.toBeInTheDocument()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('renders the served validation problem text inline', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )
    authModel.login.mockRejectedValueOnce(
      servedFailure(422, {
        type: 'about:blank',
        title: 'Validation error',
        status: 422,
        detail: 'Request validation failed',
        code: ErrorCode.VALIDATION_ERROR,
        errors: [{ loc: ['body', 'email'], msg: 'value is not a valid email address', type: 'value_error' }],
      }),
    )

    submitLogin('user@example.com', 'password123')

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('email: value is not a valid email address')
    })
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('distinguishes a throttled request from invalid credentials', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )
    authModel.login.mockRejectedValueOnce(
      servedFailure(429, {
        type: 'about:blank',
        title: 'Too Many Requests',
        status: 429,
        detail: 'Too many login attempts. Try again later.',
        code: ErrorCode.RATE_LIMIT_EXCEEDED,
      }),
    )

    submitLogin('user@example.com', 'password123')

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Too many login attempts. Please try again later.')
    })
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('renders the unavailable sentence for a network failure', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )
    authModel.login.mockRejectedValueOnce(networkFailure())

    submitLogin('user@example.com', 'password123')

    await waitFor(() => {
      expect(screen.getByRole('alert'))
        .toHaveTextContent('Sign-in is temporarily unavailable. Please try again shortly.')
    })
    expect(screen.queryByText('Network Error')).not.toBeInTheDocument()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('renders the unavailable sentence for a server failure with an unusable detail', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )
    // The detail is a raw code echo, so it must never become the message.
    authModel.login.mockRejectedValueOnce(
      servedFailure(503, {
        type: 'about:blank',
        title: 'Service unavailable',
        status: 503,
        detail: ErrorCode.SERVICE_UNAVAILABLE,
        code: ErrorCode.SERVICE_UNAVAILABLE,
      }),
    )

    submitLogin('user@example.com', 'password123')

    await waitFor(() => {
      expect(screen.getByRole('alert'))
        .toHaveTextContent('Sign-in is temporarily unavailable. Please try again shortly.')
    })
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('never renders a raw proxy body as the inline message', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <LoginForm />
      </Wrapper>
    )
    authModel.login.mockRejectedValueOnce(servedFailure(502, '<html>Bad Gateway</html>'))

    submitLogin('user@example.com', 'password123')

    await waitFor(() => {
      expect(screen.getByRole('alert'))
        .toHaveTextContent('Sign-in is temporarily unavailable. Please try again shortly.')
    })
    expect(screen.queryByText(/bad gateway/i)).not.toBeInTheDocument()
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })
})

describe('AuthFlow - RegisterForm', { timeout: SUITE_TIMEOUT_MS }, () => {
  beforeEach(() => {
    vi.clearAllMocks()
    authModel.registerRequest.mockReset()
    sessionStorage.clear()
  })

  it('renders registration form with email field', () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <RegisterForm />
      </Wrapper>
    )

    expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /submit request/i })).toBeInTheDocument()
  })

  it('shows validation error for invalid email format', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <RegisterForm />
      </Wrapper>
    )

    const emailInput = screen.getByLabelText(/email/i)
    const submitButton = screen.getByRole('button', { name: /submit request/i })

    fireEvent.change(emailInput, { target: { value: 'invalid-email' } })
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByText(/invalid email format/i)).toBeInTheDocument()
    })
  })

  // FE-009: the client no longer duplicates the deployment blocklist, so a
  // syntax-valid address reaches the server exactly as typed, whatever the
  // domain casing or deployment configuration.
  it('sends a syntax-valid email regardless of domain casing', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <RegisterForm />
      </Wrapper>
    )

    const emailInput = screen.getByLabelText(/email/i)
    const submitButton = screen.getByRole('button', { name: /submit request/i })

    fireEvent.change(emailInput, { target: { value: 'User@TempMail.com' } })
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(authModel.registerRequest).toHaveBeenCalledWith('User@TempMail.com')
    })
    // No local eligibility refusal: the server policy is the only authority.
    expect(screen.queryAllByText(/domain is not allowed/i)).toHaveLength(0)
  })

  it('renders the server refusal inline exactly once, with the coarse sentence', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <RegisterForm />
      </Wrapper>
    )
    // Every refusal — a blocked domain, an existing request, an existing
    // account — answers with this one coarse detail.
    authModel.registerRequest.mockRejectedValueOnce(
      servedFailure(422, {
        type: 'about:blank',
        title: 'Validation error',
        status: 422,
        detail: 'Invalid registration request',
        code: ErrorCode.VALIDATION_ERROR,
      }),
    )

    const emailInput = screen.getByLabelText(/email/i)
    const submitButton = screen.getByRole('button', { name: /submit request/i })

    fireEvent.change(emailInput, { target: { value: 'user@tempmail.com' } })
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Invalid registration request')
    })
    // One surface, and no eligibility hint: neither the blocklist nor whether
    // the account already exists is disclosed.
    expect(screen.getAllByRole('alert')).toHaveLength(1)
    expect(screen.queryAllByText(/blocked|not allowed|already registered/i)).toHaveLength(0)
  })

  it('confirms the submission when the server accepts the address', async () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <RegisterForm />
      </Wrapper>
    )
    authModel.registerRequest.mockResolvedValueOnce({ id: 'request-1', email: 'user@example.com', status: 'pending' })

    const emailInput = screen.getByLabelText(/email/i)
    const submitButton = screen.getByRole('button', { name: /submit request/i })

    fireEvent.change(emailInput, { target: { value: 'user@example.com' } })
    fireEvent.click(submitButton)

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(/request has been submitted/i)
    })
    expect(screen.getAllByRole('alert')).toHaveLength(1)
  })

  it('renders login link for existing users', () => {
    const Wrapper = createWrapper()
    render(
      <Wrapper>
        <RegisterForm />
      </Wrapper>
    )

    expect(screen.getByText(/already have an account\?/i)).toBeInTheDocument()
    expect(screen.getByText(/login/i)).toBeInTheDocument()
  })
})