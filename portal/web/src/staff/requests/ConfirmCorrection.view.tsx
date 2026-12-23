import { Confirm } from '../../shared/ui/Confirm.view.tsx'
import { Facts } from '../../shared/ui/Facts.view.tsx'
import type { ConfirmCorrectionProps } from './requests.types.ts'

export function ConfirmCorrection({ plan, onBack, ...rest }: ConfirmCorrectionProps) {
  return (
    <Confirm title={plan.title} action={plan.action} danger={plan.tooMuch} {...rest}>
      <Facts
        facts={[
          { name: 'Charge now', value: plan.before },
          { name: 'Charge after', value: plan.after },
          { name: 'Reason', value: plan.reason },
        ]}
      />
      <p>{plan.effect}</p>
      {plan.tooMuch && <p className="problem">This is more than the request was charged.</p>}
      <button type="button" className="quiet" onClick={onBack}>
        Change something
      </button>
    </Confirm>
  )
}
