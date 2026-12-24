import type { ReactNode } from 'react'
import type { Offer } from '../playground.types.ts'
import type { Ask } from '../run/run.types.ts'

export type TextField = 'text' | 'most'

/** One endpoint that takes a text: its form, the request it makes, and how its answer looks. */
export type TextTool<Request extends object, Found> = {
  label: string
  hint?: string
  /** What the box holds at first, so that one click shows what the endpoint does. */
  example: string
  /** Asks for the longest answer too. */
  limited?: boolean
  submit: string
  requestOf: (values: Record<TextField, string>, model: string) => Request
  ask: Ask<Request, Found>
  show: (found: Found, request: Request, offer: Offer) => ReactNode
}

export type TextFormProps = Pick<
  TextTool<object, unknown>,
  'label' | 'hint' | 'example' | 'limited' | 'submit'
> & {
  busy: boolean
  problem: string | null
  onSubmit: (values: Record<TextField, string>) => void
  onStop: () => void
}

export type ContinuedProps = { start: string; text: string }
export type LikenessProps = {
  size: string
  pairs: { key: string; one: string; other: string; share: number }[]
}
export type CheckedProps = {
  verdict: string
  categories: { name: string; share: number; flagged: boolean }[]
}
export type FiguresProps = { figures: { name: string; value: string }[] }
