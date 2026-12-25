import type { AllowanceRecord, RunnerRecord, SupplyRecord } from '../../api/generated/staff.ts'
import { plus, roughly } from '../../shared/money/money.model.ts'
import { moment } from '../../shared/time/time.model.ts'
import type { AdditionPlan, AllowanceProps, RunnerRow, RunnersProps } from './network.types.ts'

const UNKNOWN = 'Unknown'

/** Why requests fail now, or will soon, or null while there is enough. */
export function warningOf({ low, status, available, currency }: AllowanceRecord): string | null {
  if (!low) return null
  if (status === 'exhausted') return 'The allowance is spent. Requests fail until you add to it.'
  if (status !== 'active') {
    return `The payment provider says that the allowance is ${status}. Requests fail until it is active.`
  }
  return `Only ${roughly(available ?? '0', currency)} of the allowance is left. Once it is spent, requests fail.`
}

/** What the first page says about the allowance, if anything. */
export function noticeOf(read: {
  data: AllowanceRecord | undefined
  error: Error | null
}): string | null {
  if (read.error)
    return "The allowance can't be read now, so nothing here warns you if it runs out."
  return read.data ? warningOf(read.data) : null
}

export function allowanceOf(found: AllowanceRecord): AllowanceProps {
  const shown = (amount: string | null) =>
    amount === null ? UNKNOWN : roughly(amount, found.currency)
  return {
    warning: warningOf(found),
    facts: [
      { name: 'Left', value: shown(found.available) },
      { name: 'Spent', value: shown(found.spent) },
      { name: 'Given in all', value: shown(found.granted) },
      { name: 'Warns at', value: shown(found.warn_below) },
    ],
  }
}

/** What an addition will do, to be read before it is confirmed. */
export function additionPlan(found: AllowanceRecord, amount: string): AdditionPlan {
  const { available, currency } = found
  const size = roughly(amount, currency)
  return {
    title: `Add ${size} to the allowance?`,
    action: `Add ${size}`,
    before: available === null ? UNKNOWN : roughly(available, currency),
    after: available === null ? UNKNOWN : roughly(plus(available, amount), currency),
  }
}

/** An advertised price, to compare at a glance. Nobody can judge the price of a second. */
function priceOf({ price_usd, unit }: RunnerRecord): string {
  if (price_usd === null) return UNKNOWN
  if (unit === 'seconds') return `${roughly(String(Number(price_usd) * 3600), 'usd')} an hour`
  const price = roughly(price_usd, 'usd')
  if (unit === 'fixed') return `${price} a request`
  return unit === null ? price : `${price} per ${unit}`
}

function freeOf({ free, capacity }: RunnerRecord): string {
  if (free === null) return UNKNOWN
  return capacity === null ? free.toLocaleString() : `${free} of ${capacity}`
}

function rowsOf({ model, app, runners }: SupplyRecord['data'][number]): RunnerRow[] {
  const key = `${model} ${app}`
  if (runners.length === 0) {
    return [{ key, model, runner: null, serves: '', free: '', price: '' }]
  }
  return runners.map((runner, place) => ({
    key: `${key} ${place}`,
    model,
    runner: runner.orchestrator,
    serves: runner.endpoints.join(', ').replaceAll('_', ' ') || 'Not this model',
    free: freeOf(runner),
    price: priceOf(runner),
  }))
}

export function runnersOf({ data, fresh, observed }: SupplyRecord): RunnersProps {
  return {
    rows: data.flatMap(rowsOf),
    stale: !fresh,
    readAt: observed === null ? null : moment(observed),
  }
}
