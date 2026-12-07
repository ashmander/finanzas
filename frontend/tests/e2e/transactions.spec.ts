import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** quickstart.md › escenarios 3–6 y 11 (US2). Requires the backend running. */

const PASSWORD = 'correct horse battery'

async function registerAndCreateAccount(page: Page, email: string) {
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()

  await page.getByRole('link', { name: 'Cuentas' }).click()
  for (const [name, balance] of [
    ['Bancolombia Ahorros', '1200000'],
    ['Efectivo', '0'],
  ] as const) {
    await page.getByRole('button', { name: 'Nueva cuenta' }).click()
    await page.getByLabel('Nombre').fill(name)
    await page.getByLabel('Moneda').selectOption('COP')
    await page.getByLabel('Saldo inicial').fill(balance)
    await page.getByRole('button', { name: 'Guardar' }).click()
    await expect(page.getByRole('listitem', { name })).toBeVisible()
  }
}

test('registrar, validar y anular un gasto; cuenta archivada no admite movimientos', async ({
  page,
}, testInfo) => {
  await registerAndCreateAccount(page, `e2e-tx-${testInfo.project.name}-${Date.now()}@example.com`)
  await page.getByRole('link', { name: 'Registrar' }).click()
  await expect(page.getByRole('heading', { name: 'Registrar movimiento' })).toBeVisible()
  await page
    .getByLabel('Cuenta', { exact: true })
    .selectOption({ label: 'Bancolombia Ahorros (COP)' })

  // Escenario 4: montos inválidos y fecha futura se rechazan por campo.
  const amount = page.getByLabel('Monto')
  await page.getByLabel('Descripción').fill('Mercado')
  for (const [value, message] of [
    ['0', 'El monto debe ser mayor que cero'],
    ['-5', 'Monto inválido'],
    ['10.001', 'Máximo 2 decimales'],
  ]) {
    await amount.fill(value)
    await page.getByRole('button', { name: 'Guardar' }).click()
    await expect(page.getByText(message)).toBeVisible()
  }
  const date = page.getByLabel('Fecha')
  const today = await date.inputValue()
  const tomorrow = new Date(`${today}T12:00:00Z`)
  tomorrow.setUTCDate(tomorrow.getUTCDate() + 1)
  await date.fill(tomorrow.toISOString().slice(0, 10))
  await amount.fill('25500')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByText('La fecha no puede ser futura')).toBeVisible()
  await date.fill(today)

  // Escenario 3: gasto 25.500 "Mercado" (Alimentación) → saldo 1.174.500.
  await page.getByLabel('Categoría').selectOption({ label: 'Alimentación' })
  await page.getByRole('button', { name: 'Guardar' }).click()
  const recent = page.getByRole('list', { name: 'Registrados ahora' })
  await expect(recent.getByText('Mercado')).toBeVisible()
  await expect(page.getByTestId('account-balance')).toContainText('1.174.500,00')

  // Escenario 5: anular → saldo vuelve a 1.200.000; original anulada + reverso visibles.
  await recent.getByRole('button', { name: 'Anular' }).click()
  await recent.getByRole('button', { name: 'Sí, anular' }).click()
  await expect(recent.getByText('Reverso')).toBeVisible()
  await expect(recent.getByText('Anulada')).toBeVisible()
  await expect(page.getByTestId('account-balance')).toContainText('1.200.000,00')

  // Escenario 6: volver a anular se rechaza (409) — ya no se ofrece en la UI; se valida por API.
  const originalId = await recent
    .locator('[data-transaction-id]')
    .last()
    .getAttribute('data-transaction-id')
  const me = (await (await page.request.get('/api/v1/me')).json()) as { csrf_token: string }
  const voidAgain = await page.request.post(`/api/v1/transactions/${originalId ?? ''}/void`, {
    headers: { 'X-CSRF-Token': me.csrf_token },
  })
  expect(voidAgain.status()).toBe(409)

  // Escenario 11: archivar "Efectivo" → no se ofrece para registrar (el rechazo de la API
  // está cubierto en backend/tests/integration/api/test_transactions_api.py).
  await page.getByRole('link', { name: 'Cuentas' }).click()
  await page
    .getByRole('listitem', { name: 'Efectivo' })
    .getByRole('button', { name: 'Archivar' })
    .click()
  await expect(page.getByRole('listitem', { name: 'Efectivo' })).toHaveCount(0)
  await page.getByRole('link', { name: 'Registrar' }).click()
  await expect(page.getByRole('option', { name: 'Bancolombia Ahorros (COP)' })).toBeAttached()
  await expect(page.getByRole('option', { name: /Efectivo/ })).toHaveCount(0)
})
