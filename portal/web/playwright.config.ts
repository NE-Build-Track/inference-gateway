import { defineConfig, devices } from '@playwright/test'

/** Whole journeys against the real portal server and gateway. Build the sites first. */
export default defineConfig({
  testDir: 'journeys',
  fullyParallel: true,
  forbidOnly: Boolean(process.env.CI),
  workers: 3,
  timeout: 15_000,
  expect: { timeout: 5000 },
  reporter: [['list']],
  use: { trace: 'retain-on-failure' },
  projects: [
    { name: 'chromium', use: devices['Desktop Chrome'] },
    { name: 'firefox', use: devices['Desktop Firefox'] },
    { name: 'webkit', use: devices['Desktop Safari'] },
  ],
  webServer: {
    command: 'uv run python scripts/local.py',
    cwd: '../server',
    url: 'http://localhost:18103/healthz',
    gracefulShutdown: { signal: 'SIGINT', timeout: 5000 },
  },
})
