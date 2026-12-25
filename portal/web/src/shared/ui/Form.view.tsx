import type { FormEvent, ReactNode } from 'react'

export type FormProps<Name extends string, FileName extends string> = {
  /** The fields whose values are submitted. One without a value gives an empty string. */
  fields: readonly Name[]
  /** The fields for files. One without a file gives an empty list. */
  files?: readonly FileName[]
  submit: string
  busy: boolean
  problem: string | null
  onSubmit: (values: Record<Name, string>, files: Record<FileName, File[]>) => void
  /** Adds a Cancel button. */
  onCancel?: () => void
  /** Adds a Stop button while it is busy. */
  onStop?: () => void
  /** Empties this field once its value is submitted. */
  clears?: Name
  children: ReactNode
}

/** A form whose values the browser checks first. A problem is read out as soon as it appears. */
export function Form<Name extends string, FileName extends string = never>(
  props: FormProps<Name, FileName>,
) {
  const submitted = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (props.busy) return
    const form = event.currentTarget
    const given = new FormData(form)
    const values = props.fields.map((name) => [name, String(given.get(name) ?? '').trim()])
    // A browser gives an empty file without a name where nobody chose one.
    const chosen = (name: string) =>
      given.getAll(name).filter((one) => one instanceof File && one.name !== '')
    const files = (props.files ?? []).map((name) => [name, chosen(name)])
    props.onSubmit(
      Object.fromEntries(values) as Record<Name, string>,
      Object.fromEntries(files) as Record<FileName, File[]>,
    )
    const cleared = props.clears && form.elements.namedItem(props.clears)
    if (cleared instanceof HTMLTextAreaElement) cleared.value = ''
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
        {props.onStop && props.busy && (
          <button type="button" className="second" onClick={props.onStop}>
            Stop
          </button>
        )}
        <button type="submit" disabled={props.busy}>
          {props.submit}
        </button>
      </div>
    </form>
  )
}
