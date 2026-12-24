import type { Moment } from '../../shared/time/time.types.ts'

export type AllowanceProps = {
  facts: readonly { name: string; value: string }[]
  /** Why requests fail now, or will soon. */
  warning: string | null
}

export type AdditionFormProps = {
  amount: string
  currency: string
  onSubmit: (draft: { amount: string }) => void
  onClose: () => void
}
export type AdditionPlan = { title: string; action: string; before: string; after: string }
export type ConfirmAdditionProps = {
  plan: AdditionPlan
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onBack: () => void
  onClose: () => void
}

export type RunnerRow = {
  key: string
  model: string
  runner: string | null
  serves: string
  free: string
  price: string
}
export type RunnersProps = { rows: readonly RunnerRow[]; stale: boolean; readAt: Moment | null }
