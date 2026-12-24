import { type ReactNode, useId } from 'react'

export type SectionProps = {
  title: string
  /** The button beside the heading, if there is one. */
  action?: string
  /** Set while the action runs, if it isn't a dialog that opens. */
  busy?: boolean
  onAction?: () => void
  children: ReactNode
}

export function Section({ title, action, busy, onAction, children }: SectionProps) {
  const id = useId()
  return (
    <section className="part" aria-labelledby={id}>
      <div className="page-head">
        <h2 id={id}>{title}</h2>
        {action && (
          <button type="button" className="second" disabled={busy} onClick={onAction}>
            {action}
          </button>
        )}
      </div>
      {children}
    </section>
  )
}
