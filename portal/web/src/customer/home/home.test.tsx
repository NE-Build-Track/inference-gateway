import { afterEach, expect, test } from 'vitest'
import { render } from 'vitest-browser-react'
import type { Balance, ServedModel } from '../../api/generated/customer.ts'
import { ann, answers, refusal } from '../../test/answers.ts'
import { CustomerApp } from '../CustomerApp.tsx'

const balance: Balance = {
  billing: 'prepaid',
  currency: 'usd',
  balance: '4.500000001',
  held: '0.25',
  available: '4.250000001',
}
const credit = (amount: string, created: number) => ({ amount, currency: 'usd', created })
const served = (...data: ServedModel[]) => ({ body: { data } })
const DECIDES = { model: 'clef', endpoints: ['systemone'] }

function open(given: Parameters<typeof answers>[0] = {}) {
  return answers({
    'GET /api/session': ann,
    'GET /api/balance': { body: balance },
    'GET /api/credits': {
      body: { data: [credit('5', 1_798_000_000), credit('-0.5', 1_798_100_000)] },
    },
    'GET /api/connection': { body: { api_url: 'https://api.example.com' } },
    'GET /api/playground/models': served(
      DECIDES,
      { model: 'asleep', endpoints: [] },
      { model: 'gemma', endpoints: ['chat_completions', 'responses'] },
      { model: 'qwen', endpoints: ['chat_completions', 'messages'] },
    ),
    ...given,
  })
}

const text = (elements: Element[]) => elements.map((element) => element.textContent)

afterEach(() => history.replaceState(null, '', '/'))

test('shows what is left, what is held, and what was added', async () => {
  open()
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText('$4.250000001')).toBeVisible()
  expect(text(page.getByRole('definition').elements())).toEqual([
    '$4.250000001',
    '$4.500000001',
    '$0.25',
  ])
  expect(text(page.getByRole('cell').elements())).toEqual([
    ...['Dec 24, 2026, 3:13 AM', '-$0.50'],
    ...['Dec 22, 2026, 11:26 PM', '$5.00'],
  ])
  await expect.element(page.getByText(/contact the person who invited you/)).toBeVisible()
  await expect.element(page.getByText(/Nothing is left/)).not.toBeInTheDocument()
})

test.each(['0', '0.000000000', '-0.1'])('says what %s left means', async (available) => {
  open({ 'GET /api/balance': { body: { ...balance, available } } })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText(/Nothing is left to spend/)).toBeVisible()
})

test('a customer without a limit has no balance to watch', async () => {
  open({
    'GET /api/balance': { body: { ...balance, billing: 'unlimited', available: '0' } },
    'GET /api/credits': { body: { data: [] } },
  })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText("Your requests aren't limited by a balance.")).toBeVisible()
  await expect.element(page.getByText(/Nothing is left/)).not.toBeInTheDocument()
  await expect.element(page.getByRole('table')).not.toBeInTheDocument()
})

test('shows how to connect, one way at a time', async () => {
  open()
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText(/base_url="https:\/\/api.example.com\/v1"/)).toBeVisible()
  await page.getByText('Anthropic SDK').click()
  await expect
    .element(page.getByText(/client = Anthropic\(\s+base_url="https:\/\/api.example.com",/))
    .toBeVisible()
  await expect.element(page.getByText(/from openai/)).not.toBeVisible()
  await expect
    .element(page.getByRole('link', { name: 'Create a key' }))
    .toHaveAttribute('href', '/keys')
})

/** The model that each piece of code names, in the order of the page. */
const named = (page: { container: Element }) =>
  text([...page.container.querySelectorAll('pre')]).map(
    (code) => code?.match(/"?model"?[=:] ?"([^"]+)"/)?.[1],
  )

test('each piece of code names a model that serves its endpoint', async () => {
  open()
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText(/from openai/)).toBeVisible()
  expect(named(page)).toEqual(['gemma', 'qwen', 'clef', 'gemma'])
})

test.each([
  ['no model serves its endpoint now', served({ model: 'painter', endpoints: ['images'] })],
  ['the models cannot be read', refusal(503, 'No supply')],
])('the code says where a model goes when %s', async (_, models) => {
  open({ 'GET /api/playground/models': models })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByText(/from openai/)).toBeVisible()
  const any = 'the-model-you-want'
  expect(named(page)).toEqual([any, any, 'the-decision-model-you-want', any])
})

test('a balance that cannot be read does not hide how to connect', async () => {
  open({ 'GET /api/balance': refusal(404, 'Unknown user') })
  const page = await render(<CustomerApp />)
  await expect.element(page.getByRole('alert')).toHaveTextContent('Unknown user')
  await expect.element(page.getByText(/from openai/)).toBeVisible()
})
