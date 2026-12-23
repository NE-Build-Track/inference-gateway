import { Form } from '../ui/Form.view.tsx'
import { Title } from '../ui/Title.view.tsx'
import type { AskForCodeProps } from './sign-in.types.ts'

export function AskForCode({ busy, problem, onSubmit }: AskForCodeProps) {
  return (
    <>
      <Title>Sign in</Title>
      <h1>Sign in</h1>
      <p>Type your email address. We'll send you a code to sign in with.</p>
      <Form
        fields={['email']}
        busy={busy}
        problem={problem}
        submit="Send me a code"
        onSubmit={({ email }) => onSubmit(email)}
      >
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
