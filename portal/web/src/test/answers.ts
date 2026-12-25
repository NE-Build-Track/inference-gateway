import { vi } from 'vitest'

type Reply = { status?: number; body?: unknown; id?: string } | { stream: Response } | Error
type Answer = Reply | Promise<Reply>
export type Asked = { call: string; body: unknown }

/** What was sent. A form's files are given by name. */
function bodyOf(body: BodyInit | null | undefined): unknown {
  if (typeof body === 'string') return JSON.parse(body)
  if (!(body instanceof FormData)) return
  return [...body].map(([name, value]) => [name, value instanceof File ? value.name : value])
}

/**
 * Stands in for the portal server. Each call, such as `GET /api/session`, has its answers in order,
 * and the last one stays. A call that has none fails the test. One given without its query answers
 * every query.
 */
export function answers(given: Record<string, Answer | Answer[]>): Asked[] {
  const asked: Asked[] = []
  const left = new Map(Object.entries(given).map(([call, a]) => [call, Array.isArray(a) ? a : [a]]))
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (url, init) => {
    const call = `${init?.method?.toUpperCase() ?? 'GET'} ${String(url).replace(location.origin, '')}`
    const body = bodyOf(init?.body)
    asked.push({ call, body })
    const queue = left.get(call) ?? left.get(call.split('?')[0] ?? '')
    if (!queue) throw new Error(`Nothing answers ${call}`)
    const given = Promise.resolve((queue.length > 1 ? queue.shift() : queue[0]) as Answer)
    const stopped = new Promise<never>((_, reject) => {
      init?.signal?.addEventListener('abort', () => reject(init.signal?.reason))
    })
    const answer = await Promise.race([given, stopped])
    if (answer instanceof Error) throw answer
    if ('stream' in answer) return answer.stream
    const { body: found = { ok: true }, status = 200, id } = answer
    return Response.json(found, { status, headers: id ? { 'x-request-id': id } : {} })
  })
  return asked
}

/** An answer that arrives in parts, as server-sent events. It stays open if `open` is set. */
export function streamed(id: string, parts: readonly object[], open = false) {
  const lines = parts.map(
    (part) => `${'type' in part ? `event: ${part.type}\n` : ''}data: ${JSON.stringify(part)}\n\n`,
  )
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(lines.join('')))
      if (!open) controller.close()
    },
  })
  const headers = { 'content-type': 'text/event-stream', 'x-request-id': id }
  return { stream: new Response(body, { headers }) }
}

/** An answer that is a file or a text, and not JSON. */
export function file(id: string, content: BodyInit, type: string) {
  return {
    stream: new Response(content, { headers: { 'content-type': type, 'x-request-id': id } }),
  }
}

export function refusal(status: number, message: string) {
  return { status, body: { error: { type: 'x', message } } }
}

export const ann = { body: { email: 'ann@example.com', name: 'Ann' } }
export const signedOut = refusal(401, 'Sign in first')
