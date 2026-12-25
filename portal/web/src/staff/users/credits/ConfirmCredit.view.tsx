import { Confirm } from '../../../shared/ui/Confirm.view.tsx'
import { Facts } from '../../../shared/ui/Facts.view.tsx'
import type { ConfirmCreditProps } from './credits.types.ts'

export function ConfirmCredit({ plan, onBack, ...rest }: ConfirmCreditProps) {
  return (
    <Confirm title={plan.title} action={plan.action} danger={plan.takes} {...rest}>
      <Facts
        facts={[
          { name: 'Balance now', value: plan.before },
          { name: 'Balance after', value: plan.after },
          { name: 'Reason', value: plan.reason },
        ]}
      />
      <button type="button" className="quiet" onClick={onBack}>
        Change the amount or the reason
      </button>
    </Confirm>
  )
}
