import { Link } from 'react-router'
import { Table } from '../../shared/ui/Table.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { ChangeTableProps } from './changes.types.ts'

const COLUMNS = [
  { name: 'When' },
  { name: 'Who' },
  { name: 'What' },
  { name: 'Which' },
  { name: 'Details' },
]

export function ChangeTable({ changes, more, busy, onMore }: ChangeTableProps) {
  return (
    <>
      <Table
        caption="Changes, the newest first"
        columns={COLUMNS}
        empty="Nothing has been changed yet."
      >
        {changes.map(({ id, at, who, what, target, detail }) => (
          <tr key={id}>
            <td>
              <When at={at} />
            </td>
            <td>{who}</td>
            <td>{what}</td>
            <td>
              <bdi>{target.to ? <Link to={target.to}>{target.text}</Link> : target.text}</bdi>
            </td>
            <td>{detail}</td>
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
