import { Confirm } from '../../shared/ui/Confirm.view.tsx'
import { Facts } from '../../shared/ui/Facts.view.tsx'
import type { ConfirmAdditionProps } from './network.types.ts'

export function ConfirmAddition({ plan, onBack, ...rest }: ConfirmAdditionProps) {
  return (
    <Confirm title={plan.title} action={plan.action} {...rest}>
      <Facts
        facts={[
          { name: 'Left now', value: plan.before },
          { name: 'Left after', value: plan.after },
        ]}
      />
      <button type="button" className="quiet" onClick={onBack}>
        Change the amount
      </button>
    </Confirm>
  )
}
