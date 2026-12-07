import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** quickstart.md › escenario 12 (FR-015): un usuario nunca ve datos de otro. */

const PASSWORD = 'correct horse battery'

async function register(page: Page, email: string) {
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()
}

test('un segundo usuario recibe 404 para la cuenta del primero', async ({ page }, testInfo) => {
  const stamp = `${testInfo.project.name}-${Date.now()}`

  await register(page, `e2e-iso-a-${stamp}@example.com`)
  await page.getByRole('link', { name: 'Cuentas' }).click()
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByLabel('Nombre').fill('Cuenta privada de A')
  await page.getByLabel('Saldo inicial').fill('5000')
  await page.getByRole('button', { name: 'Guardar' }).click()
  const row = page.getByRole('listitem', { name: 'Cuenta privada de A' })
  await row.getByRole('link', { name: 'Cuenta privada de A' }).click()
  await expect(page.getByRole('heading', { name: 'Cuenta privada de A' })).toBeVisible()
  const accountUrl = new URL(page.url()).pathname
  const accountId = accountUrl.split('/').pop() ?? ''

  await page.getByRole('button', { name: 'Cerrar sesión' }).click()
  await expect(page.getByRole('heading', { name: 'Iniciar sesión' })).toBeVisible()

  await register(page, `e2e-iso-b-${stamp}@example.com`)

  // API: GET /accounts/{id} de una cuenta del primero → 404 (no revela que existe).
  for (const path of [
    `/api/v1/accounts/${accountId}`,
    `/api/v1/accounts/${accountId}/transactions`,
    `/api/v1/accounts/${accountId}/balance`,
  ]) {
    expect((await page.request.get(path)).status()).toBe(404)
  }

  // UI: la URL directa muestra "no encontrada" y el resumen no incluye la cuenta.
  await page.goto(accountUrl)
  await expect(page.getByText('Cuenta no encontrada.')).toBeVisible()
  await page.getByRole('navigation').getByRole('link', { name: 'Resumen' }).click()
  await expect(page.getByRole('link', { name: 'Crea tu primera cuenta' })).toBeVisible()
  await expect(page.getByText('Cuenta privada de A')).toHaveCount(0)
})
