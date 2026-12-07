import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** quickstart.md › escenarios 9 y 10 (US4). Requires the backend running. */

const PASSWORD = 'correct horse battery'

async function createAccount(page: Page, name: string, currency: string, balance: string) {
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByLabel('Nombre').fill(name)
  await page.getByLabel('Moneda').selectOption(currency)
  await page.getByLabel('Saldo inicial').fill(balance)
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByRole('listitem', { name })).toBeVisible()
}

test('transferir entre cuentas COP y rechazar monedas distintas', async ({ page }, testInfo) => {
  const email = `e2e-tr-${testInfo.project.name}-${Date.now()}@example.com`
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()

  await page.getByRole('link', { name: 'Cuentas' }).click()
  await createAccount(page, 'Bancolombia Ahorros', 'COP', '1200000')
  await createAccount(page, 'Efectivo', 'COP', '0')
  await createAccount(page, 'Cuenta USD', 'USD', '100')

  await page.getByRole('navigation').getByRole('link', { name: 'Resumen' }).click()
  const totals = page.getByRole('list', { name: 'Totales por moneda' })
  await expect(totals).toContainText('1.200.000,00')

  // Escenario 9: transferir 200.000 de Bancolombia a Efectivo.
  await page.getByRole('link', { name: 'Transferir' }).click()
  await page.getByLabel('Origen').selectOption({ label: 'Bancolombia Ahorros (COP)' })
  // Escenario 10 (UI): una cuenta en otra moneda no se ofrece como destino.
  await expect(page.getByLabel('Destino').getByRole('option', { name: /USD/ })).toHaveCount(0)
  await page.getByLabel('Destino').selectOption({ label: 'Efectivo (COP)' })
  await page.getByLabel('Monto').fill('200000')
  await page.getByRole('button', { name: 'Transferir' }).click()
  await expect(page.getByRole('status')).toHaveText('Transferencia registrada')

  await page.getByRole('navigation').getByRole('link', { name: 'Resumen' }).click()
  const accounts = page.getByRole('list', { name: 'Cuentas activas' })
  await expect(accounts.getByRole('listitem', { name: 'Bancolombia Ahorros' })).toContainText(
    '1.000.000,00',
  )
  await expect(accounts.getByRole('listitem', { name: 'Efectivo' })).toContainText('200.000,00')
  await expect(totals).toContainText('1.200.000,00') // resumen COP sin cambio

  for (const [name, label] of [
    ['Bancolombia Ahorros', 'Transferencia enviada'],
    ['Efectivo', 'Transferencia recibida'],
  ] as const) {
    await page.getByRole('navigation').getByRole('link', { name: 'Resumen' }).click()
    await accounts.getByRole('link', { name }).click()
    await expect(page.getByRole('list', { name: 'Movimientos' })).toContainText(label)
  }

  // Escenario 10 (API): transferir de Bancolombia a Cuenta USD se rechaza.
  const ids = await page.request.get('/api/v1/accounts').then(async (r) => {
    const list = (await r.json()) as { id: string; name: string }[]
    return Object.fromEntries(list.map((a) => [a.name, a.id]))
  })
  const me = (await (await page.request.get('/api/v1/me')).json()) as { csrf_token: string }
  const rejected = await page.request.post('/api/v1/transfers', {
    headers: { 'X-CSRF-Token': me.csrf_token },
    data: {
      from_account_id: ids['Bancolombia Ahorros'],
      to_account_id: ids['Cuenta USD'],
      amount: '1000',
    },
  })
  expect(rejected.status()).toBe(422)
})
