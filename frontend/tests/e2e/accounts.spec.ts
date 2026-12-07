import { expect, test } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** quickstart.md › escenarios 1 y 2 (US1). Requires the backend running. */

const PASSWORD = 'correct horse battery'

test('crear cuentas y rechazar nombre duplicado', async ({ page }, testInfo) => {
  const email = `e2e-${testInfo.project.name}-${Date.now()}@example.com`

  // Escenario 1: registrarse, crear "Bancolombia Ahorros" y verla con su saldo.
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()

  await page.getByRole('link', { name: 'Cuentas' }).click()
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByLabel('Nombre').fill('Bancolombia Ahorros')
  await page.getByLabel('Tipo').selectOption('savings')
  await page.getByLabel('Moneda').selectOption('COP')
  await page.getByLabel('Saldo inicial').fill('1200000')
  await page.getByRole('button', { name: 'Guardar' }).click()

  const row = page.getByRole('listitem', { name: 'Bancolombia Ahorros' })
  await expect(row).toBeVisible()
  await expect(row).toContainText('1.200.000,00')

  // Escenario 2: el mismo nombre con otras mayúsculas se rechaza (409).
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByLabel('Nombre').fill('bancolombia ahorros')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByText('Ya tienes una cuenta activa con ese nombre')).toBeVisible()
  await expect(page.getByRole('listitem')).toHaveCount(1)
})
