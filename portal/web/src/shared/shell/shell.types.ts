import type { ReactNode } from 'react'

export type Place = {
  to: string
  label: string
  /** Set for a page outside the app, which the browser must load. */
  outside?: boolean
}

export type ShellProps = {
  person: string
  places: readonly Place[]
  onSignOut: () => void
  children: ReactNode
}
