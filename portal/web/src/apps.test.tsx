import { afterEach, expect, test } from 'vitest'
import { render } from 'vitest-browser-react'
import { CustomerApp } from './customer/CustomerApp.tsx'
import { StaffApp } from './staff/StaffApp.tsx'
import { ann, answers } from './test/answers.ts'

afterEach(() => history.replaceState(null, '', '/'))

test.each([
  ['staff', StaffApp, 'Overview'],
  ['customer', CustomerApp, 'Home'],
] as const)(
  'the %s app opens at its first page, and names a page it lacks',
  async (_, App, first) => {
    answers({ 'GET /api/session': ann })
    history.replaceState(null, '', '/nothing')
    const page = await render(<App />)
    await expect.element(page.getByRole('heading', { name: 'There is no such page' })).toBeVisible()
    await page.getByRole('link', { name: 'Go to the first page' }).click()
    await expect.element(page.getByRole('heading', { name: first })).toBeVisible()
  },
)
