import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/**
 * spec 003 US1 (quickstart.md › Escenarios 1 y 4): every error shown to the user carries the
 * operation reference, also when the request never reached the server. Requires the backend.
 */

const PASSWORD = 'correct horse battery'
const SHORT_REF = /[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}/

async function registerWithTwoAccounts(page: Page, email: string) {
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()
  await page.getByRole('link', { name: 'Cuentas' }).click()
  for (const name of ['Bancolombia', 'Efectivo']) {
    await page.getByRole('button', { name: 'Nueva cuenta' }).click()
    await page.getByLabel('Nombre').fill(name)
    await page.getByLabel('Moneda').selectOption('COP')
    await page.getByLabel('Saldo inicial').fill('100000')
    await page.getByRole('button', { name: 'Guardar' }).click()
    await expect(page.getByRole('listitem', { name })).toBeVisible()
  }
}

async function fillTransfer(page: Page) {
  await page.getByRole('link', { name: 'Transferir' }).click()
  await page.getByLabel('Origen').selectOption({ label: 'Bancolombia (COP)' })
  await page.getByLabel('Destino').selectOption({ label: 'Efectivo (COP)' })
  await page.getByLabel('Monto').fill('10000')
}

test('un error de negocio muestra el código de referencia del servidor', async ({
  page,
}, testInfo) => {
  await registerWithTwoAccounts(
    page,
    `e2e-err-${testInfo.project.name}-${String(Date.now())}@example.com`,
  )
  let sent = ''
  await page.route('**/api/v1/transfers', async (route) => {
    sent = route.request().headers()['x-request-id'] ?? ''
    await route.fulfill({
      status: 422,
      contentType: 'application/problem+json',
      headers: { 'X-Request-ID': sent },
      body: JSON.stringify({
        type: '/problems/account_archived',
        title: 'Account is archived',
        status: 422,
        reference: sent,
      }),
    })
  })
  await fillTransfer(page)
  await page.getByRole('button', { name: 'Transferir' }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText(/Código: /)
  expect(sent).toMatch(SHORT_REF)
  await expect(alert).toContainText(sent)
})

test('sin conexión se avisa con código y hora', async ({ page }, testInfo) => {
  await registerWithTwoAccounts(
    page,
    `e2e-net-${testInfo.project.name}-${String(Date.now())}@example.com`,
  )
  await page.route('**/api/v1/transfers', (route) => route.abort('internetdisconnected'))
  await fillTransfer(page)
  await page.getByRole('button', { name: 'Transferir' }).click()
  const alert = page.getByRole('alert')
  await expect(alert).toContainText('No se pudo conectar con el servidor')
  await expect(alert).toContainText(SHORT_REF)
})
