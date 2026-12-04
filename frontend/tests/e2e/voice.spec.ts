import { expect, test, type Page } from '@playwright/test'

/**
 * spec 002 US1: grabar → borrador → confirmar. The voice providers are not called: the
 * /voice-drafts response is intercepted (FR-020, cost $0); the confirmation hits the real
 * backend, so the balance shown comes from the 001 ledger. Chromium's fake microphone
 * produces the audio.
 */

test.use({
  permissions: ['microphone'],
  launchOptions: {
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
  },
})

const PASSWORD = 'correct horse battery'

async function registerWithAccount(page: Page, email: string): Promise<string> {
  await page.goto('/register')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByText(email)).toBeVisible()

  await page.getByRole('link', { name: 'Cuentas' }).click()
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByLabel('Nombre').fill('Nu')
  await page.getByLabel('Moneda').selectOption('COP')
  await page.getByLabel('Saldo inicial').fill('500000')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByRole('listitem', { name: 'Nu' })).toBeVisible()

  const accounts = (await (await page.request.get('/api/v1/accounts')).json()) as { id: string }[]
  return accounts[0]?.id ?? ''
}

test('nota de voz → borrador → confirmar actualiza el saldo', async ({ page }, testInfo) => {
  const accountId = await registerWithAccount(
    page,
    `e2e-voice-${testInfo.project.name}-${String(Date.now())}@example.com`,
  )
  const quota = { limit: 20, used: 0, remaining: 20, resets_at: '2026-12-03T05:00:00Z' }
  await page.route('**/api/v1/voice-drafts/quota', (route) => route.fulfill({ json: quota }))
  const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Bogota' }).format(new Date())
  let uploaded = ''
  await page.route('**/api/v1/voice-drafts', async (route) => {
    uploaded = route.request().headers()['content-type'] ?? ''
    await route.fulfill({
      json: {
        transcript: 'pagué 50 mil en Rappi con la Nu',
        draft: {
          kind: 'expense',
          account_id: accountId,
          from_account_id: null,
          to_account_id: null,
          amount: '50000.00',
          currency: 'COP',
          transaction_date: today,
          description: 'Rappi',
          category_id: null,
          missing_fields: [],
          notices: [],
          confirmable: true,
        },
        quota: { ...quota, used: 1, remaining: 19 },
      },
    })
  })

  await page.getByRole('link', { name: 'Voz' }).click()
  await expect(page.getByRole('heading', { name: 'Registrar por voz' })).toBeVisible()
  await page.getByRole('button', { name: 'Grabar' }).click()
  await expect(page.getByText(/Quedan \d+ s/)).toBeVisible()
  await page.getByRole('button', { name: 'Detener' }).click()

  await expect(page.getByText('pagué 50 mil en Rappi con la Nu')).toBeVisible()
  expect(uploaded).toContain('multipart/form-data')
  await expect(page.getByLabel('Monto')).toHaveValue('50000.00')
  await expect(page.getByText('Te quedan 19 notas de voz hoy')).toBeVisible()

  await page.getByRole('button', { name: 'Confirmar' }).click()
  await expect(page.getByText('Movimiento registrado')).toBeVisible()

  await page.getByRole('link', { name: 'Resumen' }).click()
  await expect(page.getByText('450.000,00').first()).toBeVisible()
})
