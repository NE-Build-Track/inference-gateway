import { Table } from '../ui/Table.view.tsx'
import { When } from '../ui/When.view.tsx'
import type { KeyTableProps } from './keys.types.ts'

const COLUMNS = [
  { name: 'Name' },
  { name: 'Can' },
  { name: 'Status' },
  { name: 'Created' },
  { name: 'Expires' },
  { name: 'Actions' },
]

export function KeyTable({ keys, onAction }: KeyTableProps) {
  return (
    <Table caption="Keys, the working ones first" columns={COLUMNS} empty="There are no keys yet.">
      {keys.map((key) => (
        <tr key={key.id}>
          <th scope="row">
            <bdi>{key.name}</bdi>
          </th>
          <td>{key.allows}</td>
          <td>{key.state === 'Working' ? key.state : <span className="tag">{key.state}</span>}</td>
          <td>
            <When at={key.created} />
          </td>
          <td>{key.expires ? <When at={key.expires} /> : 'Never'}</td>
          <td>
            {key.state === 'Working' && (
              <div className="row-actions">
                <button
                  type="button"
                  className="quiet"
                  aria-label={`Replace ${key.name}`}
                  onClick={() => onAction('rotate', key)}
                >
                  Replace
                </button>
                <button
                  type="button"
                  className="quiet"
                  aria-label={`Revoke ${key.name}`}
                  onClick={() => onAction('revoke', key)}
                >
                  Revoke
                </button>
              </div>
            )}
          </td>
        </tr>
      ))}
    </Table>
  )
}
