import { afterEach, expect, test } from 'vitest'
import { userEvent } from 'vitest/browser'
import { render } from 'vitest-browser-react'
import type { AllowanceRecord, RunnerRecord, SupplyRecord } from '../../api/generated/staff.ts'
import { answers, refusal, ann as zoe } from '../../test/answers.ts'
import { StaffApp } from '../StaffApp.tsx'
import { noticeOf, runnersOf, warningOf } from './network.model.ts'

const enough: AllowanceRecord = {
  status: 'active',
  currency: 'usd',
  granted: '100',
  spent: '12.5',
  available: '87.500000000',
  warn_below: '20',
  low: false,
}
const little: AllowanceRecord = { ...enough, spent: '97', available: '3.000000000', low: true }
const runner: RunnerRecord = {
  orchestrator: 'https://one.example:9000',
  endpoints: ['chat_completions', 'messages'],
  capacity: 4,
  free: 3,
  price_usd: '0.00001388888888888889',
  unit: 'seconds',
}
const supply: SupplyRecord = {
  fresh: true,
  observed: 1_790_000_000,
  data: [
    { model: 'chat', app: 'x/chat', mode: 'native', runners: [runner] },
    { model: 'voice', app: 'x/voice', mode: 'realtime', runners: [] },
  ],
}
const ADD = 'POST /api/allowance/additions'

function open(given: Parameters<typeof answers>[0] = {}) {
  const asked = answers({
    'GET /api/session': zoe,
    'GET /api/allowance': { body: enough },
    'GET /api/runners': { body: supply },
    ...given,
  })
  history.replaceState(null, '', '/network')
  return () => asked.filter(({ call }) => call === ADD).map(({ body }) => body)
}

const text = (elements: Element[]) => elements.map((element) => element.textContent)

afterEach(() => history.replaceState(null, '', '/'))

test('shows what is left, and which runners were found', async () => {
  open()
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('rowheader', { name: 'chat' })).toBeVisible()
  expect(text(page.getByRole('definition').elements())).toEqual([
    ...['$87.50', '$12.50', '$100.00', '$20.00'],
  ])
  const rows = page.getByRole('row').elements().slice(1)
  expect(rows.map((row) => text([...row.children]))).toEqual([
    ['chat', 'https://one.example:9000', 'chat completions, messages', '3 of 4', '$0.05 an hour'],
    ['voice', 'No runner found, so nobody can use this model now'],
  ])
  await expect.element(page.getByText(/^Read from the network at Sep/)).toBeVisible()
  expect(page.getByRole('status').elements()).toEqual([])
})

test('adds to the allowance once it is confirmed, and shows the new amount', async () => {
  const added = { ...enough, granted: '120.5', available: '108.000000000' }
  const sent = open({ 'GET /api/allowance': [{ body: enough }, { body: added }], [ADD]: {} })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Add to the allowance' }).click()
  await page.getByLabelText('Amount in USD').fill('20')
  await page.getByRole('button', { name: 'Continue' }).click()
  await page.getByRole('button', { name: 'Change the amount' }).click()
  await expect.element(page.getByLabelText('Amount in USD')).toHaveValue('20')
  await page.getByLabelText('Amount in USD').fill('20.5')
  await page.getByRole('button', { name: 'Continue' }).click()
  const dialog = page.getByRole('dialog', { name: 'Add $20.50 to the allowance?' })
  expect(text(dialog.getByRole('definition').elements())).toEqual(['$87.50', '$108.00'])
  expect(sent()).toEqual([])
  await dialog.getByRole('button', { name: 'Add $20.50' }).click()
  await expect.element(dialog).not.toBeInTheDocument()
  await expect.element(page.getByText('$108.00')).toBeVisible()
  expect(sent()).toEqual([{ amount: '20.5', operation_id: expect.stringMatching(/^[\w-]{36}$/) }])
})

test('a second try carries the same ID, so the amount counts once', async () => {
  const unsure = refusal(503, "The payment provider hasn't confirmed this yet.")
  const sent = open({ [ADD]: [unsure, refusal(409, 'x'), {}] })
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Add to the allowance' }).click()
  await page.getByLabelText('Amount in USD').fill('5')
  await page.getByRole('button', { name: 'Continue' }).click()
  const add = page.getByRole('button', { name: 'Add $5.00' })
  await add.click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent("The payment provider hasn't confirmed this yet.")
  await add.click()
  await expect
    .element(page.getByRole('alert'))
    .toHaveTextContent(
      'An earlier try may have gone through after all. Close this, and check before you try again',
    )
  await add.click()
  await expect.element(page.getByRole('dialog')).not.toBeInTheDocument()
  expect(sent()).toHaveLength(3)
  expect(new Set(sent().map((body) => JSON.stringify(body))).size).toBe(1)
})

test.each(['0', '-5', '0.0000001', 'lots', '1e3'])('refuses %s as an amount', async (amount) => {
  const sent = open()
  const page = await render(<StaffApp />)
  await page.getByRole('button', { name: 'Add to the allowance' }).click()
  await page.getByLabelText('Amount in USD').fill(amount)
  await userEvent.keyboard('{Enter}')
  await expect.element(page.getByLabelText('Amount in USD')).toBeInvalid()
  expect(sent()).toEqual([])
})

test('says when little is left, and when the runners are out of date', async () => {
  open({
    'GET /api/allowance': { body: little },
    'GET /api/runners': { body: { fresh: false, observed: null, data: [] } },
  })
  const page = await render(<StaffApp />)
  await expect.element(page.getByText(/^Only \$3\.00 of the allowance is left/)).toBeVisible()
  await expect.element(page.getByText(/^This list is too old to use/)).toBeVisible()
  await expect.element(page.getByText('Not read from the network yet.')).toBeVisible()
  await expect.element(page.getByText('The gateway has no models set up.')).toBeVisible()
})

test('nothing can be added while the allowance is unknown, and the runners still show', async () => {
  open({ 'GET /api/allowance': refusal(503, "The payment provider can't be read right now") })
  const page = await render(<StaffApp />)
  await expect
    .element(page.getByRole('alert'), { timeout: 5000 }) // It is asked twice more first.
    .toHaveTextContent("The payment provider can't be read right now")
  await expect.element(page.getByRole('rowheader', { name: 'chat' })).toBeVisible()
  await expect
    .element(page.getByRole('button', { name: 'Add to the allowance' }))
    .not.toBeInTheDocument()
})

test('an amount that the provider leaves out is unknown, not zero', async () => {
  open({ 'GET /api/allowance': { body: { ...enough, available: null, spent: null } } })
  const page = await render(<StaffApp />)
  await expect.element(page.getByText('$100.00')).toBeVisible()
  expect(text(page.getByRole('definition').elements())).toEqual([
    ...['Unknown', 'Unknown', '$100.00', '$20.00'],
  ])
  await page.getByRole('button', { name: 'Add to the allowance' }).click()
  await page.getByLabelText('Amount in USD').fill('5')
  await page.getByRole('button', { name: 'Continue' }).click()
  const plan = page.getByRole('dialog').getByRole('definition').elements()
  expect(text(plan)).toEqual(['Unknown', 'Unknown'])
})

test('the warning says what happens, for every state', () => {
  expect(warningOf(enough)).toBeNull()
  expect(warningOf(little)).toMatch(/^Only \$3\.00 .* requests fail\.$/)
  expect(warningOf({ ...little, available: null })).toMatch(/^Only \$0\.00/)
  expect(warningOf({ ...little, status: 'exhausted' })).toMatch(/^The allowance is spent\./)
  expect(warningOf({ ...little, status: 'paused' })).toMatch(/the allowance is paused\./)
  expect(noticeOf({ data: undefined, error: null })).toBeNull()
  expect(noticeOf({ data: enough, error: new Error('x') })).toMatch(/can't be read now/)
})

test.each<[Partial<RunnerRecord>, string[]]>([
  [{ endpoints: [] }, ['Not this model', '3 of 4', '$0.05 an hour']],
  [{ free: null }, ['chat completions, messages', 'Unknown', '$0.05 an hour']],
  [{ capacity: null, unit: 'fixed' }, ['chat completions, messages', '3', '$0.0000139 a request']],
  [{ price_usd: null }, ['chat completions, messages', '3 of 4', 'Unknown']],
  [{ unit: null }, ['chat completions, messages', '3 of 4', '$0.0000139']],
  [{ unit: 'pixels' }, ['chat completions, messages', '3 of 4', '$0.0000139 per pixels']],
])('a runner with %o', (change, shown) => {
  const runners = [{ ...runner, ...change }]
  const { rows } = runnersOf({
    ...supply,
    data: [{ model: 'chat', app: 'x', mode: 'native', runners }],
  })
  expect(rows.map(({ serves, free, price }) => [serves, free, price])).toEqual([shown])
})
