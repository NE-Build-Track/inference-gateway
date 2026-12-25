import type { Entry, ListRequestsParams, RequestRecord } from '../../api/generated/staff.ts'
import { money, plus } from '../../shared/money/money.model.ts'
import { moment } from '../../shared/time/time.model.ts'
import type {
  Correction,
  CorrectionPlan,
  EntryRow,
  Fact,
  Filter,
  RequestDetails,
  RequestRow,
} from './requests.types.ts'

export type Names = ReadonlyMap<string, string>

const DAY = 86_400
const OUTCOMES: Record<RequestRecord['outcome'], string> = {
  running: 'Running',
  succeeded: 'Succeeded',
  failed: 'Failed',
  disconnected: 'Customer left',
  interrupted: 'Gateway stopped',
}
const COSTS: Record<string, string> = {
  none: 'No network job was made, so it cost nothing.',
  pending: "The network's records haven't been read yet.",
  observed: "From the network's records.",
  corrected: "From the network's records, which changed after the request.",
  unknown: "The network's records don't show it yet.",
  unavailable: "This engine doesn't report costs.",
}

export function filterIn(address: URLSearchParams): Filter {
  const days = address.get('days') ?? ''
  return {
    days: ['1', '7', '31'].includes(days) ? days : '7',
    user: address.get('user') ?? '',
    model: address.get('model') ?? '',
    outcome: address.get('outcome') ?? '',
  }
}

export function addressOf({ days, ...rest }: Filter): Record<string, string> {
  const given = Object.entries(rest).filter(([, value]) => value)
  return { ...(days !== '7' && { days }), ...Object.fromEntries(given) }
}

export type Position = { start: number; page: string | null }

/** Every page of a list must start at the same time, or the gateway refuses to go on. */
export function firstPosition({ days }: Filter, now: number): Position {
  return { start: Math.floor(now) - Number(days) * DAY, page: null }
}

export function listing(filter: Filter, { start, page }: Position): ListRequestsParams {
  return {
    start_time: start,
    order: 'desc',
    limit: 50,
    ...(filter.user && { user_ids: [filter.user] }),
    ...(filter.model && { models: [filter.model] }),
    ...(filter.outcome && {
      outcomes: [filter.outcome] as NonNullable<ListRequestsParams['outcomes']>,
    }),
    ...(page && { page }),
  }
}

export function usersIn(requests: readonly { user_id: string }[]): string[] {
  return [...new Set(requests.map((request) => request.user_id))].toSorted()
}

function chargeOf({ retail_amount, currency }: RequestRecord): string {
  return retail_amount === null ? 'Not known yet' : money(retail_amount, currency)
}

function costOf(request: RequestRecord): string {
  if (request.wholesale_status === 'none') return money('0', request.currency)
  const { wholesale_amount: amount, wholesale_currency: currency } = request
  return amount === null || currency === null ? 'Not known' : money(amount, currency)
}

function common(request: RequestRecord, names: Names) {
  return {
    id: request.id,
    at: moment(request.created),
    user: { id: request.user_id, name: names.get(request.user_id) ?? request.user_id },
    model: request.model,
    outcome: OUTCOMES[request.outcome],
    charge: chargeOf(request),
    cost: costOf(request),
  }
}

export function requestRow(request: RequestRecord, names: Names): RequestRow {
  return common(request, names)
}

function measured(request: RequestRecord): Fact[] {
  const counts: [string, number | null][] = [
    ['Input tokens', request.input_tokens],
    ['Of those, cached', request.cached_input_tokens],
    ['Output tokens', request.output_tokens],
    ['Seconds', request.seconds],
    ['Characters', request.characters],
    ['Images', request.images],
  ]
  return counts.flatMap(([name, value]) =>
    value === null ? [] : [{ name, value: value.toLocaleString() }],
  )
}

function entryRow({ id, created, kind, reason, amount, currency }: Entry): EntryRow {
  return {
    id,
    at: moment(created),
    what: kind === 'charge' ? 'Charge' : 'Correction',
    reason,
    amount: money(amount, currency),
  }
}

export function requestDetails(request: RequestRecord, names: Names): RequestDetails {
  const trail = [
    { name: 'Request', value: request.id },
    { name: 'Key', value: request.key_id },
    { name: 'Price version', value: request.price_version },
    { name: 'Network job', value: request.job_id ?? 'None' },
  ]
  return {
    ...common(request, names),
    costNote: COSTS[request.wholesale_status] ?? request.wholesale_status,
    used: measured(request),
    trail,
    entries: request.entries.map(entryRow),
    attempts: request.attempts.length > 0 ? JSON.stringify(request.attempts, null, 2) : null,
  }
}

/** A correction to the charge: money given back makes it smaller. */
export function amountOf({ way, amount }: Correction): string {
  return way === 'back' ? `-${amount}` : amount
}

/** What a correction will do, to be read before it is confirmed. */
export function correctionPlan(request: RequestRecord, draft: Correction): CorrectionPlan {
  const size = money(draft.amount, request.currency)
  const back = draft.way === 'back'
  const moves = back ? `${size} goes back onto the` : `${size} is taken from the`
  const after = plus(request.retail_amount ?? '0', amountOf(draft))
  return {
    title: back ? `Give ${size} back?` : `Charge ${size} more?`,
    action: back ? `Give ${size} back` : `Charge ${size} more`,
    before: chargeOf(request),
    after: money(after, request.currency),
    effect: request.prepaid
      ? `${moves} customer's balance.`
      : 'This request was not paid from a balance, so only its record changes.',
    tooMuch: after.startsWith('-'),
    reason: draft.reason,
  }
}
