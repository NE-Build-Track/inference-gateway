import { ApiError, send, UNEXPLAINED } from './request.ts'

const ROOT = `${location.origin}/api/playground`

/**
 * The portal puts its own key in place of this one. An SDK won't start without a key, nor in a
 * browser, where a real one could be stolen. A retry could be a second request that is paid for.
 */
const SAFE = {
  apiKey: 'added-by-the-portal',
  dangerouslyAllowBrowser: true,
  fetch: send,
} as const

function once<Client>(make: () => Promise<Client>): () => Promise<Client> {
  let made: Promise<Client> | undefined
  return () => {
    made ??= make()
    return made
  }
}

/** Each SDK is loaded when it is first used, because they are large. */
export const openai = once(async () => {
  const { OpenAI } = await import('openai')
  return new OpenAI({ ...SAFE, baseURL: `${ROOT}/v1`, maxRetries: 0 })
})

export const anthropic = once(async () => {
  const { Anthropic } = await import('@anthropic-ai/sdk')
  return new Anthropic({ ...SAFE, baseURL: ROOT, maxRetries: 0 })
})

export const typesafe = once(async () => {
  const { TypeSafeClient } = await import('@typesafe-ai/sdk')
  const retry = { maxRetries: 0 }
  return new TypeSafeClient({
    ...SAFE,
    baseURL: ROOT,
    retry,
    timeout: 300_000,
    compression: false,
  })
})

/** A conversation out loud. The SDK opens a socket for it, and a socket has an address of its own kind. */
export async function realtime(model: string) {
  const [{ OpenAI }, { OpenAIRealtimeWebSocket }] = await Promise.all([
    import('openai'),
    import('openai/realtime/websocket'),
  ])
  const baseURL = `${ROOT.replace(/^http/, 'ws')}/v1`
  return new OpenAIRealtimeWebSocket({ model }, new OpenAI({ ...SAFE, baseURL, maxRetries: 0 }))
}

type Told = { error?: unknown; message?: unknown } | null | undefined

/** The reason in an answer's body. OpenAI's SDK gives the inner part, and the others the whole. */
function reasonIn(body: unknown): string | undefined {
  const { error, message } = (body ?? {}) as NonNullable<Told>
  if (typeof message === 'string') return message
  return typeof error === 'object' ? reasonIn(error) : undefined
}

/** What went wrong in an SDK, as the rest of the pages say it. */
export function explained(failure: unknown): ApiError {
  if (failure instanceof ApiError) return failure
  const { status, error, body } = failure as Record<string, unknown>
  const reason = reasonIn(error) ?? reasonIn(body)
  if (typeof status === 'number') return new ApiError(status, reason ?? UNEXPLAINED)
  return new ApiError(0, reason ?? 'The answer broke off. Check your connection and try again')
}

type Sent<Found> = { withResponse(): Promise<{ data: Found; response: Response }> }

/** The answer to an SDK's call, once its ID is told to `began`. The ID finds the charge later. */
export async function answerTo<Found>(
  call: Sent<Found>,
  began?: (requestId: string | null) => void,
): Promise<Found> {
  try {
    const { data, response } = await call.withResponse()
    began?.(response.headers.get('x-request-id'))
    return data
  } catch (failure) {
    throw explained(failure)
  }
}

/** Puts a streamed answer together, and shows it as it grows. */
export async function partsOf<Part, Found>(
  parts: AsyncIterable<Part>,
  empty: Found,
  add: (found: Found, part: Part) => Found,
  show: (found: Found) => void,
): Promise<Found> {
  let found = empty
  try {
    for await (const part of parts) {
      found = add(found, part)
      show(found)
    }
  } catch (failure) {
    throw explained(failure)
  }
  return found
}
