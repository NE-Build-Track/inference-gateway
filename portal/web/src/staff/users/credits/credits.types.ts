import type { Moment } from '../../../shared/time/time.types.ts'

export type CreditRow = { id: string; amount: string; reason: string; at: Moment }
export type BalanceProps = {
  balance: string
  held: string
  available: string
  credits: CreditRow[]
}

export type CreditDraft = { amount: string; reason: string }
export type CreditFormProps = {
  draft: CreditDraft
  currency: string
  onSubmit: (draft: CreditDraft) => void
  onClose: () => void
}
export type CreditPlan = {
  title: string
  action: string
  takes: boolean
  before: string
  after: string
  reason: string
}
export type ConfirmCreditProps = {
  plan: CreditPlan
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onBack: () => void
  onClose: () => void
}
