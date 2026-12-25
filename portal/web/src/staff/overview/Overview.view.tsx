import { Link } from 'react-router'
import { Switch } from '../../shared/ui/Switch.view.tsx'
import { Table } from '../../shared/ui/Table.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { By, OverviewProps, PartRow } from './overview.types.ts'

const FIRST: Record<By, string> = { model: 'Model', user: 'User', day: 'Day' }
const ORDER = 'the largest sales first'
const CAPTIONS: Record<By, string> = {
  model: `Models, ${ORDER}`,
  user: `Users, ${ORDER}`,
  day: 'Days, the newest first',
}

function Part(part: PartRow['part']) {
  if ('day' in part) return <When at={part.day} />
  if ('model' in part) return <bdi>{part.model}</bdi>
  return (
    <Link to={part.to}>
      <bdi>{part.user}</bdi>
    </Link>
  )
}

export function Overview({ by, ways, figures, parts, more }: OverviewProps) {
  const columns = [
    { name: FIRST[by] },
    { name: 'Requests', number: true },
    { name: 'Failed', number: true },
    { name: 'Sales', number: true },
    { name: 'Network cost', number: true },
    { name: 'Margin', number: true },
  ]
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
      <Table caption={CAPTIONS[by]} columns={columns} empty="There were no requests in this time.">
        {parts.map(({ key, part, ...row }) => (
          <tr key={key}>
            <th scope="row">
              <Part {...part} />
            </th>
            <td className="number">{row.requests}</td>
            <td className="number">{row.failed}</td>
            <td className="number">{row.sales}</td>
            <td className="number">{row.cost}</td>
            <td className="number">{row.margin}</td>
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
