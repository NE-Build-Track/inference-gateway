import { Confirm } from '../../shared/ui/Confirm.view.tsx'
import { Facts } from '../../shared/ui/Facts.view.tsx'
import type { ConfirmPriceProps } from './prices.types.ts'

export function ConfirmPrice({ plan, onBack, ...rest }: ConfirmPriceProps) {
  return (
    <Confirm title={`Change the price of ${plan.model}?`} action="Set this price" {...rest}>
      <Facts
        facts={[
          { name: 'Price now', value: plan.before },
          { name: 'New price', value: plan.after },
        ]}
      />
      <p>Every customer pays it from their next request on. Running requests keep their price.</p>
      <button type="button" className="quiet" onClick={onBack}>
        Change something
      </button>
    </Confirm>
  )
}
