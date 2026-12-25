import { Link } from 'react-router'
import { Table } from '../../shared/ui/Table.view.tsx'
import type { UserTableProps } from './users.types.ts'

const COLUMNS = [
  { name: 'Name' },
  { name: 'Email address' },
  { name: 'Status' },
  { name: 'Available', number: true },
]

export function UserTable({ users, more, busy, onMore }: UserTableProps) {
  return (
    <>
      <Table caption="Users, by name" columns={COLUMNS} empty="Nobody was found.">
        {users.map((user) => (
          <tr key={user.id}>
            <th scope="row">
              <Link to={`/users/${user.id}`}>
                <bdi>{user.name}</bdi>
              </Link>
            </th>
            <td>{user.email ?? 'None'}</td>
            <td>{user.disabled ? <span className="tag">Disabled</span> : 'Active'}</td>
            <td className="number">{user.available}</td>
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
