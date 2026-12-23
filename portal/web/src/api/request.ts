/** An answer that isn't a success. `status` is 0 if there was no answer at all. */
export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

/** The portal and the gateway explain a refusal in one shape. Anything else gets words of our own. */
function reasonIn(body: unknown): string {
  const error = (body as { error?: { message?: unknown } } | null)?.error
  return typeof error?.message === 'string' ? error.message : 'Something went wrong. Try again'
}

/** The only call to the network. The generated client goes through it. */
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
