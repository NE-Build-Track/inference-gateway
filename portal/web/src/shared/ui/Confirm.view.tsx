import type { ReactNode } from 'react'
import { Dialog } from './Dialog.view.tsx'

export type ConfirmProps = {
  title: string
  /** What the button does, such as "Disable Ann". */
  action: string
  /** Set for a change that stops something or can't be undone. */
  danger?: boolean
  busy: boolean
  problem: string | null
  onConfirm: () => void
  onClose: () => void
  /** What will change. */
  children: ReactNode
}

/** Asks before a change. Cancel comes first, so that Enter alone changes nothing. */
export function Confirm(props: ConfirmProps) {
  return (
    <Dialog title={props.title} onClose={props.onClose}>
      {props.children}
      <p role="alert" className="problem">
        {props.problem}
      </p>
      <div className="actions">
        <button type="button" className="second" onClick={props.onClose}>
          Cancel
        </button>
        <button
          type="button"
          className={props.danger ? 'danger' : undefined}
          disabled={props.busy}
          onClick={props.onConfirm}
        >
          {props.action}
        </button>
      </div>
    </Dialog>
  )
}
