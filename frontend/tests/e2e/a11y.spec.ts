import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** T091: every page passes axe (WCAG 2.1 AA) on desktop and mobile, with no overflow. */

const PASSWORD = 'correct horse battery'

// Fake microphone for the /voice scenario (spec 002); launch options must be file-level.
test.use({
  permissions: ['microphone'],
  launchOptions: {
    args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'],
  },
})

async function expectAccessible(page: Page, name: string) {
  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  const violations = results.violations.map(
    (v) => `${v.id} (${v.impact ?? 'n/a'}): ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`,
  )
  expect(violations, `axe violations on ${name}`).toEqual([])
  // Responsive: nothing wider than the viewport (no horizontal scroll on mobile).
  const overflow = Number(
    await page.evaluate(
      'document.documentElement.scrollWidth - document.documentElement.clientWidth',
    ),
  )
  expect(overflow, `horizontal overflow on ${name}`).toBeLessThanOrEqual(0)
}

test('todas las páginas son accesibles y caben en pantalla', async ({ page }, testInfo) => {
  await page.goto('/login')
  await expect(page).toHaveTitle('Iniciar sesión · Finanzas')
  await expectAccessible(page, 'login')

  await page.goto('/register')
  await expectAccessible(page, 'registro')
  await page.getByLabel('Email').fill(`e2e-a11y-${testInfo.project.name}-${Date.now()}@example.com`)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByRole('heading', { name: 'Resumen' })).toBeVisible()
  await expectAccessible(page, 'resumen vacío')

  const nav = page.getByRole('navigation')
  await nav.getByRole('link', { name: 'Cuentas' }).click()
  await expect(page).toHaveTitle('Cuentas · Finanzas')
  for (const [name, balance] of [
    ['Bancolombia Ahorros con un nombre bastante largo', '1200000'],
    ['Efectivo', '0'],
  ]) {
    await page.getByRole('button', { name: 'Nueva cuenta' }).click()
    await page.getByLabel('Nombre', { exact: true }).fill(name)
    await page.getByLabel('Saldo inicial').fill(balance)
    await page.getByRole('button', { name: 'Guardar' }).click()
    await expect(page.getByRole('listitem', { name })).toBeVisible()
  }
  await page.getByRole('button', { name: 'Nueva cuenta' }).click()
  await page.getByRole('button', { name: 'Guardar' }).click() // show field errors
  await expect(page.getByText('Ingresa un nombre')).toBeVisible()
  await expectAccessible(page, 'cuentas con formulario y errores')

  await nav.getByRole('link', { name: 'Registrar' }).click()
  await page.getByLabel('Monto').fill('25500')
  await page.getByLabel('Descripción').fill('Mercado')
  await page.getByRole('button', { name: 'Guardar' }).click()
  await page
    .getByRole('list', { name: 'Registrados ahora' })
    .getByRole('button', { name: 'Anular' })
    .click()
  await expectAccessible(page, 'registrar movimiento con confirmación')

  await nav.getByRole('link', { name: 'Transferir' }).click()
  await page.getByLabel('Destino').selectOption({ label: 'Efectivo (COP)' })
  await page.getByLabel('Monto').fill('1000')
  await page.getByRole('button', { name: 'Transferir' }).click()
  await expect(page.getByRole('status')).toHaveText('Transferencia registrada')
  await expectAccessible(page, 'transferir')

  await nav.getByRole('link', { name: 'Resumen' }).click()
  await expect(page.getByRole('list', { name: 'Cuentas activas' })).toBeVisible()
  await expectAccessible(page, 'resumen')

  await page
    .getByRole('link', { name: /Bancolombia Ahorros/ })
    .first()
    .click()
  await expect(page.getByRole('list', { name: 'Movimientos' })).toBeVisible()
  await expect(page).toHaveTitle(/· Finanzas$/)
  await expectAccessible(page, 'historial')

  await page.goto('/no-existe')
  await expectAccessible(page, '404')
})

test('el enlace para saltar al contenido lleva al contenido principal', async ({
  page,
}, testInfo) => {
  await page.goto('/register')
  await page.getByLabel('Email').fill(`e2e-skip-${testInfo.project.name}-${Date.now()}@example.com`)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByRole('heading', { name: 'Resumen' })).toBeVisible()

  await page.keyboard.press('Tab')
  const skip = page.getByRole('link', { name: 'Saltar al contenido' })
  await expect(skip).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('main')).toBeFocused()
})

async function csrfToken(page: Page): Promise<string> {
  const me = (await (await page.request.get('/api/v1/me')).json()) as { csrf_token: string }
  return me.csrf_token
}

test.describe('registro por voz', () => {
  // T047 (spec 002): /voice is accessible while recording and with an incomplete draft.
  test('la página de voz es accesible grabando y con el borrador', async ({ page }, testInfo) => {
    await page.goto('/register')
    await page
      .getByLabel('Email')
      .fill(`e2e-a11y-voice-${testInfo.project.name}-${Date.now()}@example.com`)
    await page.getByLabel('Contraseña').fill(PASSWORD)
    await acceptDataPolicy(page)
    await page.getByRole('button', { name: 'Crear cuenta' }).click()
    await expect(page.getByRole('heading', { name: 'Resumen' })).toBeVisible()
    for (const name of ['Nu', 'Bancolombia']) {
      await page.request.post('/api/v1/accounts', {
        data: { name, type: 'savings', currency: 'COP' },
        headers: { 'X-CSRF-Token': await csrfToken(page) },
      })
    }

    const quota = { limit: 20, used: 0, remaining: 20, resets_at: '2026-12-03T05:00:00Z' }
    const today = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Bogota' }).format(
      new Date(),
    )
    await page.route('**/api/v1/voice-drafts/quota', (route) => route.fulfill({ json: quota }))
    await page.route('**/api/v1/voice-drafts', (route) =>
      route.fulfill({
        json: {
          transcript: 'pagué 30 mil de almuerzo',
          draft: {
            kind: 'expense',
            account_id: null,
            from_account_id: null,
            to_account_id: null,
            amount: '30000',
            currency: null,
            transaction_date: today,
            description: 'almuerzo',
            category_id: null,
            missing_fields: ['account'],
            notices: [],
            confirmable: false,
          },
          quota: { ...quota, used: 1, remaining: 19 },
          note_id: `${'a'.repeat(32)}-${'b'.repeat(16)}.${'c'.repeat(32)}`,
        },
      }),
    )

    await page.getByRole('navigation').getByRole('link', { name: 'Voz' }).click()
    await expect(page).toHaveTitle(/· Finanzas$/)
    await expectAccessible(page, 'voz inicial')

    await page.getByRole('button', { name: 'Grabar' }).click()
    await expect(page.getByText(/Quedan \d+ s/)).toBeVisible()
    await expectAccessible(page, 'voz grabando')
    await page.waitForTimeout(1500) // spec 003: < 1 s is never sent

    await page.getByRole('button', { name: 'Detener' }).click()
    await expect(page.getByLabel('Cuenta')).toHaveAccessibleDescription('Elige una cuenta')
    await expectAccessible(page, 'voz borrador con cuenta faltante')

    await page.getByRole('radio', { name: 'Transferencia' }).check()
    await expectAccessible(page, 'voz borrador de transferencia')
  })

  // spec 003 T051: the new recorder states and an error with its reference are accessible.
  test('estados del grabador y error con código son accesibles', async ({ page }, testInfo) => {
    test.slow() // one real 15 s recording
    await page.goto('/register')
    await page
      .getByLabel('Email')
      .fill(`e2e-a11y-rec-${testInfo.project.name}-${Date.now()}@example.com`)
    await page.getByLabel('Contraseña').fill(PASSWORD)
    await acceptDataPolicy(page)
    await page.getByRole('button', { name: 'Crear cuenta' }).click()
    await expect(page.getByRole('heading', { name: 'Resumen' })).toBeVisible()
    await page.request.post('/api/v1/accounts', {
      data: { name: 'Nu', type: 'savings', currency: 'COP' },
      headers: { 'X-CSRF-Token': await csrfToken(page) },
    })
    const quota = { limit: 20, used: 0, remaining: 20, resets_at: '2026-12-03T05:00:00Z' }
    await page.route('**/api/v1/voice-drafts/quota', (route) => route.fulfill({ json: quota }))
    await page.route('**/api/v1/voice-drafts', (route) =>
      route.fulfill({
        status: 502,
        contentType: 'application/problem+json',
        headers: { 'X-Request-ID': 'A11Y-0001' },
        body: JSON.stringify({
          type: '/problems/voice_provider_error',
          title: 'x',
          status: 502,
          reference: 'A11Y-0001',
        }),
      }),
    )
    await page.getByRole('navigation').getByRole('link', { name: 'Voz' }).click()

    await page.getByRole('button', { name: 'Grabar' }).click()
    await page.getByRole('button', { name: 'Detener' }).click()
    await expect(page.getByText('No escuché nada')).toBeVisible()
    await expectAccessible(page, 'voz sin voz')

    await page.getByRole('button', { name: 'Grabar' }).click()
    await expect(page.getByText('Llegaste al límite de 15 s')).toBeVisible({ timeout: 20_000 })
    await expectAccessible(page, 'voz límite alcanzado')

    await page.getByRole('button', { name: 'Enviar' }).click()
    await expect(page.getByRole('alert')).toContainText('Código: A11Y-0001')
    await expectAccessible(page, 'voz error con código')
  })
})
