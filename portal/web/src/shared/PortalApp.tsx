import './styles/all.ts'
import { QueryClientProvider } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { BrowserRouter } from 'react-router'
import { createClient, useSession, useSignOut } from './session/session.queries.ts'
import { Shell } from './shell/Shell.view.tsx'
import type { Place } from './shell/shell.types.ts'
import { SignInPage } from './sign-in/SignInPage.tsx'
import { Ready } from './ui/Ready.tsx'
import { Title } from './ui/Title.view.tsx'

export type PortalProps = {
  places: readonly Place[]
  /** Shown below the sign-in form. */
  aside?: ReactNode
  children: ReactNode
}

/** Shows the pages only to somebody who is signed in. */
function Gate({ places, aside, children }: PortalProps) {
  const session = useSession()
  const signingOut = useSignOut()
  return (
    <>
      {session.data === undefined && <Title />}
      <Ready query={session}>
        {(person) =>
          person ? (
            <Shell person={person.email} places={places} onSignOut={() => signingOut.mutate()}>
              {children}
            </Shell>
          ) : (
            <SignInPage aside={aside} />
          )
        }
      </Ready>
    </>
  )
}

export function PortalApp(props: PortalProps) {
  const [client] = useState(createClient)
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <Gate {...props} />
      </BrowserRouter>
    </QueryClientProvider>
  )
}
