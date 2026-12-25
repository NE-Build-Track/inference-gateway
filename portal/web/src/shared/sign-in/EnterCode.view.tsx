import { Form } from '../ui/Form.view.tsx'
import { Title } from '../ui/Title.view.tsx'
import type { EnterCodeProps } from './sign-in.types.ts'

export function EnterCode({ email, busy, problem, onSubmit, onRestart }: EnterCodeProps) {
  return (
    <>
      <Title>Check your email</Title>
      <h1>Check your email</h1>
      <p>
        If <strong>{email}</strong> has an account, we sent it a code of six digits. It works for 10
        minutes, in this browser only.
      </p>
      <Form
        fields={['code']}
        busy={busy}
        problem={problem}
        submit="Sign in"
        onSubmit={({ code }) => onSubmit(code)}
      >
        <label htmlFor="code">Code</label>
        <input
          key="code"
          id="code"
          name="code"
          className="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="\s*(\d\s*){6}"
          title="Six digits"
          // biome-ignore lint/a11y/noAutofocus: the person has just asked for this step.
          autoFocus
          required
        />
      </Form>
      <button type="button" className="quiet" onClick={onRestart}>
        Use another address, or get a new code
      </button>
    </>
  )
}
