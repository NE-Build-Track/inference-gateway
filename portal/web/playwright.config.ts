import { defineConfig, devices } from '@playwright/test'

/** A microphone that hears a tone, and that nobody is asked about. */
const FAKE = ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream']
const FAKED = { 'media.navigator.streams.fake': true, 'media.navigator.permission.disabled': true }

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
    { name: 'chromium', use: { ...devices['Desktop Chrome'], launchOptions: { args: FAKE } } },
    {
      name: 'firefox',
      use: { ...devices['Desktop Firefox'], launchOptions: { firefoxUserPrefs: FAKED } },
    },
    // It has no stand-in for a microphone.
    { name: 'webkit', use: devices['Desktop Safari'] },
  ],
  webServer: {
    command: 'uv run python scripts/local.py',
    cwd: '../server',
    url: `http://localhost:${Number(process.env.LOCAL_PORT ?? 18102) + 1}/healthz`,
    // Words needn't arrive slowly for a test.
    env: { LOCAL_WORD_SECONDS: '0' },
    gracefulShutdown: { signal: 'SIGINT', timeout: 5000 },
  },
})
