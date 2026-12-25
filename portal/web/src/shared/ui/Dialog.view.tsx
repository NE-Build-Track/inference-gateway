import { type ReactNode, useId } from 'react'

export type DialogProps = { title: string; onClose: () => void; children: ReactNode }

/** The browser keeps the keyboard inside, closes on Escape, and then puts the focus back. */
function show(dialog: HTMLDialogElement) {
  dialog.showModal()
  return () => dialog.close()
}

/** A dialog that is open for as long as it is on the page. */
export function Dialog({ title, onClose, children }: DialogProps) {
  const id = useId()
  return (
    <dialog
      ref={show}
      aria-labelledby={id}
      onClose={(event) => {
        // One that has left the page has closed already, and another may have taken its place.
        if (event.currentTarget.isConnected) onClose()
      }}
    >
      <h2 id={id}>{title}</h2>
      {children}
    </dialog>
  )
}
