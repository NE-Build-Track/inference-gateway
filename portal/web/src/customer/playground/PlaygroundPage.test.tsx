import { afterEach, expect, test } from 'vitest'
import { page as screen } from 'vitest/browser'
import { refusal } from '../../test/answers.ts'
import { open } from '../../test/playground.tsx'

afterEach(() => history.replaceState(null, '', '/'))

const endpoints = () => screen.getByRole('navigation', { name: 'Endpoints' })

test('lists every endpoint by SDK, and says which has no model', async () => {
  const { page } = await open('chat')
  await expect.element(page.getByRole('heading', { name: 'OpenAI: Chat' })).toBeVisible()
  const names = endpoints()
    .getByRole('region')
    .elements()
    .map((group) => [...group.querySelectorAll('h2, a')].map((one) => one.textContent))
  expect(names).toEqual([
    ['OpenAI', 'Chat', 'Responses', 'Completions', 'Embeddings', 'Moderation', 'Decisions'].concat([
      'Compaction',
      'Token count',
      'Models',
    ]),
    ['Anthropic', 'Messages', 'Token count', 'Models'],
    ['TypeSafe', 'System One', 'Models'],
  ])
  await expect
    .element(endpoints().getByRole('link', { name: 'Chat' }))
    .toHaveAttribute('aria-current', 'page')
  await endpoints().getByRole('link', { name: 'System One' }).click()
  await expect.element(page.getByRole('heading', { name: 'TypeSafe: System One' })).toBeVisible()
})

test('offers only models that serve the endpoint and have a price', async () => {
  const { page } = await open('chat')
  const model = page.getByLabelText('Model')
  await expect.element(model).toHaveValue('talker')
  expect([...model.element().querySelectorAll('option')].map((one) => one.value)).toEqual([
    'talker',
    'thinker',
  ])
  await expect
    .element(page.getByText('$1.00 in, $2.00 out per million tokens. You have $4.50 to spend.'))
    .toBeVisible()
  await model.selectOptions('thinker')
  await expect.element(page.getByText(/^\$3\.00 in, \$2\.00 out/)).toBeVisible()
  expect(location.search).toBe('?model=thinker')
  await endpoints().getByRole('link', { name: 'Moderation' }).click()
  await expect.element(page.getByText(/^\$1\.00 per million characters\./)).toBeVisible()
})

test('an endpoint that no model serves cannot be tried', async () => {
  const { page } = await open('system-one', {
    'GET /api/playground/models': { body: { data: [{ model: 'checker', endpoints: ['x'] }] } },
  })
  await expect.element(page.getByText('No model serves this endpoint right now.')).toBeVisible()
  await expect.element(page.getByRole('button', { name: 'Ask' })).not.toBeInTheDocument()
  await expect
    .element(endpoints().getByRole('link', { name: 'System One no model yet' }))
    .toBeVisible()
  // The lists of models need none.
  await endpoints().getByRole('link', { name: 'Models' }).last().click()
  await expect.element(page.getByRole('button', { name: 'Ask' })).toBeVisible()
})

test('a customer without a limit is told only the price', async () => {
  const unlimited = { billing: 'unlimited', currency: 'usd', balance: '0', held: '0' }
  const { page } = await open('chat', {
    'GET /api/balance': { body: { ...unlimited, available: '0' } },
  })
  await expect
    .element(page.getByText('$1.00 in, $2.00 out per million tokens.', { exact: true }))
    .toBeVisible()
})

test('an endpoint that does not exist is said to be missing', async () => {
  const { page } = await open('telepathy')
  await expect.element(page.getByRole('heading', { name: 'There is no such page' })).toBeVisible()
})

test('says why the models cannot be listed', async () => {
  const { page } = await open('chat', {
    'GET /api/playground/models': refusal(404, 'Unknown customer'),
  })
  await expect.element(page.getByRole('alert')).toHaveTextContent('Unknown customer')
})
