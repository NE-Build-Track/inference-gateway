import type { ReactNode } from 'react'
import { Logo } from '../ui/Logo.view.tsx'

export function SignInFrame({ children }: { children: ReactNode }) {
  return (
    <div className="sign-in">
      <header>
        <Logo />
      </header>
      <main>{children}</main>
    </div>
  )
}
