import { expect, looksRight, STAFF, signIn, test } from './portal.ts'

test('a member of staff signs in', async ({ page, browserName }) => {
  // The one staff address can have five codes an hour, so one browser is enough here.
  test.skip(browserName !== 'chromium')
  await signIn(page, STAFF, 'zoe@example.com')
  await expect(page.getByRole('heading', { name: 'Overview' })).toBeVisible()
  await looksRight(page)
})
