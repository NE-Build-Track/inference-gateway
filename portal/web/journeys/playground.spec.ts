import { readFile } from 'node:fs/promises'
import type { Page, TestInfo } from '@playwright/test'
import { CUSTOMER, expect, looksRight, signIn, test } from './portal.ts'
import { made, newKey, printed, printedInTurn, samples } from './samples.ts'

/** Each signs in as a customer of their own, because they run at the same time. */
const TALKS = [
  ['h', 'chat', 'OpenAI: Chat'],
  ['i', 'responses', 'OpenAI: Responses'],
  ['j', 'messages', 'Anthropic: Messages'],
] as const

for (const [customer, place, title] of TALKS) {
  test(`a customer talks with a model in ${title}`, async ({ page, browserName }, info) => {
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
    for (const said of await printed(await samples(page), key, info.outputPath())) {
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
  }, info) => {
    test.slow()
    await signIn(page, CUSTOMER, `${customer}-${browserName}@example.com`)
    const key = await newKey(page)
    for (const [place, button, answer, prints] of tools) {
      await page.goto(`${CUSTOMER}/playground/${place}`)
      await page.getByRole('button', { name: button, exact: true }).click()
      await expect(page.getByRole('region', { name: /^Answers?$/ })).toContainText(answer)
      await expect(page.locator('.receipt')).toContainText(/\$0\.0|Free/)
      for (const said of await printed(await samples(page), key, info.outputPath())) {
        expect(said.trim(), `${place} as code`).toMatch(prints)
      }
      await looksRight(page)
    }
  })
}

/** Downloads what the page made, under another name than the programs use, and gives its path. */
async function kept(page: Page, name: string, info: TestInfo): Promise<string> {
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: `Download ${name}` }).click(),
  ])
  const path = info.outputPath(`kept-${name}`)
  await download.saveAs(path)
  return path
}

const PNG = Buffer.from([0x89, 0x50, 0x4e, 0x47])

test('a customer makes a picture and changes it, and each gives code that works', async ({
  page,
  browserName,
}, info) => {
  test.slow()
  await signIn(page, CUSTOMER, `m-${browserName}@example.com`)
  const key = await newKey(page)
  await page.goto(`${CUSTOMER}/playground/image-generation?model=mock-image`)
  await page.getByLabel('How many').fill('2')
  await page.getByRole('button', { name: 'Make it' }).click()
  await expect(page.locator('.receipt')).toContainText('$0.06')
  await expect(page.getByRole('img', { name: /^Picture \d of 2, made from: A light/ })).toHaveCount(
    2,
  )
  await looksRight(page)
  const first = await kept(page, 'picture-1.png', info)
  const second = await kept(page, 'picture-2.png', info)
  const all = [await readFile(first), await readFile(second)]
  expect(all[0]?.subarray(0, 4)).toEqual(PNG)
  expect(all[0]).not.toEqual(all[1])
  // The mock makes the same picture from the same words.
  const again = await made(await samples(page), key, info.outputPath(), 'picture-2.png')
  expect(again).toEqual([all[1], all[1]])

  for (const [place, label, button] of [
    ['image-edits', 'Your picture, or several', 'Change it'],
    ['image-variations', 'Your picture', 'Make others like it'],
  ] as const) {
    await page.goto(`${CUSTOMER}/playground/${place}`)
    await page.getByLabel(label).setInputFiles(place === 'image-edits' ? [first, second] : first)
    await page.getByRole('button', { name: button }).click()
    await expect(page.getByRole('img', { name: /^The picture/ })).toBeVisible()
    await expect(page.locator('.receipt')).toContainText('$0.03')
    await looksRight(page)
    const shown = await readFile(await kept(page, 'picture-1.png', info))
    const same = await made(await samples(page), key, info.outputPath(), 'picture-1.png')
    expect(same).toEqual([shown, shown])
  }
})

test('a customer hears a text and writes it down again, and each gives code that works', async ({
  page,
  browserName,
}, info) => {
  test.slow()
  await signIn(page, CUSTOMER, `n-${browserName}@example.com`)
  const key = await newKey(page)
  await page.goto(`${CUSTOMER}/playground/speech`)
  await page.getByRole('button', { name: 'Read it aloud' }).click()
  const player = page.getByLabel('The text, read aloud')
  await expect.poll(() => player.evaluate((one: HTMLAudioElement) => one.duration)).toBeCloseTo(2)
  await expect(page.locator('.receipt')).toContainText('46 characters')
  await looksRight(page)
  const sound = await kept(page, 'speech.wav', info)
  const heard = await readFile(sound)
  const again = await made(await samples(page), key, info.outputPath(), 'speech.wav')
  expect(again).toEqual([heard, heard])

  for (const place of ['transcription', 'translation']) {
    await page.goto(`${CUSTOMER}/playground/${place}`)
    await page.getByLabel('Recording').setInputFiles(sound)
    await page.getByRole('button', { name: 'Write it down' }).click()
    await expect(page.getByText('The recording is 2.0 seconds long.')).toBeVisible()
    await expect(page.locator('.receipt')).toContainText('$0.02')
    for (const said of await printed(await samples(page), key, info.outputPath())) {
      expect(said).toContain('The recording is 2.0 seconds long.')
    }
    await page.getByLabel('Write it as').selectOption('Text with times')
    await page.getByRole('button', { name: 'Write it down' }).click()
    await expect(page.getByRole('row', { name: /^0:01\.0 0:02\.0/ })).toBeVisible()
    await looksRight(page)
  }
})

test('a customer talks with a model out loud, and the call gives code that works', async ({
  page,
  browserName,
}, info) => {
  test.slow()
  await signIn(page, CUSTOMER, `o-${browserName}@example.com`)
  const key = await newKey(page)
  await page.goto(`${CUSTOMER}/playground/realtime`)
  await expect(page.getByRole('button', { name: 'Start the call' })).toBeVisible()
  await looksRight(page)
  const spoken = browserName !== 'webkit'
  if (!spoken) await page.getByLabel('Use the microphone').uncheck()
  await page.getByRole('button', { name: 'Start the call' }).click()
  const talk = page.getByRole('region', { name: 'Conversation' })
  if (spoken) {
    await expect(page.getByRole('status')).toHaveText('Hearing you')
    await page.getByRole('button', { name: 'Microphone off' }).click()
    await expect(talk.getByText(/I heard: \d+\.\d seconds of sound/)).toBeVisible()
  }
  await page.getByLabel('Or type what you want to say').fill('Is the harbour open?')
  await page.keyboard.press('Enter')
  await expect(
    talk.getByText(/I heard: Is the harbour open\?.* short and friendly\.$/),
  ).toBeVisible()
  await looksRight(page)
  await page.getByRole('button', { name: 'Hang up' }).click()
  await expect(page.locator('.receipt')).toContainText(/seconds? of audio\s*\$0\.\d/)
  await looksRight(page)
  for (const said of await printedInTurn(await samples(page), key, info.outputPath())) {
    expect(said).toContain('I heard: Good morning. I was told: Keep your answers short')
  }
})
