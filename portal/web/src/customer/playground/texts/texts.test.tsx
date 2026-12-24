import { afterEach, expect, test } from 'vitest'
import { refusal, streamed } from '../../../test/answers.ts'
import { page as listed, open, record } from '../../../test/playground.tsx'

afterEach(() => history.replaceState(null, '', '/'))

const cells = (page: Awaited<ReturnType<typeof open>>['page']) =>
  page
    .getByRole('table')
    .getByRole('row')
    .elements()
    .slice(1)
    .map((row) => [...row.children].map((cell) => cell.textContent))

test('goes on with a text', async () => {
  const part = (text: string) => ({ choices: [{ index: 0, text }] })
  const { page, sent } = await open('completions', {
    'POST /api/playground/v1/completions': streamed('req-1', [
      part(' the ferry'),
      part(' left.'),
      { choices: [] },
    ]),
  })
  await page.getByLabelText('Start of the text').fill('At noon')
  await page.getByLabelText('Longest answer, in tokens').fill('5')
  await page.getByRole('button', { name: 'Go on with it' }).click()
  await expect.element(page.getByText('At noon the ferry left.')).toBeVisible()
  await expect.element(page.getByText('the ferry left.', { exact: true })).toHaveRole('mark')
  await expect.element(page.getByText('$0.001268')).toBeVisible()
  expect(sent()[0]?.body).toEqual({
    model: 'talker',
    prompt: 'At noon',
    max_tokens: 5,
    stream: true,
  })
})

test('compares texts by their meaning, the most alike first', async () => {
  const vector = (index: number, embedding: number[]) => ({ object: 'embedding', index, embedding })
  const { page, sent } = await open('embeddings', {
    'POST /api/playground/v1/embeddings': {
      id: 'req-1',
      body: { data: [vector(2, [3, 4]), vector(0, [1, 0]), vector(1, [0, 2])] },
    },
  })
  await page.getByLabelText('Texts, one on each line').fill('ship\n\n  toast \nboat')
  await page.getByRole('button', { name: 'Compare them' }).click()
  await expect.element(page.getByText('Each text became 2 numbers.')).toBeVisible()
  expect(cells(page)).toEqual([
    ['toast', 'boat', '80%'],
    ['ship', 'boat', '60%'],
    ['ship', 'toast', '0%'],
  ])
  expect(sent()[0]?.body).toMatchObject({ model: 'talker', input: ['ship', 'toast', 'boat'] })
})

test('one text has nothing to be compared with, and zeros are like nothing', async () => {
  const data = (...vectors: number[][]) => ({
    body: { data: vectors.map((embedding, index) => ({ index, embedding })) },
  })
  const { page } = await open('embeddings', {
    'POST /api/playground/v1/embeddings': [data([1]), data([0], [1]), data()],
  })
  const texts = page.getByLabelText('Texts, one on each line')
  const compare = page.getByRole('button', { name: 'Compare them' })
  await texts.fill('ship')
  await compare.click()
  await expect.element(page.getByText(/Give two texts or more/)).toBeVisible()
  await texts.fill('ship\nboat')
  await compare.click()
  await expect.element(page.getByRole('cell', { name: '0%' })).toBeVisible()
  await compare.click()
  await expect.element(page.getByText('Each text became 0 numbers.')).toBeVisible()
})

test('checks a text for harm, by category', async () => {
  const categories = { hate: false, 'self-harm/intent': true, violence: false }
  const category_scores = { hate: 0.001, 'self-harm/intent': 0.914 }
  const { page, sent } = await open('moderation', {
    'POST /api/playground/v1/moderations': [
      { body: { results: [{ flagged: true, categories, category_scores }] }, id: 'req-1' },
      { body: { results: [{ flagged: false, categories: {}, category_scores: {} }] } },
      { body: { results: [] } },
    ],
    'GET /api/requests': listed(
      record({ input_tokens: null, output_tokens: null, characters: 9, retail_amount: '0.000009' }),
    ),
  })
  const check = page.getByRole('button', { name: 'Check it' })
  await page.getByLabelText('Text to check').fill('Something')
  await check.click()
  await expect.element(page.getByText('The model found harmful content')).toBeVisible()
  expect(cells(page)).toEqual([
    ['Self harm: intent', 'Yes', '91.4%'],
    ['Hate', 'No', '0.1%'],
    ['Violence', 'No', '0%'],
  ])
  await expect.element(page.getByText('9 characters', { exact: true })).toBeVisible()
  expect(sent()[0]?.body).toEqual({ model: 'checker', input: 'Something' })
  await check.click()
  await expect.element(page.getByText('Nothing harmful was found')).toBeVisible()
  await check.click()
  await expect.element(page.getByText('Nothing harmful was found')).toBeVisible()
})

test('makes a conversation shorter', async () => {
  const usage = { input_tokens: 1200, output_tokens: 80 }
  const { page, sent } = await open('compaction', {
    'POST /api/playground/v1/responses/compact': { body: { output: [], usage }, id: 'req-1' },
  })
  await page.getByLabelText(/Conversation, with a message/).fill('Hi\nHello\nWhen?')
  await page.getByRole('button', { name: 'Make it shorter' }).click()
  await expect.element(page.getByText('Tokens before')).toBeVisible()
  const figures = page.getByRole('definition').elements()
  expect(figures.map((figure) => figure.textContent)).toEqual(['1,200', '80'])
  expect(sent()[0]?.body).toEqual({
    model: 'talker',
    input: [
      { role: 'user', content: 'Hi' },
      { role: 'assistant', content: 'Hello' },
      { role: 'user', content: 'When?' },
    ],
  })
})

test.each([
  ['token-count', 'responses/input_tokens', { input: 'Hi there' }],
  [
    'messages-token-count',
    'messages/count_tokens',
    { messages: [{ role: 'user', content: 'Hi there' }] },
  ],
])('%s counts, and says what sending costs', async (slug, path, request) => {
  const { page, sent } = await open(slug, {
    [`POST /api/playground/v1/${path}`]: { body: { input_tokens: 2345 }, id: 'req-1' },
    'GET /api/requests': listed(record({ billing_status: 'not_billable', retail_amount: '0' })),
  })
  await page.getByLabelText('Text to count').fill('Hi there')
  await page.getByRole('button', { name: 'Count its tokens' }).click()
  await expect.element(page.getByText('Sending it costs about')).toBeVisible()
  const figures = page.getByRole('definition').elements()
  expect(figures.map((figure) => figure.textContent)).toEqual(['2,345', '$0.00235'])
  await expect.element(page.getByText('Free', { exact: true })).toBeVisible()
  expect(sent()[0]?.body).toEqual({ model: 'talker', ...request })
})

test('a model that is not sold by the token has no price for a count', async () => {
  const { page } = await open('token-count?model=checker', {
    'POST /api/playground/v1/responses/input_tokens': { body: { input_tokens: 2 } },
  })
  await page.getByRole('button', { name: 'Count its tokens' }).click()
  await expect.element(page.getByText('Tokens', { exact: true })).toBeVisible()
  await expect.element(page.getByText('Sending it costs about')).not.toBeInTheDocument()
  // Without an ID, the gateway's record of it can't be found.
  await expect.element(page.getByText('See Usage for the charge')).toBeVisible()
})

test('a refusal is said in the form, with the code that was refused', async () => {
  const { page } = await open('moderation', {
    'POST /api/playground/v1/moderations': [
      refusal(400, 'The text is too long'),
      { status: 502, body: 'x' },
    ],
  })
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('The text is too long')
  await expect.element(page.getByText('This request in Python')).toBeVisible()
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect.element(page.getByRole('alert')).toHaveTextContent('Something went wrong. Try again')
})

test('a charge that never shows up is left to the page for it', async () => {
  const { page } = await open('moderation', {
    'POST /api/playground/v1/moderations': { body: { results: [] }, id: 'req-1' },
    'GET /api/requests': listed(),
  })
  await page.getByRole('button', { name: 'Check it' }).click()
  await expect.element(page.getByText('Working out the charge')).toBeVisible()
  await expect.element(page.getByText('See Usage for the charge'), { timeout: 7000 }).toBeVisible()
})
