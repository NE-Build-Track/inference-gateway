import type { FormEvent, ReactNode } from 'react'

export type FormProps = {
  /** The one field whose value is submitted. */
  name: string
  submit: string
  busy: boolean
  problem: string | null
  onSubmit: (value: string) => void
  children: ReactNode
}

/** A form of one field. A problem is read out as soon as it appears. */
export function Form({ name, submit, busy, problem, onSubmit, children }: FormProps) {
  const submitted = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    onSubmit(String(new FormData(event.currentTarget).get(name)).trim())
  }
  return (
    <form onSubmit={submitted}>
      {children}
      <p role="alert" className="problem">
        {problem}
      </p>
      <button type="submit" disabled={busy}>
        {submit}
      </button>
    </form>
  )
}
