import react from '@vitejs/plugin-react'
import { playwright } from '@vitest/browser-playwright'
import { defineConfig } from 'vitest/config'
import { brandPlugin } from './brand.plugin.ts'

export default defineConfig({
  plugins: [react(), brandPlugin()],
  server: { fs: { allow: ['.', '../brand'] } },
  test: {
    include: ['src/**/*.test.{ts,tsx}'],
    browser: {
      enabled: true,
      headless: true,
      provider: playwright({
        actionTimeout: 3000,
        contextOptions: { locale: 'en-US', timezoneId: 'America/New_York' },
      }),
      instances: [{ browser: 'chromium' }],
      screenshotFailures: false,
    },
    restoreMocks: true,
    testTimeout: 8000,
    coverage: {
      include: ['src/**/*.{ts,tsx}'],
      exclude: ['src/api/generated/**', 'src/test/**', 'src/**/*.d.ts', 'src/**/*.types.ts'],
      reporter: ['text'],
      thresholds: { lines: 95, branches: 95, functions: 95, statements: 95 },
    },
  },
})
