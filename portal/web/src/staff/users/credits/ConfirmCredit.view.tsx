import { Confirm } from '../../../shared/ui/Confirm.view.tsx'
import type { ConfirmCreditProps } from './credits.types.ts'

export function ConfirmCredit({ plan, onBack, ...rest }: ConfirmCreditProps) {
  return (
    <Confirm title={plan.title} action={plan.action} danger={plan.takes} {...rest}>
      <dl className="facts">
        <div>
          <dt>Balance now</dt>
          <dd>{plan.before}</dd>
        </div>
        <div>
          <dt>Balance after</dt>
          <dd>{plan.after}</dd>
        </div>
        <div>
          <dt>Reason</dt>
          <dd>{plan.reason}</dd>
        </div>
      </dl>
      <button type="button" className="quiet" onClick={onBack}>
        Change the amount or the reason
      </button>
    </Confirm>
  )
}
