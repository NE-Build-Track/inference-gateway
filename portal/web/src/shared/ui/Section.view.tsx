import { type ReactNode, useId } from 'react'

export type SectionProps = {
  title: string
  /** The button beside the heading. */
  action: string
  onAction: () => void
  children: ReactNode
}

export function Section({ title, action, onAction, children }: SectionProps) {
  const id = useId()
  return (
    <section className="part" aria-labelledby={id}>
      <div className="page-head">
        <h2 id={id}>{title}</h2>
        <button type="button" className="second" onClick={onAction}>
          {action}
        </button>
      </div>
      {children}
    </section>
  )
}
