import { screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Schemas } from '../../src/api/client'
import { todayIn } from '../../src/lib/dates'
import { formatMoney } from '../../src/lib/money'
import { json, mockApi, problem, SESSION, USER, type RecordedRequest } from './mockApi'
import { renderApp } from './renderApp'

type Account = Schemas['AccountOut']
type Category = Schemas['CategoryOut']
type Transaction = Schemas['TransactionOut']

const ACCOUNT: Account = {
  id: '0193a000-0000-7000-8000-0000000000a1',
  name: 'Bancolombia Ahorros',
  type: 'savings',
  currency: 'COP',
  initial_balance: '1200000.00',
  balance: '1200000.00',
  status: 'active',
  has_transactions: false,
  created_at: '2026-12-02T15:00:00Z',
}
const FOOD: Category = { id: 'cat-food', name: 'Alimentación', kind: 'expense', is_system: true }
const SALARY: Category = { id: 'cat-salary', name: 'Salario', kind: 'income', is_system: true }

function money(amount: string, currency = 'COP'): string {
  return formatMoney(amount, currency).replace(/\s+/g, ' ')
}

/** In-memory API: recording and voiding update the account balance. */
function transactionsApi(
  { accounts = [ACCOUNT] }: { accounts?: Account[] } = {},
  extra: Parameters<typeof mockApi>[0] = {},
) {
  const balances = new Map(accounts.map((a) => [a.id, Number(a.balance)]))
  const categories = [FOOD, SALARY]
  const transactions: Transaction[] = []
  let seq = 0
  const apply = (accountId: string, delta: number) => {
    balances.set(accountId, (balances.get(accountId) ?? 0) + delta)
  }
  const routes: Parameters<typeof mockApi>[0] = {
    'GET /me': () => json(SESSION),
    'GET /accounts': () =>
      json(accounts.map((a) => ({ ...a, balance: (balances.get(a.id) ?? 0).toFixed(2) }))),
    'GET /categories': () => json(categories),
    'POST /categories': (req) => {
      const body = req.body as { name: string; kind: Category['kind'] }
      const created: Category = { id: `cat-${body.name}`, ...body, is_system: false }
      categories.push(created)
      return json(created, 201)
    },
    'POST /transactions': (req) => {
      const body = req.body as {
        account_id: string
        kind: 'income' | 'expense'
        amount: string
        transaction_date?: string
        description?: string
        category_id?: string | null
      }
      const sign = body.kind === 'income' ? 1 : -1
      const amount = Number(body.amount)
      apply(body.account_id, sign * amount)
      const tx: Transaction = {
        id: `tx-${++seq}`,
        account_id: body.account_id,
        kind: body.kind,
        amount: amount.toFixed(2),
        signed_amount: (sign * amount).toFixed(2),
        currency: 'COP',
        transaction_date: body.transaction_date ?? '2026-12-02',
        recorded_at: '2026-12-02T15:00:00Z',
        description: body.description ?? null,
        category: categories.find((c) => c.id === body.category_id) ?? null,
        transfer_id: null,
        reverses_id: null,
        voided_by_id: null,
        is_voided: false,
      }
      transactions.push(tx)
      routes[`POST /transactions/${tx.id}/void`] ??= () => {
        const reversal: Transaction = {
          ...tx,
          id: `tx-${++seq}`,
          kind: 'reversal',
          signed_amount: (-sign * amount).toFixed(2),
          category: null,
          reverses_id: tx.id,
        }
        apply(tx.account_id, -sign * amount)
        return json(reversal, 201)
      }
      return json(tx, 201)
    },
  }
  Object.assign(routes, extra)
  return { calls: mockApi(routes), transactions }
}

const posted = (calls: RecordedRequest[], path: string) =>
  calls.filter((c) => c.method === 'POST' && c.path === path)

afterEach(() => {
  vi.unstubAllGlobals()
})

async function openForm() {
  const view = renderApp('/transactions/new')
  await screen.findByRole('option', { name: /Bancolombia Ahorros/ })
  return view
}

describe('transaction form', () => {
  it('is reachable from the main navigation', async () => {
    transactionsApi()
    const { user, router } = renderApp('/')

    await user.click(await screen.findByRole('link', { name: 'Registrar' }))

    expect(router.state.location.pathname).toBe('/transactions/new')
    expect(await screen.findByRole('heading', { name: 'Registrar movimiento' })).toBeInTheDocument()
  })

  it('asks to create an account first when there are none', async () => {
    transactionsApi({ accounts: [] })
    renderApp('/transactions/new')

    expect(await screen.findByText(/Primero crea una cuenta/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ir a Cuentas' })).toHaveAttribute('href', '/accounts')
  })

  it('defaults to an expense dated today in the user timezone', async () => {
    transactionsApi()
    await openForm()

    expect(screen.getByRole('radio', { name: 'Gasto' })).toBeChecked()
    const date = screen.getByLabelText('Fecha')
    expect(date).toHaveValue(todayIn(USER.timezone))
    expect(date).toHaveAttribute('max', todayIn(USER.timezone))
    expect(screen.getByText(money('1200000.00'))).toBeInTheDocument()
  })

  it('filters categories by kind', async () => {
    transactionsApi()
    const { user } = await openForm()

    const category = screen.getByLabelText('Categoría')
    expect(
      await within(category).findByRole('option', { name: 'Alimentación' }),
    ).toBeInTheDocument()
    expect(within(category).queryByRole('option', { name: 'Salario' })).not.toBeInTheDocument()

    await user.click(screen.getByRole('radio', { name: 'Ingreso' }))
    expect(within(category).getByRole('option', { name: 'Salario' })).toBeInTheDocument()
    expect(within(category).queryByRole('option', { name: 'Alimentación' })).not.toBeInTheDocument()
  })

  it.each([
    ['0', 'El monto debe ser mayor que cero'],
    ['-5', 'Monto inválido'],
    ['', 'Ingresa un monto'],
    ['10,001', 'Máximo 2 decimales'],
  ])('rejects amount %j before calling the API', async (amount, message) => {
    const { calls } = transactionsApi()
    const { user } = await openForm()

    if (amount) await user.type(screen.getByLabelText('Monto'), amount)
    await user.type(screen.getByLabelText('Descripción'), 'Mercado')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByText(message)).toBeInTheDocument()
    expect(screen.getByLabelText('Monto')).toHaveAttribute('aria-invalid', 'true')
    expect(posted(calls, '/transactions')).toHaveLength(0)
  })

  it('requires a description when there is no category', async () => {
    const { calls } = transactionsApi()
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '1000')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(
      await screen.findByText('Escribe una descripción o elige una categoría'),
    ).toBeInTheDocument()
    expect(posted(calls, '/transactions')).toHaveLength(0)
  })

  it('records an expense as a decimal string and updates the balance', async () => {
    const { calls } = transactionsApi()
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '25500,50')
    await user.selectOptions(
      screen.getByLabelText('Categoría'),
      await screen.findByRole('option', { name: 'Alimentación' }),
    )
    await user.type(screen.getByLabelText('Descripción'), ' Mercado ')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    const recent = await screen.findByRole('list', { name: 'Registrados ahora' })
    expect(within(recent).getByText('Mercado')).toBeInTheDocument()
    expect(within(recent).getByText(money('-25500.50'))).toBeInTheDocument()
    expect(posted(calls, '/transactions')[0]?.body).toEqual({
      account_id: ACCOUNT.id,
      kind: 'expense',
      amount: '25500.50',
      transaction_date: todayIn(USER.timezone),
      description: 'Mercado',
      category_id: FOOD.id,
    })
    expect(await screen.findByText(money('1174499.50'))).toBeInTheDocument()
    expect(screen.getByLabelText('Monto')).toHaveValue('')
    expect(screen.getByRole('status')).toHaveTextContent('Movimiento registrado')
  })

  it('shows server validation errors on their field', async () => {
    transactionsApi(
      {},
      {
        'POST /transactions': () =>
          problem(
            422,
            'Date cannot be in the future',
            [{ field: 'transaction_date', message: 'Date cannot be in the future' }],
            '/problems/future_date',
          ),
      },
    )
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '100')
    await user.type(screen.getByLabelText('Descripción'), 'Taxi')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByText('La fecha no puede ser futura')).toBeInTheDocument()
    expect(screen.getByLabelText('Fecha')).toHaveAttribute('aria-invalid', 'true')
  })

  it('creates a category inline and selects it', async () => {
    const { calls } = transactionsApi()
    const { user } = await openForm()

    await user.click(screen.getByRole('button', { name: 'Nueva categoría' }))
    await user.type(screen.getByLabelText('Nombre de la categoría'), 'Mascotas')
    await user.click(screen.getByRole('button', { name: 'Agregar' }))

    await waitFor(() => {
      expect(screen.getByLabelText('Categoría')).toHaveDisplayValue('Mascotas')
    })
    expect(posted(calls, '/categories')[0]?.body).toEqual({ name: 'Mascotas', kind: 'expense' })
  })
})

describe('error handling', () => {
  it('shows a generic alert on an unexpected server error', async () => {
    transactionsApi({}, { 'POST /transactions': () => problem(500, 'Internal Server Error') })
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '100')
    await user.type(screen.getByLabelText('Descripción'), 'Taxi')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo registrar el movimiento')
  })

  it('explains a duplicate category name', async () => {
    transactionsApi({}, { 'POST /categories': () => problem(409, 'Duplicate category') })
    const { user } = await openForm()

    await user.click(screen.getByRole('button', { name: 'Nueva categoría' }))
    await user.type(screen.getByLabelText('Nombre de la categoría'), 'alimentación{Enter}')

    expect(await screen.findByText('Ya existe esa categoría')).toBeInTheDocument()
    expect(screen.getByLabelText('Nombre de la categoría')).toHaveAttribute('aria-invalid', 'true')
  })

  it('maps an archived account error to the account field', async () => {
    transactionsApi(
      {},
      {
        'POST /transactions': () =>
          problem(
            422,
            'Account is archived',
            [{ field: 'account_id', message: 'Account is archived' }],
            '/problems/account_archived',
          ),
      },
    )
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '100')
    await user.type(screen.getByLabelText('Descripción'), 'Taxi')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))

    expect(await screen.findByText('La cuenta está archivada')).toBeInTheDocument()
  })
})

describe('void', () => {
  it('asks for confirmation, then shows the voided original and its reversal', async () => {
    const { calls } = transactionsApi()
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '25500')
    await user.type(screen.getByLabelText('Descripción'), 'Mercado')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))
    const recent = await screen.findByRole('list', { name: 'Registrados ahora' })

    await user.click(within(recent).getByRole('button', { name: 'Anular' }))
    expect(within(recent).getByText('¿Anular este movimiento?')).toBeInTheDocument()
    await user.click(within(recent).getByRole('button', { name: 'Cancelar' }))
    expect(posted(calls, '/transactions/tx-1/void')).toHaveLength(0)

    await user.click(within(recent).getByRole('button', { name: 'Anular' }))
    await user.click(within(recent).getByRole('button', { name: 'Sí, anular' }))

    expect(await within(recent).findByText('Reverso')).toBeInTheDocument()
    expect(within(recent).getByText('Anulada')).toBeInTheDocument()
    expect(within(recent).queryByRole('button', { name: 'Anular' })).not.toBeInTheDocument()
    expect(posted(calls, '/transactions/tx-1/void')[0]?.headers.get('X-CSRF-Token')).toBe(
      SESSION.csrf_token,
    )
    expect(await screen.findByText(money('1200000.00'))).toBeInTheDocument()
  })

  it('reports a conflict when it was already voided', async () => {
    transactionsApi({}, { 'POST /transactions/tx-1/void': () => problem(409, 'Already voided') })
    const { user } = await openForm()

    await user.type(screen.getByLabelText('Monto'), '1')
    await user.type(screen.getByLabelText('Descripción'), 'x')
    await user.click(screen.getByRole('button', { name: 'Guardar' }))
    const recent = await screen.findByRole('list', { name: 'Registrados ahora' })
    await user.click(within(recent).getByRole('button', { name: 'Anular' }))
    await user.click(within(recent).getByRole('button', { name: 'Sí, anular' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('ya estaba anulado')
  })
})
