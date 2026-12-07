import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { json, mockApi, problem, SESSION, USER } from './mockApi'
import { renderApp } from './renderApp'

const PASSWORD = 'correct horse battery'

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
    const calls = mockApi({ 'GET /me': () => problem(401, 'Authentication required') })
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
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByText(USER.email)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
    const register = calls.find((c) => c.path === '/auth/register')
    expect(register?.body).toEqual({
      email: 'ana@example.com',
      password: PASSWORD,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    })
  })

  it('shows a conflict message for an existing email', async () => {
    mockApi({
      'GET /me': () => problem(401, 'Authentication required'),
      'POST /auth/register': () => problem(409, 'Email already registered'),
    })
    const { user } = renderApp('/register')

    await user.type(await screen.findByLabelText('Email'), 'ana@example.com')
    await user.type(screen.getByLabelText('Contraseña'), PASSWORD)
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Ya existe una cuenta con ese email')
  })

  it('explains that registration is by invitation only (spec 004 US2)', async () => {
    mockApi({
      'GET /me': () => problem(401, 'Authentication required'),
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
    await user.click(screen.getByRole('button', { name: 'Crear cuenta' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('El registro es solo por invitación')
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
