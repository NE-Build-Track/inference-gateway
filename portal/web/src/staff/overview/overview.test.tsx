import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { render } from 'vitest-browser-react'
import type { Total, TotalRow } from '../../api/generated/staff.ts'
import { answers, refusal, ann as zoe } from '../../test/answers.ts'
import { StaffApp } from '../StaffApp.tsx'

const enough = {
  status: 'active',
  currency: 'usd',
  granted: '100',
  spent: '12.5',
  available: '87.5',
  warn_below: '20',
  low: false,
}
const usd = (amount: string) => [{ amount, currency: 'usd' }]
const total: Total = {
  requests: 1234,
  failed: 12,
  input_tokens: 0,
  output_tokens: 0,
  seconds: 0,
  characters: 0,
  images: 0,
  charges: [{ amount: '3.5', currency: 'eur' }, ...usd('1250.123456789')],
  charge_unknown: 0,
  costs: usd('400.5'),
  cost_unknown: 1,
  margins: usd('849.6234'),
  margin_unknown: 1300,
}
const row: TotalRow = { ...total, model: 'chat', user_id: null, start_time: null }
const nothing: Partial<TotalRow> = {
  requests: 0,
  failed: 0,
  charges: [],
  costs: [],
  cost_unknown: 0,
  margins: [],
  margin_unknown: 0,
}
// The test browser is in New York. It is 23 December there, at 10 in the morning.
const today = Date.parse('2026-12-23T05:00:00Z') / 1000
const from = (days: number, by: string) =>
  `GET /api/totals?start_time=${today - (days - 1) * 86_400}&by=${by}`
const found = (data: TotalRow[], has_more = false) => ({ body: { total, data, has_more } })

function open(path: string, given: Parameters<typeof answers>[0]) {
  answers({ 'GET /api/session': zoe, 'GET /api/allowance': { body: enough }, ...given })
  history.replaceState(null, '', path)
}

const text = (elements: Element[]) => elements.map((element) => element.textContent)

beforeEach(() => vi.useFakeTimers({ now: Date.UTC(2026, 11, 23, 15), toFake: ['Date'] }))
afterEach(() => {
  vi.useRealTimers()
  history.replaceState(null, '', '/')
})

test('puts the ways to see the figures side by side', async () => {
  open('/', { [from(7, 'model')]: found([row]) })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('rowheader', { name: 'chat' })).toBeVisible()
  for (const last of ['Last 31 days', 'By day']) {
    const list = page.getByRole('link', { name: last }).element().closest('ul')
    const tops = [...(list?.children ?? [])].map((one) => one.getBoundingClientRect().top)
    expect(tops).toHaveLength(3)
    expect(new Set(tops).size).toBe(1)
  }
})

test('shows a week in four figures, and says what they leave out', async () => {
  open('/', { [from(7, 'model')]: found([row, { ...row, ...nothing, model: 'voice' }]) })
  const page = await render(<StaffApp />)
  await expect.element(page.getByRole('rowheader', { name: 'chat' })).toBeVisible()
  expect(text(page.getByRole('definition').elements())).toEqual([
    ...['1,234', '12 failed'],
    '€3.50 + $1,250.12',
    ...['$400.50', '1 request not known yet'],
    ...['$849.62', '1,300 requests not known yet'],
  ])
  const rows = page.getByRole('row').elements().slice(1)
  expect(rows.map((one) => text([...one.children]))).toEqual([
    ['chat', '1,234', '12', '€3.50 + $1,250.12', '$400.50', '$849.62'],
    ['voice', '0', '0', 'None', 'None', 'None'],
  ])
})

test('the time and the parts are links, so a view can be kept and shared', async () => {
  open('/', {
    [from(7, 'model')]: found([row]),
    [from(31, 'model')]: found([row]),
    [from(31, 'user')]: found([{ ...row, model: null, user_id: 'user_1' }], true),
    [from(31, 'day')]: found([{ ...row, model: null, start_time: today }]),
    'GET /api/users?user_ids=user_1&limit=1000': {
      body: { data: [{ id: 'user_1', name: 'Ann' }], has_more: false },
    },
  })
  const page = await render(<StaffApp />)
  await page.getByRole('link', { name: 'Last 31 days' }).click()
  await page.getByRole('link', { name: 'By user' }).click()
  await expect
    .element(page.getByRole('link', { name: 'Ann' }))
    .toHaveAttribute('href', '/users/user_1')
  await expect.element(page.getByText(/Only the first 1 are listed/)).toBeVisible()
  await page.getByRole('link', { name: 'By day' }).click()
  await expect.element(page.getByRole('rowheader', { name: 'Dec 23, 2026' })).toBeVisible()
  expect(location.search).toBe('?days=31&by=day')
  const chosen = page.getByRole('navigation').getByRole('link').elements()
  expect(text(chosen.filter((link) => link.ariaCurrent === 'true'))).toEqual([
    'Last 31 days',
    'By day',
  ])
})

test('the figures stay in place while they are divided in another way', async () => {
  const byUser = Promise.withResolvers<ReturnType<typeof found>>()
  open('/', {
    [from(7, 'model')]: found([row]),
    [from(7, 'user')]: byUser.promise,
  })
  const page = await render(<StaffApp />)
  await page.getByRole('link', { name: 'By user' }).click()
  await expect.element(page.getByRole('link', { name: 'By user' })).toHaveAttribute('aria-current')
  // What is shown is still divided by model, and says so.
  await expect.element(page.getByRole('columnheader', { name: 'Model' })).toBeVisible()
  await expect.element(page.getByText('1,234').first()).toBeVisible()
  byUser.resolve(found([]))
  await expect.element(page.getByText('There were no requests in this time.')).toBeVisible()
})

test('a quiet day is not an error, and an address with nonsense shows the week', async () => {
  const quiet = { ...total, ...nothing, cost_unknown: 2 }
  open('/?days=1&by=user', {
    [from(1, 'user')]: { body: { total: quiet, data: [], has_more: false } },
    [from(7, 'model')]: refusal(400, 'Too busy'),
  })
  const page = await render(<StaffApp />)
  await expect.element(page.getByText('There were no requests in this time.')).toBeVisible()
  expect(text(page.getByRole('definition').elements()).slice(0, 4)).toEqual([
    ...['0', 'None'],
    ...['Unknown', '2 requests not known yet'],
  ])
  history.pushState(null, '', '/?days=9&by=moon')
  dispatchEvent(new PopStateEvent('popstate'))
  await expect.element(page.getByRole('alert')).toHaveTextContent('Too busy')
})

test('the first page warns before the allowance runs out, or when nobody can tell', async () => {
  const asked = { [from(7, 'model')]: found([row]) }
  open('/', { ...asked, 'GET /api/allowance': { body: { ...enough, available: '3', low: true } } })
  const page = await render(<StaffApp />)
  await expect
    .element(page.getByRole('status'))
    .toHaveTextContent('Only $3.00 of the allowance is left. Once it is spent, requests fail.')
  await expect
    .element(page.getByRole('link', { name: 'See the allowance' }))
    .toHaveAttribute('href', '/network')
  await page.unmount()
  open('/', { ...asked, 'GET /api/allowance': refusal(503, 'x') })
  const again = await render(<StaffApp />)
  await expect
    .element(again.getByRole('status'), { timeout: 5000 })
    .toHaveTextContent("The allowance can't be read now, so nothing here warns you if it runs out.")
  await expect.element(again.getByRole('rowheader', { name: 'chat' })).toBeVisible()
})
