import type { ReactNode } from 'react'

export type FactsProps = { facts: readonly { name: string; value: ReactNode }[]; big?: boolean }

/** Names with their values, in as many columns as fit. */
export function Facts({ facts, big }: FactsProps) {
  return (
    <dl className="facts">
      {facts.map(({ name, value }) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd className={big ? 'big' : undefined}>{value}</dd>
        </div>
      ))}
    </dl>
  )
}
