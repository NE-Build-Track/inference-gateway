import { afterEach, expect, test } from 'vitest'
import { userEvent } from 'vitest/browser'
import { refusal, streamed } from '../../../test/answers.ts'
import { balance, page as listed, open, record } from '../../../test/playground.tsx'

afterEach(() => history.replaceState(null, '', '/'))

const CHAT = 'POST /api/playground/v1/chat/completions'
const RESPONSES = 'POST /api/playground/v1/responses'
const MESSAGES = 'POST /api/playground/v1/messages'

const chunk = (delta: object, finish: string | null = null) => ({
  object: 'chat.completion.chunk',
  choices: [{ index: 0, delta, finish_reason: finish }],
})
const ANSWERS = {
  chat: {
    call: CHAT,
    parts: [
      chunk({ role: 'assistant', reasoning_content: 'Let me ' }),
      chunk({ reasoning_content: 'see' }),
      chunk({ content: 'It **opens** ' }),
      chunk({ content: 'at nine' }),
      { object: 'chat.completion.chunk', choices: [] },
      chunk({}, 'stop'),
    ],
    whole: {
      choices: [
        { finish_reason: 'length', message: { content: 'At nine', reasoning_content: 'Hm' } },
      ],
    },
    request: {
      model: 'talker',
      messages: [
        { role: 'system', content: 'Be brief' },
        { role: 'user', content: 'When?' },
      ],
      max_completion_tokens: 50,
      temperature: 0.5,
    },
  },
  responses: {
    call: RESPONSES,
    parts: [
      { type: 'response.created', response: {} },
      { type: 'response.reasoning_text.delta', delta: 'Let me ' },
      { type: 'response.reasoning_summary_text.delta', delta: 'see' },
      { type: 'response.output_text.delta', delta: 'It **opens** ' },
      { type: 'response.output_text.delta', delta: 'at nine' },
      { type: 'response.completed', response: {} },
    ],
    whole: {
      status: 'incomplete',
      output: [
        { type: 'reasoning', summary: [], content: [{ text: 'Hm' }] },
        { type: 'message', content: [{ type: 'output_text', text: 'At nine' }] },
      ],
    },
    request: {
      model: 'talker',
      instructions: 'Be brief',
      input: [{ role: 'user', content: 'When?' }],
      max_output_tokens: 50,
      temperature: 0.5,
    },
  },
  messages: {
    call: MESSAGES,
    parts: [
      { type: 'message_start', message: {} },
      { type: 'content_block_delta', delta: { type: 'thinking_delta', thinking: 'Let me ' } },
      { type: 'content_block_delta', delta: { type: 'thinking_delta', thinking: 'see' } },
      { type: 'content_block_delta', delta: { type: 'signature_delta', signature: 'x' } },
      { type: 'content_block_delta', delta: { type: 'text_delta', text: 'It **opens** ' } },
      { type: 'content_block_delta', delta: { type: 'text_delta', text: 'at nine' } },
      { type: 'message_delta', delta: { stop_reason: 'end_turn' } },
      { type: 'message_stop' },
    ],
    whole: {
      stop_reason: 'max_tokens',
      content: [
        { type: 'thinking', thinking: 'Hm' },
        { type: 'text', text: 'At nine' },
        { type: 'redacted_thinking' },
      ],
    },
    request: {
      model: 'talker',
      system: 'Be brief',
      messages: [{ role: 'user', content: 'When?' }],
      max_tokens: 50,
    },
  },
} as const
const NAMES = ['chat', 'responses', 'messages'] as const

test.each(NAMES)('%s shows an answer as it arrives, and what it cost', async (name) => {
  const { call, parts } = ANSWERS[name]
  const { page, sent } = await open(name, {
    [call]: streamed('req-1', parts),
    'GET /api/requests': [
      listed(record({ id: 'req-0', retail_amount: '9' })),
      listed(record({ billing_status: 'pending', retail_amount: null })),
      listed(record()),
    ],
    'GET /api/balance': [balance('4.5'), balance('4.25')],
  })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('It opens at nine')).toBeVisible()
  await expect.element(page.getByText('opens', { exact: true })).toHaveRole('strong')
  await expect.element(page.getByText('Let me see')).not.toBeVisible()
  await page.getByText('Thinking', { exact: true }).click()
  await expect.element(page.getByText('Let me see')).toBeVisible()
  await expect.element(page.getByText('Working out the charge')).toBeVisible()
  await expect.element(page.getByText('$0.001268')).toBeVisible()
  await expect.element(page.getByText('1,200 tokens in, 34 tokens out')).toBeVisible()
  await expect.element(page.getByText(/You have \$4\.25 to spend/)).toBeVisible()
  expect(sent()).toHaveLength(1)
  expect(sent()[0]?.body).toMatchObject({ stream: true })
  await expect.element(page.getByLabelText('Message')).toHaveValue('')
})

test.each(NAMES)('%s follows the settings, and says when an answer is cut', async (name) => {
  const { call, whole, request } = ANSWERS[name]
  const { page, sent } = await open(name, { [call]: { body: whole, id: 'req-1' } })
  await page.getByLabelText('Message').fill('When?')
  await page.getByText('Settings').click()
  await page.getByLabelText('Instructions for the model').fill('Be brief')
  await page.getByLabelText('Longest answer, in tokens').fill('50')
  if (name === 'messages') {
    await expect.element(page.getByLabelText(/Temperature/)).not.toBeInTheDocument()
  } else {
    await page.getByLabelText(/Temperature/).fill('0.5')
  }
  await page.getByLabelText('Show the answer as it arrives').click()
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('At nine')).toBeVisible()
  await expect.element(page.getByText(/reached its longest length/)).toBeVisible()
  await page.getByText('Thinking', { exact: true }).click()
  await expect.element(page.getByText('Hm')).toBeVisible()
  expect(sent()[0]?.body).toEqual(request)
})

test.each(NAMES)('%s sends the whole conversation each time', async (name) => {
  const { call, parts } = ANSWERS[name]
  const { page, sent } = await open(name, {
    [call]: [streamed('req-1', parts), streamed('req-2', parts)],
  })
  const box = page.getByLabelText('Message')
  await box.fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('It opens at nine')).toBeVisible()
  await page.getByRole('button', { name: 'Send' }).click() // Nothing is written, so nothing is sent.
  await box.fill('And on Sundays?')
  ;(box.element() as HTMLTextAreaElement).focus()
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('It opens at nine').nth(1)).toBeVisible()
  const body = sent()[1]?.body as { input?: unknown; messages?: unknown }
  expect(sent()).toHaveLength(2)
  expect(body.input ?? body.messages).toEqual([
    { role: 'user', content: 'When?' },
    { role: 'assistant', content: 'It **opens** at nine' },
    { role: 'user', content: 'And on Sundays?' },
  ])
  await page.getByRole('button', { name: 'Start a new conversation' }).click()
  await expect.element(page.getByRole('list').filter({ hasText: 'When?' })).not.toBeInTheDocument()
})

test('a message that got no answer can be sent again, and is not part of the talk', async () => {
  const { page, sent } = await open('chat', {
    [CHAT]: [
      refusal(402, 'Your balance is too low'),
      refusal(503, 'No model is free'),
      streamed('req-1', ANSWERS.chat.parts),
    ],
  })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('Your balance is too low')).toBeVisible()
  await page.getByRole('button', { name: 'Send it again' }).click()
  await expect.element(page.getByText('No model is free')).toBeVisible()
  expect(sent()[1]?.body).toEqual(sent()[0]?.body)
  await page.getByLabelText('Message').fill('Hello?')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect.element(page.getByText('It opens at nine')).toBeVisible()
  expect(sent()[2]?.body).toMatchObject({ messages: [{ role: 'user', content: 'Hello?' }] })
})

const BROKEN = {
  chat: { error: { message: 'The model failed' } },
  responses: { type: 'response.failed', response: { error: { message: 'The model failed' } } },
  messages: { type: 'error', error: { type: 'api_error', message: 'The model failed' } },
} as const

test.each(NAMES)('%s keeps what arrived before an answer broke off', async (name) => {
  const { call, parts } = ANSWERS[name]
  const { page } = await open(name, {
    [call]: streamed('req-1', [...parts.slice(0, 5), BROKEN[name]]),
  })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('The model failed')).toBeVisible()
  await expect.element(page.getByText(/It opens/)).toBeVisible()
})

test('an error event in Responses, or one without words, is explained', async () => {
  const { page } = await open('responses', {
    [RESPONSES]: [
      streamed('req-1', [{ type: 'response.failed', response: { error: null } }]),
      streamed('req-2', [{ type: 'error', message: 'Too much at once' }]),
    ],
  })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('The model failed')).toBeVisible()
  await page.getByRole('button', { name: 'Send it again' }).click()
  await expect.element(page.getByText('Too much at once')).toBeVisible()
})

test('a lost connection is said plainly', async () => {
  const { page } = await open('chat', { [CHAT]: new TypeError('Failed to fetch') })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText(/The answer broke off\. Check your connection/)).toBeVisible()
})

test.each(NAMES)('%s can be stopped, and says what that cost', async (name) => {
  const { call, parts } = ANSWERS[name]
  const { page, sent } = await open(name, { [call]: streamed('req-1', parts.slice(0, 5), true) })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText(/It opens/)).toBeVisible()
  await expect.element(page.getByRole('button', { name: 'Send' })).toBeDisabled()
  await page.getByLabelText('Message').fill('And then?')
  await userEvent.keyboard('{Enter}')
  await expect.element(page.getByLabelText('Message')).toHaveValue('And then?')
  expect(sent()).toHaveLength(1)
  await page.getByRole('button', { name: 'Stop' }).click()
  await expect.element(page.getByText('You stopped it')).toBeVisible()
  await expect.element(page.getByText('$0.001268')).toBeVisible()
  await expect.element(page.getByText(/It opens/)).toBeVisible()
})

test('stopping before the first word says so, and has nothing to charge', async () => {
  const { page, asked } = await open('chat', { [CHAT]: new Promise<never>(() => {}) })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('Waiting for the model')).toBeVisible()
  await page.getByRole('button', { name: 'Stop' }).click()
  await expect.element(page.getByText('You stopped it')).toBeVisible()
  await expect.element(page.getByText('See Usage for the charge')).toBeVisible()
  await expect.element(page.getByText('Waiting for the model')).not.toBeInTheDocument()
  expect(asked.some(({ call }) => call.startsWith('GET /api/requests'))).toBe(false)
})

test('Responses says when a refusal arrives, and when an answer is cut', async () => {
  const { page } = await open('responses', {
    [RESPONSES]: streamed('req-1', [
      { type: 'response.refusal.delta', delta: 'I would rather not' },
      { type: 'response.incomplete', response: {} },
    ]),
  })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('I would rather not')).toBeVisible()
  await expect.element(page.getByText(/reached its longest length/)).toBeVisible()
})

test('leaving the page stops the answer', async () => {
  let left = false
  const { stream } = streamed('req-1', ANSWERS.chat.parts.slice(0, 5), true)
  const { page } = await open('chat', { [CHAT]: { stream } })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText(/It opens/)).toBeVisible()
  const { fetch } = globalThis as unknown as { fetch: { mock: { calls: [string, RequestInit][] } } }
  const asked = fetch.mock.calls.find(([url]) => String(url).endsWith('/chat/completions'))
  asked?.[1].signal?.addEventListener('abort', () => {
    left = true
  })
  await page.getByRole('link', { name: 'Home' }).click()
  await expect.poll(() => left).toBe(true)
})

test('a model that ends without a word, or refuses, is not a blank', async () => {
  const { page } = await open('chat', {
    [CHAT]: [
      streamed('req-1', [chunk({}, 'stop')]),
      streamed('req-2', [chunk({ refusal: 'I would rather not' }, 'stop')]),
    ],
  })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('The model ended without an answer.')).toBeVisible()
  await page.getByLabelText('Message').fill('Now?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByText('I would rather not')).toBeVisible()
})

test('Enter sends a message, and Shift with Enter starts a new line', async () => {
  const { page, sent } = await open('chat', {
    [CHAT]: streamed('req-1', ANSWERS.chat.parts),
  })
  const box = page.getByLabelText('Message')
  await box.click()
  await userEvent.keyboard('One{Shift>}{Enter}{/Shift}two{Enter}')
  await expect.element(page.getByText('It opens at nine')).toBeVisible()
  expect(sent()[0]?.body).toMatchObject({ messages: [{ role: 'user', content: 'One\ntwo' }] })
})

test('a wrong setting that is folded away is shown', async () => {
  const { page, sent } = await open('chat')
  await page.getByText('Settings').click()
  await page.getByLabelText('Longest answer, in tokens').fill('0')
  await page.getByText('Settings').click()
  await expect.element(page.getByLabelText('Longest answer, in tokens')).not.toBeVisible()
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByLabelText('Longest answer, in tokens')).toBeVisible()
  expect(sent()).toEqual([])
})

test('an answer cannot bring in a picture, a script or a hidden address', async () => {
  const text =
    '# Title\n\n![x](https://bad.example/x.png)<img src=x onerror=alert(1)> [a](javascript:alert) [b](https://example.com)\n\n```\ncode\n```'
  const { page } = await open('chat', { [CHAT]: streamed('req-1', [chunk({ content: text })]) })
  await page.getByLabelText('Message').fill('When?')
  await page.getByRole('button', { name: 'Send' }).click()
  await expect.element(page.getByRole('heading', { name: 'Title', level: 3 })).toBeVisible()
  await expect.element(page.getByRole('img', { name: 'x' })).not.toBeInTheDocument()
  expect(document.querySelectorAll('.markdown :is(img, script)')).toHaveLength(0)
  await expect.element(page.getByText('a', { exact: true })).toHaveAttribute('href', '')
  const link = page.getByRole('link', { name: 'b', exact: true })
  await expect.element(link).toHaveAttribute('href', 'https://example.com')
  await expect.element(link).toHaveAttribute('rel', 'noreferrer')
  await expect.element(page.getByText('code', { exact: true })).toBeVisible()
})
