import { CUSTOMER, expect, looksRight, test } from './portal.ts'

test('anyone can read the models and prices, even without scripts', async ({ browser }) => {
  const context = await browser.newContext({ javaScriptEnabled: false })
  const page = await context.newPage()
  const answer = await page.goto(`${CUSTOMER}/models`)
  expect(answer?.headers()['x-robots-tag']).toBeUndefined()
  await expect(page).toHaveTitle('Models and prices · Relaywell')
  await expect(page.locator('link[rel=canonical]')).toHaveAttribute('href', `${CUSTOMER}/models`)
  const price = page.getByRole('row').filter({ hasText: 'fake-model' })
  await expect(price.getByRole('cell')).toHaveText(['$1.00', '$1.00', '$2.00'])
  await context.close()
})

test('the page of models leads to signing in, and back', async ({ page }) => {
  await page.goto(CUSTOMER)
  await page.getByRole('link', { name: 'See the models and their prices' }).click()
  await expect(page.getByRole('heading', { name: 'Models and prices' })).toBeVisible()
  await looksRight(page)
  await page.getByRole('link', { name: 'Your account' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  const icon = await page.request.get(`${CUSTOMER}/icon.png`)
  expect(icon.headers()['content-type']).toBe('image/png')
})
