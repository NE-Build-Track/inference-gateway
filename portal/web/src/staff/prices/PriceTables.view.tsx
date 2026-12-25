import { Table } from '../../shared/ui/Table.view.tsx'
import type { PriceTablesProps } from './prices.types.ts'

const SELLING = [
  { name: 'Model' },
  { name: 'Price' },
  { name: 'Held while running' },
  { name: 'Version' },
  { name: 'Actions' },
]
const RETIRED = [{ name: 'Model' }, { name: 'Price' }, { name: 'Version' }]

export function PriceTables({ selling, retired, onRetire }: PriceTablesProps) {
  return (
    <>
      <Table caption="Models for sale" columns={SELLING} empty="No model is for sale yet.">
        {selling.map((price) => (
          <tr key={price.version}>
            <th scope="row">{price.model}</th>
            <td>{price.price}</td>
            <td>{price.hold ?? 'The whole charge'}</td>
            <td translate="no">{price.version}</td>
            <td>
              <button
                type="button"
                className="quiet"
                aria-label={`Stop selling ${price.model}`}
                onClick={() => onRetire(price)}
              >
                Stop selling
              </button>
            </td>
          </tr>
        ))}
      </Table>
      {retired.length > 0 && (
        <details>
          <summary>Earlier prices ({retired.length})</summary>
          <Table caption="Earlier prices" columns={RETIRED} empty="">
            {retired.map((price) => (
              <tr key={price.version}>
                <th scope="row">{price.model}</th>
                <td>{price.price}</td>
                <td translate="no">{price.version}</td>
              </tr>
            ))}
          </Table>
        </details>
      )}
    </>
  )
}
