import { type KeyboardEvent, type TextareaHTMLAttributes, useId } from 'react'

export type AreaProps = TextareaHTMLAttributes<HTMLTextAreaElement> & {
  label: string
  name: string
  hint?: string
  /** Set where Enter sends the form, and Shift with Enter starts a new line. */
  sends?: boolean
}

function sendOnEnter(event: KeyboardEvent<HTMLTextAreaElement>) {
  // Enter also ends a word that is being composed, as in Japanese.
  if (event.key !== 'Enter' || event.shiftKey || event.nativeEvent.isComposing) return
  event.preventDefault()
  event.currentTarget.form?.requestSubmit()
}

/** A labelled box for a longer text, which grows with it. */
export function Area({ label, hint, sends, ...area }: AreaProps) {
  const id = useId()
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <textarea
        id={id}
        aria-describedby={hint ? `${id}-hint` : undefined}
        onKeyDown={sends ? sendOnEnter : undefined}
        {...area}
      />
      {hint && (
        <p id={`${id}-hint`} className="hint">
          {hint}
        </p>
      )}
    </div>
  )
}
