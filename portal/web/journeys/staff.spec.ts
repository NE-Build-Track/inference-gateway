import { expect, looksRight, STAFF, signIn, test } from './portal.ts'

test('a member of staff signs in', async ({ page, browserName }) => {
  await signIn(page, STAFF, `staff-b-${browserName}@example.com`)
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await looksRight(page)
})
