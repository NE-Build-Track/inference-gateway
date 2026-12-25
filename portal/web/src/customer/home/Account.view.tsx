import { Facts } from '../../shared/ui/Facts.view.tsx'
import { Table } from '../../shared/ui/Table.view.tsx'
import { When } from '../../shared/ui/When.view.tsx'
import type { AccountProps } from './home.types.ts'

const COLUMNS = [{ name: 'When' }, { name: 'Amount', number: true }]

export function Account({ balance, credits }: AccountProps) {
  return (
    <>
      {balance ? (
        <>
          <Facts
            big
            facts={[
              { name: 'Available', value: balance.available },
              { name: 'Balance', value: balance.total },
              { name: 'Held by running requests', value: balance.held },
            ]}
          />
          {balance.empty && (
            <p className="problem">
              Nothing is left to spend, so new requests are refused until credit is added.
            </p>
          )}
          <p className="hint">To add credit, contact the person who invited you.</p>
        </>
      ) : (
        <p>Your requests aren't limited by a balance.</p>
      )}
      {credits.length > 0 && (
        <Table caption="Credits, the newest first" columns={COLUMNS} empty="">
          {credits.map((credit) => (
            <tr key={credit.key}>
              <td>
                <When at={credit.at} />
              </td>
              <td className="number">{credit.amount}</td>
            </tr>
          ))}
        </Table>
      )}
    </>
  )
}
