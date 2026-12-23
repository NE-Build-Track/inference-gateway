/** The ledger keeps nine decimal places. A JavaScript number would lose some, so nothing here uses one. */
const PLACES = 9

/** Every digit of an amount, in the reader's own format. */
export function money(amount: string, currency: string): string {
  const format = new Intl.NumberFormat(undefined, {
    style: 'currency',
    currency,
    maximumFractionDigits: PLACES,
  })
  return format.format(amount as Intl.StringNumericLiteral)
}

function units(amount: string): bigint {
  const [whole = '', part = ''] = amount.replace('-', '').split('.')
  const size = BigInt(whole + part.padEnd(PLACES, '0'))
  return amount.startsWith('-') ? -size : size
}

/** Adds two decimal strings without rounding. */
export function plus(one: string, other: string): string {
  const total = units(one) + units(other)
  const digits = String(total < 0n ? -total : total).padStart(PLACES + 1, '0')
  return `${total < 0n ? '-' : ''}${digits.slice(0, -PLACES)}.${digits.slice(-PLACES)}`
}
