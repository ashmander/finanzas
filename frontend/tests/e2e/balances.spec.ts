import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** quickstart.md › escenarios 7 y 8 (US3). Requires the backend running. */

const PASSWORD = 'correct horse battery'

async function createAccount(page: Page, name: string, currency: string, balance: string) {
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByLabel('Nombre').fill(name)
  await page.getByLabel('Moneda').selectOption(currency)
  await page.getByLabel('Saldo inicial').fill(balance)
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByRole('listitem', { name })).toBeVisible()
}

function lastMonth(today: string): { day: string; from: string; to: string } {
  const [year, month] = today.split('-').map(Number) as [number, number]
  const first = new Date(Date.UTC(year, month - 2, 1))
  const last = new Date(Date.UTC(year, month - 1, 0))
  const iso = (d: Date) => d.toISOString().slice(0, 10)
  return { day: iso(new Date(Date.UTC(year, month - 2, 15))), from: iso(first), to: iso(last) }
}

test('resumen por moneda e historial filtrado por mes', async ({ page }, testInfo) => {
  const email = `e2e-bal-${testInfo.project.name}-${Date.now()}@example.com`
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()

  // Escenario 7: 3 cuentas; el resumen muestra totales COP y USD por separado.
  await page.getByRole('link', { name: 'Cuentas' }).click()
  await createAccount(page, 'Bancolombia Ahorros', 'COP', '1200000')
  await createAccount(page, 'Efectivo', 'COP', '0')
  await createAccount(page, 'Cuenta USD', 'USD', '100')

  // Escenario 8: ingreso con fecha del mes pasado.
  await page.getByRole('link', { name: 'Registrar' }).click()
  await page.getByLabel('Cuenta', { exact: true }).selectOption({ label: 'Efectivo (COP)' })
  await page.getByRole('radio', { name: 'Ingreso' }).check()
  const today = await page.getByLabel('Fecha').inputValue()
  const month = lastMonth(today)
  await page.getByLabel('Fecha').fill(month.day)
  await page.getByLabel('Monto').fill('300000')
  await page.getByLabel('Descripción').fill('Venta bicicleta')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByRole('status')).toHaveText('Movimiento registrado')
  // And one this month, which the filter must exclude.
  await page.getByLabel('Fecha').fill(today)
  await page.getByLabel('Monto').fill('1000')
  await page.getByLabel('Descripción').fill('Hoy')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByRole('list', { name: 'Registrados ahora' }).getByText('Hoy')).toBeVisible()

  await page.getByRole('navigation').getByRole('link', { name: 'Resumen' }).click()
  const accounts = page.getByRole('list', { name: 'Cuentas activas' })
  await expect(accounts.getByRole('listitem')).toHaveCount(3)
  const totals = page.getByRole('list', { name: 'Totales por moneda' })
  await expect(totals.getByRole('listitem')).toHaveCount(2)
  await expect(totals).toContainText('1.501.000,00')
  await expect(totals).toContainText('US$')

  await accounts.getByRole('link', { name: 'Efectivo' }).click()
  await expect(page.getByRole('heading', { name: 'Efectivo' })).toBeVisible()
  await page.getByLabel('Desde').fill(month.from)
  await page.getByLabel('Hasta').fill(month.to)
  await page.getByRole('button', { name: 'Filtrar' }).click()

  const history = page.getByRole('list', { name: 'Movimientos' })
  await expect(history.getByRole('listitem')).toHaveCount(1)
  await expect(history).toContainText('Venta bicicleta')
  await expect(page.getByTestId('closing-balance')).toContainText('300.000,00')
})
