import { AxeBuilder } from '@axe-core/playwright'
import { test as base, expect, type Page } from '@playwright/test'

export { expect }

const PORT = Number(process.env.LOCAL_PORT ?? 18102)
export const STAFF = `http://localhost:${PORT}`
export const CUSTOMER = `http://localhost:${PORT + 1}`
const MAIL = `http://localhost:${PORT + 2}`
const GATEWAY = `http://127.0.0.1:${PORT + 3}`

type Sent = { to: string[]; text: string }

/** A page that fails its test if the browser reports a script error or something the policy blocks. */
export const test = base.extend<{ network: undefined; page: Page }>({
  network: [
    async ({ context }, use, info) => {
      // Each test comes from a network address of its own, so they don't share the hourly limit.
      const id = Number.parseInt(info.testId.slice(-6), 36) % 60_000
      const address = `10.${info.workerIndex % 250}.${id >> 8}.${id & 255}`
      await context.setExtraHTTPHeaders({ 'X-Forwarded-For': address })
      await use(undefined)
    },
    { auto: true },
  ],
  page: async ({ page }, use) => {
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    page.on('console', (message) => {
      // The browser reports every refused call, and being signed out is one.
      if (message.type() === 'error' && !/status of 40[01]/.test(message.text())) {
        errors.push(message.text())
      }
    })
    await use(page)
    expect(errors).toEqual([])
  },
})

/** Waits for the newest email to this address that has the pattern in it, and gives that part. */
async function mailed(email: string, pattern: RegExp): Promise<string> {
  let found = ''
  await expect
    .poll(async () => {
      const sent = (await (await fetch(MAIL)).json()) as Sent[]
      const mine = sent.filter(({ to, text }) => to[0] === email && pattern.test(text))
      found = mine.at(-1)?.text.match(pattern)?.[0] ?? ''
      return found
    })
    .not.toBe('')
  return found
}

export function codeFor(email: string): Promise<string> {
  return mailed(email, /\b\d{6}\b/)
}

/** The link in the invitation. */
export function invitedTo(email: string): Promise<string> {
  return mailed(email, /^http\S+$/m)
}

export async function signIn(page: Page, site: string, email: string): Promise<void> {
  await page.goto(site)
  await page.getByLabel('Email address').fill(email)
  await page.getByRole('button', { name: 'Send me a code' }).click()
  await expect(page.getByLabel('Code')).toBeFocused()
  await page.getByLabel('Code').fill(await codeFor(email))
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
}

/** Checks the page as it stands in both themes, and that it fits a small phone. */
export async function looksRight(page: Page): Promise<void> {
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme })
    // What is still fading in has too little contrast. Safari cancels a fade when the theme changes.
    await page.evaluate(() =>
      Promise.allSettled(document.getAnimations().map((one) => one.finished)),
    )
    const { violations } = await new AxeBuilder({ page }).analyze()
    expect(violations.map((v) => `${colorScheme}: ${v.id} ${v.nodes[0]?.html}`)).toEqual([])
  }
  const size = page.viewportSize()
  await page.setViewportSize({ width: 320, height: 640 })
  const wide = await page.evaluate(() => document.documentElement.scrollWidth)
  expect(wide, 'the page scrolls sideways on a phone').toBeLessThanOrEqual(320)
  if (size) await page.setViewportSize(size)
}

/** Uses a key as a customer's program would, and gives the answer's status. */
export async function callModel(key: string): Promise<number> {
  const answer = await fetch(`${GATEWAY}/v1/chat/completions`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({ model: 'mock-chat', messages: [{ role: 'user', content: 'Hi' }] }),
  })
  return answer.status
}

/** Waits until none of a customer's requests is running. The gateway notes how one ended a moment
 * after its answer, and the page reads that once. */
export async function settled(page: Page): Promise<void> {
  const hourAgo = Math.floor(Date.now() / 1000) - 3600
  await expect
    .poll(async () => {
      const answer = await page.request.get(`${CUSTOMER}/api/requests?start_time=${hourAgo}`)
      const { data } = (await answer.json()) as { data: { outcome: string }[] }
      return data.filter(({ outcome }) => outcome === 'running').length
    })
    .toBe(0)
}
