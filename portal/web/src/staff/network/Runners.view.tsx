import { Table } from '../../shared/ui/Table.view.tsx'
import { Warning } from '../../shared/ui/Warning.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { RunnersProps } from './network.types.ts'

const COLUMNS = [
  { name: 'Model' },
  { name: 'Runner' },
  { name: 'Serves' },
  { name: 'Free', number: true },
  { name: 'Price', number: true },
]

export function Runners({ rows, stale, readAt }: RunnersProps) {
  return (
    <>
      {stale && (
        <Warning message="This list is too old to use, so requests fail until it is read again." />
      )}
      <Table caption="Runners found" columns={COLUMNS} empty="The gateway has no models set up.">
        {rows.map(({ key, model, runner, serves, free, price }) => (
          <tr key={key}>
            <th scope="row">
              <bdi>{model}</bdi>
            </th>
            {runner === null ? (
              <td colSpan={4}>No runner found, so nobody can use this model now</td>
            ) : (
              <>
                <td translate="no">{runner}</td>
                <td>{serves}</td>
                <td className="number">{free}</td>
                <td className="number">{price}</td>
              </>
            )}
          </tr>
        ))}
      </Table>
      <p className="hint">
        {readAt ? (
          <>
            Read from the network at <When at={readAt} />.
          </>
        ) : (
          'Not read from the network yet.'
        )}
      </p>
    </>
  )
}
