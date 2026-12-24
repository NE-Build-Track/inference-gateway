/** What a request being made can tell the page before it has ended. */
export type Progress<Found> = {
  signal: AbortSignal
  /** The answer so far. */
  show: (found: Found) => void
  began: (requestId: string | null) => void
}

export type Ask<Params, Found> = (params: Params, progress: Progress<Found>) => Promise<Found>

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
