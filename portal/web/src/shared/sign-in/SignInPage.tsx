import { type ReactNode, useState } from 'react'
import { useAskForCode, useSignIn } from '../session/session.queries.ts'
import { AskForCode } from './AskForCode.view.tsx'
import { EnterCode } from './EnterCode.view.tsx'
import { SignInFrame } from './SignInFrame.view.tsx'
import { tidyCode } from './sign-in.model.ts'

export function SignInPage({ aside }: { aside?: ReactNode }) {
  const [sentTo, setSentTo] = useState<string | null>(null)
  const asking = useAskForCode()
  const signingIn = useSignIn()
  const restart = () => {
    signingIn.reset()
    setSentTo(null)
  }
  return (
    <SignInFrame>
      {sentTo === null ? (
        <AskForCode
          busy={asking.isPending}
          problem={asking.error?.message ?? null}
          onSubmit={(email) => asking.mutate(email, { onSuccess: () => setSentTo(email) })}
        />
      ) : (
        <EnterCode
          email={sentTo}
          busy={signingIn.isPending}
          problem={signingIn.error?.message ?? null}
          onSubmit={(code) => signingIn.mutate(tidyCode(code))}
          onRestart={restart}
        />
      )}
      {aside}
    </SignInFrame>
  )
}
