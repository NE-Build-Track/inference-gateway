/** A model as an SDK describes it. */
export type Listed = { name: string; about: string; released: string | null }

export type LookUp = { model?: string }

export type ModelFormProps = {
  /** Set if the SDK can ask for one model by its name. */
  one: boolean
  busy: boolean
  problem: string | null
  onSubmit: (values: { model: string }) => void
}

export type ModelTableProps = { models: readonly Listed[] }
