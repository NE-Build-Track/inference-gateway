import type { FormState, Trying } from '../run/run.types.ts'

export type TextField = 'text' | 'most'

export type TextFormOptions = {
  label: string
  hint?: string
  /** What the box holds at first, so that one click shows what the endpoint does. */
  example: string
  /** Asks for the longest answer too. */
  limited?: boolean
  submit: string
}

type Values = Record<TextField, string>

/** One endpoint that takes a text. */
export type TextTool<Request extends object, Found> = Trying<Values, Request, Found> & {
  form: TextFormOptions
}

export type TextFormProps = TextFormOptions & FormState<Values>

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
