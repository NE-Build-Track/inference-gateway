import type { Moment } from '../../shared/time/time.types.ts'

export type ChangeRow = {
  id: number
  at: Moment
  /** An email address, or the key or command that was used. */
  who: string
  what: string
  target: { text: string; to: string | null }
  detail: string
}
export type ChangeTableProps = {
  changes: ChangeRow[]
  more: boolean
  busy: boolean
  onMore: () => void
}
