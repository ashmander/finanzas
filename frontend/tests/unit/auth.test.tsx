import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { json, mockApi, POLICY, problem, SESSION, USER } from './mockApi'
import { renderApp } from './renderApp'

const PASSWORD = 'correct horse battery'
const CONSENT_LABEL = /Autorizo el tratamiento de mis datos personales/
const NO_SESSION = {
  'GET /me': () => problem(401, 'Authentication required'),
  'GET /legal/data-policy': () => json(POLICY),
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('protected routes', () => {
  it('redirects to login when there is no session', async () => {
    mockApi({ 'GET /me': () => problem(401, 'Authentication required') })
    const { router } = renderApp('/')

    expect(await screen.findByRole('heading', { name: 'Iniciar sesión' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
  })

  it('shows the layout with the user email when logged in', async () => {
    mockApi({ 'GET /me': () => json(SESSION) })
    renderApp('/')

    expect(await screen.findByText(USER.email)).toBeInTheDocument()
    expect(screen.getByRole('navigation')).toBeInTheDocument()
  })
})

describe('login', () => {
  it('validates the form before calling the API', async () => {
    const calls = mockApi({ 'GET /me': () => problem(401, 'Authentication required') })
    const { user } = renderApp('/login')

    await user.click(await screen.findByRole('button', { name: 'Entrar' }))

    expect(await screen.findByText('Ingresa un email válido')).toBeInTheDocument()
    expect(screen.getByText('Ingresa tu contraseña')).toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/auth/login')).toHaveLength(0)
  })

  it('logs in and goes to the home page', async () => {
    let loggedIn = false
    const calls = mockApi({
      'GET /me': () => (loggedIn ? json(SESSION) : problem(401, 'Authentication required')),
      'POST /auth/login': () => {
        loggedIn = true
        return json(SESSION)
      },
    })
    const { user, router } = renderApp('/login')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByText(USER.email)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    const login = calls.find((c) => c.path === '/auth/login')
    expect(login?.body).toEqual({ email: 'ana@example.com', password: PASSWORD })
  })

  it('shows an error on wrong credentials', async () => {
    mockApi({
      'GET /me': () => problem(401, 'Authentication required'),
      'POST /auth/login': () => problem(401, 'Invalid email or password'),
    })
    const { user } = renderApp('/login')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), 'wrong password!!')
    await user.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Email o contraseña incorrectos')
  })

  it('shows a message when rate limited', async () => {
    mockApi({
      'GET /me': () => problem(401, 'Authentication required'),
      'POST /auth/login': () => problem(429, 'Too many attempts'),
    })
    const { user } = renderApp('/login')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByRole('button', { name: 'Entrar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Demasiados intentos')
  })
})

describe('register', () => {
  it('requires a password of at least 12 characters', async () => {
    const calls = mockApi(NO_SESSION)
    const { user } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), 'short')
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByText('Mínimo 12 caracteres')).toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/auth/register')).toHaveLength(0)
  })

  it('registers with the browser timezone, logs in and goes home', async () => {
    let loggedIn = false
    const calls = mockApi({
      ...NO_SESSION,
      'GET /me': () => (loggedIn ? json(SESSION) : problem(401, 'Authentication required')),
      'POST /auth/register': () => json(USER, 201),
      'POST /auth/login': () => {
        loggedIn = true
        return json(SESSION)
      },
    })
    const { user, router } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByLabelText(CONSENT_LABEL))
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByText(USER.email)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    const register = calls.find((c) => c.path === '/auth/register')
    expect(register?.body).toEqual({
      email: 'ana@example.com',
      password: PASSWORD,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      accepted_policy_version: POLICY.version,
    })
  })

  it('shows a conflict message for an existing email', async () => {
    mockApi({
      ...NO_SESSION,
      'POST /auth/register': () => problem(409, 'Email already registered'),
    })
    const { user } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByLabelText(CONSENT_LABEL))
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Ya existe una cuenta con ese email')
  })

  it('explains that registration is by invitation only (spec 004 US2)', async () => {
    mockApi({
      ...NO_SESSION,
      'POST /auth/register': () =>
        problem(
          403,
          'Registration is by invitation only',
          undefined,
          '/problems/registration_invite_only',
        ),
    })
    const { user } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'outsider@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByLabelText(CONSENT_LABEL))
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('El registro es solo por invitación')
  })

  it('shows the consent checkbox unchecked with a link to the policy (spec 004 US4)', async () => {
    mockApi(NO_SESSION)
    renderApp('/register')

    const consent = await screen.findByLabelText(CONSENT_LABEL)
    expect(consent).not.toBeChecked()
    expect(screen.getByRole('link', { name: 'Política de Tratamiento de Datos' })).toHaveAttribute(
      'href',
      '/privacidad',
    )
  })

  it('does not register without the consent', async () => {
    const calls = mockApi(NO_SESSION)
    const { user } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(
      await screen.findByText('Debes autorizar el tratamiento de tus datos para crear la cuenta'),
    ).toBeInTheDocument()
    expect(calls.filter((c) => c.path === '/auth/register')).toHaveLength(0)
  })

  it('asks to accept again when the policy changed', async () => {
    let version = POLICY.version
    const calls = mockApi({
      ...NO_SESSION,
      'GET /legal/data-policy': () => json({ ...POLICY, version }),
      'POST /auth/register': () => {
        version = '2.0'
        return problem(
          409,
          'The data policy changed',
          undefined,
          '/problems/policy_version_outdated',
        )
      },
    })
    const { user } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByLabelText(CONSENT_LABEL))
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'La política de datos cambió. Revísala y vuelve a aceptarla.',
    )
    await waitFor(() => {
      expect(screen.getByLabelText(CONSENT_LABEL)).not.toBeChecked()
    })
    await waitFor(() => {
      expect(calls.filter((c) => c.path === '/legal/data-policy').length).toBeGreaterThan(1)
    })
  })
})

describe('data policy page', () => {
  it('is public and shows sections, processors and controller (spec 004 FR-017)', async () => {
    mockApi(NO_SESSION)
    renderApp('/privacidad')

    expect(
      await screen.findByRole('heading', { name: 'Política de Tratamiento de Datos' }),
    ).toBeInTheDocument()
    expect(await screen.findByText(/Versión 1\.0/)).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Tus derechos' })).toBeInTheDocument()
    expect(screen.getByText('Consultas en 10 días hábiles.')).toBeInTheDocument()
    expect(screen.getByText(/OpenAI/)).toBeInTheDocument()
    expect(screen.getByText(/privacidad@example\.com/)).toBeInTheDocument()
  })
})

describe('logout', () => {
  it('sends the CSRF token and returns to login', async () => {
    let loggedIn = true
    const calls = mockApi({
      'GET /me': () => (loggedIn ? json(SESSION) : problem(401, 'Authentication required')),
      'POST /auth/logout': () => {
        loggedIn = false
        return json(null, 204)
      },
    })
    const { user, router } = renderApp('/')

    await user.click(await screen.findByRole('button', { name: 'Cerrar sesión' }))

    await waitFor(() => {
      expect(router.state.location.pathname).toBe('/login')
    })
    const logout = calls.find((c) => c.path === '/auth/logout')
    expect(logout?.headers.get('X-CSRF-Token')).toBe(SESSION.csrf_token)
  })
})
