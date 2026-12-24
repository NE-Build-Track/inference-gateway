import type { Moment } from '../../shared/time/time.types.ts'

export type AccountProps = {
  /** Null for a customer whose requests aren't limited by a balance. */
  balance: { available: string; total: string; held: string; empty: boolean } | null
  credits: { key: string; at: Moment; amount: string }[]
}
export type Sample = { name: string; code: string }
export type ConnectProps = { samples: Sample[] }
