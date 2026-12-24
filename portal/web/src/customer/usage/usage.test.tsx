import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import type { CustomerRequest, CustomerTotalRow } from '../../api/generated/customer.ts'
import { ann, answers } from '../../test/answers.ts'
import { CustomerApp } from '../CustomerApp.tsx'

const NOW = Date.parse('2026-12-23T15:00:00Z') / 1000
// Midnight in New York, where the test browser is, six days before.
const WEEK = Date.parse('2026-12-17T05:00:00Z') / 1000
const TODAY = Date.parse('2026-12-23T05:00:00Z') / 1000

const total = {
  requests: 1200,
  failed: 3,
  input_tokens: 45_000,
  output_tokens: 6789,
  seconds: 0,
  characters: 0,
  images: 0,
  charges: [{ amount: '1.239', currency: 'usd' }],
  charge_unknown: 1,
}
const row: CustomerTotalRow = { ...total, model: 'chat', start_time: null }
const request: CustomerRequest = {
  id: 'req_1',
  key_id: 'key_1',
  model: 'chat',
  protocol: 'openai',
  created: NOW - 60,
  outcome: 'succeeded',
  billing_status: 'charged',
  input_tokens: 1200,
  cached_input_tokens: 0,
  output_tokens: 1,
  seconds: null,
  characters: null,
  images: null,
  currency: 'usd',
  retail_amount: '0.0012',
}
const none = { input_tokens: null, output_tokens: null }
const totals = (data: CustomerTotalRow[]) => ({ body: { total, data, has_more: false } })
const list = (data: CustomerRequest[], next: string | null = null) => ({
  body: { data, has_more: next !== null, next_page: next },
})
const asks = (start: number, page = '') =>
  `GET /api/requests?start_time=${start}&order=desc&limit=50${page}`

const text = (elements: Iterable<Element>) => [...elements].map((element) => element.textContent)

function open(path: string, given: Parameters<typeof answers>[0]) {
  answers({ 'GET /api/session': ann, ...given })
  history.replaceState(null, '', path)
}

beforeEach(() => vi.spyOn(Date, 'now').mockReturnValue(NOW * 1000))
afterEach(() => history.replaceState(null, '', '/'))

test('shows a week of figures, their parts, and each request', async () => {
  open('/usage', {
    [`GET /api/totals?start_time=${WEEK}&by=model`]: totals([row]),
    [asks(WEEK)]: list(
      [
        request,
        { ...request, ...none, id: 'req_2', seconds: 1, outcome: 'disconnected' },
        { ...request, ...none, id: 'req_3', images: 2, retail_amount: null, outcome: 'running' },
      ],
      'next',
    ),
    [asks(WEEK, '&page=next')]: list([{ ...request, ...none, id: 'req_4', outcome: 'failed' }]),
  })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByRole('rowheader', { name: 'chat' })).toBeVisible()
  expect(text(page.getByRole('definition').elements())).toEqual([
    ...['1,200', '3 failed'],
    ...['$1.24', '1 request not known yet'],
    ...['45,000', '6,789'],
  ])
  await page.getByRole('button', { name: 'Show more' }).click()
  await expect.element(page.getByRole('cell', { name: 'Not measured' })).toBeVisible()
  await expect.element(page.getByRole('button', { name: 'Show more' })).not.toBeInTheDocument()
  const rows = page.getByRole('row').elements()
  const at = 'Dec 23, 2026, 9:59 AM'
  expect(rows.map((one) => text(one.children))).toEqual([
    ['Model', 'Requests', 'Failed', 'Input tokens', 'Output tokens', 'Charges'],
    ['chat', '1,200', '3', '45,000', '6,789', '$1.24'],
    ['When', 'Model', 'Outcome', 'Used', 'Charge'],
    [at, 'chat', 'Succeeded', '1,200 tokens in, 1 token out', '$0.0012'],
    [at, 'chat', 'You disconnected', '1 second of audio', '$0.0012'],
    [at, 'chat', 'Running', '2 images', 'Not known yet'],
    [at, 'chat', 'Failed', 'Not measured', '$0.0012'],
  ])
})

test('a customer cannot ask for the figures by user', async () => {
  open('/usage?days=1&by=user', {
    [`GET /api/totals?start_time=${TODAY}&by=model`]: totals([]),
    [`GET /api/totals?start_time=${TODAY}&by=day`]: totals([
      { ...row, model: null, start_time: TODAY },
    ]),
    [asks(TODAY)]: list([]),
  })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText('There were no requests in this time.')).toBeVisible()
  await expect.element(page.getByRole('table')).not.toBeInTheDocument()
  await expect.element(page.getByRole('link', { name: 'By user' })).not.toBeInTheDocument()
  await page.getByRole('link', { name: 'By day' }).click()
  await expect.element(page.getByRole('rowheader', { name: 'Dec 23, 2026' })).toBeVisible()
  expect(location.pathname + location.search).toBe('/usage?days=1&by=day')
})
