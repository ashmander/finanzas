import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Schemas } from '../../src/api/client'
import { todayIn } from '../../src/lib/dates'
import { json, mockApi, problem, SESSION, USER, type RecordedRequest } from './mockApi'
import { renderApp } from './renderApp'

type Account = Schemas['AccountOut']

function account(id: string, name: string, currency = 'COP', balance = '0.00'): Account {
  return {
    id,
    name,
    type: 'cash',
    currency,
    initial_balance: balance,
    balance,
    status: 'active',
    has_transactions: false,
    created_at: '2026-12-02T15:00:00Z',
  }
}

const BANK = account('acc-bank', 'Banco', 'COP', '1000000.00')
const CASH = account('acc-cash', 'Efectivo')
const NEQUI = account('acc-nequi', 'Nequi')
const USD = account('acc-usd', 'Cuenta USD', 'USD', '100.00')
const CURRENCIES = [
  { code: 'COP', exponent: 2 },
  { code: 'USD', exponent: 2 },
]

function transfersApi(extra: Parameters<typeof mockApi>[0] = {}) {
  const routes: Parameters<typeof mockApi>[0] = {
    'GET /me': () => json(SESSION),
    'GET /currencies': () => json(CURRENCIES),
    'GET /accounts': () => json([BANK, CASH, USD, NEQUI]),
    'POST /transfers': (req) => {
      const body = req.body as Record<string, string | undefined>
      return json(
        {
          id: 'tr-1',
          from_account_id: body.from_account_id,
          to_account_id: body.to_account_id,
          amount: `${body.amount ?? ''}.00`,
          currency: 'COP',
          transaction_date: body.transaction_date,
          description: body.description ?? null,
          is_voided: false,
        },
        201,
      )
    },
    'POST /transfers/tr-1/void': () =>
      json(
        {
          id: 'tr-1',
          from_account_id: BANK.id,
          to_account_id: CASH.id,
          amount: '200000.00',
          currency: 'COP',
          transaction_date: '2026-12-02',
          description: null,
          is_voided: true,
        },
        201,
      ),
  }
  Object.assign(routes, extra)
  return mockApi(routes)
}

const posted = (calls: RecordedRequest[], path: string) =>
  calls.filter((c) => c.method === 'POST' && c.path === path)

function optionNames(select: HTMLElement): string[] {
  return within(select)
    .getAllByRole('option')
    .map((o) => o.textContent)
}

async function openForm() {
  const view = renderApp('/transfers/new')
  await screen.findByRole('heading', { name: 'Transferir' })
  await within(await screen.findByLabelText('Origen')).findByRole('option', {
    name: 'Banco (COP)',
  })
  return view
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('transfer form', () => {
  it('is reachable from the main navigation', async () => {
    transfersApi({ 'GET /summary': () => json({ accounts: [], totals_by_currency: [] }) })
    const { user, router } = renderApp('/')

    await user.click(await screen.findByRole('link', { name: 'Transferir' }))

    expect(router.state.location.pathname).toBe('/transfers/new')
  })

  it('offers only other accounts in the same currency as destination', async () => {
    transfersApi()
    const { user } = await openForm()

    const destination = screen.getByLabelText('Destino')
    expect(optionNames(destination)).toEqual([
      'Elige la cuenta destino',
      'Efectivo (COP)',
      'Nequi (COP)',
    ])

    await user.selectOptions(screen.getByLabelText('Origen'), USD.id)
    expect(await screen.findByText('No tienes otra cuenta activa en USD.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Transferir' })).toBeDisabled()
  })

  it('validates before calling the API', async () => {
    const calls = transfersApi()
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '0')
    await user.click(screen.getByRole('button', { name: 'Transferir' }))

    expect(
      await screen.findByText('Elige la cuenta destino', { selector: 'p' }),
    ).toBeInTheDocument()
    expect(screen.getByLabelText('Destino')).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByText('El monto debe ser mayor que cero')).toBeInTheDocument()
    expect(posted(calls, '/transfers')).toHaveLength(0)
  })

  it('transfers and lists it with its accounts', async () => {
    const calls = transfersApi()
    const { user } = await openForm()

    await user.selectOptions(screen.getByLabelText('Destino'), CASH.id)
    await user.type(screen.getByLabelText('Monto'), '200000')
    await user.type(screen.getByLabelText('Descripción'), 'Retiro cajero')
    await user.click(screen.getByRole('button', { name: 'Transferir' }))

    const recent = await screen.findByRole('list', { name: 'Transferencias registradas ahora' })
    expect(within(recent).getByText('Banco → Efectivo')).toBeInTheDocument()
    expect(posted(calls, '/transfers')[0]?.body).toEqual({
      from_account_id: BANK.id,
      to_account_id: CASH.id,
      amount: '200000',
      transaction_date: todayIn(USER.timezone),
      description: 'Retiro cajero',
    })
    expect(screen.getByRole('status')).toHaveTextContent('Transferencia registrada')
  })

  it('maps a currency mismatch from the server to the destination field', async () => {
    transfersApi({
      'POST /transfers': () =>
        problem(
          422,
          'Currency mismatch',
          [{ field: 'to_account_id', message: 'Currency mismatch' }],
          '/problems/currency_mismatch',
        ),
    })
    const { user } = await openForm()

    await user.selectOptions(screen.getByLabelText('Destino'), CASH.id)
    await user.type(screen.getByLabelText('Monto'), '1')
    await user.click(screen.getByRole('button', { name: 'Transferir' }))

    expect(await screen.findByText('Las cuentas deben tener la misma moneda')).toBeInTheDocument()
  })

  it('voids a transfer after confirmation', async () => {
    const calls = transfersApi()
    const { user } = await openForm()

    await user.selectOptions(screen.getByLabelText('Destino'), CASH.id)
    await user.type(screen.getByLabelText('Monto'), '200000')
    await user.click(screen.getByRole('button', { name: 'Transferir' }))
    const recent = await screen.findByRole('list', { name: 'Transferencias registradas ahora' })

    await user.click(within(recent).getByRole('button', { name: 'Anular transferencia' }))
    expect(within(recent).getByText('¿Anular la transferencia completa?')).toBeInTheDocument()
    await user.click(within(recent).getByRole('button', { name: 'Sí, anular' }))

    expect(await within(recent).findByText('Anulada')).toBeInTheDocument()
    expect(posted(calls, '/transfers/tr-1/void')).toHaveLength(1)
    expect(
      within(recent).queryByRole('button', { name: 'Anular transferencia' }),
    ).not.toBeInTheDocument()
  })
})

describe('transfer legs in the account history', () => {
  it('voids the whole transfer from one of its legs', async () => {
    const leg = {
      id: 'tx-leg',
      account_id: BANK.id,
      kind: 'transfer_out',
      amount: '200000.00',
      signed_amount: '-200000.00',
      currency: 'COP',
      transaction_date: '2026-12-02',
      recorded_at: '2026-12-02T15:00:00Z',
      description: null,
      category: null,
      transfer_id: 'tr-1',
      reverses_id: null,
      voided_by_id: null,
      is_voided: false,
      running_balance: '800000.00',
    }
    const calls = transfersApi({
      [`GET /accounts/${BANK.id}`]: () => json(BANK),
      [`GET /accounts/${BANK.id}/transactions`]: () =>
        json({
          items: [leg],
          next_cursor: null,
          closing_balance: { amount: '800000.00', currency: 'COP' },
        }),
    })
    const { user } = renderApp(`/accounts/${BANK.id}`)

    const list = await screen.findByRole('list', { name: 'Movimientos' })
    expect(within(list).getByText('Transferencia enviada')).toBeInTheDocument()
    expect(within(list).queryByRole('button', { name: 'Anular' })).not.toBeInTheDocument()
    await user.click(within(list).getByRole('button', { name: 'Anular transferencia' }))
    await user.click(within(list).getByRole('button', { name: 'Sí, anular' }))

    await waitFor(() => {
      expect(posted(calls, '/transfers/tr-1/void')).toHaveLength(1)
    })
    expect(posted(calls, '/transactions/tx-leg/void')).toHaveLength(0)
  })
})
