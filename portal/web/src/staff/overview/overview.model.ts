import type { Amount, Total, TotalRow, Totals } from '../../api/generated/staff.ts'
import { roughly } from '../../shared/money/money.model.ts'
import { dayAt } from '../../shared/time/time.model.ts'
import type { By, Figure, Option, OverviewProps, PartRow, View } from './overview.types.ts'

const DAYS: { value: View['days']; label: string }[] = [
  { value: '1', label: 'Today' },
  { value: '7', label: 'Last 7 days' },
  { value: '31', label: 'Last 31 days' },
]
const BY: { value: By; label: string }[] = [
  { value: 'model', label: 'By model' },
  { value: 'user', label: 'By user' },
  { value: 'day', label: 'By day' },
]

export function viewIn(address: URLSearchParams): View {
  const known = <T extends string>(options: { value: T }[], value: string | null, first: T) =>
    options.find((option) => option.value === value)?.value ?? first
  return {
    days: known(DAYS, address.get('days'), '7'),
    by: known(BY, address.get('by'), 'model'),
  }
}

function addressOf({ days, by }: View): string {
  return `/?days=${days}&by=${by}`
}

export function dayOptions(view: View): Option[] {
  return DAYS.map(({ value, label }) => ({
    label,
    to: addressOf({ ...view, days: value }),
    current: value === view.days,
  }))
}

function partOptions(view: View): Option[] {
  return BY.map(({ value, label }) => ({
    label,
    to: addressOf({ ...view, by: value }),
    current: value === view.by,
  }))
}

/** Amounts in several currencies can't be added, so they stand side by side. */
function amounts(given: readonly Amount[], unknown: number): string {
  if (given.length === 0) return unknown > 0 ? 'Unknown' : 'None'
  return given.map(({ amount, currency }) => roughly(amount, currency)).join(' + ')
}

function without(unknown: number): string | null {
  if (unknown === 0) return null
  return `${unknown.toLocaleString()} ${unknown === 1 ? 'request' : 'requests'} not known yet`
}

function figures(total: Total): Figure[] {
  return [
    {
      name: 'Requests',
      value: total.requests.toLocaleString(),
      note: total.failed === 0 ? null : `${total.failed.toLocaleString()} failed`,
    },
    {
      name: 'Sales',
      value: amounts(total.charges, total.charge_unknown),
      note: without(total.charge_unknown),
    },
    {
      name: 'Network cost',
      value: amounts(total.costs, total.cost_unknown),
      note: without(total.cost_unknown),
    },
    {
      name: 'Margin',
      value: amounts(total.margins, total.margin_unknown),
      note: without(total.margin_unknown),
    },
  ]
}

export type Divided = Totals & { by: By }
export type Names = ReadonlyMap<string, string>

function nameOf({ model, user_id, start_time }: TotalRow, names: Names): PartRow['part'] {
  if (user_id !== null) {
    return { user: names.get(user_id) ?? user_id, to: `/users/${encodeURIComponent(user_id)}` }
  }
  return model === null ? { day: dayAt(start_time ?? 0) } : { model }
}

function part(row: TotalRow, names: Names): PartRow {
  return {
    part: nameOf(row, names),
    key: String(row.model ?? row.user_id ?? row.start_time),
    requests: row.requests.toLocaleString(),
    failed: row.failed.toLocaleString(),
    sales: amounts(row.charges, row.charge_unknown),
    cost: amounts(row.costs, row.cost_unknown),
    margin: amounts(row.margins, row.margin_unknown),
  }
}

export function usersIn(totals: Totals | undefined): string[] {
  return (totals?.data ?? []).flatMap((row) => row.user_id ?? []).toSorted()
}

/** The totals may still be divided as they were before, until the new ones are here. */
export function overview(totals: Divided, view: View, names: Names): OverviewProps {
  return {
    by: totals.by,
    ways: partOptions(view),
    figures: figures(totals.total),
    parts: totals.data.map((row) => part(row, names)),
    more: totals.has_more,
  }
}
