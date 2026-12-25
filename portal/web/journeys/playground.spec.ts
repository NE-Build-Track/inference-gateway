import { execFile } from 'node:child_process'
import { promisify } from 'node:util'
import type { Page } from '@playwright/test'
import { CUSTOMER, expect, looksRight, signIn, test } from './portal.ts'

const run = promisify(execFile)
/** Playwright asks for colours, which Node would add to what it prints. */
const PLAIN = { ...process.env, FORCE_COLOR: '0' }

async function newKey(page: Page): Promise<string> {
  await page.goto(`${CUSTOMER}/keys`)
  await page.getByRole('button', { name: 'Create a key' }).click()
  await page.getByLabel('Name').fill('Samples')
  await page.getByRole('button', { name: 'Create', exact: true }).click()
  const secret = (await page.locator('.secret').textContent()) ?? ''
  await page.getByRole('button', { name: 'I have it' }).click()
  return secret
}

/** The two programs that the page gives for a request. */
async function samples(page: Page): Promise<{ python: string; javascript: string }> {
  const [python = '', javascript = ''] = await page
    .getByRole('region', { name: 'Code for this request' })
    .locator('code')
    .allTextContents()
  return { python, javascript }
}

/** Runs them as a customer would, once a key is put in, and gives what they print. */
async function printed(code: { python: string; javascript: string }, key: string) {
  const python = code.python.replace('your key', key)
  const javascript = code.javascript.replace('your key', key)
  const [one, other] = await Promise.all([
    run('uv', ['run', '--no-sync', 'python', '-c', python], { cwd: '../server' }),
    run('node', ['--input-type=module', '--eval', javascript], { env: PLAIN }),
  ])
  return [one.stdout, other.stdout]
}

/** Each signs in as a customer of their own, because they run at the same time. */
const TALKS = [
  ['h', 'chat', 'OpenAI: Chat'],
  ['i', 'responses', 'OpenAI: Responses'],
  ['j', 'messages', 'Anthropic: Messages'],
] as const

for (const [customer, place, title] of TALKS) {
  test(`a customer talks with a model in ${title}`, async ({ page, browserName }) => {
    test.slow()
    await signIn(page, CUSTOMER, `${customer}-${browserName}@example.com`)
    const key = await newKey(page)
    await page.goto(`${CUSTOMER}/playground/${place}`)
    await expect(page.getByRole('heading', { name: title })).toBeVisible()
    await page.getByLabel('Message').fill('Is the harbour open?')
    await page.getByLabel('Message').press('Enter')
    const talk = page.getByRole('region', { name: 'Conversation' })
    await expect(talk.getByRole('blockquote')).toHaveText('Is the harbour open?')
    await expect(page.locator('.receipt')).toContainText(/\d+ tokens in, \d+ tokens out\s*\$0\.0/)
    for (const said of await printed(await samples(page), key)) {
      expect(said).toContain('> Is the harbour open?')
    }
    await page.getByText('Settings').click()
    await looksRight(page)
    await page.getByLabel('Instructions for the model').fill('Be brief')
    await page.getByLabel('Message').fill('And tomorrow?')
    await page.getByRole('button', { name: 'Send', exact: true }).click()
    await expect(talk.getByText('It was told: Be brief')).toBeVisible()
    await expect(talk.getByRole('listitem')).toHaveCount(4)
  })
}

const TOOLS = {
  k: [
    ['completions', 'Go on with it', 'All is well', /All is well/],
    ['embeddings', 'Compare them', 'Each text became 1,024 numbers.', /^1024$/],
    ['moderation', 'Check it', 'Nothing harmful was found', /^false$/i],
    ['decisions', 'Ask', 'Which team should answer?', /returns/],
    ['compaction', 'Make it shorter', 'Tokens after', /22/],
  ],
  l: [
    ['token-count', 'Count its tokens', 'Sending it costs about', /^7$/],
    ['models', 'Ask', 'mock-chat', /^mock-chat$/m],
    ['messages-token-count', 'Count its tokens', 'Sending it costs about', /^7$/],
    ['anthropic-models', 'Ask', 'mock-chat', /^mock-chat$/m],
    ['system-one', 'Ask', 'Which team should answer?', /returns/],
    ['typesafe-models', 'Ask', 'mock-systemone', /^mock-systemone$/m],
  ],
} as const

for (const [customer, tools] of Object.entries(TOOLS)) {
  const names = tools.map(([place]) => place).join(', ')
  test(`a customer tries ${names}, and each gives code that works`, async ({
    page,
    browserName,
  }) => {
    test.slow()
    await signIn(page, CUSTOMER, `${customer}-${browserName}@example.com`)
    const key = await newKey(page)
    for (const [place, button, answer, prints] of tools) {
      await page.goto(`${CUSTOMER}/playground/${place}`)
      await page.getByRole('button', { name: button, exact: true }).click()
      await expect(page.getByRole('region', { name: /^Answers?$/ })).toContainText(answer)
      await expect(page.locator('.receipt')).toContainText(/\$0\.0|Free/)
      for (const said of await printed(await samples(page), key)) {
        expect(said.trim(), `${place} as code`).toMatch(prints)
      }
      await looksRight(page)
    }
  })
}
