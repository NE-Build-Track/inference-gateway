import type { Moment } from '../../shared/time/time.types.ts'

export type RequestRow = {
  id: string
  at: Moment
  model: string
  outcome: string
  /** What was measured, in words. */
  used: string
  charge: string
}
export type RequestTableProps = {
  requests: RequestRow[]
  more: boolean
  busy: boolean
  onMore: () => void
}
