import type { Moment } from '../../shared/time/time.types.ts'

/** What the list is narrowed to, as it is in the page's address. */
export type Filter = { days: string; user: string; model: string; outcome: string }
export type FindRequestsProps = {
  filter: Filter
  models: string[]
  /** The name of the one user whose requests are listed, or null for everybody. */
  user: string | null
  onFilter: (filter: Filter) => void
  onOpen: (request: string) => void
}

export type RequestRow = {
  id: string
  at: Moment
  user: { id: string; name: string }
  model: string
  outcome: string
  charge: string
  cost: string
}
export type RequestTableProps = {
  requests: RequestRow[]
  more: boolean
  busy: boolean
  onMore: () => void
}

export type Fact = { name: string; value: string }
export type EntryRow = { id: string; at: Moment; what: string; reason: string; amount: string }
export type RequestDetails = {
  id: string
  at: Moment
  user: { id: string; name: string }
  model: string
  outcome: string
  charge: string
  cost: string
  /** Why the network cost is what it is, in words. */
  costNote: string
  used: Fact[]
  /** Names that help to look further, such as the price version. */
  trail: Fact[]
  entries: EntryRow[]
  /** The engine's own records, or null if there are none. */
  attempts: string | null
}
export type RequestViewProps = {
  request: RequestDetails
  looking: boolean
  /** What came of asking for the network cost again. */
  lookup: string | null
  onCorrect: () => void
  onLookUp: () => void
}

export type Correction = { way: string; amount: string; reason: string }
export type CorrectionFormProps = {
  draft: Correction
  currency: string
  onSubmit: (draft: Correction) => void
  onClose: () => void
}
export type CorrectionPlan = {
  title: string
  action: string
  before: string
  after: string
  effect: string
  /** Set if this is more than the customer was charged. */
  tooMuch: boolean
  reason: string
}
export type ConfirmCorrectionProps = {
  plan: CorrectionPlan
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onBack: () => void
  onClose: () => void
}
