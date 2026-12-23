import { vi } from 'vitest'

type Reply = { status?: number; body?: unknown } | Error
type Answer = Reply | Promise<Reply>
export type Asked = { call: string; body: unknown }

/**
 * Stands in for the portal server. Each call, such as `GET /api/session`, has its answers in order,
 * and the last one stays. A call that has none fails the test.
 */
export function answers(given: Record<string, Answer | Answer[]>): Asked[] {
  const asked: Asked[] = []
  const left = new Map(Object.entries(given).map(([call, a]) => [call, Array.isArray(a) ? a : [a]]))
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const call = `${init?.method ?? 'GET'} ${url}`
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : undefined
    asked.push({ call, body })
    const queue = left.get(call)
    if (!queue) throw new Error(`Nothing answers ${call}`)
    const answer = await ((queue.length > 1 ? queue.shift() : queue[0]) as Answer)
    if (answer instanceof Error) throw answer
    return Response.json(answer.body ?? { ok: true }, { status: answer.status ?? 200 })
  })
  return asked
}

export function refusal(status: number, message: string) {
  return { status, body: { error: { type: 'x', message } } }
}

export const ann = { body: { email: 'ann@example.com', name: 'Ann' } }
export const signedOut = refusal(401, 'Sign in first')
