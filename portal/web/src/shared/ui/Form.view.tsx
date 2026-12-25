import type { FormEvent, ReactNode } from 'react'

export type FormProps<Name extends string> = {
  /** The fields whose values are submitted. One without a value gives an empty string. */
  fields: readonly Name[]
  submit: string
  busy: boolean
  problem: string | null
  onSubmit: (values: Record<Name, string>) => void
  /** Adds a Cancel button. */
  onCancel?: () => void
  children: ReactNode
}

/** A form whose values the browser checks first. A problem is read out as soon as it appears. */
export function Form<Name extends string>(props: FormProps<Name>) {
  const submitted = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const given = new FormData(event.currentTarget)
    const values = props.fields.map((name) => [name, String(given.get(name) ?? '').trim()])
    props.onSubmit(Object.fromEntries(values) as Record<Name, string>)
  }
  return (
    <form onSubmit={submitted}>
      {props.children}
      <p role="alert" className="problem">
        {props.problem}
      </p>
      <div className="actions">
        {props.onCancel && (
          <button type="button" className="second" onClick={props.onCancel}>
            Cancel
          </button>
        )}
        <button type="submit" disabled={props.busy}>
          {props.submit}
        </button>
      </div>
    </form>
  )
}
