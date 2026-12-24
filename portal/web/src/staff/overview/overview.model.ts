import type { Totals } from '../../api/generated/staff.ts'
import {
  amountFigure,
  amounts,
  type Names,
  requestFigure,
  totalsOf,
} from '../../shared/totals/totals.model.ts'
import type { TotalsProps, View, Way } from '../../shared/totals/totals.types.ts'

export const WAYS = ['model', 'user', 'day'] as const

export function usersIn(totals: Totals | undefined): string[] {
  return (totals?.data ?? []).flatMap((row) => row.user_id ?? []).toSorted()
}

export function overview(found: Totals & { by: Way }, view: View, names: Names): TotalsProps {
  const { total } = found
  return totalsOf({
    by: found.by,
    view,
    ways: WAYS,
    names,
    figures: [
      requestFigure(total),
      amountFigure('Sales', total.charges, total.charge_unknown),
      amountFigure('Network cost', total.costs, total.cost_unknown),
      amountFigure('Margin', total.margins, total.margin_unknown),
    ],
    rows: found.data,
    more: found.has_more,
    columns: {
      Requests: (row) => row.requests.toLocaleString(),
      Failed: (row) => row.failed.toLocaleString(),
      Sales: (row) => amounts(row.charges, row.charge_unknown),
      'Network cost': (row) => amounts(row.costs, row.cost_unknown),
      Margin: (row) => amounts(row.margins, row.margin_unknown),
    },
  })
}
