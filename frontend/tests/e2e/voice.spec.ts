import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/**
 * spec 002 US1 and quickstart.md edge cases: grabar → borrador → confirmar. The voice providers are not called: the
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
  await acceptDataPolicy(page)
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
        note_id: `${'a'.repeat(32)}-${'b'.repeat(16)}.${'c'.repeat(32)}`,
      },
    })
  })

  await page.getByRole('link', { name: 'Voz' }).click()
  await expect(page.getByRole('heading', { name: 'Registrar por voz' })).toBeVisible()
  await page.getByRole('button', { name: 'Grabar' }).click()
  await expect(page.getByText(/Quedan \d+ s/)).toBeVisible()
  await page.waitForTimeout(1500) // spec 003: < 1 s is never sent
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

const QUOTA = { limit: 20, used: 0, remaining: 20, resets_at: '2026-12-03T05:00:00Z' }

// quickstart.md › Validación manual #8, #10 and a provider outage: the note is explained, nothing
// is registered and manual entry stays one click away.
for (const { name, status, type, headers, message } of [
  {
    name: 'nota ininteligible (422)',
    status: 422,
    type: '/problems/audio_unintelligible',
    headers: {},
    message: /No entendimos la nota/,
  },
  {
    name: 'límite por minuto (429)',
    status: 429,
    type: '/problems/rate_limited',
    headers: { 'Retry-After': '42' },
    message: /Espera un momento/,
  },
  {
    name: 'proveedor caído (502)',
    status: 502,
    type: '/problems/voice_provider_error',
    headers: {},
    message: /servicio de voz no está disponible/,
  },
]) {
  test(`${name}: explica el error y ofrece el registro manual`, async ({ page }, testInfo) => {
    await registerWithAccount(
      page,
      `e2e-voice-${String(status)}-${testInfo.project.name}-${String(Date.now())}@example.com`,
    )
    await page.route('**/api/v1/voice-drafts/quota', (route) => route.fulfill({ json: QUOTA }))
    await page.route('**/api/v1/voice-drafts', (route) =>
      route.fulfill({
        status,
        headers,
        contentType: 'application/problem+json',
        body: JSON.stringify({ type, title: 'x', status, instance: '/api/v1/voice-drafts' }),
      }),
    )

    await page.getByRole('link', { name: 'Voz' }).click()
    await page.getByRole('button', { name: 'Grabar' }).click()
    await page.waitForTimeout(1500) // spec 003: < 1 s is never sent
    await page.getByRole('button', { name: 'Detener' }).click()

    await expect(page.getByRole('alert')).toHaveText(message)
    await expect(page.getByRole('button', { name: 'Confirmar' })).toHaveCount(0)
    await page.getByRole('link', { name: 'Registrar a mano' }).click()
    await expect(page).toHaveURL(/\/transactions\/new$/)
    const accounts = (await (await page.request.get('/api/v1/accounts')).json()) as {
      has_transactions: boolean
    }[]
    expect(accounts.map((a) => a.has_transactions)).toEqual([false])
  })
}

// spec 003 US5 (quickstart.md › Escenario 8): recordings that must never reach the server.
// Chromium's fake microphone emits a tone, so silence is covered by the unit tests instead.
test.describe('grabador sin envíos inútiles (spec 003)', () => {
  async function openRecorder(page: Page, testInfo: { project: { name: string } }, tag: string) {
    await registerWithAccount(
      page,
      `e2e-rec-${tag}-${testInfo.project.name}-${String(Date.now())}@example.com`,
    )
    await page.route('**/api/v1/voice-drafts/quota', (route) => route.fulfill({ json: QUOTA }))
    const sent: string[] = []
    await page.route('**/api/v1/voice-drafts', async (route) => {
      sent.push(route.request().method())
      await route.fulfill({
        status: 422,
        contentType: 'application/problem+json',
        body: JSON.stringify({ type: '/problems/audio_unintelligible', title: 'x', status: 422 }),
      })
    })
    await page.getByRole('link', { name: 'Voz' }).click()
    return sent
  }

  test('Cancelar no envía nada', async ({ page }, testInfo) => {
    const sent = await openRecorder(page, testInfo, 'cancel')
    await page.getByRole('button', { name: 'Grabar' }).click()
    await page.waitForTimeout(1500)
    await page.getByRole('button', { name: 'Cancelar' }).click()
    await expect(page.getByRole('button', { name: 'Grabar' })).toBeVisible()
    expect(sent).toEqual([])
  })

  test('menos de 1 s no se envía', async ({ page }, testInfo) => {
    const sent = await openRecorder(page, testInfo, 'short')
    await page.getByRole('button', { name: 'Grabar' }).click()
    await page.getByRole('button', { name: 'Detener' }).click()
    await expect(page.getByText('No escuché nada')).toBeVisible()
    expect(sent).toEqual([])
  })

  test('al llegar a 15 s pregunta: Descartar no envía, Enviar sí', async ({ page }, testInfo) => {
    test.slow() // two real 15 s recordings
    const sent = await openRecorder(page, testInfo, 'limit')
    await page.getByRole('button', { name: 'Grabar' }).click()
    await expect(page.getByText('Llegaste al límite de 15 s')).toBeVisible({ timeout: 20_000 })
    await page.getByRole('button', { name: 'Descartar' }).click()
    expect(sent).toEqual([])

    await page.getByRole('button', { name: 'Grabar' }).click()
    await expect(page.getByText('Llegaste al límite de 15 s')).toBeVisible({ timeout: 20_000 })
    await page.getByRole('button', { name: 'Enviar' }).click()
    await expect(page.getByRole('alert')).toContainText('No entendimos la nota')
    expect(sent).toEqual(['POST'])
  })
})
