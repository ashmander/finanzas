import { expect, type Page } from '@playwright/test'

/** Checks the data-processing consent (never pre-checked, spec 004 FR-015) on /register. */
export async function acceptDataPolicy(page: Page): Promise<void> {
  const consent = page.getByLabel(/Autorizo el tratamiento de mis datos personales/)
  await expect(consent).not.toBeChecked()
  await consent.check()
}
