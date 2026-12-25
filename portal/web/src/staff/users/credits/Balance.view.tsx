import { Facts } from '../../../shared/ui/Facts.view.tsx'
import { Table } from '../../../shared/ui/Table.view.tsx'
import { When } from '../../../shared/ui/When.view.tsx'
import type { BalanceProps } from './credits.types.ts'

const COLUMNS = [{ name: 'When' }, { name: 'Reason' }, { name: 'Amount', number: true }]

export function Balance({ balance, held, available, credits }: BalanceProps) {
  return (
    <>
      <Facts
        big
        facts={[
          { name: 'Available', value: available },
          { name: 'Balance', value: balance },
          { name: 'Held by running requests', value: held },
        ]}
      />
      <Table
        caption="Credits, the newest first"
        columns={COLUMNS}
        empty="There are no credits yet."
      >
        {credits.map((credit) => (
          <tr key={credit.id}>
            <td>
              <When at={credit.at} />
            </td>
            <td>{credit.reason}</td>
            <td className="number">{credit.amount}</td>
          </tr>
        ))}
      </Table>
    </>
  )
}
