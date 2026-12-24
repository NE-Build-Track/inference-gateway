import { roughly } from '../money/money.model.ts'
import { dayAt } from '../time/time.model.ts'
import type { Days, Figure, Option, PartRow, TotalsProps, View, Way } from './totals.types.ts'

const DAYS: { value: Days; label: string }[] = [
  { value: '1', label: 'Today' },
  { value: '7', label: 'Last 7 days' },
  { value: '31', label: 'Last 31 days' },
]
const WAYS: Record<Way, { label: string; column: string; caption: string }> = {
  model: { label: 'By model', column: 'Model', caption: 'Models, the largest charges first' },
  user: { label: 'By user', column: 'User', caption: 'Users, the largest charges first' },
  day: { label: 'By day', column: 'Day', caption: 'Days, the newest first' },
}

/** The first way is the one that is shown unless the address names another. */
export function viewIn<W extends Way>(address: URLSearchParams, ways: readonly [W, ...W[]]) {
  const [days, by] = [address.get('days'), address.get('by')]
  return {
    days: DAYS.find((option) => option.value === days)?.value ?? '7',
    by: ways.find((way) => way === by) ?? ways[0],
  } satisfies View<W>
}

function addressOf({ days, by }: View): string {
  return `?days=${days}&by=${by}`
}

export function dayOptions(view: View): Option[] {
  return DAYS.map(({ value, label }) => ({
    label,
    to: addressOf({ ...view, days: value }),
    current: value === view.days,
  }))
}

function wayOptions(view: View, ways: readonly Way[]): Option[] {
  return ways.map((way) => ({
    label: WAYS[way].label,
    to: addressOf({ ...view, by: way }),
    current: way === view.by,
  }))
}

type Amount = { amount: string; currency: string }

/** Amounts in several currencies can't be added, so they stand side by side. */
export function amounts(given: readonly Amount[], unknown: number): string {
  if (given.length === 0) return unknown > 0 ? 'Unknown' : 'None'
  return given.map(({ amount, currency }) => roughly(amount, currency)).join(' + ')
}

export function amountFigure(name: string, given: readonly Amount[], unknown: number): Figure {
  const requests = unknown === 1 ? 'request' : 'requests'
  return {
    name,
    value: amounts(given, unknown),
    note: unknown === 0 ? null : `${unknown.toLocaleString()} ${requests} not known yet`,
  }
}

export function requestFigure({ requests, failed }: { requests: number; failed: number }): Figure {
  return {
    name: 'Requests',
    value: requests.toLocaleString(),
    note: failed === 0 ? null : `${failed.toLocaleString()} failed`,
  }
}

type Row = { start_time: number | null; model: string | null; user_id?: string | null }
export type Names = ReadonlyMap<string, string>

function nameOf({ model, user_id, start_time }: Row, names: Names): PartRow['part'] {
  if (user_id) {
    return { user: names.get(user_id) ?? user_id, to: `/users/${encodeURIComponent(user_id)}` }
  }
  return model === null ? { day: dayAt(start_time ?? 0) } : { model }
}

export type Shown<R extends Row> = {
  /** How the parts are divided. It may still be the earlier way, until the new parts are here. */
  by: Way
  view: View
  ways: readonly Way[]
  figures: Figure[]
  rows: readonly R[]
  more: boolean
  /** The columns after the first, and what each one says of a part. */
  columns: Record<string, (row: R) => string>
  names?: Names
}

export function totalsOf<R extends Row>(shown: Shown<R>): TotalsProps {
  const { by, view, ways, figures, rows, more, columns, names = new Map() } = shown
  return {
    caption: WAYS[by].caption,
    columns: [WAYS[by].column, ...Object.keys(columns)],
    ways: wayOptions(view, ways),
    figures,
    parts: rows.map((row) => ({
      key: String(row.model ?? row.user_id ?? row.start_time),
      part: nameOf(row, names),
      cells: Object.values(columns).map((say) => say(row)),
    })),
    more,
  }
}
