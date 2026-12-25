import { CUSTOMER, codeFor, expect, looksRight, STAFF, signIn, test } from './portal.ts'

test('a customer signs in, stays signed in, and signs out', async ({ page }, info) => {
  await page.goto(CUSTOMER)
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await expect(page).toHaveTitle('Sign in · Relaywell')
  await looksRight(page)
  const email = `a-${info.project.name}@example.com`
  await signIn(page, CUSTOMER, email)
  await expect(page.getByRole('heading', { name: 'Home' })).toBeVisible()
  await expect(page.getByText(email)).toBeVisible()
  await looksRight(page)
  await page.reload()
  await expect(page.getByText(email)).toBeVisible()
  expect(await page.evaluate(() => document.cookie), 'no script can read the session').toBe('')
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByLabel('Email address')).toBeVisible()
  await page.reload()
  await expect(page.getByLabel('Email address')).toBeVisible()
})

test('a wrong code is refused in words, and the right one still works', async ({ page }, info) => {
  const email = `b-${info.project.name}@example.com`
  await page.goto(CUSTOMER)
  await page.getByLabel('Email address').fill(email)
  await page.getByRole('button', { name: 'Send me a code' }).click()
  const code = await codeFor(email)
  await page.getByLabel('Code').fill(code === '000000' ? '000001' : '000000')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('That code is wrong or has ended')
  await looksRight(page)
  await page.getByLabel('Code').fill(`${code.slice(0, 3)} ${code.slice(3)}`)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
})

test('an unknown address sees what a known one sees', async ({ page }) => {
  await page.goto(CUSTOMER)
  await page.getByLabel('Email address').fill('nobody@example.com')
  await page.getByRole('button', { name: 'Send me a code' }).click()
  await expect(page.getByRole('heading', { name: 'Check your email' })).toBeVisible()
  await expect(page.getByText('If nobody@example.com has an account')).toBeVisible()
})

test('a customer is not staff', async ({ page }, info) => {
  await signIn(page, CUSTOMER, `c-${info.project.name}@example.com`)
  await page.goto(STAFF)
  await expect(page.getByLabel('Email address')).toBeVisible()
})

test('signing in needs only the keyboard', async ({ page, browserName }, info) => {
  const email = `d-${info.project.name}@example.com`
  // Safari moves between buttons and links with this key, unless its settings say otherwise.
  const tab = browserName === 'webkit' ? 'Alt+Tab' : 'Tab'
  await page.goto(CUSTOMER)
  await expect(page.getByLabel('Email address')).toBeVisible()
  await page.keyboard.press(tab)
  await page.keyboard.type(email)
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('Code')).toBeFocused()
  await page.keyboard.type(await codeFor(email))
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
  await page.keyboard.press(tab)
  await expect(page.getByRole('link', { name: 'Skip to the page' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('main')).toBeFocused()
})
