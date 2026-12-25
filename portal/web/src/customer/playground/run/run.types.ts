import type { ReactNode } from 'react'
import type { Offer } from '../playground.types.ts'

/** What a request being made can tell the page before it has ended. */
export type Progress<Found> = {
  signal: AbortSignal
  /** The answer so far. */
  show: (found: Found) => void
  began: (requestId: string | null) => void
}

export type Ask<Params, Found> = (params: Params, progress: Progress<Found>) => Promise<Found>

/** How one endpoint is tried: the request that a form makes, and how its answer looks. */
export type Trying<Values, Request extends object, Found> = {
  requestOf: (values: Values, model: string) => Request
  ask: Ask<Request, Found>
  show: (found: Found, request: Request, offer: Offer) => ReactNode
}

/** What every form is given. */
export type FormState<Values> = {
  busy: boolean
  problem: string | null
  onSubmit: (values: Values) => void
  onStop: () => void
}

export type Run<Params, Found> = {
  start: (params: Params) => void
  stop: () => void
  /** Forgets the last request and its answer. */
  clear: () => void
  busy: boolean
  /** What was sent last. */
  sent: Params | null
  found: Found | null
  problem: string | null
  stopped: boolean
  /** Set once it has ended, if the gateway kept a record of it. */
  requestId: string | null
  seconds: number
}

export type ReceiptProps = {
  stopped: boolean
  /** Such as "Took 1.2 seconds". */
  time: string
  used: string | null
  /** Null while it is being worked out. */
  charge: string | null
}
