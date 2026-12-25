import { expect, test, vi } from 'vitest'
import { answers, refusal } from '../test/answers.ts'
import { ApiError, request } from './request.ts'

const failure = (url: string, init?: RequestInit) =>
  request(url, init).then(
    () => undefined,
    (error: unknown) => error,
  )

test('gives the answer, and sends what it is given', async () => {
  const asked = answers({ 'POST /api/x': { body: { a: '1.000000001' } } })
  const body = JSON.stringify({ b: 2 })
  expect(await request('/api/x', { method: 'POST', body })).toEqual({ a: '1.000000001' })
  expect(asked).toEqual([{ call: 'POST /api/x', body: { b: 2 } }])
})

test('a refusal keeps its status and its own words', async () => {
  answers({ 'GET /api/x': refusal(409, 'Another user has this email address') })
  const error = await failure('/api/x')
  expect(error).toBeInstanceOf(ApiError)
  expect(error).toMatchObject({ status: 409, message: 'Another user has this email address' })
})

test.each([{}, { error: 'text' }, { error: { message: 5 } }, []])(
  'a refusal of another shape gets plain words: %j',
  async (body) => {
    answers({ 'GET /api/x': { status: 500, body } })
    expect(await failure('/api/x')).toMatchObject({
      status: 500,
      message: 'Something went wrong. Try again',
    })
  },
)

test('an answer that is not JSON is a failure, whatever its status', async () => {
  vi.spyOn(globalThis, 'fetch').mockImplementation(async () => new Response('<p>proxy</p>'))
  expect(await failure('/api/x')).toMatchObject({ status: 0 })
})

test('no answer at all says so', async () => {
  answers({ 'GET /api/x': new TypeError('Failed to fetch') })
  expect(await failure('/api/x')).toMatchObject({
    status: 0,
    message: "The portal can't be reached. Check your connection and try again",
  })
})

test('a call that the page itself gave up is not a failure to show', async () => {
  answers({ 'GET /api/x': new DOMException('Aborted', 'AbortError') })
  const error = await failure('/api/x', { signal: AbortSignal.abort() })
  expect(error).toBeInstanceOf(DOMException)
})
