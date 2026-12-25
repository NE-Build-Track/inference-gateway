import { execFileSync } from 'node:child_process'
import { CUSTOMER, callModel, expect, looksRight, signIn, test } from './portal.ts'

test('a customer connects a program, and sees what it used and cost', async ({
  page,
  browserName,
}) => {
  test.slow()
  await signIn(page, CUSTOMER, `g-${browserName}@example.com`)
  await expect(page.getByRole('definition').first()).toHaveText('$5.00')
  await page.getByText('Without an SDK').click()
  const sample = (await page.locator('details[open] code').textContent()) ?? ''
  await looksRight(page)

  await page.getByRole('link', { name: 'Create a key' }).click()
  await expect(page.getByText('There are no keys yet.')).toBeVisible()
  await page.getByRole('button', { name: 'Create a key' }).click()
  await looksRight(page)
  await page.getByLabel('Name').fill('Laptop')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  const secret = (await page.locator('.secret').textContent()) ?? ''
  await page.getByRole('button', { name: 'I have it' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'Laptop' })).toContainText('Working')
  await looksRight(page)

  // What the page tells a customer to type must work as it stands.
  const typed = sample.replace('your key', secret)
  expect(execFileSync('bash', ['-c', typed], { encoding: 'utf8' })).toContain('Echo: Hello')

  await page.getByRole('link', { name: 'Usage' }).click()
  await expect(page.getByRole('row').filter({ hasText: 'fake-model' })).toHaveCount(2)
  await expect(page.getByRole('cell', { name: 'Succeeded' })).toBeVisible()
  await page.getByRole('link', { name: 'By day' }).click()
  await expect(page.getByRole('columnheader', { name: 'Day' })).toBeVisible()
  await looksRight(page)

  await page.getByRole('link', { name: 'Home' }).click()
  await expect(page.getByRole('definition').first()).toHaveText(/^\$4\.99/)

  await page.getByRole('link', { name: 'Keys' }).click()
  await page.getByRole('button', { name: 'Revoke Laptop' }).click()
  await looksRight(page)
  await page.getByRole('button', { name: 'Revoke', exact: true }).click()
  await expect(page.getByText('Revoked')).toBeVisible()
  expect(await callModel(secret), 'once revoked').toBe(401)
})
