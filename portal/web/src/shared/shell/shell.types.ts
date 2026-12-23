import type { ReactNode } from 'react'

export type Place = { to: string; label: string }

export type ShellProps = {
  person: string
  places: readonly Place[]
  onSignOut: () => void
  children: ReactNode
}
