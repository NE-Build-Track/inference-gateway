import { useState } from 'react'

/** Every try carries the same ID, so the gateway moves the money once however often it is sent. */
export function useOperationId(): string {
  const [operation] = useState(() => crypto.randomUUID())
  return operation
}

/** The one refusal that says something about an earlier try, and not about this one. */
export function moneyProblem(error: { status?: number; message: string } | null): string | null {
  return error?.status === 409
    ? 'An earlier try went through after all. Close this, and look at the list before you try again'
    : (error?.message ?? null)
}
