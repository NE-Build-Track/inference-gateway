import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import type { RequestRecord } from '../../api/generated/staff.ts'
import { startOf } from '../../shared/time/time.model.ts'
import { answers, refusal, ann as zoe } from '../../test/answers.ts'
import { StaffApp } from '../StaffApp.tsx'

const NOW = 1_798_000_000
const request: RequestRecord = {
  id: 'req_1',
  key_id: 'key_1',
  model: 'chat',
  protocol: 'openai',
  created: NOW - 60,
  outcome: 'succeeded',
  billing_status: 'charged',
  input_tokens: 12_000,
  cached_input_tokens: 0,
  output_tokens: 34,
  seconds: null,
  characters: null,
  images: null,
  currency: 'usd',
  retail_amount: '0.500000000',
  user_id: 'user_1',
  backend: 'livepeer',
  updated: NOW,
  price_version: 'v1',
  prepaid: 1,
  hold: null,
  entries: [
    {
      id: 'charge_req_1',
      request_id: 'req_1',
      kind: 'charge',
      amount: '0.600000000',
      currency: 'usd',
      reason: 'measured usage',
      created: NOW - 50,
    },
    {
      id: 'adjust_1',
      request_id: 'req_1',
      kind: 'adjustment',
      amount: '-0.100000000',
      currency: 'usd',
      reason: 'Slow answer',
      created: NOW - 40,
    },
  ],
  job_id: 'job_9',
  wholesale_status: 'observed',
  wholesale_amount: '0.2',
  wholesale_currency: 'usd',
  wholesale_basis: 'backend_reported',
  wholesale_usage: {},
  wholesale_usage_source: null,
  attempts: [{ orchestrator: 'one' }],
  reconciled: NOW,
  next_reconcile: NOW,
  reconcile_failures: 0,
  report_pending: 0,
}
const other: RequestRecord = {
  ...request,
  id: 'req_2',
  user_id: 'user_2',
  outcome: 'disconnected',
  retail_amount: null,
  wholesale_status: 'pending',
  wholesale_amount: null,
  wholesale_currency: null,
}
const free: RequestRecord = {
  ...other,
  id: 'req_3',
  outcome: 'failed',
  retail_amount: '0',
  wholesale_status: 'none',
}
const page = (data: RequestRecord[], next: string | null = null) => ({
  body: { object: 'page', data, has_more: next !== null, next_page: next },
})
const week = `GET /api/requests?start_time=${NOW - 7 * 86_400}&order=desc&limit=50`
const names = (...users: [string, string][]) => ({
  body: { data: users.map(([id, name]) => ({ id, name })), has_more: false },
})
const PRICES = { 'GET /api/prices': { body: { data: [{ model: 'chat', version: 'v1' }] } } }
const BOTH = 'GET /api/users?user_ids=user_1&user_ids=user_2&limit=1000'
const ONE = 'GET /api/users?user_ids=user_1&limit=1000'

type Given = Parameters<typeof answers>[0]

function open(path: string, given: Given) {
  const asked = answers({ 'GET /api/session': zoe, ...PRICES, ...given })
  history.replaceState(null, '', path)
  return { asked, sent: () => asked.filter((a) => !a.call.startsWith('GET')) }
}

function openOne(given: Given = {}, record = request) {
  return open('/requests/req_1', {
    'GET /api/requests/req_1': { body: record },
    [ONE]: names(['user_1', 'Ann']),
    ...given,
  })
}

const text = (elements: Element[]) => elements.map((element) => element.textContent)

beforeEach(() => {
  vi.spyOn(Date, 'now').mockReturnValue(NOW * 1000 + 400)
  vi.spyOn(crypto, 'randomUUID').mockReturnValue('0-0-0-0-1')
})
afterEach(() => history.replaceState(null, '', '/'))

test('lists requests by name, and goes on from the same start', async () => {
  open('/requests', {
    [week]: page([request], 'next'),
    [`${week}&page=next`]: page([other, free]),
    [ONE]: names(['user_1', 'Ann']),
    [BOTH]: names(['user_1', 'Ann']),
  })
  const screen = await render(<StaffApp />)
  await expect.element(screen.getByRole('cell', { name: 'Ann' })).toBeVisible()
  // Time goes on while the page is read, and the next page must still start where the first did.
  vi.mocked(Date.now).mockReturnValue(NOW * 1000 + 90_000)
  await screen.getByRole('button', { name: 'Show more' }).click()
  await expect.element(screen.getByRole('row').nth(3)).toBeVisible()
  const rows = screen.getByRole('row').elements().slice(1)
  expect(rows.map((row) => text([...row.children].slice(1)))).toEqual([
    ['Ann', 'chat', 'Succeeded', '$0.50', '$0.20'],
    ['user_2', 'chat', 'Customer left', 'Not known yet', 'Not known'],
    ['user_2', 'chat', 'Failed', '$0.00', '$0.00'],
  ])
  await expect.element(screen.getByRole('button', { name: 'Show more' })).not.toBeInTheDocument()
})

test('narrows the list, keeps the user, and has it all in the address', async () => {
  const day = `GET /api/requests?start_time=${NOW - 86_400}&order=desc&limit=50`
  const { asked } = open('/requests?user=user_1&days=oops', {
    [`${week}&user_ids=user_1`]: page([request]),
    [`${day}&user_ids=user_1&models=chat&outcomes=failed`]: page([]),
    [week]: page([]),
    [ONE]: names(['user_1', 'Ann']),
  })
  const screen = await render(<StaffApp />)
  await expect
    .element(screen.getByText(/Only requests of/))
    .toHaveTextContent("Only requests of Ann. Show everybody's")
  await screen.getByLabelText('When').selectOptions('Last 24 hours')
  await screen.getByLabelText('Model').selectOptions('chat')
  await screen.getByLabelText('Outcome').selectOptions('Failed')
  await screen.getByRole('button', { name: 'Find' }).click()
  await expect.element(screen.getByText('No requests were found for this time.')).toBeVisible()
  expect(location.search).toBe('?days=1&model=chat&outcome=failed&user=user_1')
  await screen.getByRole('link', { name: "Show everybody's" }).click()
  await expect.element(screen.getByText(/Only requests of/)).not.toBeInTheDocument()
  await expect.poll(() => asked.at(-1)?.call).toBe(week)
  expect(location.search).toBe('')
})

test('opens a request by its ID, and shows what it cost and why', async () => {
  open('/requests', {
    [week]: page([]),
    'GET /api/requests/req_1': { body: request },
    [ONE]: names(['user_1', 'Ann']),
  })
  const screen = await render(<StaffApp />)
  await screen.getByLabelText("Or a request's ID").fill('req_1')
  await screen.getByRole('button', { name: 'Find' }).click()
  await expect.element(screen.getByRole('link', { name: 'Ann' })).toBeVisible()
  expect(text(screen.getByRole('definition').elements())).toEqual([
    ...['Ann', 'chat', 'Succeeded', '12,000', '0', '34'],
    ...['$0.50', '$0.20'],
    ...['req_1', 'key_1', 'v1', 'job_9'],
  ])
  const entries = screen.getByRole('row').elements().slice(1)
  expect(entries.map((row) => text([...row.children].slice(1)))).toEqual([
    ['Charge', 'measured usage', '$0.60'],
    ['Correction', 'Slow answer', '-$0.10'],
  ])
  await expect.element(screen.getByText("From the network's records.")).toBeVisible()
  await screen.getByText("The engine's own records").click()
  await expect.element(screen.getByText(/"orchestrator": "one"/)).toBeVisible()
})

test('a request that nothing is known of yet says so', async () => {
  openOne({}, { ...other, entries: [], attempts: [], job_id: null, wholesale_status: 'novel' })
  const screen = await render(<StaffApp />)
  await expect.element(screen.getByText('Nothing is charged so far.')).toBeVisible()
  await expect.element(screen.getByText('Not known yet')).toBeVisible()
  await expect.element(screen.getByText('novel')).toBeVisible()
  await expect.element(screen.getByText("The engine's own records")).not.toBeInTheDocument()
})

test('money given back is taken off the charge, once', async () => {
  const { sent } = openOne({
    'POST /api/requests/req_1/adjustments': [
      refusal(502, "The gateway isn't answering"),
      refusal(409, 'Conflicting adjustment operation ID'),
      { body: request },
    ],
  })
  const screen = await render(<StaffApp />)
  await screen.getByRole('button', { name: 'Correct the charge' }).click()
  await screen.getByLabelText('Amount in USD').fill('0.7')
  await screen.getByLabelText('Reason').fill('Broken answer')
  await screen.getByRole('button', { name: 'Continue' }).click()
  const dialog = screen.getByRole('dialog', { name: 'Give $0.70 back?' })
  await expect.element(dialog).toBeVisible()
  expect(text(dialog.getByRole('definition').elements())).toEqual([
    '$0.50',
    '-$0.20',
    'Broken answer',
  ])
  await expect
    .element(dialog.getByText("$0.70 goes back onto the customer's balance."))
    .toBeVisible()
  await expect.element(dialog.getByText('This is more than the request was charged.')).toBeVisible()
  const give = dialog.getByRole('button', { name: 'Give $0.70 back' })
  await give.click()
  await expect.element(dialog.getByRole('alert')).toHaveTextContent("The gateway isn't answering")
  await give.click()
  await expect
    .element(dialog.getByRole('alert'))
    .toHaveTextContent(
      'An earlier try went through after all. Close this, and look at the list before you try again',
    )
  await give.click()
  await expect.element(dialog).not.toBeInTheDocument()
  const call = {
    call: 'POST /api/requests/req_1/adjustments',
    body: { amount: '-0.7', reason: 'Broken answer', operation_id: '0-0-0-0-1' },
  }
  expect(sent()).toEqual([call, call, call])
})

test("a correction moves the overview's figures at once", async () => {
  const total = {
    requests: 1,
    failed: 0,
    costs: [],
    cost_unknown: 0,
    margins: [],
    margin_unknown: 0,
  }
  const sales = (amount: string) => ({
    body: {
      total: { ...total, charges: [{ amount, currency: 'usd' }], charge_unknown: 0 },
      data: [],
      has_more: false,
    },
  })
  openOne({
    [`GET /api/totals?start_time=${startOf(7, NOW)}&by=model`]: [sales('0.5'), sales('0.25')],
    'POST /api/requests/req_1/adjustments': { body: request },
  })
  history.replaceState(null, '', '/')
  const screen = await render(<StaffApp />)
  await expect.element(screen.getByText('$0.50')).toBeVisible()
  history.pushState(null, '', '/requests/req_1')
  dispatchEvent(new PopStateEvent('popstate'))
  await screen.getByRole('button', { name: 'Correct the charge' }).click()
  await screen.getByLabelText('Amount in USD').fill('0.25')
  await screen.getByLabelText('Reason').fill('Broken answer')
  await screen.getByRole('button', { name: 'Continue' }).click()
  await screen.getByRole('button', { name: 'Give $0.25 back' }).click()
  await screen.getByRole('link', { name: 'Overview' }).click()
  await expect.element(screen.getByText('$0.25')).toBeVisible()
})

test('charging more says whose balance pays, or that none does', async () => {
  const { sent } = openOne(
    { 'POST /api/requests/req_1/adjustments': { body: request } },
    { ...request, prepaid: 0, retail_amount: null },
  )
  const screen = await render(<StaffApp />)
  await screen.getByRole('button', { name: 'Correct the charge' }).click()
  await screen.getByLabelText('Charge more').click()
  await screen.getByLabelText('Amount in USD').fill('1')
  await screen.getByLabelText('Reason').fill('Missed')
  await screen.getByRole('button', { name: 'Continue' }).click()
  await screen.getByRole('button', { name: 'Change something' }).click()
  await expect.element(screen.getByLabelText('Charge more')).toBeChecked()
  await screen.getByRole('button', { name: 'Continue' }).click()
  const dialog = screen.getByRole('dialog', { name: 'Charge $1.00 more?' })
  await expect.element(dialog.getByText(/was not paid from a balance/)).toBeVisible()
  await expect.element(dialog.getByText(/This is more than/)).not.toBeInTheDocument()
  await dialog.getByRole('button', { name: 'Charge $1.00 more' }).click()
  await expect.element(dialog).not.toBeInTheDocument()
  expect(sent()[0]?.body).toMatchObject({ amount: '1' })
})

test('the network cost can be looked up again', async () => {
  const { sent } = openOne({
    'POST /api/requests/req_1/reconcile': [refusal(404, 'Unknown request'), {}],
  })
  const screen = await render(<StaffApp />)
  const again = screen.getByRole('button', { name: 'Look it up again' })
  await again.click()
  await expect.element(screen.getByText('Unknown request')).toBeVisible()
  await again.click()
  await expect.element(screen.getByText(/It will be looked up/)).toBeVisible()
  expect(sent()).toHaveLength(2)
})
