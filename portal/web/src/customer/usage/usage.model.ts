import type { CustomerRequest, CustomerTotals } from '../../api/generated/customer.ts'
import { money } from '../../shared/money/money.model.ts'
import { moment } from '../../shared/time/time.model.ts'
import { amountFigure, amounts, requestFigure, totalsOf } from '../../shared/totals/totals.model.ts'
import type { TotalsProps, View, Way } from '../../shared/totals/totals.types.ts'
import type { RequestRow } from './usage.types.ts'

export const WAYS = ['model', 'day'] as const

const OUTCOMES: Record<CustomerRequest['outcome'], string> = {
  running: 'Running',
  succeeded: 'Succeeded',
  failed: 'Failed',
  disconnected: 'You disconnected',
  interrupted: 'Interrupted',
}

export function usage(found: CustomerTotals & { by: Way }, view: View): TotalsProps {
  const { total } = found
  return totalsOf({
    by: found.by,
    view,
    ways: WAYS,
    figures: [
      requestFigure(total),
      amountFigure('Charges', total.charges, total.charge_unknown),
      tokenFigure('Input tokens', total.input_tokens),
      tokenFigure('Output tokens', total.output_tokens),
    ],
    rows: found.data,
    more: found.has_more,
    columns: {
      Requests: (row) => row.requests.toLocaleString(),
      Failed: (row) => row.failed.toLocaleString(),
      'Input tokens': (row) => row.input_tokens.toLocaleString(),
      'Output tokens': (row) => row.output_tokens.toLocaleString(),
      Charges: (row) => amounts(row.charges, row.charge_unknown),
    },
  })
}

function tokenFigure(name: string, tokens: number) {
  return { name, value: tokens.toLocaleString(), note: null }
}

export function usedText(request: CustomerRequest): string {
  const counts: [number | null, string, string][] = [
    [request.input_tokens, 'token in', 'tokens in'],
    [request.output_tokens, 'token out', 'tokens out'],
    [request.seconds, 'second of audio', 'seconds of audio'],
    [request.characters, 'character', 'characters'],
    [request.images, 'image', 'images'],
  ]
  const words = counts.flatMap(([count, one, many]) =>
    count === null ? [] : [`${count.toLocaleString()} ${count === 1 ? one : many}`],
  )
  return words.join(', ') || 'Not measured'
}

export function requestRow(request: CustomerRequest): RequestRow {
  const { id, created, model, outcome, retail_amount: amount, currency } = request
  return {
    id,
    at: moment(created),
    model,
    outcome: OUTCOMES[outcome],
    used: usedText(request),
    charge: amount === null ? 'Not known yet' : money(amount, currency),
  }
}
