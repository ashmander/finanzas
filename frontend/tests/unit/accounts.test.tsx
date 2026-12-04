import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Schemas } from '../../src/api/client'
import { formatMoney } from '../../src/lib/money'
import { json, mockApi, problem, SESSION, type RecordedRequest } from './mockApi'
import { renderApp } from './renderApp'

type Account = Schemas['AccountOut']

const CURRENCIES = [
  { code: 'COP', exponent: 2 },
  { code: 'JPY', exponent: 0 },
  { code: 'USD', exponent: 2 },
]

function account(overrides: Partial<Account> = {}): Account {
  return {
    id: '0193a000-0000-7000-8000-0000000000a1',
    name: 'Bancolombia Ahorros',
    type: 'savings',
    currency: 'COP',
    initial_balance: '1200000.00',
    balance: '1200000.00',
    status: 'active',
    has_transactions: false,
    created_at: '2026-12-02T15:00:00Z',
    ...overrides,
  }
}

/** In-memory accounts API so mutations are reflected in the refetched list. */
function accountsApi(initial: Account[] = [], extra: Parameters<typeof mockApi>[0] = {}) {
  const accounts = [...initial]
  const byId = (req: RecordedRequest) => accounts.find((a) => req.path.includes(a.id))
  const setStatus = (req: RecordedRequest, status: Account['status']) => {
    const found = byId(req)
    if (!found) return problem(404, 'Not found')
    found.status = status
    return json(found)
  }
  const routes: Parameters<typeof mockApi>[0] = {
    'GET /me': () => json(SESSION),
    'GET /currencies': () => json(CURRENCIES),
    'GET /accounts': (req) => {
      const status = req.query.get('status') ?? 'active'
      return json(accounts.filter((a) => status === 'all' || a.status === status))
    },
    'POST /accounts': (req) => {
      const body = req.body as { name: string; type: Account['type']; currency: string }
      const created = account({
        id: `0193a000-0000-7000-8000-00000000000${accounts.length + 2}`,
        ...body,
        initial_balance: '0.00',
        balance: '0.00',
      })
      accounts.push(created)
      return json(created, 201)
    },
  }
  for (const a of initial) {
    routes[`POST /accounts/${a.id}/archive`] = (req) => setStatus(req, 'archived')
    routes[`POST /accounts/${a.id}/unarchive`] = (req) => setStatus(req, 'active')
    routes[`PATCH /accounts/${a.id}`] = (req) => {
      Object.assign(a, req.body)
      return json(a)
    }
  }
  Object.assign(routes, extra)
  return { calls: mockApi(routes), accounts }
}

/** Formatted amount as Testing Library sees it (its normalizer turns NBSP into spaces). */
function money(amount: string, currency = 'COP'): string {
  return formatMoney(amount, currency).replace(/\s+/g, ' ')
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('accounts list', () => {
  it('is reachable from the main navigation', async () => {
    accountsApi()
    const { user, router } = renderApp('/')

    await user.click(await screen.findByRole('link', { name: 'Cuentas' }))

    expect(router.state.location.pathname).toBe('/accounts')
    expect(await screen.findByRole('heading', { name: 'Cuentas' })).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    accountsApi()
    renderApp('/accounts')

    expect(await screen.findByText('Aún no tienes cuentas activas.')).toBeInTheDocument()
  })

  it('lists active accounts with type and formatted balance', async () => {
    accountsApi([
      account(),
      account({
        id: '0193a000-0000-7000-8000-0000000000a2',
        name: 'Visa',
        type: 'credit_card',
        balance: '-350000.50',
      }),
    ])
    renderApp('/accounts')

    const row = await screen.findByRole('listitem', { name: 'Bancolombia Ahorros' })
    expect(within(row).getByText('Ahorros')).toBeInTheDocument()
    expect(within(row).getByText(money('1200000.00'))).toBeInTheDocument()
    const visa = screen.getByRole('listitem', { name: 'Visa' })
    expect(within(visa).getByText('Tarjeta de crédito')).toBeInTheDocument()
    expect(within(visa).getByText(money('-350000.50'))).toHaveAttribute('data-negative', 'true')
  })
})

describe('create account', () => {
  it('validates before calling the API', async () => {
    const { calls } = accountsApi()
    const { user } = renderApp('/accounts')

    await user.click(await screen.findByRole('button', { name: 'Nueva cuenta' }))
    await user.clear(screen.getByLabelText('Saldo inicial'))
    await user.type(screen.getByLabelText('Saldo inicial'), '10,001')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByText('Ingresa un nombre')).toBeInTheDocument()
    expect(screen.getByText('Máximo 2 decimales')).toBeInTheDocument()
    expect(calls.filter((c) => c.method === 'POST')).toHaveLength(0)
  })

  it('creates an account and shows it in the list', async () => {
    const { calls } = accountsApi()
    const { user } = renderApp('/accounts')

    await user.click(await screen.findByRole('button', { name: 'Nueva cuenta' }))
    await user.type(screen.getByLabelText('Nombre'), 'Efectivo')
    await user.selectOptions(screen.getByLabelText('Tipo'), 'cash')
    await screen.findByRole('option', { name: 'USD' })
    await user.selectOptions(screen.getByLabelText('Moneda'), 'COP')
    await user.clear(screen.getByLabelText('Saldo inicial'))
    await user.type(screen.getByLabelText('Saldo inicial'), '50000,5')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByRole('listitem', { name: 'Efectivo' })).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST' && c.path === '/accounts')
    expect(post?.body).toEqual({
      name: 'Efectivo',
      type: 'cash',
      currency: 'COP',
      initial_balance: '50000.5',
    })
    expect(post?.headers.get('X-CSRF-Token')).toBe(SESSION.csrf_token)
    expect(screen.queryByRole('button', { name: 'Guardar' })).not.toBeInTheDocument()
  })

  it('accepts a negative initial balance and respects currency decimals', async () => {
    const { calls } = accountsApi()
    const { user } = renderApp('/accounts')

    await user.click(await screen.findByRole('button', { name: 'Nueva cuenta' }))
    await user.type(screen.getByLabelText('Nombre'), 'Tarjeta JPY')
    await screen.findByRole('option', { name: 'JPY' })
    await user.selectOptions(screen.getByLabelText('Moneda'), 'JPY')
    await user.clear(screen.getByLabelText('Saldo inicial'))
    await user.type(screen.getByLabelText('Saldo inicial'), '-1500,5')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))
    expect(await screen.findByText('Esta moneda no admite decimales')).toBeInTheDocument()

    await user.clear(screen.getByLabelText('Saldo inicial'))
    await user.type(screen.getByLabelText('Saldo inicial'), '-1500')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
        currency: 'JPY',
        initial_balance: '-1500',
      })
    })
  })

  it('shows the duplicate-name conflict on the name field', async () => {
    accountsApi([], {
      'POST /accounts': () =>
        problem(409, 'An active account with this name already exists', [
          { field: 'name', message: 'An active account with this name already exists' },
        ]),
    })
    const { user } = renderApp('/accounts')

    await user.click(await screen.findByRole('button', { name: 'Nueva cuenta' }))
    await user.type(screen.getByLabelText('Nombre'), 'bancolombia ahorros')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(
      await screen.findByText('Ya tienes una cuenta activa con ese nombre'),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Nombre')).toHaveAttribute('aria-invalid', 'true')
  })
})

describe('edit account', () => {
  it('renames an account', async () => {
    const { calls } = accountsApi([account()])
    const { user } = renderApp('/accounts')

    const row = await screen.findByRole('listitem', { name: 'Bancolombia Ahorros' })
    await user.click(within(row).getByRole('button', { name: 'Editar' }))
    expect(screen.queryByLabelText('Saldo inicial')).not.toBeInTheDocument()
    await user.clear(screen.getByLabelText('Nombre'))
    await user.type(screen.getByLabelText('Nombre'), 'Ahorros')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByRole('listitem', { name: 'Ahorros' })).toBeInTheDocument()
    const patch = calls.find((c) => c.method === 'PATCH')
    expect(patch?.body).toEqual({ name: 'Ahorros', type: 'savings', currency: 'COP' })
  })

  it('locks the currency when the account has transactions', async () => {
    accountsApi([account({ has_transactions: true })])
    const { user } = renderApp('/accounts')

    const row = await screen.findByRole('listitem', { name: 'Bancolombia Ahorros' })
    await user.click(within(row).getByRole('button', { name: 'Editar' }))

    expect(screen.getByLabelText('Moneda')).toBeDisabled()
    expect(
      screen.getByText('La moneda no se puede cambiar porque la cuenta tiene movimientos.'),
    ).toBeInTheDocument()
  })
})

describe('archive and unarchive', () => {
  it('archives an account and reactivates it from the archived view', async () => {
    const { calls } = accountsApi([account()])
    const { user } = renderApp('/accounts')

    const row = await screen.findByRole('listitem', { name: 'Bancolombia Ahorros' })
    await user.click(within(row).getByRole('button', { name: 'Archivar' }))
    expect(await screen.findByText('Aún no tienes cuentas activas.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Archivadas' }))
    const archived = await screen.findByRole('listitem', { name: 'Bancolombia Ahorros' })
    expect(calls.some((c) => c.path === '/accounts' && c.query.get('status') === 'archived')).toBe(
      true,
    )
    await user.click(within(archived).getByRole('button', { name: 'Reactivar' }))

    expect(await screen.findByText('No tienes cuentas archivadas.')).toBeInTheDocument()
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual(
      expect.arrayContaining([
        `POST /accounts/${account().id}/archive`,
        `POST /accounts/${account().id}/unarchive`,
      ]),
    )
  })

  it('explains a name conflict when reactivating', async () => {
    const archived = account({ status: 'archived' })
    accountsApi([archived], {
      [`POST /accounts/${archived.id}/unarchive`]: () =>
        problem(409, 'An active account with this name already exists'),
    })
    const { user } = renderApp('/accounts')

    await user.click(await screen.findByRole('button', { name: 'Archivadas' }))
    const row = await screen.findByRole('listitem', { name: 'Bancolombia Ahorros' })
    await user.click(within(row).getByRole('button', { name: 'Reactivar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Ya tienes una cuenta activa con ese nombre',
    )
  })
})
