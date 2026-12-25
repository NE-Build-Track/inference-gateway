import type { Moment } from '../../shared/time/time.types.ts'

export type By = 'model' | 'user' | 'day'
export type View = { days: '1' | '7' | '31'; by: By }
export type Option = { label: string; to: string; current: boolean }

export type Figure = {
  name: string
  value: string
  /** What is worth knowing about it, such as what it leaves out. */
  note: string | null
}
export type PartRow = {
  key: string
  part: { model: string } | { user: string; to: string } | { day: Moment }
  requests: string
  failed: string
  sales: string
  cost: string
  margin: string
}
export type OverviewProps = {
  by: By
  /** The ways to divide the figures. */
  ways: Option[]
  figures: Figure[]
  parts: PartRow[]
  more: boolean
}
