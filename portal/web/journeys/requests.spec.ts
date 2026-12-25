import type { Page } from '@playwright/test'
import { callModel, expect, looksRight, STAFF, signIn, test } from './portal.ts'

async function go(page: Page, place: string): Promise<void> {
  await page.getByRole('navigation').getByRole('link', { name: place }).click()
  await expect(page.getByRole('heading', { name: place, level: 1 })).toBeVisible()
}

test('a charge is given back, and the change log tells who did it', async ({
  page,
  browserName,
}) => {
  test.slow()
  const staff = `staff-c-${browserName}@example.com`
  const user = `B-${browserName}`
  await signIn(page, STAFF, staff)
  await go(page, 'Users')
  await page.getByRole('link', { name: user, exact: false }).click()
  // When the credits come, they push down what is below them.
  await expect(page.getByRole('cell', { name: 'A first credit' })).toBeVisible()
  await page.getByRole('button', { name: 'Create a key' }).click()
  await page.getByLabel('Name').fill('Laptop')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  const secret = (await page.locator('.secret').textContent()) ?? ''
  await page.getByRole('button', { name: 'I have it' }).click()
  for (let i = 0; i < 51; i += 1) expect(await callModel(secret)).toBe(200)

  await page.getByRole('link', { name: 'Their requests' }).click()
  await expect(page.getByText(/Only requests of/)).toContainText(user, { ignoreCase: true })
  await expect(page.getByRole('row')).toHaveCount(51)
  await page.getByRole('button', { name: 'Show more' }).click()
  await expect(page.getByRole('row')).toHaveCount(52)
  await looksRight(page)

  await page.getByRole('row').nth(1).getByRole('link').click()
  await expect(page.getByRole('heading', { name: 'Charge' })).toBeVisible()
  await looksRight(page)
  await page.getByRole('button', { name: 'Correct the charge' }).click()
  await looksRight(page)
  await page.getByLabel('Amount in USD').fill('1.5')
  await page.getByLabel('Reason').fill('Broken answer')
  await page.getByRole('button', { name: 'Continue' }).click()
  await looksRight(page)
  await page.getByRole('button', { name: 'Give $1.50 back' }).click()
  await expect(page.getByRole('cell', { name: 'Broken answer' })).toBeVisible()

  await go(page, 'Change log')
  const change = page.getByRole('row').filter({ hasText: staff })
  await expect(change.first()).toContainText('Corrected a charge')
  await expect(change.first()).toContainText('amount: -1.5')
  await expect(change.nth(1)).toContainText('Created a key')
  await looksRight(page)

  await go(page, 'Overview')
  await page.getByRole('link', { name: 'By user' }).click()
  await expect(
    page.getByRole('row').filter({ hasText: user }).getByRole('cell').first(),
  ).toHaveText('51')
  await looksRight(page)
})

test('a model goes on sale and off again', async ({ page, browserName }) => {
  test.slow()
  const model = `new-model-${browserName}`
  await signIn(page, STAFF, `staff-d-${browserName}@example.com`)
  await go(page, 'Prices')
  await looksRight(page)
  await page.getByRole('button', { name: 'Set a price' }).click()
  await looksRight(page)
  await page.getByLabel('Model', { exact: true }).fill(model)
  await page.getByLabel('Images').check()
  await page.getByLabel('Per image').fill('0.04')
  await page.getByLabel('Name of this version').fill(`first-${browserName}`)
  await page.getByRole('button', { name: 'Continue' }).click()
  await looksRight(page)
  await page.getByRole('button', { name: 'Set this price' }).click()
  await expect(page.getByRole('row', { name: model })).toContainText('$0.04 an image')
  await page.getByRole('button', { name: `Stop selling ${model}` }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Stop selling' }).click()
  await expect(page.getByRole('button', { name: `Stop selling ${model}` })).toHaveCount(0)
  await page
    .getByText(/Earlier prices/)
    .first()
    .click()
  await expect(page.getByRole('row', { name: model })).toBeVisible()
  await looksRight(page)
})
