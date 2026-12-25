import { expect, looksRight, STAFF, signIn, test } from './portal.ts'

test('a member of staff signs in, and sees how it goes', async ({ page, browserName }) => {
  await signIn(page, STAFF, `staff-b-${browserName}@example.com`)
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await expect(page.getByRole('term').first()).toHaveText('Requests')
  await page.getByRole('link', { name: 'Last 31 days' }).click()
  await page.getByRole('link', { name: 'By day' }).click()
  await expect(page.getByRole('link', { name: 'By day' })).toHaveAttribute('aria-current', 'true')
  await expect(page).toHaveURL(/days=31&by=day/)
  await looksRight(page)
})

test('staff see what the gateway may spend, and add to it', async ({ page, browserName }) => {
  const zoe = `staff-e-${browserName}@example.com`
  await signIn(page, STAFF, zoe)
  await page.getByRole('link', { name: 'Network' }).click()
  await expect(page.getByRole('row', { name: /fake-model/ })).toContainText('3 of 4')
  await looksRight(page)
  await page.getByRole('button', { name: 'Add to the allowance' }).click()
  await page.getByLabel('Amount in USD').fill('20.5')
  await page.getByRole('button', { name: 'Continue' }).click()
  await looksRight(page)
  await page.getByRole('button', { name: 'Add $20.50' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.getByRole('link', { name: 'Change log' }).click()
  const change = page.getByRole('row').filter({ hasText: zoe })
  await expect(change).toContainText('Added to the allowance')
  await expect(change).toContainText('20.5')
  // The warning, with an allowance that is nearly spent.
  const amounts = { granted: '100', spent: '97', available: '3', warn_below: '20' }
  const json = { status: 'active', currency: 'usd', low: true, ...amounts }
  await page.route('**/api/allowance', (route) => route.fulfill({ json }))
  await page.goto(STAFF)
  await expect(page.getByText(/^Only \$3\.00 of the allowance is left/)).toBeVisible()
  await looksRight(page)
  await page.getByRole('link', { name: 'See the allowance' }).click()
  await expect(page.getByRole('heading', { name: 'Network' })).toBeVisible()
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})
