import { Table } from '../../../shared/ui/Table.view.tsx'
import { When } from '../../../shared/ui/When.view.tsx'
import type { BalanceProps } from './credits.types.ts'

const COLUMNS = [{ name: 'When' }, { name: 'Reason' }, { name: 'Amount', number: true }]

export function Balance({ balance, held, available, credits }: BalanceProps) {
  return (
    <>
      <dl className="facts">
        <div>
          <dt>Available</dt>
          <dd className="big">{available}</dd>
        </div>
        <div>
          <dt>Balance</dt>
          <dd className="big">{balance}</dd>
        </div>
        <div>
          <dt>Held by running requests</dt>
          <dd className="big">{held}</dd>
        </div>
      </dl>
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
