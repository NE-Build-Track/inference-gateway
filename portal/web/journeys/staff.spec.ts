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
