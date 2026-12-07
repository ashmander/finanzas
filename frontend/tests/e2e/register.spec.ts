import AxeBuilder from '@axe-core/playwright'
import { expect, test } from '@playwright/test'

import { acceptDataPolicy } from './helpers.js'

/** spec 004 US4: consent is required and the data policy is public. */

const PASSWORD = 'correct horse battery'

test('el registro exige la autorización de datos', async ({ page }, testInfo) => {
  await page.goto('/register')
  await page
    .getByLabel('Email')
    .fill(`e2e-consent-${testInfo.project.name}-${Date.now()}@example.com`)
  await page.getByLabel('Contraseña').fill(PASSWORD)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(
    page.getByText('Debes autorizar el tratamiento de tus datos para crear la cuenta'),
  ).toBeVisible()

  await acceptDataPolicy(page)
  await page.getByRole('button', { name: 'Crear cuenta' }).click()
  await expect(page.getByRole('heading', { name: 'Resumen' })).toBeVisible()
})

test('la política de datos es pública y accesible', async ({ page }) => {
  await page.goto('/privacidad')
  await expect(
    page.getByRole('heading', { name: 'Política de Tratamiento de Datos' }),
  ).toBeVisible()
  await expect(page.getByText(/Versión \d/)).toBeVisible()
  await expect(page.getByRole('heading', { name: 'Tus derechos' })).toBeVisible()

  const results = await new AxeBuilder({ page })
    .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
    .analyze()
  expect(results.violations.map((v) => v.id)).toEqual([])
})
