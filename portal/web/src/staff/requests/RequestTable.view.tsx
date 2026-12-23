import { Link } from 'react-router'
import { Table } from '../../shared/ui/Table.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { RequestTableProps } from './requests.types.ts'

const COLUMNS = [
  { name: 'When' },
  { name: 'User' },
  { name: 'Model' },
  { name: 'Outcome' },
  { name: 'Charge', number: true },
  { name: 'Network cost', number: true },
]

export function RequestTable({ requests, more, busy, onMore }: RequestTableProps) {
  return (
    <>
      <Table
        caption="Requests, the newest first"
        columns={COLUMNS}
        empty="No requests were found for this time."
      >
        {requests.map((request) => (
          <tr key={request.id}>
            <th scope="row">
              <Link to={`/requests/${encodeURIComponent(request.id)}`}>
                <When at={request.at} />
              </Link>
            </th>
            <td>
              <bdi>{request.user.name}</bdi>
            </td>
            <td>{request.model}</td>
            <td>{request.outcome}</td>
            <td className="number">{request.charge}</td>
            <td className="number">{request.cost}</td>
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
