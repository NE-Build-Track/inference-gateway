import type { NewPrice, PriceRecord } from '../../api/generated/staff.ts'
import { money } from '../../shared/money/money.model.ts'
import { priceText, type Rates } from '../../shared/prices/prices.model.ts'
import type { PriceDraft, PricePlan, PriceRow } from './prices.types.ts'

function ratesOf(price: PriceRecord): Rates {
  return {
    currency: price.currency,
    unit: price.unit,
    input: price.input_rate,
    cached: price.cached_rate,
    output: price.output_rate,
    minute: price.per_minute,
    characters: price.per_million_characters,
    image: price.per_image,
  }
}

function priceRow(price: PriceRecord): PriceRow {
  const whole = price.unit === 'character' || price.unit === 'image'
  return {
    version: price.version,
    model: price.model,
    price: priceText(ratesOf(price)),
    hold: whole ? null : money(price.hold, price.currency),
  }
}

export function priceTables(prices: readonly PriceRecord[]) {
  return {
    selling: prices.filter((price) => price.active).map(priceRow),
    retired: prices.filter((price) => !price.active).map(priceRow),
  }
}

export function modelsIn(prices: readonly PriceRecord[]): string[] {
  return [...new Set(prices.map((price) => price.model))]
}

/** A new version's name must be one that no price has had, so it is made from the time. */
export function emptyDraft(now: Date): PriceDraft {
  const version = now.toISOString().slice(0, 19).replaceAll(':', '')
  return {
    model: '',
    currency: 'USD',
    unit: 'token',
    input: '',
    cached: '',
    output: '',
    rate: '',
    hold: '',
    version,
  }
}

/** What the gateway is asked to set: only the rates that belong to the unit. */
export function newPrice(draft: PriceDraft): NewPrice {
  const { model, version, currency, rate } = draft
  const hold = draft.hold ? { hold: draft.hold } : {}
  switch (draft.unit) {
    case 'token':
      return {
        model,
        version,
        currency,
        input_per_million: draft.input,
        output_per_million: draft.output,
        ...(draft.cached && { cached_input_per_million: draft.cached }),
        ...hold,
      }
    case 'minute':
      return { model, version, currency, per_minute: rate, ...hold }
    case 'character':
      return { model, version, currency, per_million_characters: rate }
    case 'image':
      return { model, version, currency, per_image: rate }
  }
}

/** What a new price will change, to be read before it is confirmed. */
export function pricePlan(draft: PriceDraft, prices: readonly PriceRecord[]): PricePlan {
  const now = prices.find((price) => price.active && price.model === draft.model)
  return {
    model: draft.model,
    before: now ? priceText(ratesOf(now)) : 'Not for sale',
    after: priceText({
      currency: draft.currency,
      unit: draft.unit,
      input: draft.input,
      cached: draft.cached || null,
      output: draft.output,
      minute: draft.rate,
      characters: draft.rate,
      image: draft.rate,
    }),
  }
}
