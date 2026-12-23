import { Dialog } from '../../shared/ui/Dialog.view.tsx'
import { Field } from '../../shared/ui/Field.view.tsx'
import { Form } from '../../shared/ui/Form.view.tsx'
import type { EditUserProps } from './users.types.ts'

export function EditUser({ user, busy, problem, onSubmit, onClose }: EditUserProps) {
  return (
    <Dialog title="Change name or address" onClose={onClose}>
      <Form
        fields={['name', 'email']}
        submit="Save"
        busy={busy}
        problem={problem}
        onSubmit={onSubmit}
        onCancel={onClose}
      >
        <Field
          label="Name"
          name="name"
          maxLength={200}
          autoComplete="off"
          defaultValue={user.name}
          required
        />
        <Field
          label="Email address"
          name="email"
          type="email"
          optional
          maxLength={254}
          autoComplete="off"
          defaultValue={user.email ?? ''}
          hint="Whoever reads mail there can sign in to the customer portal as this user. Empty it to stop that."
        />
      </Form>
    </Dialog>
  )
}
