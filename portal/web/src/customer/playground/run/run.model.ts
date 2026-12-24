import type { CustomerRequest } from '../../../api/generated/customer.ts'
import { money } from '../../../shared/money/money.model.ts'
import { usedText } from '../../usage/usage.model.ts'
import type { ReceiptProps } from './run.types.ts'

/** The files that a request holds. */
export function filesIn(request: object): File[] {
  return Object.values(request)
    .flat()
    .filter((value) => value instanceof File)
}

/** What a request took. `given` is the gateway's record of it, and `waiting` is set if that may come. */
export function receiptOf(
  seconds: number,
  given: CustomerRequest | 'free' | null,
  waiting: boolean,
): Omit<ReceiptProps, 'stopped'> {
  const places = seconds < 1 ? 2 : 1
  const digits = { minimumFractionDigits: places, maximumFractionDigits: places }
  const time = `Took ${seconds.toLocaleString(undefined, digits)} seconds`
  if (given === 'free') return { time, used: null, charge: 'Free' }
  if (!given) return { time, used: null, charge: waiting ? null : 'See Usage for the charge' }
  const { retail_amount: amount, currency } = given
  const free = amount === null || Number(amount) === 0
  if (free) return { time, used: null, charge: 'Free' }
  return { time, used: usedText(given), charge: money(amount, currency) }
}
