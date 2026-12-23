import { type ReactNode, useId } from 'react'

export type Column = { name: string; number?: boolean }
export type TableProps = {
  caption: string
  columns: readonly Column[]
  /** Said in place of the table when it has no rows. */
  empty: string
  children: ReactNode[]
}

/** A table that scrolls sideways by itself on a narrow screen, also with the keyboard. */
export function Table({ caption, columns, empty, children }: TableProps) {
  const id = useId()
  if (children.length === 0) return <p className="empty">{empty}</p>
  return (
    // biome-ignore lint/a11y/noNoninteractiveTabindex: without it, Safari can't scroll by keyboard.
    <section className="scroller" aria-labelledby={id} tabIndex={0}>
      <table>
        <caption id={id}>{caption}</caption>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column.name} scope="col" className={column.number ? 'number' : undefined}>
                {column.name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>{children}</tbody>
      </table>
    </section>
  )
}
