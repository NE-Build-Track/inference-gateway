export type AskForCodeProps = {
  busy: boolean
  problem: string | null
  onSubmit: (email: string) => void
}

export type EnterCodeProps = {
  email: string
  busy: boolean
  problem: string | null
  onSubmit: (code: string) => void
  onRestart: () => void
}
