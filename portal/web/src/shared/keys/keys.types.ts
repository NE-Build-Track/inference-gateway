import type { Moment } from '../time/time.types.ts'

type Scope = 'inference' | 'reports' | 'admin' | 'portal'
/** A key as the gateway gives it. */
export type Key = {
  id: string
  name: string
  scopes: readonly Scope[]
  created: number
  expires: number | null
  revoked: boolean
}

export type KeyRow = {
  id: string
  name: string
  /** What the key may do, in words. */
  allows: string
  created: Moment
  expires: Moment | null
  state: 'Working' | 'Expired' | 'Revoked'
}
export type KeyAction = 'rotate' | 'revoke'
export type KeyTableProps = { keys: KeyRow[]; onAction: (action: KeyAction, key: KeyRow) => void }

export type NewKeyValues = { name: string; allows: string; until: string }
export type NewKeyProps = {
  /** The first day that can be a key's last. */
  today: string
  busy: boolean
  problem: string | null
  onSubmit: (values: NewKeyValues) => void
  onClose: () => void
}

export type ConfirmKeyProps = {
  action: KeyAction
  name: string
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onClose: () => void
}

export type SecretProps = {
  secret: string
  /** What came of copying, or null before it. */
  copied: string | null
  onCopy: () => void
  onClose: () => void
}
