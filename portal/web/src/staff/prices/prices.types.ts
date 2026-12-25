export type PriceRow = {
  version: string
  model: string
  price: string
  /** What a running request sets aside, or null if that is its whole charge. */
  hold: string | null
}
export type PriceTablesProps = {
  selling: PriceRow[]
  retired: PriceRow[]
  onRetire: (price: PriceRow) => void
}

export type Unit = 'token' | 'minute' | 'character' | 'image'
export type PriceField =
  'model' | 'currency' | 'input' | 'cached' | 'output' | 'rate' | 'hold' | 'version'
export type PriceDraft = Record<PriceField, string> & { unit: Unit }
export type PriceFormProps = {
  draft: PriceDraft
  /** Models that have had a price, offered while typing. */
  models: string[]
  onUnit: (unit: Unit) => void
  onSubmit: (draft: PriceDraft) => void
  onClose: () => void
}
export type PricePlan = { model: string; before: string; after: string }
export type ConfirmPriceProps = {
  plan: PricePlan
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onBack: () => void
  onClose: () => void
}
