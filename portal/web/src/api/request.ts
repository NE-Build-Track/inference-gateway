/** An answer that isn't a success. `status` is 0 if there was no answer at all. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export const UNEXPLAINED = 'Something went wrong. Try again'

/** The portal and the gateway explain a refusal in one shape. Anything else gets words of our own. */
function reasonIn(body: unknown): string {
  const error = (body as { error?: { message?: unknown } } | null)?.error
  return typeof error?.message === 'string' ? error.message : UNEXPLAINED
}

/**
 * What the SDKs call the network with. OpenAI's needs `Response` before it uploads a file. It would
 * otherwise get one from an address that the page's security policy doesn't allow.
 */
const calls: typeof fetch = (url, init) => fetch(url, init)
export const send = Object.assign(calls, { Response })

/** The generated client goes through this. Only this file calls the network. */
export async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let answer: Response
  try {
    answer = await fetch(url, init)
  } catch (error) {
    if (init?.signal?.aborted) throw error
    throw new ApiError(0, "The portal can't be reached. Check your connection and try again")
  }
  const body: unknown = await answer.json().catch(() => undefined)
  if (answer.ok && body !== undefined) return body as T
  throw new ApiError(answer.ok ? 0 : answer.status, reasonIn(body ?? null))
}
