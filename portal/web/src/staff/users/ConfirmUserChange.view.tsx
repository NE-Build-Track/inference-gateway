import { Confirm } from '../../shared/ui/Confirm.view.tsx'
import type { UserDetails } from './users.types.ts'

export type ConfirmUserChangeProps = {
  user: UserDetails
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onClose: () => void
}

export function ConfirmAccess({ user, ...rest }: ConfirmUserChangeProps) {
  return user.disabled ? (
    <Confirm title={`Enable ${user.name}?`} action="Enable" {...rest}>
      <p>Their working keys are accepted again, and they can sign in to the customer portal.</p>
    </Confirm>
  ) : (
    <Confirm title={`Disable ${user.name}?`} action="Disable" danger {...rest}>
      <p>
        All their keys stop working at once, and they are signed out of the customer portal. Their
        balance and records stay. You can enable them again.
      </p>
    </Confirm>
  )
}

export function ConfirmBilling({ user, ...rest }: ConfirmUserChangeProps) {
  return user.billing === 'prepaid' ? (
    <Confirm title={`Make ${user.name} unlimited?`} action="Make unlimited" danger {...rest}>
      <p>
        Their next requests are recorded but not taken from their balance, and no balance stops
        them. You still pay the network for each one.
      </p>
    </Confirm>
  ) : (
    <Confirm title={`Make ${user.name} prepaid?`} action="Make prepaid" danger {...rest}>
      <p>
        Their next requests are taken from their balance. Without enough on it, those requests are
        refused.
      </p>
    </Confirm>
  )
}
