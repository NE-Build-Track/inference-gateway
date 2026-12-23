import { money } from '../money/money.model.ts'

export type Rates = {
  currency: string
  unit: 'token' | 'minute' | 'character' | 'image'
  input: string
  cached: string | null
  output: string
  minute: string | null
  characters: string | null
  image: string | null
}

/** A price in words. */
export function priceText(rates: Rates): string {
  const rate = (amount: string | null) => money(amount ?? '0', rates.currency)
  switch (rates.unit) {
    case 'minute':
      return `${rate(rates.minute)} a minute`
    case 'character':
      return `${rate(rates.characters)} per million characters`
    case 'image':
      return `${rate(rates.image)} an image`
    case 'token': {
      const cached = rates.cached === null ? '' : `, ${rate(rates.cached)} cached`
      return `${rate(rates.input)} in${cached}, ${rate(rates.output)} out per million tokens`
    }
  }
}
