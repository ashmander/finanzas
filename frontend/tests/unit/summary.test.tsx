import { screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { Schemas } from '../../src/api/client'
import { formatMoney } from '../../src/lib/money'
import { json, mockApi, SESSION } from './mockApi'
import { renderApp } from './renderApp'

type Account = Schemas['AccountOut']

function money(amount: string, currency = 'COP'): string {
  return formatMoney(amount, currency).replace(/\s+/g, ' ')
}

function account(overrides: Partial<Account>): Account {
  return {
    id: '0193a000-0000-7000-8000-0000000000a1',
    name: 'Bancolombia Ahorros',
    type: 'savings',
    currency: 'COP',
    initial_balance: '0.00',
    balance: '0.00',
    status: 'active',
    has_transactions: true,
    created_at: '2026-12-02T15:00:00Z',
    ...overrides,
  }
}

const SUMMARY = {
  accounts: [
    account({ balance: '1000000.00' }),
    account({ id: 'acc-cash', name: 'Efectivo', type: 'cash', balance: '200000.00' }),
    account({ id: 'acc-visa', name: 'Visa', type: 'credit_card', balance: '-350000.50' }),
    account({ id: 'acc-usd', name: 'Cuenta USD', currency: 'USD', balance: '100.00' }),
  ],
  totals_by_currency: [
    { amount: '849999.50', currency: 'COP' },
    { amount: '100.00', currency: 'USD' },
  ],
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('summary', () => {
  it('is the home page and lists active accounts with their balance', async () => {
    mockApi({ 'GET /me': () => json(SESSION), 'GET /summary': () => json(SUMMARY) })
    renderApp('/')

    expect(await screen.findByRole('heading', { name: 'Resumen' })).toBeInTheDocument()
    expect(document.title).toBe('Resumen · Finanzas')
    const accounts = await screen.findByRole('list', { name: 'Cuentas activas' })
    const cash = within(accounts).getByRole('listitem', { name: 'Efectivo' })
    expect(within(cash).getByText(money('200000.00'))).toBeInTheDocument()
    expect(within(cash).getByText('Efectivo · COP')).toBeInTheDocument()
    const visa = within(accounts).getByRole('listitem', { name: 'Visa' })
    expect(within(visa).getByText(money('-350000.50'))).toHaveAttribute('data-negative', 'true')
  })

  it('shows totals per currency without mixing them', async () => {
    mockApi({ 'GET /me': () => json(SESSION), 'GET /summary': () => json(SUMMARY) })
    renderApp('/')

    const totals = await screen.findByRole('list', { name: 'Totales por moneda' })
    expect(within(totals).getAllByRole('listitem')).toHaveLength(2)
    expect(within(totals).getByText(money('849999.50'))).toBeInTheDocument()
    expect(within(totals).getByText(money('100.00', 'USD'))).toBeInTheDocument()
  })

  it('links each account to its history', async () => {
    mockApi({ 'GET /me': () => json(SESSION), 'GET /summary': () => json(SUMMARY) })
    renderApp('/')

    expect(await screen.findByRole('link', { name: 'Efectivo' })).toHaveAttribute(
      'href',
      '/accounts/acc-cash',
    )
  })

  it('invites to create the first account when there are none', async () => {
    mockApi({
      'GET /me': () => json(SESSION),
      'GET /summary': () => json({ accounts: [], totals_by_currency: [] }),
    })
    renderApp('/')

    expect(await screen.findByRole('link', { name: 'Crea tu primera cuenta' })).toHaveAttribute(
      'href',
      '/accounts',
    )
    expect(screen.queryByRole('list', { name: 'Totales por moneda' })).not.toBeInTheDocument()
  })
})
