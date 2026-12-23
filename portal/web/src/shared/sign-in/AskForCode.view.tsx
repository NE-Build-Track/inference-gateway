import { Form } from '../ui/Form.view.tsx'
import type { AskForCodeProps } from './sign-in.types.ts'

export function AskForCode({ busy, problem, onSubmit }: AskForCodeProps) {
  return (
    <>
      <h1>Sign in</h1>
      <p>Type your email address. We'll send you a code to sign in with.</p>
      <Form busy={busy} problem={problem} submit="Send me a code" onSubmit={onSubmit} name="email">
        <label htmlFor="email">Email address</label>
        <input
          key="email"
          id="email"
          name="email"
          type="email"
          autoComplete="email"
          spellCheck={false}
          maxLength={254}
          required
        />
      </Form>
    </>
  )
}
