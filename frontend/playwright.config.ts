import { defineConfig, devices, type PlaywrightTestConfig } from '@playwright/test'

/*
 * CI: the workflow starts the backend (port 8000, throwaway SQLite) and Playwright starts Vite.
 * Local: Playwright starts its own backend (tests/e2e/backend.sh: port 8001, temp SQLite, no
 * backend/.env) and Vite on 5174 proxying to it, so `pnpm e2e` never writes to the docker
 * compose database. E2E_BASE_URL runs the suite against an app that is already up instead.
 */
const CI = Boolean(process.env.CI)
const external = process.env.E2E_BASE_URL
const API_PORT = 8001
const WEB_PORT = 5174
const baseURL = external ?? (CI ? 'http://localhost:5173' : `http://localhost:${String(WEB_PORT)}`)

const webServer: PlaywrightTestConfig['webServer'] = external
  ? undefined
  : CI
    ? [{ command: 'pnpm dev', url: baseURL, reuseExistingServer: false }]
    : [
        {
          command: 'bash tests/e2e/backend.sh',
          url: `http://localhost:${String(API_PORT)}/api/v1/health`,
          env: { E2E_API_PORT: String(API_PORT) },
          reuseExistingServer: false,
          timeout: 120_000,
        },
        {
          command: `pnpm dev --port ${String(WEB_PORT)} --strictPort`,
          url: baseURL,
          env: { API_PROXY_TARGET: `http://localhost:${String(API_PORT)}` },
          reuseExistingServer: false,
        },
      ]

export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: true,
  forbidOnly: CI,
  retries: CI ? 1 : 0,
  reporter: CI ? 'github' : 'list',
  use: { baseURL, trace: 'on-first-retry' },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  webServer,
})
