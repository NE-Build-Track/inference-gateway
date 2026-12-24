export type Kind = 'yes' | 'choice' | 'score'

/** A question as it is being written. */
export type Draft = {
  id: number
  kind: Kind
  ask: string
  /** The answers to choose from, or the levels from the lowest, one on each line. */
  options: string
}

/** What was asked, without what doesn't matter for its kind. */
export type Question = { name: string; kind: Kind; ask: string; options: string[] }

export type Asking = { model: string; text: string; questions: Question[] }

export type Judged = {
  name: string
  /** The likeliest answer. */
  verdict: string
  /** What a score's number means. */
  note: string | null
  odds: { label: string; share: number }[]
}

export type EditorProps = {
  drafts: readonly Draft[]
  onChange: (id: number, change: Partial<Draft>) => void
  onAdd: () => void
  onRemove: (id: number) => void
}

export type JudgedProps = { answers: readonly (Judged & { ask: string })[] }
