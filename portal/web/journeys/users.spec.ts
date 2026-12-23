import { CUSTOMER, expect, GATEWAY, looksRight, STAFF, signIn, test } from './portal.ts'

async function callModel(key: string): Promise<number> {
  const answer = await fetch(`${GATEWAY}/v1/chat/completions`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ model: 'fake-model', messages: [{ role: 'user', content: 'Hi' }] }),
  })
  return answer.status
}

test('a user is added, given credit and a key, and later disabled', async ({
  page,
  browser,
  browserName,
}) => {
  test.slow()
  const name = `Nia ${browserName}`
  const email = `nia-${browserName}@example.com`
  await signIn(page, STAFF, `staff-a-${browserName}@example.com`)
  await page.getByRole('link', { name: 'Users' }).click()
  await expect(page.getByRole('link', { name: 'Ann' })).toBeVisible()
  await looksRight(page)

  await page.getByRole('button', { name: 'Add a user' }).click()
  await looksRight(page)
  await page.getByLabel('Name', { exact: true }).fill(name)
  await page.getByLabel('Email address (optional)').fill(email)
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name })).toBeVisible()

  await page.getByRole('button', { name: 'Create a key' }).click()
  await looksRight(page)
  await page.getByLabel('Name').fill('Laptop')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  const secret = (await page.locator('.secret').textContent()) ?? ''
  await looksRight(page)
  await page.getByRole('button', { name: 'I have it' }).click()
  await expect(page.getByText(secret)).toHaveCount(0)
  expect(await callModel(secret), 'without a balance').toBe(429)

  await page.getByRole('button', { name: 'Add credit' }).click()
  await page.getByLabel('Amount in USD').fill('20')
  await page.getByLabel('Reason').fill('Invoice 7')
  await page.getByRole('button', { name: 'Continue' }).click()
  await looksRight(page)
  await page.getByRole('button', { name: 'Give $20.00' }).click()
  await expect(page.getByRole('cell', { name: 'Invoice 7' })).toBeVisible()
  await looksRight(page)
  expect(await callModel(secret), 'with a balance').toBe(200)

  const customer = await (await browser.newContext()).newPage()
  await signIn(customer, CUSTOMER, email)

  await page.getByRole('button', { name: 'Disable' }).click()
  await page.getByRole('dialog').getByRole('button', { name: 'Disable' }).click()
  await expect(page.getByText('Disabled')).toBeVisible()
  expect(await callModel(secret), 'once disabled').toBe(401)
  await customer.reload()
  await expect(customer.getByRole('heading', { name: 'Sign in' })).toBeVisible()
})
