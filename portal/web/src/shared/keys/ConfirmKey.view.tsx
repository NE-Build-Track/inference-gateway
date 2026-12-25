import { Confirm } from '../ui/Confirm.view.tsx'
import type { ConfirmKeyProps } from './keys.types.ts'

export function ConfirmKey({ action, name, ...rest }: ConfirmKeyProps) {
  return action === 'rotate' ? (
    <Confirm title={`Replace ${name}?`} action="Replace" danger {...rest}>
      <p>
        You get a new key that can do the same. The old one stops working at once, so whatever uses
        it fails until it has the new one.
      </p>
    </Confirm>
  ) : (
    <Confirm title={`Revoke ${name}?`} action="Revoke" danger {...rest}>
      <p>The key stops working at once. This can't be undone.</p>
    </Confirm>
  )
}
