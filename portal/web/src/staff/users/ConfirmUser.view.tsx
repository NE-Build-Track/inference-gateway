import { Confirm } from '../../shared/ui/Confirm.view.tsx'
import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Facts } from '../../shared/ui/Facts.view.tsx'
import type { ConfirmUserProps, HalfDoneProps, InviteProps } from './users.types.ts'

/** Shows what adding a user will do. */
export function ConfirmUser(props: ConfirmUserProps) {
  return (
    <Dialog title={`Add ${props.name}?`} onClose={props.onClose}>
      <Facts facts={props.facts} />
      <p role="alert" className="problem">
        {props.problem}
      </p>
      <div className="actions">
        <button type="button" className="second" onClick={props.onBack}>
          Back
        </button>
        <button type="button" disabled={props.busy} onClick={props.onConfirm}>
          Add
        </button>
      </div>
    </Dialog>
  )
}

/** Shown if the user was added, and what comes after that failed. */
export function HalfDone({ name, problem, onOpen }: HalfDoneProps) {
  return (
    <Dialog title={`${name} was added, but not all is done`} onClose={onOpen}>
      <p role="alert" className="problem">
        {problem}
      </p>
      <p>Look at the balance on the next page, and send the invitation from there.</p>
      <div className="actions">
        <button type="button" onClick={onOpen}>
          Go on
        </button>
      </div>
    </Dialog>
  )
}

export function Invite({ name, email, ...rest }: InviteProps) {
  return (
    <Confirm title={`Invite ${name}?`} action="Send" {...rest}>
      <p>
        An email goes to {email}, with a link to the customer portal. The link holds no secret, so
        you can send it as often as you like. To withdraw it, disable the user.
      </p>
    </Confirm>
  )
}
