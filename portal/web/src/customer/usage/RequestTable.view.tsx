import { Table } from '../../shared/ui/Table.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { RequestTableProps } from './usage.types.ts'

const COLUMNS = [
  { name: 'When' },
  { name: 'Model' },
  { name: 'Outcome' },
  { name: 'Used' },
  { name: 'Charge', number: true },
]

export function RequestTable({ requests, more, busy, onMore }: RequestTableProps) {
  if (requests.length === 0) return null
  return (
    <>
      <Table caption="Requests, the newest first" columns={COLUMNS} empty="">
        {requests.map((request) => (
          <tr key={request.id}>
            <th scope="row">
              <When at={request.at} />
            </th>
            <td>{request.model}</td>
            <td>{request.outcome}</td>
            <td>{request.used}</td>
            <td className="number">{request.charge}</td>
          </tr>
        ))}
      </Table>
      {more && (
        <button type="button" className="second" disabled={busy} onClick={onMore}>
          Show more
        </button>
      )}
    </>
  )
}
