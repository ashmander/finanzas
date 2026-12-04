import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Schemas } from '../../src/api/client'
import { formatDate } from '../../src/lib/dates'
import { formatMoney } from '../../src/lib/money'
import { json, mockApi, problem, SESSION, type RecordedRequest } from './mockApi'
import { renderApp } from './renderApp'

type Entry = Schemas['LedgerEntryOut']

const ID = '0193a000-0000-7000-8000-0000000000a1'
const ACCOUNT = {
  id: ID,
  name: 'Bancolombia Ahorros',
  type: 'savings',
  currency: 'COP',
  initial_balance: '1000.00',
  balance: '919.00',
  status: 'active',
  has_transactions: true,
  created_at: '2026-10-01T15:00:00Z',
}

function money(amount: string, currency = 'COP'): string {
  return formatMoney(amount, currency).replace(/\s+/g, ' ')
}

function entry(n: number, overrides: Partial<Entry> = {}): Entry {
  return {
    id: `tx-${n}`,
    account_id: ID,
    kind: 'expense',
    amount: '1.00',
    signed_amount: '-1.00',
    currency: 'COP',
    transaction_date: '2026-12-01',
    recorded_at: '2026-12-02T15:00:00Z',
    description: `Movimiento ${n}`,
    category: null,
    transfer_id: null,
    reverses_id: null,
    voided_by_id: null,
    is_voided: false,
    running_balance: '919.00',
    ...overrides,
  }
}

const PAGE_1 = {
  items: [
    entry(1, {
      kind: 'reversal',
      signed_amount: '30.00',
      amount: '30.00',
      description: 'Taxi',
      reverses_id: 'tx-2',
      running_balance: '950.00',
    }),
    entry(2, {
      amount: '30.00',
      signed_amount: '-30.00',
      description: 'Taxi',
      transaction_date: '2026-11-20',
      is_voided: true,
      voided_by_id: 'tx-1',
      running_balance: '920.00',
    }),
    entry(3, {
      amount: '100.00',
      signed_amount: '-100.00',
      description: null,
      category: { id: 'cat-food', name: 'Alimentación', kind: 'expense', is_system: true },
      transaction_date: '2026-11-20',
      running_balance: '950.00',
    }),
  ],
  next_cursor: 'cursor-2',
  closing_balance: { amount: '950.00', currency: 'COP' },
}
const PAGE_2 = {
  items: [
    entry(4, {
      kind: 'income',
      amount: '50.00',
      signed_amount: '50.00',
      description: 'Venta',
      transaction_date: '2026-10-05',
      running_balance: '1050.00',
    }),
  ],
  next_cursor: null,
  closing_balance: { amount: '950.00', currency: 'COP' },
}

function historyApi(extra: Parameters<typeof mockApi>[0] = {}) {
  return mockApi({
    'GET /me': () => json(SESSION),
    [`GET /accounts/${ID}`]: () => json(ACCOUNT),
    [`GET /accounts/${ID}/transactions`]: (req) =>
      json(req.query.get('cursor') === 'cursor-2' ? PAGE_2 : PAGE_1),
    [`GET /accounts/${ID}/balance`]: (req) =>
      json({
        account_id: ID,
        as_of: req.query.get('as_of'),
        balance: { amount: '1050.00', currency: 'COP' },
      }),
    ...extra,
  })
}

const ledgerCalls = (calls: RecordedRequest[]) =>
  calls.filter((c) => c.path === `/accounts/${ID}/transactions`)

function rowsOf(list: HTMLElement): HTMLElement[] {
  return within(list).getAllByRole('listitem')
}

function rowAt(list: HTMLElement, index: number): HTMLElement {
  const row = rowsOf(list)[index]
  if (!row) throw new Error(`No row ${index}`)
  return row
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('account history', () => {
  it('shows entries newest first with running balance and closing balance', async () => {
    historyApi()
    renderApp(`/accounts/${ID}`)

    expect(await screen.findByRole('heading', { name: 'Bancolombia Ahorros' })).toBeInTheDocument()
    const list = await screen.findByRole('list', { name: 'Movimientos' })
    expect(rowsOf(list)).toHaveLength(3)
    const food = rowAt(list, 2)
    expect(within(food).getByText('Alimentación')).toBeInTheDocument()
    expect(within(food).getByText(money('-100.00'))).toBeInTheDocument()
    expect(within(food).getByText(`Saldo ${money('950.00')}`)).toBeInTheDocument()
    expect(within(food).getByText(formatDate('2026-11-20'))).toBeInTheDocument()
    expect(screen.getByTestId('closing-balance')).toHaveTextContent(money('950.00'))
  })

  it('distinguishes voided transactions and reversals', async () => {
    historyApi()
    renderApp(`/accounts/${ID}`)

    const list = await screen.findByRole('list', { name: 'Movimientos' })
    const reversal = rowAt(list, 0)
    const voided = rowAt(list, 1)
    expect(within(reversal).getByText('Reverso')).toBeInTheDocument()
    expect(within(reversal).queryByRole('button', { name: 'Anular' })).not.toBeInTheDocument()
    expect(within(voided).getByText('Anulada')).toBeInTheDocument()
    expect(within(voided).queryByRole('button', { name: 'Anular' })).not.toBeInTheDocument()
  })

  it('loads the next page with the cursor', async () => {
    const calls = historyApi()
    const { user } = renderApp(`/accounts/${ID}`)

    await user.click(await screen.findByRole('button', { name: 'Cargar más' }))

    expect(await screen.findByText('Venta')).toBeInTheDocument()
    expect(
      within(screen.getByRole('list', { name: 'Movimientos' })).getAllByRole('listitem'),
    ).toHaveLength(4)
    expect(ledgerCalls(calls).at(-1)?.query.get('cursor')).toBe('cursor-2')
    expect(screen.queryByRole('button', { name: 'Cargar más' })).not.toBeInTheDocument()
  })

  it('filters by date range through the URL', async () => {
    const calls = historyApi()
    const { user, router } = renderApp(`/accounts/${ID}`)

    await screen.findByRole('list', { name: 'Movimientos' })
    await user.type(screen.getByLabelText('Desde'), '2026-11-01')
    await user.type(screen.getByLabelText('Hasta'), '2026-11-30')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))

    await waitFor(() => {
      expect(ledgerCalls(calls).at(-1)?.query.get('from')).toBe('2026-11-01')
    })
    expect(ledgerCalls(calls).at(-1)?.query.get('to')).toBe('2026-11-30')
    expect(router.state.location.search).toBe('?from=2026-11-01&to=2026-11-30')
    expect(screen.getByText(/Saldo al cierre del período/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Limpiar' }))
    await waitFor(() => {
      expect(router.state.location.search).toBe('')
    })
  })

  it('rejects an inverted date range without calling the API', async () => {
    const calls = historyApi()
    const { user } = renderApp(`/accounts/${ID}`)

    await screen.findByRole('list', { name: 'Movimientos' })
    const before = ledgerCalls(calls).length
    await user.type(screen.getByLabelText('Desde'), '2026-12-01')
    await user.type(screen.getByLabelText('Hasta'), '2026-11-01')
    await user.click(screen.getByRole('button', { name: 'Filtrar' }))

    expect(
      await screen.findByText('La fecha inicial no puede ser posterior a la final'),
    ).toBeInTheDocument()
    expect(ledgerCalls(calls)).toHaveLength(before)
  })

  it('shows the balance as of a chosen day', async () => {
    const calls = historyApi()
    const { user } = renderApp(`/accounts/${ID}`)

    await screen.findByRole('list', { name: 'Movimientos' })
    await user.type(screen.getByLabelText('Saldo al día'), '2026-10-31')
    await user.click(screen.getByRole('button', { name: 'Consultar' }))

    expect(await screen.findByTestId('balance-as-of')).toHaveTextContent(money('1050.00'))
    expect(calls.find((c) => c.path.endsWith('/balance'))?.query.get('as_of')).toBe('2026-10-31')
  })

  it('voids a transaction from the history after confirmation', async () => {
    const calls = historyApi({
      'POST /transactions/tx-3/void': () => json(entry(9, { kind: 'reversal' }), 201),
    })
    const { user } = renderApp(`/accounts/${ID}`)

    const list = await screen.findByRole('list', { name: 'Movimientos' })
    const row = rowAt(list, 2)
    await user.click(within(row).getByRole('button', { name: 'Anular' }))
    await user.click(within(row).getByRole('button', { name: 'Sí, anular' }))

    await waitFor(() => {
      expect(calls.some((c) => c.method === 'POST' && c.path === '/transactions/tx-3/void')).toBe(
        true,
      )
    })
    await waitFor(() => {
      expect(ledgerCalls(calls).length).toBeGreaterThan(1)
    })
  })

  it('shows not found for an unknown account', async () => {
    historyApi({
      [`GET /accounts/${ID}`]: () => problem(404, 'Account not found'),
      [`GET /accounts/${ID}/transactions`]: () => problem(404, 'Account not found'),
    })
    renderApp(`/accounts/${ID}`)

    expect(await screen.findByText('Cuenta no encontrada.')).toBeInTheDocument()
  })
})
