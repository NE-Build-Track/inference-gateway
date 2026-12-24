import type { ReactNode } from 'react'

/** Something to act on soon. What went wrong with this page itself is a Problem instead. */
export function Warning({ message, children }: { message: string; children?: ReactNode }) {
  return (
    <div className="warning">
      <p role="status">{message}</p>
      {children}
    </div>
  )
}
