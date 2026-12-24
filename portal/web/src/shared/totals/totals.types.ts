import type { Moment } from '../time/time.types.ts'

/** What a total can be divided by. */
export type Way = 'model' | 'user' | 'day'
export type Days = '1' | '7' | '31'
export type View<W extends Way = Way> = { days: Days; by: W }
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
  /** One for each column after the first. */
  cells: string[]
}
export type TotalsProps = {
  caption: string
  columns: string[]
  /** The ways to divide the figures. */
  ways: Option[]
  figures: Figure[]
  parts: PartRow[]
  more: boolean
}
