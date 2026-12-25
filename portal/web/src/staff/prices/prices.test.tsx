import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import type { PriceRecord } from '../../api/generated/staff.ts'
import { answers, refusal, ann as zoe } from '../../test/answers.ts'
import { StaffApp } from '../StaffApp.tsx'

const chat: PriceRecord = {
  version: 'v2',
  model: 'chat',
  currency: 'usd',
  unit: 'token',
  active: true,
  input_rate: '0.60',
  cached_rate: '0.06',
  output_rate: '2',
  per_minute: null,
  per_million_characters: null,
  per_image: null,
  hold: '0.05',
}
const none = { input_rate: '0', cached_rate: null, output_rate: '0' }
const old = { ...chat, version: 'v1', active: false, cached_rate: null, input_rate: '9' }
const voice = {
  ...chat,
  ...none,
  version: 'm1',
  model: 'voice',
  unit: 'minute',
  per_minute: '0.08',
}
const speech = {
  ...chat,
  ...none,
  version: 's1',
  model: 'speech',
  unit: 'character',
  per_million_characters: '15',
}
const image = {
  ...chat,
  ...none,
  version: 'i1',
  model: 'image',
  unit: 'image',
  per_image: '0.04',
}

function open(given: Parameters<typeof answers>[0] = {}) {
  const asked = answers({
    'GET /api/session': zoe,
    'GET /api/prices': { body: { data: [chat, old, voice, speech, image] } },
    ...given,
  })
  history.replaceState(null, '', '/prices')
  return () => asked.filter((a) => !a.call.startsWith('GET'))
}

const text = (elements: Element[]) => elements.map((element) => element.textContent)

beforeEach(() => vi.useFakeTimers({ now: Date.UTC(2026, 11, 23, 15, 4, 5), toFake: ['Date'] }))
afterEach(() => {
  vi.useRealTimers()
  history.replaceState(null, '', '/')
})

test('shows what is for sale in words, and earlier prices on request', async () => {
  open()
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('rowheader', { name: 'chat' })).toBeVisible()
  const rows = page.getByRole('row').elements().slice(1)
  expect(rows.map((row) => text([...row.children].slice(0, 4)))).toEqual([
    ['chat', '$0.60 in, $0.06 cached, $2.00 out per million tokens', '$0.05', 'v2'],
    ['voice', '$0.08 a minute', '$0.05', 'm1'],
    ['speech', '$15.00 per million characters', 'The whole charge', 's1'],
    ['image', '$0.04 an image', 'The whole charge', 'i1'],
  ])
  await page.getByText('Earlier prices (1)').click()
  await expect
    .element(page.getByRole('cell', { name: '$9.00 in, $2.00 out per million tokens' }))
    .toBeVisible()
})

test('a new price is set after showing the one it replaces', async () => {
  const sent = open({
    'POST /api/prices': [refusal(409, 'That version is used already'), { status: 201, body: {} }],
  })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Set a price' }).click()
  await page.getByLabelText('Model').fill('chat')
  await page.getByLabelText('Input, per million tokens', { exact: true }).fill('0.7')
  await page.getByLabelText('Output, per million tokens').fill('2.5')
  await page.getByRole('button', { name: 'Continue' }).click()
  const dialog = page.getByRole('dialog', { name: 'Change the price of chat?' })
  await expect.element(dialog).toBeVisible()
  expect(text(dialog.getByRole('definition').elements())).toEqual([
    '$0.60 in, $0.06 cached, $2.00 out per million tokens',
    '$0.70 in, $2.50 out per million tokens',
  ])
  expect(sent()).toEqual([])
  await dialog.getByRole('button', { name: 'Set this price' }).click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent('That version is used already')
  await dialog.getByRole('button', { name: 'Change something' }).click()
  await expect.element(page.getByLabelText('Name of this version')).toHaveValue('2026-12-23T150405')
  await page.getByLabelText('Name of this version').fill('v3')
  await page.getByLabelText('Cached input, per million tokens (optional)').fill('0.1')
  await page.getByLabelText('Held while a request runs (optional)').fill('0.2')
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent('')
  await dialog.getByRole('button', { name: 'Set this price' }).click()
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
  const tokens = {
    model: 'chat',
    currency: 'USD',
    input_per_million: '0.7',
    output_per_million: '2.5',
  }
  expect(sent().map((a) => a.body)).toEqual([
    { ...tokens, version: '2026-12-23T150405' },
    { ...tokens, version: 'v3', cached_input_per_million: '0.1', hold: '0.2' },
  ])
})

test.each([
  ['Minutes of voice or recording', 'Per minute', 'per_minute', '$3.00 a minute'],
  [
    'Characters spoken',
    'Per million characters',
    'per_million_characters',
    '$3.00 per million characters',
  ],
  ['Images', 'Per image', 'per_image', '$3.00 an image'],
])('a price by %s sends only that rate', async (unit, label, field, words) => {
  const sent = open({ 'POST /api/prices': { status: 201, body: {} } })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Set a price' }).click()
  await page.getByLabelText('Model').fill('new-one')
  await page.getByLabelText(unit).click()
  await page.getByLabelText(label).fill('3')
  await page.getByRole('button', { name: 'Continue' }).click()
  const dialog = page.getByRole('dialog', { name: 'Change the price of new-one?' })
  await expect.element(dialog.getByText('Not for sale')).toBeVisible()
  await expect.element(dialog.getByText(words)).toBeVisible()
  await dialog.getByRole('button', { name: 'Set this price' }).click()
  await expect.element(dialog).not.toBeInTheDocument()
  expect(sent()[0]?.body).toEqual({
    model: 'new-one',
    currency: 'USD',
    version: '2026-12-23T150405',
    [field]: '3',
  })
})

test('a price that is not an amount is never sent', async () => {
  const sent = open()
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Set a price' }).click()
  await page.getByLabelText('Model').fill('chat')
  await page.getByLabelText('Input, per million tokens', { exact: true }).fill('-1')
  await page.getByRole('button', { name: 'Continue' }).click()
  await expect
    .element(page.getByLabelText('Input, per million tokens', { exact: true }))
    .toBeInvalid()
  await page.getByRole('button', { name: 'Cancel' }).click()
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
  expect(sent()).toEqual([])
})

test('a model is taken off sale after asking', async () => {
  const sent = open({ 'POST /api/prices/v2/retire': [refusal(404, 'Unknown price version'), {}] })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Stop selling chat' }).click()
  const dialog = page.getByRole('dialog', { name: 'Stop selling chat?' })
  await dialog.getByRole('button', { name: 'Stop selling' }).click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent('Unknown price version')
  await dialog.getByRole('button', { name: 'Stop selling' }).click()
  await expect.element(dialog).not.toBeInTheDocument()
  expect(sent()).toHaveLength(2)
})
