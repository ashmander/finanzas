import AxeBuilder from '@axe-core/playwright'
import { expect, test, type Page } from '@playwright/test'

/** T091: every page passes axe (WCAG 2.1 AA) on desktop and mobile, with no overflow. */

const PASSWORD = 'correct horse battery'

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
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByRole('heading', { name: 'Resumen' })).toBeVisible()

  await page.keyboard.press('Tab')
  const skip = page.getByRole('link', { name: 'Saltar al contenido' })
  await expect(skip).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('main')).toBeFocused()
})
