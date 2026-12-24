import { Link } from 'react-router'
import { Switch } from '../ui/Switch.view.tsx'
import { Table } from '../ui/Table.view.tsx'
import { When } from '../ui/When.view.tsx'
import type { PartRow, TotalsProps } from './totals.types.ts'

function Part(part: PartRow['part']) {
  if ('day' in part) return <When at={part.day} />
  if ('model' in part) return <bdi>{part.model}</bdi>
  return (
    <Link to={part.to}>
      <bdi>{part.user}</bdi>
    </Link>
  )
}

/** A few figures, and a table that divides them. */
export function Totals({ caption, columns, ways, figures, parts, more }: TotalsProps) {
  return (
    <>
      <dl className="figures">
        {figures.map(({ name, value, note }) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd className="figure">{value}</dd>
            {note && <dd className="hint">{note}</dd>}
          </div>
        ))}
      </dl>
      <Switch label="Divided" options={ways} />
      <Table
        caption={caption}
        columns={columns.map((name, place) => ({ name, number: place > 0 }))}
        empty="There were no requests in this time."
      >
        {parts.map(({ key, part, cells }) => (
          <tr key={key}>
            <th scope="row">
              <Part {...part} />
            </th>
            {cells.map((cell, place) => (
              <td key={columns[place + 1]} className="number">
                {cell}
              </td>
            ))}
          </tr>
        ))}
      </Table>
      {more && (
        <p className="hint">
          Only the first {parts.length} are listed. The figures above have all.
        </p>
      )}
    </>
  )
}
